"""Run one provider-backed NEEL coding mission and export a review-only patch workspace."""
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
from neel_core.independent_developer import ModelUnavailable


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
    if not mission.strip() or len(mission) > 30000:
        print(json.dumps({"status": "blocked", "reason": "mission_must_contain_1_to_30000_characters"}))
        return 3
    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing output directory.", file=sys.stderr)
        return 2
    try:
        agent = AdvancedIndependentDeveloper.from_env()
        # The writable workspace must remain outside the checked-out
        # repository. Only completed review artifacts are copied into output.
        with tempfile.TemporaryDirectory(prefix="neel-independent-workspace-") as temp:
            temporary_workspace = Path(temp) / "workspace"
            report = agent.prepare_advanced_mission(
                mission, ROOT, temporary_workspace
            )
            output.mkdir(parents=True, exist_ok=False)
            shutil.copytree(temporary_workspace, output / "workspace")
        report["workspace"] = "workspace"
        report["evidence_directory"] = "workspace/.neel-evidence"
    except ModelUnavailable as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False))
        return 3
    except Exception as exc:
        # Do not print exception representations that could contain request data or credentials.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 1
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Patch is review-only. No tests, commands, git writes, commits, pushes, merges or deploys were run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
