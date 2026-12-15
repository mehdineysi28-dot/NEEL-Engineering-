"""Run one policy-bound NEEL mission and export a review-only patch workspace."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.independent_developer import ModelUnavailable, model_provider_from_env
from neel_core.mission_control import MissionBudget, MissionPolicy, MissionSpec
from neel_core.mission_engine import MissionEngine


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mission_group = parser.add_mutually_exclusive_group(required=True)
    mission_group.add_argument("--mission", help="Bounded development mission")
    mission_group.add_argument("--mission-file", help="UTF-8 file containing a bounded development mission")
    parser.add_argument("--output", default="neel-mission-output")
    args = parser.parse_args()
    if args.mission_file:
        try:
            mission = Path(args.mission_file).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            print(json.dumps({"status": "blocked", "reason": "mission_file_unavailable"}))
            return 3
    else:
        mission = args.mission
    if not isinstance(mission, str) or not mission.strip() or len(mission) > 4000:
        print(json.dumps({"status": "blocked", "reason": "mission_must_contain_1_to_4000_characters"}))
        return 3

    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing output directory.", file=sys.stderr)
        return 2

    try:
        provider = model_provider_from_env()
        mission_lower = mission.lower()
        documentation_terms = ("مستند", "راهنما", "readme", "documentation", "docs", "نصب", "install")
        local_model_terms = ("مدل محلی", "qwen", "local model", "offline", "آفلاین")
        if any(term in mission_lower for term in documentation_terms):
            if any(term in mission_lower for term in local_model_terms):
                roots = (
                    "docs/ANDROID_LOCAL_MODEL_SETUP_FA.md",
                    "docs/NEEL_MODEL_PROVIDER.md",
                    "docs/NEEL_LOCAL_FIRST_AI_ARCHITECTURE.md",
                )
            else:
                roots = ("docs", "README.md")
        else:
            roots = ("src", "tests", "docs")
        policy = MissionPolicy(
            allowed_path_roots=roots,
            budget=MissionBudget(
                max_runtime_seconds=300,
                max_files=20,
                max_patch_bytes=256_000,
                max_repair_attempts=0,
            ),
        )
        spec = MissionSpec(
            mission_id="github-actions-mission",
            request=mission.strip(),
            allowed_paths=roots,
            acceptance_criteria=(
                "The proposed changes remain within the declared mission scope.",
                "The proposal includes review evidence and file checksums.",
                "No generated code is executed and no Git write is performed.",
            ),
            policy=policy,
        )
        engine = MissionEngine(provider)
        # Keep the writable workspace outside the checkout and export only
        # review artifacts after the engine has completed successfully.
        with tempfile.TemporaryDirectory(prefix="neel-mission-") as temp:
            temporary_workspace = Path(temp) / "workspace"
            report = engine.prepare(spec, ROOT, temporary_workspace)
            output.mkdir(parents=True, exist_ok=False)
            shutil.copytree(temporary_workspace, output / "workspace")
        report["workspace"] = "workspace"
        report["evidence_directory"] = "workspace/.neel-evidence"
    except ModelUnavailable as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False))
        return 3
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 1

    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Proposal is review-only. No tests, shell commands, Git writes, commits, pushes, merges or deploys were run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
