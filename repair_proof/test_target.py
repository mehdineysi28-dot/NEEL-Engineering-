import unittest

from target import calculate_total


class RepairProofTests(unittest.TestCase):
    def test_total_includes_tax(self):
        self.assertAlmostEqual(calculate_total(100.0, 0.10), 110.0)


if __name__ == "__main__":
    unittest.main()
