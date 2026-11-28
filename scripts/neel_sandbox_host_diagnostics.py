"""Collect non-secret, read-only diagnostics for Bubblewrap host isolation.

The probe launches only /usr/bin/true inside the same namespace shape used by
NEEL's sandbox. It never runs generated code and never weakens sandbox policy.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path


def read_text(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def main() -> int:
    bwrap = shutil.which("bwrap")
    true_bin = shutil.which("true", path="/usr/bin:/bin")
    report = {
        "platform": platform.platform(),
        "kernel": platform.release(),
        "uid": os.getuid(),
        "gid": os.getgid(),
        "bwrap_path": bwrap,
        "bwrap_version": None,
        "true_path": true_bin,
        "user_namespace_limits": {
            "max_user_namespaces": read_text("/proc/sys/user/max_user_namespaces"),
            "unprivileged_userns_clone": read_text("/proc/sys/kernel/unprivileged_userns_clone"),
        },
        "process_namespace_maps": {
            "uid_map": read_text("/proc/self/uid_map"),
            "gid_map": read_text("/proc/self/gid_map"),
        },
        "probe": {"attempted": False, "returncode": None, "stdout": "", "stderr": ""},
    }
    if bwrap:
        version = subprocess.run(
            [bwrap, "--version"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5,
            check=False,
        )
        report["bwrap_version"] = version.stdout.strip() or version.stderr.strip()
    if bwrap and true_bin:
        command = [
            bwrap, "--die-with-parent", "--new-session", "--unshare-all",
            "--tmpfs", "/", "--dir", "/usr", "--ro-bind", "/usr", "/usr",
            "--dir", "/lib", "--ro-bind-try", "/lib", "/lib",
            "--dir", "/lib64", "--ro-bind-try", "/lib64", "/lib64",
            "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--", true_bin,
        ]
        report["probe"]["attempted"] = True
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, timeout=8, check=False,
                env={"PATH": "/usr/bin:/bin"},
            )
            report["probe"].update({
                "returncode": result.returncode,
                "stdout": result.stdout[-2000:],
                "stderr": result.stderr[-4000:],
            })
        except subprocess.TimeoutExpired as exc:
            report["probe"].update({
                "returncode": None,
                "stdout": (exc.stdout or "")[-2000:] if isinstance(exc.stdout, str) else "",
                "stderr": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else "",
                "error": "probe_timeout",
            })
        except OSError as exc:
            report["probe"].update({"error": type(exc).__name__})
    else:
        report["probe"]["error"] = "bwrap_or_true_missing"
    report["probe"]["passed"] = report["probe"]["returncode"] == 0
    print(json.dumps(report, ensure_ascii=False, indent=2))
    output = Path(os.environ.get("NEEL_SANDBOX_DIAGNOSTICS_FILE", "neel-host-diagnostics.json"))
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
