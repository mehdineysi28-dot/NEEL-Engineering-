"""Verify the Docker isolation boundary, then run a metadata-only NEEL mission."""
from __future__ import annotations

import json
import socket
import tempfile
from pathlib import Path

from neel_core import JsonlAuditLog, Task, WorkspaceGuard
from neel_integrations.langgraph import LangGraphPlanAdapter
from neel_integrations.openhands import OpenHandsMissionAdapter


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("ISOLATION CHECK FAILED: " + message)


def status_value(key: str) -> str:
    for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip()
    raise SystemExit("Missing /proc status field: " + key)


def verify_container_boundary() -> dict[str, object]:
    result: dict[str, object] = {}

    routes = Path("/proc/net/route").read_text(encoding="ascii").splitlines()[1:]
    defaults = [line.split() for line in routes
                if len(line.split()) > 1 and line.split()[1] == "00000000"]
    require(not defaults, "a default IPv4 route is visible")
    result["no_default_ipv4_route"] = True

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        try:
            sock.connect(("1.1.1.1", 443))
        except OSError:
            result["external_tcp_probe_blocked"] = True
        else:
            raise SystemExit("ISOLATION CHECK FAILED: external TCP connection succeeded")
    finally:
        sock.close()

    require(int(status_value("CapEff"), 16) == 0, "effective Linux capabilities are not zero")
    result["effective_capabilities_zero"] = True
    require(status_value("NoNewPrivs") == "1", "NoNewPrivs is not enabled")
    result["no_new_privileges"] = True

    probe = Path("/neel-readonly-root-probe")
    try:
        probe.write_text("must fail", encoding="ascii")
    except OSError:
        result["root_filesystem_read_only"] = True
    else:
        probe.unlink(missing_ok=True)
        raise SystemExit("ISOLATION CHECK FAILED: root filesystem is writable")

    with tempfile.NamedTemporaryFile(dir="/tmp", prefix="neel-isolation-", delete=True) as f:
        f.write(b"tmpfs-ok")
        f.flush()
    result["temporary_storage_writable"] = True

    cgroup = Path("/sys/fs/cgroup")
    for filename, key, maximum in (
        ("pids.max", "pids_limit", 128),
        ("memory.max", "memory_limit_bytes", 1024**3),
    ):
        file = cgroup / filename
        require(file.exists(), "missing cgroup limit " + filename)
        value = file.read_text(encoding="ascii").strip()
        require(value != "max" and int(value) <= maximum,
                filename + " is unlimited or exceeds configured maximum")
        result[key] = int(value)

    cpu_file = cgroup / "cpu.max"
    require(cpu_file.exists(), "missing cpu.max")
    quota, period = cpu_file.read_text(encoding="ascii").split()
    require(quota != "max" and int(quota) <= int(period),
            "CPU quota is unlimited or exceeds one core")
    result["cpu_quota"] = quota
    result["cpu_period"] = int(period)
    return result


def run_mission() -> dict[str, object]:
    request = "برای یک ساختمان مسکونی، نقشه، سازه، فونداسیون و برآورد اولیه را بررسی و موارد ناقص را مشخص کن."
    graph = LangGraphPlanAdapter().build_plan(request)
    require(graph.status == "planned", "LangGraph did not produce a plan")
    require(len(graph.nodes) >= 2, "LangGraph plan has too few nodes")
    require(graph.execution_enabled is False, "LangGraph execution unexpectedly enabled")
    require(graph.provider_enabled is False, "LangGraph provider unexpectedly enabled")
    require(graph.tools_enabled is False, "LangGraph tools unexpectedly enabled")

    with tempfile.TemporaryDirectory(prefix="neel-mission-", dir="/tmp") as temp:
        root = Path(temp)
        guard = WorkspaceGuard(root / "workspace")
        audit = JsonlAuditLog(root / "audit.jsonl")
        task = Task(
            title="Cross-agent civil request triage",
            operation="read_file",
            task_id="mission-civil-triage-01",
        )
        proposal = OpenHandsMissionAdapter().prepare_neel_task(
            task,
            guard,
            "Read-only mission: review request metadata and return a proposal only.",
            audit_log=audit,
        )
        require(proposal["mode"] == "dry_run", "OpenHands adapter was not dry-run")
        require(proposal["execution_enabled"] is False, "execution was enabled")
        require(proposal["provider_enabled"] is False, "provider was enabled")
        require(proposal["network_enabled"] is False, "network was enabled in adapter")
        require(proposal["approval_verified"] is False, "approval state unexpectedly verified")
        require(proposal["risk"] == "safe", "unexpected task risk")
        require((root / "audit.jsonl").is_file(), "audit log was not written")

        return {
            "request": request,
            "langgraph_plan": graph.to_dict(),
            "openhands_proposal": proposal,
            "audit_log_created": True,
        }


def run_civil_benchmark() -> dict[str, object]:
    """Run a deterministic, synthetic quantity-takeoff benchmark (not structural design)."""
    case_path = Path("benchmarks/civil/slab_quantity_case.json")
    case = json.loads(case_path.read_text(encoding="utf-8"))
    require(case.get("case_id") == "NEEL-CIVIL-SLAB-001", "unexpected benchmark case")
    length = float(case["slab"]["length_m"])
    width = float(case["slab"]["width_m"])
    thickness = float(case["slab"]["thickness_m"])
    openings = case["slab"]["openings"]
    waste = float(case["slab"]["waste_allowance"])
    require(length > 0 and width > 0 and thickness > 0, "slab dimensions must be positive")
    require(0 <= waste < 0.25, "waste allowance is outside benchmark bounds")
    gross_area = length * width
    opening_area = sum(float(item["length_m"]) * float(item["width_m"]) for item in openings)
    net_area = gross_area - opening_area
    require(net_area > 0, "openings consume the entire slab")
    net_volume = net_area * thickness
    order_volume = round(net_volume * (1 + waste), 2)
    expected = case["expected"]
    require(round(gross_area, 2) == float(expected["gross_area_m2"]), "gross area mismatch")
    require(round(opening_area, 2) == float(expected["opening_area_m2"]), "opening area mismatch")
    require(round(net_area, 2) == float(expected["net_area_m2"]), "net area mismatch")
    require(round(net_volume, 2) == float(expected["net_concrete_m3"]), "net concrete volume mismatch")
    require(order_volume == float(expected["order_concrete_m3"]), "order volume mismatch")
    return {
        "case_id": case["case_id"],
        "status": "passed",
        "gross_area_m2": round(gross_area, 2),
        "opening_area_m2": round(opening_area, 2),
        "net_area_m2": round(net_area, 2),
        "net_concrete_m3": round(net_volume, 2),
        "waste_allowance_percent": round(waste * 100, 2),
        "order_concrete_m3": order_volume,
        "reinforcement_quantity": "not calculated: bar schedule/design data absent",
        "engineering_limit": "quantity benchmark only; not a construction design or approved BOQ",
    }


def main() -> None:
    isolation = verify_container_boundary()
    mission = run_mission()
    civil_benchmark = run_civil_benchmark()
    report = {
        "status": "passed",
        "mission": "NEEL cross-agent civil request triage",
        "isolation": isolation,
        "mission_result": mission,
        "civil_benchmark": civil_benchmark,
        "safety": {
            "openhands_sdk_runtime_invoked": False,
            "generated_code_executed": False,
            "provider_calls": False,
            "external_tools": False,
            "project_source_writes": False,
            "smolagents_or_crewai_invoked": False,
        },
        "scope": "Docker container isolation and NEEL planning/dry-run adapters; not production proof",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
