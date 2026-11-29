"""End-to-end proof: advanced agent patch generation followed by isolated Docker execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.advanced_independent_developer import AdvancedIndependentDeveloper
from neel_core.docker_sandbox import create_sandbox
from neel_core.sandbox import SandboxPolicy


class DeterministicProofProvider:
    """Offline provider fixture: deterministic response, no network or credentials."""

    def complete(self, *, system: str, user: str) -> str:
        request = json.loads(user)
        if "mission" not in request:
            raise RuntimeError("agent request contract missing")
        if "repository_paths" in request:
            return json.dumps({
                "title": "Docker sandbox proof",
                "summary": "Prepare bounded Python execution and network isolation proof.",
                "tasks": [{
                    "id": "add_proof_programs",
                    "title": "Add proof programs",
                    "objective": "Create a rectangle area program and an outbound network denial probe.",
                    "depends_on": [],
                    "acceptance_criteria": [
                        "Rectangle area program prints AREA=42",
                        "Network probe reports NETWORK_BLOCKED in isolated execution",
                    ],
                    "risk": "low",
                    "allowed_paths": ["src/rectangle_area.py", "src/network_probe.py"],
                }],
            })
        if "repository_files" not in request:
            raise RuntimeError("patch request contract missing")
        return json.dumps({
            "summary": "Generated rectangle-area and network-isolation proof programs.",
            "files": [
                {
                    "path": "src/rectangle_area.py",
                    "content": (
                        "def rectangle_area(width, height):\n"
                        "    return width * height\n"
                        "print(f'AREA={rectangle_area(6, 7)}')\n"
                    ),
                },
                {
                    "path": "src/network_probe.py",
                    "content": (
                        "import socket\n"
                        "try:\n"
                        "    socket.create_connection(('1.1.1.1', 53), timeout=1)\n"
                        "except OSError:\n"
                        "    print('NETWORK_BLOCKED')\n"
                        "else:\n"
                        "    print('NETWORK_ALLOWED')\n"
                        "    raise SystemExit(9)\n"
                    ),
                },
            ],
        })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="neel-execution-proof")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        print("Refusing to overwrite an existing proof directory.", file=sys.stderr)
        return 2

    output.mkdir(parents=True, exist_ok=False)
    report: dict = {
        "provider": "deterministic_offline_test_fixture",
        "provider_mode": "offline_deterministic_fixture",
        "model_api_used": False,
        "live_model_used": False,
        "agent_runtime_used": True,
        "generated_by_live_model": False,
        "sandbox_backend": "docker",
        "sandbox_preflight": "not_run",
        "execution": {},
        "security_checks": {},
    }
    try:
        with tempfile.TemporaryDirectory(prefix="neel-agent-proof-") as temp:
            temp_root = Path(temp)
            source = temp_root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "seed.py").write_text("SEED = True\n", encoding="utf-8")
            workspace = temp_root / "isolated-workspace"

            agent = AdvancedIndependentDeveloper(DeterministicProofProvider())
            mission = (
                "Create a Python program that calculates and prints the area of a "
                "6 by 7 rectangle. Also create a separate network-isolation probe "
                "that reports NETWORK_BLOCKED when outbound networking is unavailable."
            )
            prepared = agent.prepare_advanced_mission(mission, source, workspace)
            report["agent_status"] = prepared["status"]
            report["agent_changed_files"] = prepared["changed_files"]
            report["source_unchanged"] = (
                (source / "src" / "seed.py").read_text(encoding="utf-8") == "SEED = True\n"
            )
            if set(prepared["changed_files"]) != {"src/rectangle_area.py", "src/network_probe.py"}:
                raise RuntimeError("agent patch manifest did not match the expected files")
            if not report["source_unchanged"]:
                raise RuntimeError("agent modified the source checkout")

            python = shutil.which("python3", path="/usr/bin:/bin")
            if not python:
                raise RuntimeError("system_python3_not_found")
            policy = SandboxPolicy(
                allowed_executables=(python,),
                timeout_seconds=8,
                memory_limit_bytes=256 * 1024 * 1024,
                cpu_seconds=5,
                max_output_bytes=8192,
                max_processes=8,
                max_open_files=32,
            )
            sandbox = create_sandbox(
                workspace,
                policy,
                backend="docker",
            )
            preflight = sandbox.verify_runtime(python)
            report["sandbox_backend"] = "docker"
            report["sandbox_preflight"] = "passed"
            report["sandbox_preflight_exit_code"] = preflight.returncode

            area_code = (workspace / "src" / "rectangle_area.py").read_bytes()
            area = sandbox.run_with_input_files(
                python, ("-I", "-S", "-B", "/workspace/rectangle_area.py"),
                {"rectangle_area.py": area_code},
            )
            report["execution"]["rectangle_area"] = {
                "exit_code": area.returncode,
                "stdout": area.stdout.decode("utf-8", "replace"),
                "stderr": area.stderr.decode("utf-8", "replace"),
                "timed_out": area.timed_out,
                "output_truncated": area.output_truncated,
                "sha256": hashlib.sha256(area_code).hexdigest(),
            }
            if area.returncode != 0 or area.stdout != b"AREA=42\n" or area.timed_out:
                raise RuntimeError("generated_rectangle_program_failed")

            network_code = (workspace / "src" / "network_probe.py").read_bytes()
            network = sandbox.run_with_input_files(
                python, ("-I", "-S", "-B", "/workspace/network_probe.py"),
                {"network_probe.py": network_code},
            )
            report["execution"]["network_probe"] = {
                "exit_code": network.returncode,
                "stdout": network.stdout.decode("utf-8", "replace"),
                "stderr": network.stderr.decode("utf-8", "replace"),
                "timed_out": network.timed_out,
                "output_truncated": network.output_truncated,
                "sha256": hashlib.sha256(network_code).hexdigest(),
            }
            if network.returncode != 0 or network.stdout != b"NETWORK_BLOCKED\n" or network.timed_out:
                raise RuntimeError("sandbox_network_isolation_probe_failed")

            report["security_checks"] = {
                "docker_preflight": True,
                "generated_code_ran_in_docker_container": True,
                "network_unavailable_from_sandbox": True,
                "source_checkout_unchanged": report["source_unchanged"],
                "no_shell_command_from_model": True,
                "no_secrets_or_model_api": True,
                "no_git_write": True,
            }
            report["status"] = "passed"
    except Exception as exc:
        # Preserve a bounded diagnostic from the sandbox preflight. The prior
        # 160-character gate replaced the useful Bubblewrap stderr with a
        # generic code, making host failures impossible to distinguish.
        detail = " ".join(str(exc).split())
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        report["error_code"] = (
            detail[:1200] if detail and detail.isascii()
            else "execution_proof_failed"
        )
        report["failure_stage"] = (
            "sandbox_preflight" if report.get("sandbox_preflight") == "not_run"
            else "generated_code_execution"
        )
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
