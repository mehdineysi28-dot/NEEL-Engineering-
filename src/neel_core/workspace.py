"""Filesystem boundary enforcement for a designated workspace."""

import os
import stat
from pathlib import Path
from typing import BinaryIO


class WorkspaceViolation(PermissionError):
    """Raised when a path escapes the configured workspace."""


class WorkspaceGuard:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, candidate: str | Path) -> Path:
        raw = Path(candidate).expanduser()
        target = (raw if raw.is_absolute() else self.root / raw).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceViolation(f"Path is outside workspace: {candidate}") from exc
        return target

    def open_file(
        self, candidate: str | Path, flags: int = os.O_RDONLY, mode: int = 0o600
    ) -> BinaryIO:
        """Open a regular file beneath the workspace without following symlinks.

        Directory components are traversed relative to already-open directory
        descriptors, preventing path replacement races between validation and open.
        This security-sensitive API fails closed when the OS lacks required flags.
        """
        nofollow = getattr(os, "O_NOFOLLOW", None)
        directory = getattr(os, "O_DIRECTORY", None)
        if nofollow is None or directory is None or not hasattr(os, "supports_dir_fd"):
            raise WorkspaceViolation("Secure descriptor-relative file access is unsupported")
        if os.open not in os.supports_dir_fd:
            raise WorkspaceViolation("Secure descriptor-relative file access is unsupported")

        raw = Path(candidate)
        if raw.is_absolute() or not raw.parts or any(part in ("", ".", "..") for part in raw.parts):
            raise WorkspaceViolation(f"Invalid workspace-relative path: {candidate}")

        cloexec = getattr(os, "O_CLOEXEC", 0)
        nonblock = getattr(os, "O_NONBLOCK", 0)
        dir_fd = os.open(self.root, os.O_RDONLY | directory | nofollow | cloexec)
        try:
            for part in raw.parts[:-1]:
                next_fd = os.open(
                    part, os.O_RDONLY | directory | nofollow | cloexec, dir_fd=dir_fd
                )
                os.close(dir_fd)
                dir_fd = next_fd
            file_fd = os.open(raw.parts[-1], flags | nofollow | nonblock | cloexec, mode, dir_fd=dir_fd)
            if not stat.S_ISREG(os.fstat(file_fd).st_mode):
                os.close(file_fd)
                raise WorkspaceViolation("Workspace target must be a regular file")
            return os.fdopen(file_fd, "r+b" if flags & os.O_RDWR else "wb" if flags & os.O_WRONLY else "rb")
        except OSError as exc:
            if exc.errno in (getattr(os, "ELOOP", 40), 40, getattr(os, "ENOTDIR", 20), 20):
                raise WorkspaceViolation("Symbolic links or non-directory path components are not allowed") from exc
            raise
        finally:
            os.close(dir_fd)

    def ensure_parent(self, candidate: str | Path) -> Path:
        target = self.resolve(candidate)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-resolve after directory creation to catch symlink changes.
        return self.resolve(target)
