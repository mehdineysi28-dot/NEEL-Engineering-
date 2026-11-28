"""Run one provider-backed NEEL coding mission and export a review-only patch workspace."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.independent_developer import IndependentDeveloper, ModelUnavailable


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", required=True, help="Bounded development mission")
    parser.add_argument("--output", default="neel-mission-output")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing output directory.", file=sys.stderr)
        return 2
    try:
        agent = IndependentDeveloper.from_env()
        report = agent.prepare_mission(
            args.mission,
            ROOT,
            output / "workspace",
        )
    except ModelUnavailable as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False))
        return 3
    except Exception as exc:
        # Do not print exception representations that could contain request data or credentials.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 1
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Patch is review-only. No tests, commands, git writes, commits, pushes, merges or deploys were run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
