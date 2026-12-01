"""Fail-closed Linux process sandbox using bubblewrap and prlimit.

This is an opt-in execution boundary for explicitly allowlisted executables.
It is not a container runtime and must be validated on the deployment kernel.
No shell is used; network namespaces are disabled, the namespace root is a
fresh tmpfs with only selected runtime directories mounted read-only, and each
task receives a private ephemeral writable workspace.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .workspace import WorkspaceGuard


MAX_INPUT_FILE_BYTES = 20 * 1024 * 1024
MAX_INPUT_FILES = 8
MAX_INPUT_FILES_TOTAL_BYTES = 40 * 1024 * 1024


class SandboxUnavailable(RuntimeError):
    """Raised when required OS isolation primitives are unavailable."""


class SandboxPolicyError(ValueError):
    """Raised when a requested execution violates the sandbox policy."""


@dataclass(frozen=True)
class SandboxPolicy:
    allowed_executables: tuple[str, ...]
    timeout_seconds: int = 30
    memory_limit_bytes: int = 512 * 1024 * 1024
    cpu_seconds: int = 20
    max_output_bytes: int = 1024 * 1024
    max_processes: int = 16
    max_open_files: int = 64

    def __post_init__(self) -> None:
        if not self.allowed_executables:
            raise SandboxPolicyError("at least one executable must be explicitly allowlisted")
        normalized = []
        for executable in self.allowed_executables:
            if not isinstance(executable, str) or not os.path.isabs(executable):
                raise SandboxPolicyError("allowlisted executable paths must be absolute")
            normalized.append(os.path.realpath(executable))
        if len(set(normalized)) != len(normalized):
            raise SandboxPolicyError("duplicate executable paths are not allowed")
        object.__setattr__(self, "allowed_executables", tuple(normalized))
        limits = (
            ("timeout_seconds", self.timeout_seconds, 1, 3600),
            ("memory_limit_bytes", self.memory_limit_bytes, 16 * 1024 * 1024, 16 * 1024**3),
            ("cpu_seconds", self.cpu_seconds, 1, 3600),
            ("max_output_bytes", self.max_output_bytes, 1024, 64 * 1024 * 1024),
            ("max_processes", self.max_processes, 1, 256),
            ("max_open_files", self.max_open_files, 16, 4096),
        )
        for name, value, minimum, maximum in limits:
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise SandboxPolicyError(f"{name} must be between {minimum} and {maximum}")


@dataclass(frozen=True)
class SandboxResult:
    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool
    output_truncated: bool
    cancelled: bool = False


class BubblewrapSandbox:
    """Run a fixed executable with Linux namespaces, resource limits and no network."""

    def __init__(
        self,
        workspace: str | Path,
        policy: SandboxPolicy,
        *,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        if os.name != "posix" or not Path("/proc").is_dir():
            raise SandboxUnavailable("sandbox currently requires a Linux host")
        self.guard = WorkspaceGuard(workspace)
        self.workspace = self.guard.ensure_directory(".sandbox-work", mode=0o700)
        self.policy = policy
        self.environment = dict(environment or {})
        for key, value in self.environment.items():
            if not isinstance(key, str) or not key or not key.replace("_", "a").isalnum() or not key[0].isalpha():
                raise SandboxPolicyError("environment variable names must be simple identifiers")
            if not isinstance(value, str) or "\x00" in value:
                raise SandboxPolicyError("environment values must be NUL-free strings")
        self.bwrap = shutil.which("bwrap")
        self.prlimit = shutil.which("prlimit")
        if not self.bwrap or not self.prlimit:
            raise SandboxUnavailable("both bubblewrap (bwrap) and prlimit are required; refusing unsandboxed execution")

    def _build_command(self, executable: str, args: Sequence[str], workdir: str | Path | None = None) -> list[str]:
        resolved = os.path.realpath(executable)
        if resolved not in self.policy.allowed_executables:
            raise SandboxPolicyError("executable is not allowlisted")
        if not Path(resolved).is_file() or not os.access(resolved, os.X_OK):
            raise SandboxPolicyError("allowlisted executable is missing or not executable")
        if not isinstance(args, (list, tuple)) or any(not isinstance(arg, str) or "\x00" in arg for arg in args):
            raise SandboxPolicyError("arguments must be a sequence of NUL-free strings")
        if not Path(resolved).is_relative_to("/usr"):
            raise SandboxPolicyError("only executables installed under /usr are currently supported")
        task_dir = Path(workdir).resolve() if workdir is not None else self.workspace
        try:
            task_dir.relative_to(self.workspace)
        except ValueError as exc:
            raise SandboxPolicyError("task workdir must stay inside the dedicated sandbox workspace") from exc
        if not task_dir.is_dir():
            raise SandboxPolicyError("task workdir must be an existing directory")
        command = [
            self.prlimit,
            f"--as={self.policy.memory_limit_bytes}",
            f"--cpu={self.policy.cpu_seconds}",
            f"--fsize={self.policy.max_output_bytes}",
            f"--nproc={self.policy.max_processes}",
            f"--nofile={self.policy.max_open_files}",
            "--",
            self.bwrap,
            "--die-with-parent",
            "--new-session",
            "--unshare-all",
            "--tmpfs", "/",
            "--dir", "/usr",
            "--ro-bind", "/usr", "/usr",
            "--dir", "/etc",
            "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
            "--dir", "/lib",
            "--ro-bind-try", "/lib", "/lib",
            "--dir", "/lib64",
            "--ro-bind-try", "/lib64", "/lib64",
            "--dev", "/dev",
            "--proc", "/proc",
            "--tmpfs", "/tmp",
            "--tmpfs", "/workspace",
            "--bind", str(task_dir), "/workspace",
            "--chdir", "/workspace",
            "--clearenv",
            "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
            "--setenv", "HOME", "/tmp",
        ]
        for key, value in sorted(self.environment.items()):
            command.extend(["--setenv", key, value])
        command.extend(["--", resolved, *args])
        return command

    def verify_runtime(self, executable: str | None = None) -> SandboxResult:
        """Prove this host can launch an allowlisted process inside Bubblewrap.

        Presence of bwrap is not sufficient: host user-namespace policy and
        container security settings can still prevent namespace creation.
        This check never falls back to unsandboxed execution.
        """
        selected = executable or self.policy.allowed_executables[0]
        if os.path.realpath(selected) not in self.policy.allowed_executables:
            raise SandboxPolicyError("sandbox preflight executable is not allowlisted")
        result = self.run(selected, ())
        if result.cancelled or result.timed_out or result.returncode != 0:
            # Preserve a bounded, non-secret host error so CI can distinguish
            # namespace denial, missing mounts, resource limits, and timeouts.
            # Never continue to execution when this preflight fails.
            stderr = result.stderr.decode("utf-8", "replace")[-1200:].strip()
            stdout = result.stdout.decode("utf-8", "replace")[-400:].strip()
            details = [
                f"returncode={result.returncode}",
                f"timed_out={result.timed_out}",
                f"cancelled={result.cancelled}",
            ]
            if stderr:
                details.append(f"stderr={stderr!r}")
            if stdout:
                details.append(f"stdout={stdout!r}")
            raise SandboxUnavailable(
                "Bubblewrap runtime preflight failed; refusing sandbox-required execution; "
                + "; ".join(details)
            )
        return result

    def run(self, executable: str, args: Sequence[str] = (), *, cancel_event=None) -> SandboxResult:
        # Each task receives a fresh writable directory; private state, DBs and audit logs are not mounted.
        with tempfile.TemporaryDirectory(prefix="task-", dir=self.workspace) as task_dir:
            command = self._build_command(executable, args, task_dir)
            return self._run_command(command, cancel_event=cancel_event)

    def run_with_input_files(
        self, executable: str, args: Sequence[str], input_files: Mapping[str, bytes],
        *, cancel_event=None,
    ) -> SandboxResult:
        """Run an allowlisted program with bounded, private input files."""
        if not isinstance(input_files, Mapping) or not input_files or len(input_files) > MAX_INPUT_FILES:
            raise SandboxPolicyError("one to eight input files are required")
        total_bytes = 0
        for name, content in input_files.items():
            if (not isinstance(name, str) or not name or name in {".", ".."}
                or Path(name).name != name or Path(name).is_absolute() or chr(0) in name):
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
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
            command = self._build_command(executable, args, task_path)
            return self._run_command(command, cancel_event=cancel_event)

    def _run_command(self, command: list[str], *, cancel_event=None) -> SandboxResult:
        # Temporary files avoid buffering unbounded child output in Python memory.
        with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=stdout_file,
                stderr=stderr_file,
                close_fds=True,
                env={"PATH": "/usr/bin:/bin"},
                start_new_session=True,
            )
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
                # Kill the complete subprocess group, not just the immediate
                # prlimit/bwrap process, so descendants cannot outlive a task.
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
                # The group may still contain descendants even if its leader
                # exited; issue SIGKILL to the group after the grace period.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=1.0)
            returncode = process.wait()
            if cancelled or timed_out:
                returncode = -1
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
            return SandboxResult(returncode, stdout, stderr, timed_out, output_truncated, cancelled)
