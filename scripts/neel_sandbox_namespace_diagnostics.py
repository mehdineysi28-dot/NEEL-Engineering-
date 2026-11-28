"""Diagnose Bubblewrap namespace capabilities without executing generated code."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

OUT = Path("neel-offline-evidence")
OUT.mkdir(parents=True, exist_ok=True)
bwrap = shutil.which("bwrap")
python = shutil.which("python3")
report = {
    "purpose": "host_namespace_diagnostics_only",
    "generated_code_executed": False,
    "unsandboxed_fallback": False,
    "bubblewrap": bwrap,
    "probes": [],
}

def probe(label: str, flags: list[str]) -> None:
    if not bwrap:
        report["probes"].append({"name": label, "status": "blocked", "reason": "bwrap_missing"})
        return
    command = [bwrap, "--die-with-parent", *flags,
               "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev",
               "--", "/usr/bin/true"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
        report["probes"].append({
            "name": label,
            "flags": flags,
            "returncode": result.returncode,
            "status": "passed" if result.returncode == 0 else "failed",
            "stdout": result.stdout[-500:],
            "stderr": result.stderr[-1200:],
        })
    except (OSError, subprocess.TimeoutExpired) as exc:
        report["probes"].append({
            "name": label, "flags": flags, "status": "error",
            "error_type": type(exc).__name__, "error": str(exc)[:800],
        })

if bwrap:
    # Single-capability probes identify which namespace is denied by the host.
    for flag in ("--unshare-user", "--unshare-pid", "--unshare-net",
                 "--unshare-ipc", "--unshare-uts", "--unshare-cgroup"):
        probe(flag, [flag])
    # Test the security-critical set without cgroup namespace. CPU/RAM/PID
    # limits remain enforced by the existing prlimit wrapper.
    required = ["--unshare-user", "--unshare-pid", "--unshare-net",
                "--unshare-ipc", "--unshare-uts"]
    probe("required_isolation_without_cgroup", required)
    probe("bubblewrap_unshare_all", ["--unshare-all"])
else:
    probe("bubblewrap_unavailable", [])

(OUT / "sandbox-namespace-diagnostics.json").write_text(
    json.dumps(report, indent=2) + "\\n", encoding="utf-8"
)
print(json.dumps(report, indent=2))
# Diagnostics never turn a failed isolation probe into permission to execute code.
