"""Filesystem boundary enforcement for a designated workspace.

Path-returning helpers are for validation/display only. Security-sensitive file
access must use open_file(), which walks directory descriptors and refuses
symlinks in every path component (POSIX platforms with dir_fd/O_NOFOLLOW).
"""
from __future__ import annotations

import os
import stat
from pathlib import Path


class WorkspaceViolation(PermissionError):
    """Raised when a path escapes the configured workspace or is unsafe."""


class WorkspaceGuard:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.root.is_dir():
            raise WorkspaceViolation("Workspace root must be a directory")
        # State/workspace directories contain secrets, audit data and SQLite files.
        # Restrict the directory itself so SQLite-created WAL/SHM sidecars inherit
        # a private parent-directory boundary.
        os.chmod(self.root, 0o700)

    def resolve(self, candidate: str | Path) -> Path:
        """Resolve and check a path; do not use this result for security-sensitive open()."""
        raw = Path(candidate).expanduser()
        target = (raw if raw.is_absolute() else self.root / raw).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceViolation("Path is outside workspace") from exc
        return target

    def _relative_parts(self, candidate: str | Path) -> tuple[str, ...]:
        raw = Path(candidate).expanduser()
        if raw.is_absolute():
            try:
                raw = raw.relative_to(self.root)
            except ValueError as exc:
                raise WorkspaceViolation("Path is outside workspace") from exc
        parts = raw.parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise WorkspaceViolation("Path must name an item inside the workspace")
        if any("\x00" in part for part in parts):
            raise WorkspaceViolation("NUL bytes are not allowed in paths")
        return parts

    @staticmethod
    def _require_descriptor_support() -> None:
        required = (os.open, os.mkdir)
        if os.name != "posix" or os.open not in os.supports_dir_fd or os.mkdir not in os.supports_dir_fd:
            raise WorkspaceViolation("Descriptor-safe workspace access is unavailable on this platform")
        if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
            raise WorkspaceViolation("Platform lacks required no-follow directory flags")

    def _open_parent_chain(self, parts: tuple[str, ...]) -> tuple[int, list[int]]:
        self._require_descriptor_support()
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        root_fd = os.open(self.root, flags)
        opened = [root_fd]
        current = root_fd
        try:
            for component in parts:
                next_fd = os.open(component, flags, dir_fd=current)
                opened.append(next_fd)
                current = next_fd
            return current, opened
        except OSError as exc:
            for fd in reversed(opened):
                os.close(fd)
            raise WorkspaceViolation("A path component is missing, not a directory, or a symlink") from exc

    def ensure_parent(self, candidate: str | Path) -> Path:
        """Create parent directories without following symlinks; returned Path is not an open handle."""
        parts = self._relative_parts(candidate)
        parent_parts = parts[:-1]
        self._require_descriptor_support()
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        root_fd = os.open(self.root, flags)
        opened = [root_fd]
        current = root_fd
        try:
            for component in parent_parts:
                try:
                    next_fd = os.open(component, flags, dir_fd=current)
                except FileNotFoundError:
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=current)
                    except FileExistsError:
                        pass
                    next_fd = os.open(component, flags, dir_fd=current)
                opened.append(next_fd)
                current = next_fd
        except OSError as exc:
            raise WorkspaceViolation("Cannot safely create or open workspace parent") from exc
        finally:
            for fd in reversed(opened):
                os.close(fd)
        return self.root.joinpath(*parent_parts)

    def ensure_directory(self, candidate: str | Path, mode: int = 0o700) -> Path:
        """Create/open a directory without following symlinks in any path component."""
        parts = self._relative_parts(candidate)
        parent_fd, opened = self._open_parent_chain(parts[:-1])
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        try:
            try:
                os.mkdir(parts[-1], mode=mode, dir_fd=parent_fd)
            except FileExistsError:
                pass
            fd = os.open(parts[-1], flags, dir_fd=parent_fd)
            try:
                if not stat.S_ISDIR(os.fstat(fd).st_mode):
                    raise WorkspaceViolation("Workspace item must be a directory")
                os.fchmod(fd, mode)
            finally:
                os.close(fd)
        except OSError as exc:
            raise WorkspaceViolation("Directory cannot be safely created or opened") from exc
        finally:
            for directory_fd in reversed(opened):
                os.close(directory_fd)
        return self.root.joinpath(*parts)

    def unlink_file(self, candidate: str | Path, *, missing_ok: bool = False) -> None:
        """Unlink a directory entry through a pinned, symlink-free parent chain."""
        parts = self._relative_parts(candidate)
        parent_fd, opened = self._open_parent_chain(parts[:-1])
        try:
            try:
                os.unlink(parts[-1], dir_fd=parent_fd)
            except FileNotFoundError:
                if not missing_ok:
                    raise
        except OSError as exc:
            raise WorkspaceViolation("File cannot be safely removed inside the workspace") from exc
        finally:
            for directory_fd in reversed(opened):
                os.close(directory_fd)

    def rename_file(self, source: str | Path, destination: str | Path) -> None:
        """Atomically rename a regular workspace file without following symlinks."""
        source_parts = self._relative_parts(source)
        destination_parts = self._relative_parts(destination)
        source_parent, source_opened = self._open_parent_chain(source_parts[:-1])
        destination_parent, destination_opened = self._open_parent_chain(destination_parts[:-1])
        try:
            try:
                info = os.stat(source_parts[-1], dir_fd=source_parent, follow_symlinks=False)
            except FileNotFoundError:
                raise
            if not stat.S_ISREG(info.st_mode):
                raise WorkspaceViolation("Only regular workspace files may be renamed")
            os.rename(
                source_parts[-1], destination_parts[-1],
                src_dir_fd=source_parent, dst_dir_fd=destination_parent,
            )
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise WorkspaceViolation("File cannot be safely renamed inside the workspace") from exc
        finally:
            for directory_fd in reversed(destination_opened):
                os.close(directory_fd)
            for directory_fd in reversed(source_opened):
                os.close(directory_fd)

    def open_file(self, candidate: str | Path, flags: int = os.O_RDONLY, mode: int = 0o600) -> int:
        """Open a workspace file via pinned directory descriptors; caller must os.close(fd).

        Symlinks are refused in all parent components and at the final component.
        This API intentionally fails closed where POSIX dir_fd/O_NOFOLLOW is absent.
        """
        parts = self._relative_parts(candidate)
        parent_fd, opened = self._open_parent_chain(parts[:-1])
        final_flags = flags | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        if hasattr(os, "O_CLOEXEC"):
            final_flags |= os.O_CLOEXEC
        try:
            fd = os.open(parts[-1], final_flags, mode, dir_fd=parent_fd)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise WorkspaceViolation("Only regular files may be opened through WorkspaceGuard")
            return fd
        except OSError as exc:
            raise WorkspaceViolation("File cannot be safely opened inside the workspace") from exc
        finally:
            for directory_fd in reversed(opened):
                os.close(directory_fd)
