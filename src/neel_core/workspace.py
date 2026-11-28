"""Filesystem boundary enforcement for a designated workspace."""

from pathlib import Path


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

    def ensure_parent(self, candidate: str | Path) -> Path:
        target = self.resolve(candidate)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-resolve after directory creation to catch symlink changes.
        return self.resolve(target)
