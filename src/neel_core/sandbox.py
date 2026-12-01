"""Fail-closed Bubblewrap runner for disposable NEEL workspaces.

This is an opt-in execution boundary, not a claim that the host is sandbox-ready.
It never falls back to an unsandboxed subprocess.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import platform
import selectors
import shutil
import signal
import subprocess
import time


class SandboxError(RuntimeError):
    """Base error for sandbox execution."""


class SandboxUnavailableError(SandboxError):
    """Raised when the required Linux isolation runtime is unavailable."""


class SandboxLimitExceeded(SandboxError):
    """Raised when execution exceeds a configured time or output limit."""


@dataclass(frozen=True)
class SandboxResult:
    returncode: int
    stdout: str
    stderr: str


class BubblewrapSandbox:
    """Execute an absolute-path argv inside a network-isolated Bubblewrap namespace.

    Only /usr and the minimum dynamic-loader directories are exposed read-only.
    The supplied dedicated scratch workspace is the only writable host bind.
    """

    def __init__(
        self,
        workspace: str | Path,
        *,
        bwrap_path: str | None = None,
        prlimit_path: str | None = None,
        timeout_seconds: float = 30,
        max_output_bytes: int = 1_000_000,
        cpu_seconds: int = 30,
        address_space_bytes: int = 536_870_912,
        max_processes: int = 32,
        max_file_bytes: int = 50_000_000,
        max_open_files: int = 64,
    ) -> None:
        raw = Path(workspace).expanduser()
        if raw.is_symlink():
            raise SandboxError("Sandbox workspace itself must not be a symlink")
        try:
            root = raw.resolve(strict=True)
        except OSError as exc:
            raise SandboxError("Sandbox workspace must already exist") from exc
        if not root.is_dir():
            raise SandboxError("Sandbox workspace must be a directory")
        if not 0.1 <= timeout_seconds <= 300:
            raise ValueError("timeout_seconds must be between 0.1 and 300")
        if isinstance(max_output_bytes, bool) or not isinstance(max_output_bytes, int) or not 1 <= max_output_bytes <= 10_000_000:
            raise ValueError("max_output_bytes must be between 1 and 10000000")
        limits = {
            "cpu_seconds": (cpu_seconds, 1, 300),
            "address_space_bytes": (address_space_bytes, 16_777_216, 4_294_967_296),
            "max_processes": (max_processes, 1, 256),
            "max_file_bytes": (max_file_bytes, 1, 1_000_000_000),
            "max_open_files": (max_open_files, 8, 1024),
        }
        for name, (value, minimum, maximum) in limits.items():
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
        identity = root.stat()
        self.workspace = root
        self._workspace_identity = (identity.st_dev, identity.st_ino)
        self.bwrap_path = bwrap_path
        self.prlimit_path = prlimit_path
        self.timeout_seconds = float(timeout_seconds)
        self.max_output_bytes = max_output_bytes
        self.cpu_seconds = cpu_seconds
        self.address_space_bytes = address_space_bytes
        self.max_processes = max_processes
        self.max_file_bytes = max_file_bytes
        self.max_open_files = max_open_files

    def _verify_workspace_identity(self) -> None:
        """Reject a workspace path replaced after sandbox construction."""
        try:
            current = self.workspace.lstat()
            resolved = self.workspace.resolve(strict=True)
        except OSError as exc:
            raise SandboxError("Sandbox workspace changed or disappeared") from exc
        if self.workspace.is_symlink() or not resolved.is_dir():
            raise SandboxError("Sandbox workspace must remain a real directory")
        if (current.st_dev, current.st_ino) != self._workspace_identity:
            raise SandboxError("Sandbox workspace identity changed after initialization")

    @staticmethod
    def _validate_argv(argv: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        if not isinstance(argv, (list, tuple)) or not 1 <= len(argv) <= 128:
            raise ValueError("argv must contain between 1 and 128 arguments")
        if any(not isinstance(item, str) or not item or "\x00" in item or len(item) > 8192 for item in argv):
            raise ValueError("argv entries must be non-empty strings without NUL and at most 8192 characters")
        if sum(len(item) for item in argv) > 65536:
            raise ValueError("argv exceeds the 65536-character limit")
        executable = PurePosixPath(argv[0])
        if not executable.is_absolute() or ".." in executable.parts:
            raise ValueError("executable must be an absolute path without parent traversal")
        if executable.name.lower() in {"sh", "bash", "dash", "zsh", "ksh", "csh", "fish"}:
            raise ValueError("shell interpreters are not permitted in sandbox argv")
        allowed = ("/usr/", "/bin/", "/sbin/", "/lib/", "/lib64/", "/workspace/")
        if not any(argv[0].startswith(prefix) for prefix in allowed):
            raise ValueError("executable must be inside an exposed runtime directory or workspace")
        return tuple(argv)

    def _resolve_bwrap(self) -> str:
        if platform.system() != "Linux":
            raise SandboxUnavailableError("Bubblewrap isolation is supported only on Linux")
        candidate = self.bwrap_path or shutil.which("bwrap")
        if not candidate:
            raise SandboxUnavailableError("Bubblewrap is not installed; refusing unsandboxed execution")
        resolved = shutil.which(candidate) if not Path(candidate).is_absolute() else candidate
        if not resolved or not os.path.isfile(resolved) or not os.access(resolved, os.X_OK):
            raise SandboxUnavailableError("Bubblewrap executable is unavailable or not executable")
        return resolved

    def _resolve_prlimit(self) -> str:
        candidate = self.prlimit_path or shutil.which("prlimit")
        if not candidate:
            raise SandboxUnavailableError("prlimit is not installed; refusing execution without resource limits")
        resolved = shutil.which(candidate) if not Path(candidate).is_absolute() else candidate
        if not resolved or not os.path.isfile(resolved) or not os.access(resolved, os.X_OK):
            raise SandboxUnavailableError("prlimit executable is unavailable or not executable")
        return resolved

    def _apply_resource_limits(self, prlimit: str, command: list[str]) -> list[str]:
        """Apply inherited per-process RLIMITs before Bubblewrap starts."""
        return [
            prlimit,
            f"--cpu={self.cpu_seconds}",
            f"--as={self.address_space_bytes}",
            f"--nproc={self.max_processes}",
            f"--fsize={self.max_file_bytes}",
            f"--nofile={self.max_open_files}",
            "--core=0", "--", *command,
        ]

    def _build_command(self, bwrap: str, argv: tuple[str, ...]) -> list[str]:
        command = [
            bwrap, "--die-with-parent", "--new-session", "--unshare-all",
            "--ro-bind", "/usr", "/usr",
        ]
        for host_path in ("/lib", "/lib64"):
            if os.path.exists(host_path):
                command.extend(["--ro-bind", host_path, host_path])
        if Path("/bin").is_symlink():
            command.extend(["--symlink", "usr/bin", "/bin"])
        elif Path("/bin").is_dir():
            command.extend(["--ro-bind", "/bin", "/bin"])
        if Path("/sbin").is_symlink():
            command.extend(["--symlink", "usr/sbin", "/sbin"])
        elif Path("/sbin").is_dir():
            command.extend(["--ro-bind", "/sbin", "/sbin"])

        command.extend([
            "--dir", "/etc", "--dir", "/tmp", "--tmpfs", "/tmp",
            "--dir", "/home", "--dir", "/root", "--dir", "/var",
            "--dir", "/run", "--proc", "/proc", "--dev", "/dev",
        ])
        if os.path.isfile("/etc/ld.so.cache"):
            command.extend(["--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache"])
        command.extend([
            "--bind", str(self.workspace), "/workspace",
            "--chdir", "/workspace",
            "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "HOME", "/tmp",
            "--setenv", "TMPDIR", "/tmp",
            "--setenv", "LANG", "C.UTF-8",
            "--", *argv,
        ])
        return command

    @staticmethod
    def _kill_process_group(process: subprocess.Popen) -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def run(self, argv: list[str] | tuple[str, ...]) -> SandboxResult:
        """Run argv with no shell, no inherited host environment, and bounded output."""
        args = self._validate_argv(argv)
        self._verify_workspace_identity()
        bwrap = self._resolve_bwrap()
        prlimit = self._resolve_prlimit()
        command = self._apply_resource_limits(prlimit, self._build_command(bwrap, args))
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": "/tmp",
            "TMPDIR": "/tmp",
            "LANG": "C.UTF-8",
        }
        try:
            process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                close_fds=True, start_new_session=True, env=env,
            )
        except OSError as exc:
            raise SandboxUnavailableError(
                "Bubblewrap could not start; no unsandboxed fallback was attempted"
            ) from exc

        output = {"stdout": bytearray(), "stderr": bytearray()}
        selector = selectors.DefaultSelector()
        assert process.stdout is not None and process.stderr is not None
        for name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        deadline = time.monotonic() + self.timeout_seconds
        total = 0
        try:
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SandboxLimitExceeded("Sandbox execution timed out")
                for key, _ in selector.select(min(remaining, 0.1)):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                        continue
                    total += len(chunk)
                    if total > self.max_output_bytes:
                        raise SandboxLimitExceeded("Sandbox output exceeded its configured limit")
                    output[key.data].extend(chunk)
            returncode = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except (SandboxLimitExceeded, subprocess.TimeoutExpired):
            self._kill_process_group(process)
            process.wait()
            raise
        finally:
            if process.poll() is None:
                self._kill_process_group(process)
                process.wait()
            selector.close()
            for stream in (process.stdout, process.stderr):
                if not stream.closed:
                    stream.close()

        return SandboxResult(
            returncode=returncode,
            stdout=output["stdout"].decode("utf-8", errors="replace"),
            stderr=output["stderr"].decode("utf-8", errors="replace"),
        )
