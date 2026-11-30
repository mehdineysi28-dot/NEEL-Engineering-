import unittest

from neel_core.orchestrator import TaskOrchestrator
from neel_integrations.langgraph import LangGraphPlanAdapter, LangGraphPlanRejected


class LangGraphPlanAdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter = LangGraphPlanAdapter(TaskOrchestrator())

    def test_structural_request_maps_neel_specialist_plan(self):
        result = self.adapter.build_plan("بررسی سازه و فونداسیون ساختمان")
        self.assertEqual(result.status, "planned")
        self.assertGreaterEqual(len(result.nodes), 1)
        self.assertEqual(result.nodes[0]["agent_id"], "structural_assistant")
        self.assertFalse(result.execution_enabled)
        self.assertFalse(result.provider_enabled)
        self.assertFalse(result.tools_enabled)

    def test_edges_preserve_neel_dependency_order(self):
        result = self.adapter.build_plan("بررسی نقشه و سازه و متره پروژه")
        self.assertEqual(len(result.edges), max(0, len(result.nodes) - 1))
        for index, edge in enumerate(result.edges):
            self.assertEqual(edge["from"], result.nodes[index]["id"])
            self.assertEqual(edge["to"], result.nodes[index + 1]["id"])

    def test_unknown_request_returns_clarification_without_nodes(self):
        result = self.adapter.build_plan("سلام")
        self.assertTrue(result.needs_clarification)
        self.assertEqual(result.nodes, ())
        self.assertIsNone(result.entrypoint)
        self.assertFalse(result.execution_enabled)

    def test_invalid_or_oversized_input_is_rejected(self):
        for value in ("", "   ", "x" * 4001, None):
            with self.subTest(value=value):
                with self.assertRaises(LangGraphPlanRejected):
                    self.adapter.build_plan(value)

    def test_serialization_is_plain_data(self):
        result = self.adapter.build_plan("برنامه‌ریزی پروژه")
        payload = result.to_dict()
        self.assertEqual(payload["execution_enabled"], False)
        self.assertIsInstance(payload["nodes"], tuple)
        self.assertIsInstance(payload["edges"], tuple)


if __name__ == "__main__":
    unittest.main()
