"""Docker-backed, fail-closed sandbox runtime for generated Python.

The Docker daemon is an explicit host prerequisite. Containers receive no network,
no Linux capabilities, no writable root filesystem, a read-only task mount,
non-root UID, bounded memory/PIDs/CPU/output and no host secrets or Docker socket.
There is deliberately no unsandboxed fallback.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .sandbox import (
    MAX_INPUT_FILE_BYTES,
    MAX_INPUT_FILES,
    MAX_INPUT_FILES_TOTAL_BYTES,
    SandboxPolicy,
    SandboxPolicyError,
    SandboxResult,
    SandboxUnavailable,
)
from .workspace import WorkspaceGuard


@dataclass(frozen=True)
class DockerSandboxConfig:
    image: str = "python:3.12-slim"
    container_python: str = "/usr/local/bin/python3"
    runtime_uid: int = 65534
    runtime_gid: int = 65534

    def __post_init__(self) -> None:
        if not isinstance(self.image, str) or not self.image or len(self.image) > 256:
            raise SandboxPolicyError("sandbox image must be a non-empty bounded reference")
        if self.image.startswith("-") or any(
            not (ch.isalnum() or ch in "._/:@-") for ch in self.image
        ):
            raise SandboxPolicyError("sandbox image reference contains invalid characters")
        if any(ch.isspace() for ch in self.image) or "\x00" in self.image:
            raise SandboxPolicyError("sandbox image reference contains invalid characters")
        if not Path(self.container_python).is_absolute():
            raise SandboxPolicyError("container Python path must be absolute")
        for name, value in (("runtime_uid", self.runtime_uid), ("runtime_gid", self.runtime_gid)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise SandboxPolicyError(f"{name} must be a non-root positive integer")


class DockerSandbox:
    """Execute only allowlisted Python through a locked-down Docker container."""

    def __init__(
        self,
        workspace: str | Path,
        policy: SandboxPolicy,
        *,
        environment: Mapping[str, str] | None = None,
        config: DockerSandboxConfig | None = None,
    ) -> None:
        if os.name != "posix":
            raise SandboxUnavailable("Docker sandbox currently requires a POSIX host")
        self.guard = WorkspaceGuard(workspace)
        self.workspace = self.guard.ensure_directory(".docker-sandbox-work", mode=0o700)
        self.policy = policy
        self.config = config or DockerSandboxConfig(
            image=os.environ.get("NEEL_SANDBOX_IMAGE", "python:3.12-slim")
        )
        self.environment = dict(environment or {})
        for key, value in self.environment.items():
            if (not isinstance(key, str) or not key or not key.replace("_", "a").isalnum()
                or not key[0].isalpha()):
                raise SandboxPolicyError("environment variable names must be simple identifiers")
            if not isinstance(value, str) or "\x00" in value:
                raise SandboxPolicyError("environment values must be NUL-free strings")
        self.docker = shutil.which("docker")
        if not self.docker:
            raise SandboxUnavailable("Docker CLI is unavailable; refusing unsandboxed execution")

    def _validate_executable(self, executable: str) -> None:
        resolved = os.path.realpath(executable)
        if resolved not in self.policy.allowed_executables:
            raise SandboxPolicyError("executable is not allowlisted")
        if not Path(resolved).is_file() or not os.access(resolved, os.X_OK):
            raise SandboxPolicyError("allowlisted host executable is missing or not executable")
        if not Path(resolved).name.startswith("python"):
            raise SandboxPolicyError("Docker sandbox currently accepts only allowlisted Python executables")

    def _build_command(
        self,
        executable: str,
        args: Sequence[str],
        workdir: str | Path,
        container_name: str,
    ) -> list[str]:
        self._validate_executable(executable)
        if not isinstance(args, (list, tuple)) or any(
            not isinstance(arg, str) or "\x00" in arg for arg in args
        ):
            raise SandboxPolicyError("arguments must be a sequence of NUL-free strings")
        task_dir = Path(workdir).resolve(strict=True)
        try:
            task_dir.relative_to(self.workspace)
        except ValueError as exc:
            raise SandboxPolicyError("task workdir must stay inside the dedicated sandbox workspace") from exc
        if not task_dir.is_dir():
            raise SandboxPolicyError("task workdir must be an existing directory")
        if "," in str(task_dir):
            raise SandboxPolicyError("task workdir path cannot contain Docker mount separators")
        if not container_name.startswith("neel-task-") or len(container_name) > 64:
            raise SandboxPolicyError("invalid sandbox container identity")

        command = [
            self.docker, "run", "--rm", "--pull=never",
            "--name", container_name,
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--pids-limit", str(self.policy.max_processes),
            "--memory", str(self.policy.memory_limit_bytes),
            "--memory-swap", str(self.policy.memory_limit_bytes),
            "--cpus", "1",
            "--ulimit", f"cpu={self.policy.cpu_seconds}:{self.policy.cpu_seconds}",
            "--ulimit", f"fsize={self.policy.max_output_bytes}:{self.policy.max_output_bytes}",
            "--ulimit", f"nofile={self.policy.max_open_files}:{self.policy.max_open_files}",
            "--user", f"{self.config.runtime_uid}:{self.config.runtime_gid}",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777",
            "--mount", f"type=bind,src={task_dir},dst=/workspace,readonly",
            "--workdir", "/workspace",
            "--env", "PATH=/usr/local/bin:/usr/bin:/bin",
            "--env", "HOME=/tmp",
            "--env", "PYTHONDONTWRITEBYTECODE=1",
        ]
        for key, value in sorted(self.environment.items()):
            command.extend(["--env", key + "=" + value])
        command.extend([
            "--entrypoint", self.config.container_python,
            self.config.image,
            *args,
        ])
        return command

    def verify_runtime(self, executable: str | None = None) -> SandboxResult:
        """Check daemon and image, then execute a harmless Python preflight in isolation."""
        selected = executable or self.policy.allowed_executables[0]
        self._validate_executable(selected)
        for label, command in (
            ("Docker daemon", [self.docker, "info", "--format", "{{.ServerVersion}}"]),
            ("sandbox image", [self.docker, "image", "inspect", self.config.image, "--format", "{{.Id}}"]),
        ):
            try:
                check = subprocess.run(
                    command, stdin=subprocess.DEVNULL, capture_output=True,
                    timeout=min(10, self.policy.timeout_seconds), check=False,
                    env={"PATH": "/usr/bin:/bin"},
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SandboxUnavailable(f"{label} preflight failed: {type(exc).__name__}") from exc
            if check.returncode != 0:
                detail = check.stderr.decode("utf-8", "replace")[-600:].strip()
                raise SandboxUnavailable(f"{label} unavailable: {detail or 'non-zero exit'}")
        result = self.run(selected, ("-I", "-S", "-B", "-c", "pass"))
        if result.returncode != 0 or result.timed_out or result.cancelled:
            detail = result.stderr.decode("utf-8", "replace")[-800:].strip()
            raise SandboxUnavailable(f"Docker isolated execution preflight failed: {detail or result.returncode}")
        return result

    def run(
        self,
        executable: str,
        args: Sequence[str] = (),
        *,
        cancel_event=None,
    ) -> SandboxResult:
        with tempfile.TemporaryDirectory(prefix="task-", dir=self.workspace) as task_dir:
            task_path = Path(task_dir)
            os.chmod(task_path, 0o555)
            container_name = "neel-task-" + uuid.uuid4().hex[:20]
            command = self._build_command(executable, args, task_path, container_name)
            try:
                return self._run_command(command, container_name, cancel_event=cancel_event)
            finally:
                os.chmod(task_path, 0o700)

    def run_with_input_files(
        self,
        executable: str,
        args: Sequence[str],
        input_files: Mapping[str, bytes],
        *,
        cancel_event=None,
    ) -> SandboxResult:
        if not isinstance(input_files, Mapping) or not input_files or len(input_files) > MAX_INPUT_FILES:
            raise SandboxPolicyError("one to eight input files are required")
        total_bytes = 0
        for name, content in input_files.items():
            if (not isinstance(name, str) or not name or name in {".", ".."}
                or Path(name).name != name or Path(name).is_absolute() or "\x00" in name):
                raise SandboxPolicyError("input file names must be simple path components")
            if not isinstance(content, bytes) or len(content) > MAX_INPUT_FILE_BYTES:
                raise SandboxPolicyError("input files must be bytes no larger than 20 MiB")
            total_bytes += len(content)
            if total_bytes > MAX_INPUT_FILES_TOTAL_BYTES:
                raise SandboxPolicyError("combined input files exceed the 40 MiB limit")
        with tempfile.TemporaryDirectory(prefix="task-", dir=self.workspace) as task_dir:
            task_path = Path(task_dir)
            for name, content in input_files.items():
                target = task_path / name
                fd = os.open(
                    target,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                    0o444,
                )
                with os.fdopen(fd, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(target, 0o444)
            os.chmod(task_path, 0o555)
            container_name = "neel-task-" + uuid.uuid4().hex[:20]
            command = self._build_command(executable, args, task_path, container_name)
            try:
                return self._run_command(command, container_name, cancel_event=cancel_event)
            finally:
                os.chmod(task_path, 0o700)
                for child in task_path.iterdir():
                    if child.is_file() and not child.is_symlink():
                        os.chmod(child, 0o600)

    def _run_command(self, command: list[str], container_name: str, *, cancel_event=None) -> SandboxResult:
        with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
            try:
                process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=stdout_file, stderr=stderr_file,
                    close_fds=True, env={"PATH": "/usr/bin:/bin"}, start_new_session=True,
                )
            except OSError as exc:
                raise SandboxUnavailable(f"cannot start Docker sandbox: {type(exc).__name__}") from exc
            deadline = time.monotonic() + self.policy.timeout_seconds
            timed_out = False
            cancelled = False
            while process.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                time.sleep(0.025)
            if cancelled or timed_out:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)
            returncode = process.wait()
            # If the CLI was cancelled, explicitly stop/remove the daemon-side
            # container so a task cannot continue after its Worker lease is lost.
            if cancelled or timed_out:
                try:
                    subprocess.run(
                        [self.docker, "rm", "-f", container_name],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, timeout=5, check=False,
                        env={"PATH": "/usr/bin:/bin"},
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
            stdout_file.seek(0)
            stderr_file.seek(0)
            stdout_raw = stdout_file.read(self.policy.max_output_bytes + 1)
            stderr_raw = stderr_file.read(self.policy.max_output_bytes + 1)
            output_truncated = (
                len(stdout_raw) > self.policy.max_output_bytes
                or len(stderr_raw) > self.policy.max_output_bytes
            )
            stdout = stdout_raw[:self.policy.max_output_bytes]
            stderr = stderr_raw[:self.policy.max_output_bytes]
            if returncode == 125:
                detail = stderr.decode("utf-8", "replace")[-800:].strip()
                raise SandboxUnavailable(f"Docker refused isolated container execution: {detail}")
            return SandboxResult(
                -1 if cancelled or timed_out else returncode,
                stdout, stderr, timed_out, output_truncated, cancelled,
            )


def create_sandbox(
    workspace: str | Path,
    policy: SandboxPolicy,
    *,
    environment: Mapping[str, str] | None = None,
    backend: str | None = None,
):
    """Select an explicitly configured isolated backend; never fall back unsafely."""
    selected = (backend or os.environ.get("NEEL_SANDBOX_BACKEND", "docker")).strip().lower()
    if selected == "docker":
        return DockerSandbox(workspace, policy, environment=environment)
    if selected == "bubblewrap":
        from .sandbox import BubblewrapSandbox
        return BubblewrapSandbox(workspace, policy, environment=environment)
    raise SandboxPolicyError("NEEL_SANDBOX_BACKEND must be 'docker' or 'bubblewrap'")
