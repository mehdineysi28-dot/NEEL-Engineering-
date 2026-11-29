"""Run the complete tracked Python src/tests snapshot through the isolated repository runner.

This CI proof is offline and review-only: it reads tracked files, executes tests
inside Docker with network disabled, and never modifies the checkout or Git.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.docker_sandbox import DockerSandbox
from neel_core.sandbox import SandboxPolicy
from neel_core.sandbox_test_runner import SandboxedRepositoryTestRunner


def tracked_python_snapshot() -> dict[str, bytes]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "src", "tests"],
        cwd=ROOT, check=True, capture_output=True,
    )
    files: dict[str, bytes] = {}
    for raw_path in result.stdout.split(b"\\0"):
        if not raw_path:
            continue
        path = raw_path.decode("utf-8")
        if not path.endswith(".py") or not path.startswith(("src/", "tests/")):
            continue
        candidate = ROOT / path
        if candidate.is_symlink() or not candidate.is_file():
            raise RuntimeError(f"unsafe_tracked_test_path:{path}")
        data = candidate.read_bytes()
        files[path] = data
    if not files or not any(path.startswith("tests/") for path in files):
        raise RuntimeError("tracked_python_tests_missing")
    return files


def main() -> int:
    report: dict = {
        "schema_version": 1,
        "proof": "real_repository_test_runner_docker",
        "provider_api_used": False,
        "network_access": False,
        "host_fallback": False,
        "git_write": False,
        "merge": False,
        "deploy": False,
    }
    try:
        before = subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT,
            check=True, capture_output=True, text=True,
        ).stdout
        snapshot = tracked_python_snapshot()
        total_bytes = sum(map(len, snapshot.values()))
        report.update({
            "snapshot_file_count": len(snapshot),
            "snapshot_total_bytes": total_bytes,
            "snapshot_sha256": hashlib.sha256(
                b"".join(path.encode() + b"\\0" + snapshot[path] for path in sorted(snapshot))
            ).hexdigest(),
        })
        python = shutil.which("python3")
        if not python:
            raise RuntimeError("host_python3_not_found")
        policy = SandboxPolicy(
            allowed_executables=(os.path.realpath(python),),
            timeout_seconds=240,
            memory_limit_bytes=1024 * 1024 * 1024,
            cpu_seconds=180,
            max_output_bytes=512 * 1024,
            max_processes=64,
            max_open_files=128,
        )
        with tempfile.TemporaryDirectory(prefix="neel-repository-runner-") as temp:
            sandbox = DockerSandbox(temp, policy)
            runner = SandboxedRepositoryTestRunner(
                sandbox, python_executable=os.path.realpath(python)
            )
            result = runner.run(snapshot)
        report["runner_report"] = result
        after = subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT,
            check=True, capture_output=True, text=True,
        ).stdout
        report["checkout_unchanged"] = before == after
        report["status"] = (
            "passed" if result["status"] == "passed" and before == after
            else "failed"
        )
        if not report["checkout_unchanged"]:
            report["error"] = "checkout_changed_during_read_only_test_run"
    except Exception as exc:
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        report["error"] = " ".join(str(exc).split())[:1200]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
