"""Verify the isolation properties of the NEEL GitHub Actions job container.

This is a container-boundary check, not a substitute for the Bubblewrap
host-namespace integration test. It fails closed if any expected control
cannot be observed from inside the job container.
"""
from __future__ import annotations

import json
import os
import socket
import tempfile
from pathlib import Path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("ISOLATION CHECK FAILED: " + message)


def read_status_value(key: str) -> str:
    for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()
    raise SystemExit("ISOLATION CHECK FAILED: missing /proc/self/status field " + key)


def main() -> None:
    report: dict[str, object] = {}

    routes = Path("/proc/net/route").read_text(encoding="ascii").splitlines()[1:]
    default_routes = [
        line.split() for line in routes
        if len(line.split()) > 1 and line.split()[1] == "00000000"
    ]
    require(not default_routes, "container has a default IPv4 route")
    report["no_default_ipv4_route"] = True

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(1.0)
    try:
        try:
            probe.connect(("1.1.1.1", 443))
        except OSError:
            report["external_tcp_probe_blocked"] = True
        else:
            raise SystemExit("ISOLATION CHECK FAILED: external TCP connection succeeded")
    finally:
        probe.close()

    cap_eff = read_status_value("CapEff")
    require(int(cap_eff, 16) == 0, "effective Linux capabilities are not fully dropped")
    report["effective_capabilities_zero"] = True

    no_new_privs = read_status_value("NoNewPrivs")
    require(no_new_privs == "1", "NoNewPrivs is not enabled")
    report["no_new_privileges"] = True

    root_probe = Path("/neel-readonly-root-probe")
    try:
        root_probe.write_text("must fail", encoding="ascii")
    except OSError:
        report["root_filesystem_read_only"] = True
    else:
        root_probe.unlink(missing_ok=True)
        raise SystemExit("ISOLATION CHECK FAILED: container root filesystem is writable")

    with tempfile.NamedTemporaryFile(dir="/tmp", prefix="neel-isolation-", delete=True) as handle:
        handle.write(b"tmpfs-ok")
        handle.flush()
    report["temporary_storage_writable"] = True

    cgroup = Path("/sys/fs/cgroup")
    pids_max = cgroup / "pids.max"
    if pids_max.exists():
        value = pids_max.read_text(encoding="ascii").strip()
        require(value != "max" and int(value) <= 128, "pids limit is absent or exceeds 128")
        report["pids_max"] = int(value)

    memory_max = cgroup / "memory.max"
    if memory_max.exists():
        value = memory_max.read_text(encoding="ascii").strip()
        require(value != "max" and int(value) <= 1024**3, "memory limit is absent or exceeds 1 GiB")
        report["memory_max_bytes"] = int(value)

    cpu_max = cgroup / "cpu.max"
    if cpu_max.exists():
        quota, period = cpu_max.read_text(encoding="ascii").split()
        require(quota != "max" and int(quota) <= int(period), "CPU limit exceeds one core or is unlimited")
        report["cpu_quota"] = quota
        report["cpu_period"] = int(period)

    report["status"] = "passed"
    report["scope"] = "GitHub Actions Docker job container; not host-level Bubblewrap proof"
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
