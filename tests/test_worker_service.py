import unittest

from neel_core.worker_runtime import WorkerContext
from neel_core.worker_service import analyze_text, calculate, concrete_volume


class WorkerServiceHandlerTests(unittest.TestCase):
    def setUp(self):
        self.context = WorkerContext(
            task_id="worker-test-001", worker_id="worker-test-01",
            fencing_token=1, attempt=1, lease_until=200,
        )

    def test_calculate_add(self):
        self.assertEqual(
            calculate({"action": "add", "a": 2, "b": 3}, self.context)["result"],
            5,
        )

    def test_calculate_rejects_bool_and_nonfinite_values(self):
        for payload in (
            {"action": "add", "a": True, "b": 3},
            {"action": "add", "a": float("inf"), "b": 3},
            {"action": "divide", "a": 3, "b": 0},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    calculate(payload, self.context)

    def test_analyze_text(self):
        self.assertEqual(
            analyze_text({"text": "one two"}, self.context),
            {"characters": 7, "words": 2},
        )

    def test_concrete_volume_rectangular_prism(self):
        result = concrete_volume(
            {"length_m": 5, "width_m": 4, "thickness_m": 0.2},
            self.context,
        )
        self.assertEqual(result["volume_m3"], 4.0)
        self.assertEqual(result["volume_liters"], 4000.0)
        self.assertTrue(result["engineering_review_required"])
        self.assertEqual(result["validation"], "geometric_quantity_only")


if __name__ == "__main__":
    unittest.main()
