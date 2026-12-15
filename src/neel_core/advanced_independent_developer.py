"""Evidence-first advanced independent developer orchestration for NEEL.

This layer keeps the legacy provider and patch validators as the narrow model
adapter, while adding task identity, source/workspace separation, immutable
evidence, unified diffs, content hashes and an append-only audit trail.
It never executes generated code and never writes to Git.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

from .independent_developer import (
    IndependentDeveloper as _ProviderPatchEngine,
    IndependentDeveloperError,
    ModelProvider,
    scan_repository,
)


class AdvancedIndependentDeveloper(_ProviderPatchEngine):
    """Owner-gated, evidence-producing coding agent with no implicit capabilities."""

    VERSION = "2.0.0"
    MAX_DIFF_BYTES = 2 * 1024 * 1024

    def __init__(self, provider: ModelProvider) -> None:
        super().__init__(provider)

    @staticmethod
    def _sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def _write_exclusive(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        except Exception:
            try:
                path.unlink(missing_ok=True)
            finally:
                raise

    def prepare_advanced_mission(
        self,
        request: str,
        source_repository: str | Path,
        isolated_workspace: str | Path,
    ) -> dict[str, Any]:
        source = Path(source_repository).resolve(strict=True)
        workspace = Path(isolated_workspace).expanduser().resolve()
        if not source.is_dir():
            raise IndependentDeveloperError("source_repository_must_be_directory")
        if workspace == source:
            raise IndependentDeveloperError("workspace_must_be_distinct_from_source_repository")
        try:
            workspace.relative_to(source)
        except ValueError:
            pass
        else:
            # Even an ignored top-level directory is part of the checkout.
            # Keep every workspace outside the repository, not merely outside
            # the currently scanned src/tests/docs subtrees.
            raise IndependentDeveloperError("workspace_must_be_outside_source_repository")
        if workspace.exists():
            raise IndependentDeveloperError("isolated_workspace_destination_must_be_new")
        if not isinstance(request, str) or not request.strip() or len(request) > 4000:
            raise IndependentDeveloperError("mission_request_must_contain_1_to_4000_characters")

        before = scan_repository(source)
        source_digest = self._sha256(
            json.dumps(before.files, sort_keys=True, ensure_ascii=False).encode("utf-8")
        )
        started = time.time()
        # The inherited planner and patch validator are retained as the narrow,
        # provider-backed adapter; all writes remain inside the new workspace.
        report = super().prepare_advanced_mission(request, source, workspace)

        try:
            after = scan_repository(workspace)
            changed = sorted(report["changed_files"])
            diff_parts: list[str] = []
            file_evidence: list[dict[str, Any]] = []
            for relative in changed:
                old = before.files.get(relative, "")
                new = after.files.get(relative, "")
                diff_parts.extend(difflib.unified_diff(
                    old.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile="a/" + relative,
                    tofile="b/" + relative,
                ))
                encoded = new.encode("utf-8")
                file_evidence.append({
                    "path": relative,
                    "sha256": self._sha256(encoded),
                    "size_bytes": len(encoded),
                    "source_file_existed": relative in before.files,
                })

            diff = "".join(diff_parts).encode("utf-8")
            if len(diff) > self.MAX_DIFF_BYTES:
                raise IndependentDeveloperError("evidence_diff_limit_exceeded")

            evidence_dir = workspace / ".neel-evidence"
            evidence_dir.mkdir(mode=0o700)
            diff_path = evidence_dir / "proposal.diff"
            self._write_exclusive(diff_path, diff)

            task_id = self._sha256(
                (source_digest + "\0" + request.strip()).encode("utf-8")
            )[:32]
            evidence = {
                "schema_version": 1,
                "agent": "NEEL Advanced Independent Developer",
                "agent_version": self.VERSION,
                "task_id": task_id,
                "status": "review_only",
                "created_at_unix": int(started),
                "duration_seconds": round(time.time() - started, 3),
                "source_snapshot_sha256": source_digest,
                "plan": report["plan"],
                "summary": report["summary"],
                "inspected_file_count": report["inspected_file_count"],
                "changed_files": file_evidence,
                "diff": {
                    "path": ".neel-evidence/proposal.diff",
                    "sha256": self._sha256(diff),
                    "size_bytes": len(diff),
                },
                "execution": {"performed": False, "reason": "verified_sandbox_adapter_not_enabled"},
                "tests": {"performed": False, "reason": "generated_code_execution_not_authorized"},
                "model_provider": {"configured": True, "used_for_planning_and_patch": True},
                "owner_approval_required": True,
                "git_write": False,
                "commit": False,
                "push": False,
                "merge": False,
                "deploy": False,
            }
            evidence_bytes = (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            self._write_exclusive(evidence_dir / "evidence.json", evidence_bytes)
            audit = [
                {"event": "mission_started", "at_unix": int(started), "task_id": task_id},
                {"event": "source_snapshot_captured", "at_unix": int(started), "sha256": source_digest},
                {"event": "patch_prepared", "at_unix": int(time.time()), "changed_files": changed},
                {"event": "review_evidence_written", "at_unix": int(time.time()), "diff_sha256": self._sha256(diff)},
                {"event": "awaiting_owner_review", "at_unix": int(time.time())},
            ]
            self._write_exclusive(
                evidence_dir / "audit.jsonl",
                ("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in audit)).encode("utf-8"),
            )
            report.update({
                "agent": "NEEL Advanced Independent Developer",
                "agent_version": self.VERSION,
                "task_id": task_id,
                "status": "review_only",
                "evidence_directory": str(evidence_dir),
                "evidence_files": [
                    ".neel-evidence/proposal.diff",
                    ".neel-evidence/evidence.json",
                    ".neel-evidence/audit.jsonl",
                ],
                "execution": "not_run",
                "tests": "not_run",
                "git_write": False,
                "commit": False,
                "push": False,
                "merge": False,
                "deploy": False,
                "owner_approval_required": True,
            })
            return report
        except Exception:
            # Keep no partial proposal if evidence construction fails.
            import shutil
            shutil.rmtree(workspace, ignore_errors=True)
            raise

    def prepare_mission(
        self,
        request: str,
        source_repository: str | Path,
        isolated_workspace: str | Path,
    ) -> dict[str, Any]:
        """Compatibility entry point; all missions use the advanced evidence flow."""
        return self.prepare_advanced_mission(request, source_repository, isolated_workspace)
