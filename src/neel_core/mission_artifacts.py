"""Immutable, owner-scoped durable artifacts for resumable development missions.

Artifacts are content-addressed beneath a guarded private workspace. This module
never extracts archives, executes code, or modifies a repository checkout.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path
from typing import Any

from .workspace import WorkspaceGuard, WorkspaceViolation

_SAFE_TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")
_SAFE_ARTIFACT_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MAX_ARTIFACT_BYTES = 2 * 1024 * 1024


class MissionArtifactError(RuntimeError):
    """An artifact is invalid, unavailable, or fails integrity verification."""


class MissionArtifactStore:
    """Store immutable bounded blobs using descriptor-safe workspace access."""

    def __init__(self, root: str | Path, *, max_artifact_bytes: int = _MAX_ARTIFACT_BYTES):
        if type(max_artifact_bytes) is not int or not 1 <= max_artifact_bytes <= _MAX_ARTIFACT_BYTES:
            raise ValueError("max_artifact_bytes must be between 1 byte and 2 MiB")
        self.workspace = WorkspaceGuard(root)
        self.max_artifact_bytes = max_artifact_bytes

    @staticmethod
    def _validate_identity(task_id: str, artifact_name: str) -> None:
        if not isinstance(task_id, str) or not _SAFE_TASK_ID.fullmatch(task_id):
            raise MissionArtifactError("invalid_mission_artifact_task_id")
        if not isinstance(artifact_name, str) or not _SAFE_ARTIFACT_NAME.fullmatch(artifact_name):
            raise MissionArtifactError("invalid_mission_artifact_name")

    def _directory(self, task_id: str) -> str:
        if not isinstance(task_id, str) or not _SAFE_TASK_ID.fullmatch(task_id):
            raise MissionArtifactError("invalid_mission_artifact_task_id")
        self.workspace.ensure_directory("tasks")
        self.workspace.ensure_directory(f"tasks/{task_id}")
        return f"tasks/{task_id}/artifacts"

    def put(self, task_id: str, artifact_name: str, content: bytes) -> dict[str, Any]:
        self._validate_identity(task_id, artifact_name)
        if not isinstance(content, bytes) or len(content) > self.max_artifact_bytes:
            raise MissionArtifactError("mission_artifact_content_out_of_bounds")
        digest = hashlib.sha256(content).hexdigest()
        directory = self._directory(task_id)
        self.workspace.ensure_directory(directory)
        relative_path = f"{directory}/{artifact_name}-{digest}.blob"

        # Content-addressed names make a retry deterministic. If a previous
        # process wrote the blob before its DB checkpoint, verify and reuse it.
        try:
            existing = self.get(
                task_id, relative_path, expected_sha256=digest,
                expected_size=len(content), artifact_name=artifact_name,
            )
            return existing
        except (FileNotFoundError, WorkspaceViolation):
            pass

        fd = None
        try:
            fd = self.workspace.open_file(
                relative_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
            view = memoryview(content)
            written = 0
            while written < len(view):
                count = os.write(fd, view[written:])
                if count <= 0:
                    raise MissionArtifactError("mission_artifact_write_incomplete")
                written += count
            os.fsync(fd)
        except Exception:
            if fd is not None:
                os.close(fd)
                fd = None
            self.workspace.unlink_file(relative_path, missing_ok=True)
            # A concurrent retry may have won the O_EXCL race. Re-open only
            # through WorkspaceGuard and accept it only if its digest matches.
            try:
                return self.get(
                    task_id, relative_path, expected_sha256=digest,
                    expected_size=len(content), artifact_name=artifact_name,
                )
            except Exception:
                raise
        finally:
            if fd is not None:
                os.close(fd)

        return {
            "name": artifact_name, "path": relative_path,
            "sha256": digest, "size_bytes": len(content),
        }

    def get(
        self, task_id: str, relative_path: str, *,
        expected_sha256: str, expected_size: int,
        artifact_name: str,
    ) -> dict[str, Any]:
        self._validate_identity(task_id, artifact_name)
        if not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
            raise MissionArtifactError("invalid_mission_artifact_digest")
        if type(expected_size) is not int or not 0 <= expected_size <= self.max_artifact_bytes:
            raise MissionArtifactError("invalid_mission_artifact_size")
        directory = self._directory(task_id)
        expected_path = f"{directory}/{artifact_name}-{expected_sha256}.blob"
        if relative_path != expected_path:
            raise MissionArtifactError("mission_artifact_path_mismatch")
        fd = self.workspace.open_file(relative_path, os.O_RDONLY)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size != expected_size:
                raise MissionArtifactError("mission_artifact_size_mismatch")
            chunks = []
            remaining = expected_size + 1
            while remaining:
                chunk = os.read(fd, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            content = b"".join(chunks)
        finally:
            os.close(fd)
        if len(content) != expected_size or hashlib.sha256(content).hexdigest() != expected_sha256:
            raise MissionArtifactError("mission_artifact_integrity_check_failed")
        return {
            "name": artifact_name, "path": relative_path,
            "sha256": expected_sha256, "size_bytes": expected_size,
            "content": content,
        }
