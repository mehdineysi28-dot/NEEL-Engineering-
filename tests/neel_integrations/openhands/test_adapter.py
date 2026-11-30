import unittest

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

    def test_result_is_serializable(self):
        result = self.adapter.prepare(self.mission).to_dict()
        self.assertEqual(result["mission_id"], "mission-001")
        self.assertEqual(result["mode"], "dry_run")


if __name__ == "__main__":
    unittest.main()
