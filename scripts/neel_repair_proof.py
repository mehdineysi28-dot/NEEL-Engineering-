"""Narrow proof-of-capability: repair one known seeded defect, fail closed otherwise."""
from pathlib import Path

path = Path("repair_proof/target.py")
source = path.read_text(encoding="utf-8")
old = "    # INTENTIONAL_TEST_BUG: subtracts tax instead of adding it.\n    return price - (price * tax_rate)\n"
new = "    # REPAIRED_BY_GITHUB_ACTIONS: tax is added to the base price.\n    return price + (price * tax_rate)\n"
if new in source:
    print("Target already repaired; no change needed.")
elif old in source:
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
    print("Detected the seeded defect and applied the bounded repair.")
else:
    raise SystemExit("Unknown target state; refusing to modify files.")
