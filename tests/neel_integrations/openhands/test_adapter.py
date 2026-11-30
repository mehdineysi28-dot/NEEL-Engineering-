import tempfile
import unittest
from pathlib import Path

from neel_core import JsonlAuditLog, Task, WorkspaceGuard

from neel_integrations.openhands import (
    AdapterPolicy,
    AdapterRejected,
    OpenHandsMissionAdapter,
)


class OpenHandsAdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter = OpenHandsMissionAdapter()
        self.mission = {
            "mission_id": "mission-001",
            "workspace": "workspace/task-001",
            "instruction": "Inspect the project and propose a change.",
        }

    def test_prepares_plan_only_mission(self):
        result = self.adapter.prepare(self.mission)
        self.assertEqual(result.mode, "dry_run")
        self.assertFalse(result.provider_enabled)
        self.assertFalse(result.execution_enabled)
        self.assertFalse(result.network_enabled)
        self.assertEqual(result.workspace_relative_path, "workspace/task-001")

    def test_rejects_absolute_workspace(self):
        for path in ("/tmp/neel", "//server/share", "C:/Windows"):
            with self.subTest(path=path), self.assertRaises(AdapterRejected):
                self.adapter.prepare({**self.mission, "workspace": path})

    def test_rejects_parent_and_dot_segments(self):
        for path in ("workspace/../../secret", "workspace/./task", ".", "workspace//task"):
            with self.subTest(path=path), self.assertRaises(AdapterRejected):
                self.adapter.prepare({**self.mission, "workspace": path})

    def test_rejects_backslash_and_null(self):
        for path in ("workspace\\\\..\\\\secret", "workspace/\\x00secret"):
            with self.subTest(path=path), self.assertRaises(AdapterRejected):
                self.adapter.prepare({**self.mission, "workspace": path})

    def test_rejects_missing_required_fields(self):
        with self.assertRaises(AdapterRejected):
            self.adapter.prepare({"mission_id": "m", "workspace": "workspace"})

    def test_rejects_unsafe_mission_id(self):
        for value in ("", "../escape", "has space", "x" * 129):
            with self.subTest(value=value), self.assertRaises(AdapterRejected):
                self.adapter.prepare({**self.mission, "mission_id": value})

    def test_rejects_oversized_instruction(self):
        adapter = OpenHandsMissionAdapter(AdapterPolicy(max_instruction_chars=4))
        with self.assertRaises(AdapterRejected):
            adapter.prepare({**self.mission, "instruction": "12345"})

    def test_write_intent_is_rejected_even_with_boolean_approval_claim(self):
        for approved in (False, True):
            with self.subTest(owner_approved=approved), self.assertRaises(AdapterRejected):
                self.adapter.prepare({
                    **self.mission, "write_intent": True, "owner_approved": approved
                })

    def test_rejects_policy_that_attempts_to_enable_execution(self):
        adapter = OpenHandsMissionAdapter(AdapterPolicy(allow_execution=True))
        with self.assertRaises(AdapterRejected):
            adapter.prepare(self.mission)

    def test_rejects_policy_that_attempts_to_enable_provider_or_network(self):
        for policy in (
            AdapterPolicy(allow_provider_calls=True),
            AdapterPolicy(allow_network=True),
        ):
            with self.subTest(policy=policy), self.assertRaises(AdapterRejected):
                OpenHandsMissionAdapter(policy).prepare(self.mission)

    def test_neel_core_task_uses_canonical_risk_and_workspace_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            guard = WorkspaceGuard(Path(directory) / "workspace")
            task = Task(
                title="Inspect repository",
                operation="read_file",
                task_id="core-task-01",
            )
            result = self.adapter.prepare_neel_task(
                task, guard, "Inspect source and prepare a proposal."
            )
            self.assertEqual(result["task_id"], "core-task-01")
            self.assertEqual(result["risk"], "safe")
            self.assertEqual(result["mode"], "dry_run")
            self.assertFalse(result["approval_verified"])
            self.assertFalse(result["execution_enabled"])
            self.assertFalse(result["provider_enabled"])
            self.assertFalse(result["network_enabled"])
            self.assertTrue(result["workspace_relative_path"].startswith("neel-openhands/"))

    def test_neel_core_task_records_preparation_in_existing_audit_log(self):
        with tempfile.TemporaryDirectory() as directory:
            guard = WorkspaceGuard(Path(directory) / "workspace")
            audit_path = Path(directory) / "audit.jsonl"
            audit = JsonlAuditLog(audit_path)
            task = Task(
                title="Review task",
                operation="write_workspace_file",
                task_id="core-task-02",
            )
            result = self.adapter.prepare_neel_task(
                task, guard, "Prepare a proposal only.", audit_log=audit
            )
            self.assertEqual(result["risk"], "controlled")
            self.assertTrue(audit_path.exists())
            self.assertIn("openhands.mission_prepared", audit_path.read_text(encoding="utf-8"))

    def test_neel_core_task_rejects_non_core_task(self):
        with tempfile.TemporaryDirectory() as directory:
            guard = WorkspaceGuard(Path(directory) / "workspace")
            with self.assertRaises(AdapterRejected):
                self.adapter.prepare_neel_task(
                    {"task_id": "not-a-core-task"}, guard, "Do not execute."
                )

    def test_signed_owner_approval_is_consumed_once_for_non_safe_task(self):
        from neel_core import ApprovalAuthority

        task = Task(
            title="Prepare controlled change",
            operation="write_workspace_file",
            task_id="approval-task-01",
        )
        authority = ApprovalAuthority(b"x" * 32)
        decision = authority.issue(task, "owner-1")
        self.assertTrue(self.adapter.consume_execution_approval(
            task, authority, decision, "owner-1"
        ))
        with self.assertRaises(AdapterRejected):
            self.adapter.consume_execution_approval(
                task, authority, decision, "owner-1"
            )

    def test_signed_owner_approval_rejects_wrong_owner(self):
        from neel_core import ApprovalAuthority

        task = Task(
            title="Prepare controlled change",
            operation="write_workspace_file",
            task_id="approval-task-02",
        )
        authority = ApprovalAuthority(b"y" * 32)
        decision = authority.issue(task, "owner-1")
        with self.assertRaises(AdapterRejected):
            self.adapter.consume_execution_approval(
                task, authority, decision, "owner-2"
            )

    def test_safe_task_does_not_consume_owner_approval(self):
        from neel_core import ApprovalAuthority

        task = Task(
            title="Read source",
            operation="read_file",
            task_id="approval-task-03",
        )
        authority = ApprovalAuthority(b"z" * 32)
        decision = authority.issue(task, "owner-1")
        self.assertFalse(self.adapter.consume_execution_approval(
            task, authority, decision, "owner-1"
        ))
        # Safe tasks do not consume the supplied token; the authority remains
        # able to verify it for a separately approved operation bound to task.
        self.assertTrue(authority.verify_and_consume(task, decision, "owner-1"))

    def test_worker_runtime_registers_only_plan_only_openhands_handler(self):
        class FakeQueue:
            def __init__(self):
                self.completed = None
                self.payload = {
                    "operation": "openhands_prepare",
                    "payload": {
                        "task_id": "worker-task-01",
                        "title": "Inspect source",
                        "task_operation": "read_file",
                        "instruction": "Prepare a dry-run review.",
                    },
                }

            @staticmethod
            def _validate_id(value, field):
                if not isinstance(value, str) or len(value) < 8:
                    raise ValueError(f"{field} invalid")

            def claim(self, worker_id, *, now, lease_seconds=None):
                if self.payload is None:
                    return None
                payload, self.payload = self.payload, None
                return {
                    "task_id": "queue-task-01",
                    "payload": payload,
                    "fencing_token": 1,
                    "attempt": 1,
                    "lease_until": now + 60,
                }

            def complete(self, task_id, worker_id, fencing_token, result, *, now):
                self.completed = result

            def fail(self, *args, **kwargs):
                raise AssertionError("unexpected failure")

        with tempfile.TemporaryDirectory() as directory:
            guard = WorkspaceGuard(Path(directory) / "workspace")
            queue = FakeQueue()
            runtime = self.adapter.build_worker_runtime(
                queue, "openhands-worker", guard
            )
            self.assertEqual(set(runtime.handlers), {"openhands_prepare"})
            outcome = runtime.run_once(now=100)
            self.assertEqual(outcome["status"], "completed")
            self.assertEqual(queue.completed["agent_id"], "openhands_dev")
            self.assertEqual(queue.completed["mode"], "dry_run")
            self.assertFalse(queue.completed["execution_enabled"])
            self.assertFalse(queue.completed["provider_enabled"])
            self.assertFalse(queue.completed["network_enabled"])

    def test_worker_runtime_rejects_unregistered_or_disabled_openhands_agent(self):
        from neel_core import AgentManifest, SpecialistAgentRegistry

        with tempfile.TemporaryDirectory() as directory:
            guard = WorkspaceGuard(Path(directory) / "workspace")
            registry = SpecialistAgentRegistry()
            registry.register(AgentManifest(
                agent_id="openhands_dev",
                version="0.1.0",
                name_fa="برنامه‌نویس",
                name_en="Developer",
                domain="software",
                scope="Plan only",
                allowed_tools=(),
                risk_tier=1,
                owner_approval_required=True,
            ))
            registry.disable("openhands_dev")
            with self.assertRaises(AdapterRejected):
                self.adapter.build_worker_runtime(
                    object(), "openhands-worker", guard, registry=registry
                )

    def test_result_is_serializable(self):
        result = self.adapter.prepare(self.mission).to_dict()
        self.assertEqual(result["mission_id"], "mission-001")
        self.assertEqual(result["mode"], "dry_run")


if __name__ == "__main__":
    unittest.main()
