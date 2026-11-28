import unittest

from neel_core.engineering_calculations import (
    calculate_rectangular_concrete_volume,
    validate_rectangular_concrete_volume,
)
from neel_core.bridge import NEELBridge


class RectangularConcreteVolumeTests(unittest.TestCase):
    def test_reference_case_five_by_four_by_point_two(self):
        payload = {"length_m": 5, "width_m": 4, "thickness_m": 0.2}
        result = calculate_rectangular_concrete_volume(payload)
        self.assertEqual(result["volume_m3"], 4.0)
        self.assertEqual(result["volume_liters"], 4000.0)
        operation, accepted = NEELBridge._validate_queued_task({
            "request_id": "bridge-concrete-001",
            "task": {"title": "Concrete", "operation": "concrete_volume", "payload": payload},
        })
        self.assertEqual(operation, "concrete_volume")
        self.assertEqual(accepted, payload)

    def test_dimensions_must_be_positive_finite_and_bounded(self):
        for value in (0, -1, float("inf"), float("-inf"), float("nan"), 1001, 10**1000):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_rectangular_concrete_volume({
                        "length_m": value, "width_m": 2, "thickness_m": 0.2,
                    })

    def test_boolean_and_string_dimensions_are_rejected(self):
        for value in (True, "5", None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_rectangular_concrete_volume({
                        "length_m": value, "width_m": 2, "thickness_m": 0.2,
                    })

    def test_unknown_or_missing_fields_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_rectangular_concrete_volume({
                "length_m": 5, "width_m": 4, "thickness_m": 0.2, "waste": 0.1,
            })
        with self.assertRaises(ValueError):
            validate_rectangular_concrete_volume({"length_m": 5, "width_m": 4})

    def test_result_is_labeled_as_preliminary_geometry_only(self):
        result = calculate_rectangular_concrete_volume({
            "length_m": 5, "width_m": 4, "thickness_m": 0.2,
        })
        self.assertTrue(result["engineering_review_required"])
        self.assertEqual(result["validation"], "geometric_quantity_only")
        self.assertIn("openings_and_voids_are_not_deducted", result["assumptions"])


if __name__ == "__main__":
    unittest.main()
