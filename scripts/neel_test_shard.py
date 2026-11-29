"""Run one deterministic unittest shard from a real file.

Using a file entry point is required for multiprocessing's spawn start method:
children cannot re-import a parent's <stdin> script.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import unittest

# Executing this file sets sys.path[0] to scripts/, not the repository root.
# Add the checkout root so discovered tests can import the scripts namespace.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


def main() -> int:
    try:
        shard_index = int(os.environ["NEEL_TEST_SHARD_INDEX"])
        shard_count = int(os.environ["NEEL_TEST_SHARD_COUNT"])
    except (KeyError, ValueError) as exc:
        print(f"invalid shard configuration: {exc}", file=sys.stderr)
        return 2

    if shard_count < 1 or not 0 <= shard_index < shard_count:
        print("invalid test shard index/count", file=sys.stderr)
        return 2

    discovered = unittest.defaultTestLoader.discover("tests")
    all_cases = list(_flatten(discovered))
    selected = []
    for case in all_cases:
        module = case.__class__.__module__
        bucket = int.from_bytes(
            hashlib.sha256(module.encode("utf-8")).digest()[:4],
            "big",
        ) % shard_count
        if bucket == shard_index:
            selected.append(case)

    if not selected:
        print(
            f"test shard {shard_index} is empty; refusing a false-green run",
            file=sys.stderr,
        )
        return 2

    print(
        f"NEEL Action shard {shard_index + 1}/{shard_count}: "
        f"{len(selected)} of {len(all_cases)} tests"
    )
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.TestSuite(selected)
    )
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
