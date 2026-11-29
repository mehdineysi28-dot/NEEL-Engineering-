"""Policy-bound, provider-backed NEEL mission engine.

The engine turns a validated MissionSpec into a review-only patch proposal in a
fresh workspace. It does not execute generated code, run tests, or write Git.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import time
from pathlib import Path, PurePosixPath
from typing import Any

from .independent_developer import (
    IndependentDeveloperError,
    ModelProvider,
    RepositorySnapshot,
    apply_patch_to_isolated_workspace,
    generate_patch,
    scan_repository,
    _WORKSPACE_MARKER,
    _MARKER_VALUE,
)
from .mission_control import MissionPolicyError, MissionSpec


class MissionEngineError(RuntimeError):
    """A mission cannot safely be planned or prepared."""


class MissionEngine:
    """Prepare a bounded patch using an injected model provider.

    Provider configuration is deliberately external. Tests can inject a fake
    provider; production callers must explicitly supply a configured provider.
    """

    VERSION = "0.1.0"
    MAX_DIFF_BYTES = 2 * 1024 * 1024

    def __init__(self, provider: ModelProvider) -> None:
        if provider is None or not callable(getattr(provider, "complete", None)):
            raise MissionEngineError("model_provider_required")
        self._provider = provider

    @staticmethod
    def _inside_allowed_roots(relative: str, roots: tuple[str, ...]) -> bool:
        path = PurePosixPath(relative)
        return any(
            path == PurePosixPath(root) or PurePosixPath(root) in path.parents
            for root in roots
        )

    @staticmethod
    def _inside_mission_paths(relative: str, allowed_paths: tuple[str, ...]) -> bool:
        path = PurePosixPath(relative)
        return any(
            path == PurePosixPath(root) or PurePosixPath(root) in path.parents
            for root in allowed_paths
        )

    @classmethod
    def _scoped_snapshot(cls, source: Path, spec: MissionSpec) -> RepositorySnapshot:
        # Convert mission file/directory paths to the scanner's approved
        # top-level selectors. The policy still filters every returned file.
        # This avoids scanning unrelated roots before applying the mission scope.
        approved_roots = {"src", "tests", "docs"}
        approved_root_files = {"README.md", "pyproject.toml"}
        selectors: set[str] = set()
        for allowed_path in spec.allowed_paths:
            first = PurePosixPath(allowed_path).parts[0]
            if allowed_path in approved_root_files:
                selectors.add(allowed_path)
            elif first in approved_roots:
                selectors.add(first)
            else:
                raise MissionEngineError("mission_path_outside_repository_scan_allowlist")
        if not selectors:
            raise MissionEngineError("mission_scan_scope_empty")
        snapshot = scan_repository(source, include_paths=tuple(sorted(selectors)))
        selected: dict[str, str] = {}
        total = 0
        for relative, content in snapshot.files.items():
            try:
                spec.policy.validate_path(relative)
            except MissionPolicyError:
                continue
            if not cls._inside_mission_paths(relative, spec.allowed_paths):
                continue
            encoded_size = len(content.encode("utf-8"))
            total += encoded_size
            if total > 240 * 1024:
                raise MissionEngineError("mission_snapshot_limit_exceeded")
            selected[relative] = content
        return RepositorySnapshot(selected, total)

    @staticmethod
    def _create_workspace(snapshot: RepositorySnapshot, workspace: Path) -> None:
        if workspace.exists():
            raise MissionEngineError("workspace_must_be_new")
        workspace.mkdir(parents=True, mode=0o700)
        try:
            for relative, content in snapshot.files.items():
                target = workspace.joinpath(*PurePosixPath(relative).parts)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                target.write_text(content, encoding="utf-8")
                os.chmod(target, 0o600)
            marker = workspace / _WORKSPACE_MARKER
            marker.write_text(_MARKER_VALUE, encoding="ascii")
            os.chmod(marker, 0o600)
        except Exception:
            shutil.rmtree(workspace, ignore_errors=True)
            raise

    def prepare(
        self,
        spec: MissionSpec,
        source_repository: str | Path,
        isolated_workspace: str | Path,
    ) -> dict[str, Any]:
        """Generate and apply a validated proposal only in a new isolated workspace."""
        if not isinstance(spec, MissionSpec):
            raise MissionEngineError("validated_mission_spec_required")
        spec.policy.require_safe_capabilities()
        source = Path(source_repository).resolve(strict=True)
        workspace = Path(isolated_workspace).expanduser().resolve()
        if not source.is_dir():
            raise MissionEngineError("source_repository_must_be_directory")
        if workspace == source:
            raise MissionEngineError("workspace_must_be_distinct_from_source")
        try:
            workspace.relative_to(source)
        except ValueError:
            pass
        else:
            raise MissionEngineError("workspace_must_be_outside_source_repository")
        if workspace.exists():
            raise MissionEngineError("workspace_must_be_new")

        started = time.monotonic()
        snapshot = self._scoped_snapshot(source, spec)
        try:
            patch = generate_patch(spec.request, snapshot, self._provider)
            if len(patch["files"]) > spec.policy.budget.max_files:
                raise MissionEngineError("mission_file_budget_exceeded")
            changed_paths: list[str] = []
            patch_bytes = 0
            for item in patch["files"]:
                try:
                    normalized = spec.policy.validate_path(item["path"])
                except MissionPolicyError as exc:
                    raise MissionEngineError("model_patch_path_outside_mission_allowlist") from exc
                if normalized != item["path"]:
                    raise MissionEngineError("model_patch_path_not_normalized")
                if not self._inside_mission_paths(normalized, spec.allowed_paths):
                    raise MissionEngineError("model_patch_path_outside_mission_scope")
                patch_bytes += len(item["content"].encode("utf-8"))
                changed_paths.append(normalized)
            if patch_bytes > spec.policy.budget.max_patch_bytes:
                raise MissionEngineError("mission_patch_budget_exceeded")
            if len(set(changed_paths)) != len(changed_paths):
                raise MissionEngineError("model_patch_duplicate_path")
            if time.monotonic() - started >= spec.policy.budget.max_runtime_seconds:
                raise MissionEngineError("mission_runtime_budget_exceeded")

            self._create_workspace(snapshot, workspace)
            applied = apply_patch_to_isolated_workspace(workspace, patch)
            diff_parts: list[str] = []
            for relative in applied.changed_files:
                old = snapshot.files.get(relative, "")
                new_path = workspace.joinpath(*PurePosixPath(relative).parts)
                new = new_path.read_text(encoding="utf-8")
                diff_parts.extend(difflib.unified_diff(
                    old.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile="a/" + relative,
                    tofile="b/" + relative,
                ))
            diff = "".join(diff_parts).encode("utf-8")
            if len(diff) > self.MAX_DIFF_BYTES:
                raise MissionEngineError("mission_diff_limit_exceeded")
            evidence_dir = workspace / ".neel-evidence"
            evidence_dir.mkdir(mode=0o700)
            diff_path = evidence_dir / "proposal.diff"
            diff_path.write_bytes(diff)
            evidence = {
                "schema_version": 1,
                "mission_id": spec.mission_id,
                "engine": "NEEL Mission Engine",
                "engine_version": self.VERSION,
                "status": "review_only",
                "request_sha256": hashlib.sha256(spec.request.encode("utf-8")).hexdigest(),
                "changed_files": [
                    {
                        "path": relative,
                        "sha256": hashlib.sha256(
                            workspace.joinpath(*PurePosixPath(relative).parts).read_bytes()
                        ).hexdigest(),
                    }
                    for relative in applied.changed_files
                ],
                "diff": {
                    "path": ".neel-evidence/proposal.diff",
                    "sha256": hashlib.sha256(diff).hexdigest(),
                    "size_bytes": len(diff),
                },
                "acceptance_criteria": list(spec.acceptance_criteria),
                "tests": {"status": "not_run", "reason": "execution_adapter_not_enabled"},
                "model_provider_used": True,
                "repository_write": False,
                "shell_execution": False,
                "network_access_by_mission_policy": False,
                "git_write": False,
                "commit": False,
                "push": False,
                "merge": False,
                "deploy": False,
                "owner_approval_required": True,
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
            evidence_path = evidence_dir / "evidence.json"
            evidence_path.write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return {
                "status": "review_only",
                "mission_id": spec.mission_id,
                "summary": patch["summary"],
                "changed_files": list(applied.changed_files),
                "workspace": str(workspace),
                "evidence_directory": ".neel-evidence",
                "evidence": evidence,
                "tests": "not_run",
                "git_write": False,
                "merge": False,
                "deploy": False,
                "owner_approval_required": True,
            }
        except Exception:
            shutil.rmtree(workspace, ignore_errors=True)
            raise
