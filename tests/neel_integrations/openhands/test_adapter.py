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
        with self.assertRaises(AdapterRejected):
            self.adapter.prepare({**self.mission, "workspace": "/tmp/neel"})

    def test_rejects_parent_traversal(self):
        with self.assertRaises(AdapterRejected):
            self.adapter.prepare({**self.mission, "workspace": "workspace/../../secret"})

    def test_rejects_missing_required_fields(self):
        with self.assertRaises(AdapterRejected):
            self.adapter.prepare({"mission_id": "m", "workspace": "workspace"})

    def test_rejects_oversized_instruction(self):
        adapter = OpenHandsMissionAdapter(AdapterPolicy(max_instruction_chars=4))
        with self.assertRaises(AdapterRejected):
            adapter.prepare({**self.mission, "instruction": "12345"})

    def test_rejects_policy_that_attempts_to_enable_execution(self):
        adapter = OpenHandsMissionAdapter(AdapterPolicy(allow_execution=True))
        with self.assertRaises(AdapterRejected):
            adapter.prepare(self.mission)

    def test_result_is_serializable(self):
        result = self.adapter.prepare(self.mission).to_dict()
        self.assertEqual(result["mission_id"], "mission-001")
        self.assertEqual(result["mode"], "dry_run")


if __name__ == "__main__":
    unittest.main()
