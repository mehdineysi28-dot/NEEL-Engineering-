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
        directory = getattr(os, "O_DIRECTORY", None)
        nofollow = getattr(os, "O_NOFOLLOW", None)
        if directory is None or nofollow is None:
            raise WorkspaceViolation("Secure workspace directory descriptors are unsupported")
        try:
            self._root_fd = os.open(self.root, os.O_RDONLY | directory | nofollow)
        except OSError as exc:
            raise WorkspaceViolation("Unable to pin the workspace root securely") from exc

    def close(self) -> None:
        """Release the pinned workspace directory descriptor."""
        fd = getattr(self, "_root_fd", None)
        if fd is not None:
            self._root_fd = None
            os.close(fd)

    def __enter__(self) -> "WorkspaceGuard":
        if getattr(self, "_root_fd", None) is None:
            raise WorkspaceViolation("WorkspaceGuard is closed")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass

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
        """Open a regular file beneath a pinned workspace root without following symlinks.

        Directory components are traversed relative to already-open descriptors,
        preventing path replacement races between validation and open. Only ordinary
        read/write/create/truncate/append flags are accepted. Unsupported platforms
        and closed guards fail closed.
        """
        nofollow = getattr(os, "O_NOFOLLOW", None)
        directory = getattr(os, "O_DIRECTORY", None)
        if nofollow is None or directory is None or not hasattr(os, "supports_dir_fd"):
            raise WorkspaceViolation("Secure descriptor-relative file access is unsupported")
        if os.open not in os.supports_dir_fd:
            raise WorkspaceViolation("Secure descriptor-relative file access is unsupported")
        if getattr(self, "_root_fd", None) is None:
            raise WorkspaceViolation("WorkspaceGuard is closed")

        raw = Path(candidate)
        if raw.is_absolute() or not raw.parts or any(part in ("", ".", "..") for part in raw.parts):
            raise WorkspaceViolation(f"Invalid workspace-relative path: {candidate}")

        access_mode = flags & os.O_ACCMODE
        allowed = os.O_ACCMODE
        for flag_name in ("O_CREAT", "O_EXCL", "O_TRUNC", "O_APPEND", "O_SYNC", "O_DSYNC"):
            allowed |= getattr(os, flag_name, 0)
        if flags < 0 or access_mode not in (os.O_RDONLY, os.O_WRONLY, os.O_RDWR) or flags & ~allowed:
            raise WorkspaceViolation("Unsupported file open flags")

        cloexec = getattr(os, "O_CLOEXEC", 0)
        nonblock = getattr(os, "O_NONBLOCK", 0)
        dir_fd = os.dup(self._root_fd)
        file_fd = None
        try:
            for part in raw.parts[:-1]:
                next_fd = os.open(
                    part, os.O_RDONLY | directory | nofollow | cloexec, dir_fd=dir_fd
                )
                os.close(dir_fd)
                dir_fd = next_fd
            file_fd = os.open(
                raw.parts[-1], flags | nofollow | nonblock | cloexec,
                mode, dir_fd=dir_fd,
            )
            if not stat.S_ISREG(os.fstat(file_fd).st_mode):
                raise WorkspaceViolation("Workspace target must be a regular file")
            stream_mode = {
                os.O_RDONLY: "rb",
                os.O_WRONLY: "wb",
                os.O_RDWR: "r+b",
            }[access_mode]
            stream = os.fdopen(file_fd, stream_mode)
            file_fd = None
            return stream
        except OSError as exc:
            if exc.errno in (getattr(os, "ELOOP", 40), 40, getattr(os, "ENOTDIR", 20), 20):
                raise WorkspaceViolation(
                    "Symbolic links or non-directory path components are not allowed"
                ) from exc
            raise
        finally:
            if file_fd is not None:
                os.close(file_fd)
            os.close(dir_fd)

    def ensure_parent(self, candidate: str | Path) -> Path:
        """Create parent directories without following symlinks.

        The returned path is descriptive only; use open_file() for actual file
        access so the operation remains anchored to the pinned directory fd.
        """
        raw = Path(candidate)
        if raw.is_absolute() or not raw.parts or any(
            part in ("", ".", "..") for part in raw.parts
        ):
            raise WorkspaceViolation(f"Invalid workspace-relative path: {candidate}")
        directory = getattr(os, "O_DIRECTORY", None)
        nofollow = getattr(os, "O_NOFOLLOW", None)
        if directory is None or nofollow is None or os.mkdir not in os.supports_dir_fd:
            raise WorkspaceViolation("Secure directory creation is unsupported")
        dir_fd = os.dup(self._root_fd)
        try:
            for part in raw.parts[:-1]:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=dir_fd)
                except FileExistsError:
                    pass
                next_fd = os.open(
                    part, os.O_RDONLY | directory | nofollow, dir_fd=dir_fd
                )
                os.close(dir_fd)
                dir_fd = next_fd
        except OSError as exc:
            if exc.errno in (getattr(os, "ELOOP", 40), 40, getattr(os, "ENOTDIR", 20), 20):
                raise WorkspaceViolation(
                    "Symbolic links or non-directory path components are not allowed"
                ) from exc
            raise
        finally:
            os.close(dir_fd)
        return self.root.joinpath(*raw.parts)
