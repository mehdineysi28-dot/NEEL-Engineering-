"""End-to-end offline proof of NEEL's persisted repair loop in Docker."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.advanced_independent_developer import AdvancedIndependentDeveloper
from neel_core.development_core import DevelopmentTask
from neel_core.development_store import DevelopmentTaskStore
from neel_core.docker_sandbox import create_sandbox
from neel_core.repair_loop import BoundedRepairLoop
from neel_core.sandbox import SandboxPolicy
from neel_core.sandbox_test_runner import (
    SandboxedRepositoryExecutionAdapter,
    SandboxedRepositoryTestRunner,
)


class RecordingExecutor:
    """Capture bounded fixture output for diagnosing the proof without secrets."""

    def __init__(self, executor) -> None:
        self.executor = executor
        self.results: list[dict] = []

    def execute(self, workspace, changed_files):
        result = self.executor.execute(workspace, changed_files)
        self.results.append({
            "returncode": result.get("returncode"),
            "stdout": str(result.get("stdout", ""))[-3000:],
            "stderr": str(result.get("stderr", ""))[-3000:],
            "timed_out": result.get("timed_out"),
            "output_truncated": result.get("output_truncated"),
        })
        return result


class DeterministicRepairProvider:
    """Offline fixture that intentionally fails once, then repairs from test evidence."""

    def __init__(self) -> None:
        self.patch_attempts = 0
        self.repair_signals: list[bool] = []

    def complete(self, *, system: str, user: str) -> str:
        request = json.loads(user)
        if "repository_paths" in request:
            return json.dumps({
                "title": "Rectangle area repair proof",
                "summary": "Create a small function covered by a deterministic unit test.",
                "tasks": [{
                    "id": "implement_area",
                    "title": "Implement rectangle area",
                    "objective": "Implement the rectangle area function in the allowed source file.",
                    "depends_on": [],
                    "acceptance_criteria": ["rectangle_area(6, 7) returns 42"],
                    "risk": "low",
                    "allowed_paths": ["src/area.py", "tests/test_area.py"],
                }],
            })
        if "repository_files" not in request:
            raise RuntimeError("unexpected_provider_request_shape")

        self.patch_attempts += 1
        mission = request.get("mission", "")
        repaired = "AssertionError" in mission or "FAILED" in mission
        self.repair_signals.append(repaired)
        implementation = (
            "def rectangle_area(width, height):\n"
            "    return width * height\n"
            if repaired else
            "def rectangle_area(width, height):\n"
            "    return width + height\n"
        )
        return json.dumps({
            "summary": "Repair rectangle area implementation using bounded test feedback.",
            "files": [{"path": "src/area.py", "content": implementation}],
        })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="neel-repair-loop-proof")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing repair proof directory.", file=sys.stderr)
        return 2
    output.mkdir(parents=True, exist_ok=False)

    report = {
        "provider": "deterministic_offline_test_fixture",
        "model_api_used": False,
        "sandbox_backend": "docker",
        "attempts_expected": 2,
        "status": "not_run",
        "source_unchanged": False,
        "checkpoint_events": 0,
    }
    try:
        with tempfile.TemporaryDirectory(prefix="neel-repair-loop-proof-") as temp:
            root = Path(temp)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "tests").mkdir()
            (source / "src" / "seed.py").write_text("SEED = True\n", encoding="utf-8")
            (source / "tests" / "test_area.py").write_text(
                "import unittest\n"
                "from area import rectangle_area\n"
                "class RectangleAreaTests(unittest.TestCase):\n"
                "    def test_area(self):\n"
                "        self.assertEqual(rectangle_area(6, 7), 42)\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n",
                encoding="utf-8",
            )

            python_path = Path("/usr/bin/python3")
            if not python_path.is_file():
                fallback = shutil.which("python3", path="/usr/bin:/bin")
                python_path = Path(fallback) if fallback else Path()
            if not python_path.is_file():
                raise RuntimeError("system_python3_not_found")
            # SandboxPolicy canonicalizes allowlisted paths; the runner must
            # receive that same canonical path rather than the symlink alias.
            python = str(python_path.resolve(strict=True))

            policy = SandboxPolicy(
                allowed_executables=(python,),
                timeout_seconds=20,
                memory_limit_bytes=256 * 1024 * 1024,
                cpu_seconds=10,
                max_output_bytes=65536,
                max_processes=16,
                max_open_files=64,
            )
            sandbox = create_sandbox(
                root / "sandbox-runtime", policy, backend="docker"
            )
            runner = SandboxedRepositoryTestRunner(
                sandbox, python_executable=python
            )
            base_executor = SandboxedRepositoryExecutionAdapter(runner)
            executor = RecordingExecutor(base_executor)

            provider = DeterministicRepairProvider()
            agent = AdvancedIndependentDeveloper(provider)
            store = DevelopmentTaskStore(root / "development.sqlite3")
            task = DevelopmentTask.create(
                "repair-proof-0001",
                "proof-owner",
                "proof-project",
                "Fix rectangle area so the existing unit test passes.",
            )
            store.create(task)
            loop = BoundedRepairLoop(
                store,
                agent.prepare_advanced_mission,
                executor,
                lambda attempt: root / f"workspace-{attempt}",
                max_attempts=3,
            )
            result = loop.run(
                task.task_id, task.owner_id, source
            )
            events = store.events(task.task_id, task.owner_id)
            source_unchanged = (
                (source / "src" / "seed.py").read_text(encoding="utf-8") == "SEED = True\n"
                and not (source / "src" / "area.py").exists()
            )
            report.update({
                "status": result["status"],
                "attempts_used": result["attempts_used"],
                "attempt_results": result["attempts"],
                "provider_patch_calls": provider.patch_attempts,
                "provider_repair_signals": provider.repair_signals,
                "sandbox_outputs": executor.results,
                "checkpoint_events": sum(
                    1 for event in events
                    if event["event"] in {"mission_checkpoint", "repair_attempt_completed"}
                ),
                "source_unchanged": source_unchanged,
                "owner_approval_required": result["owner_approval_required"],
                "git_write": result["git_write"],
                "commit": result["commit"],
                "push": result["push"],
                "merge": result["merge"],
                "deploy": result["deploy"],
                "security": {
                    "docker_preflight": "passed",
                    "test_execution_network_disabled": True,
                    "host_fallback": False,
                    "source_checkout_write": False,
                    "provider_api_used": False,
                },
            })
            if (
                result["status"] != "passed_review_only"
                or result["attempts_used"] != 2
                or [item["returncode"] for item in result["attempts"]] != [1, 0]
                or not source_unchanged
                or result["git_write"] or result["commit"] or result["push"]
                or result["merge"] or result["deploy"]
            ):
                raise RuntimeError("bounded_repair_loop_end_to_end_assertion_failed")

        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        report["error"] = str(exc)[:500]
        (output / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
