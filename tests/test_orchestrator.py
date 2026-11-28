import unittest

from neel_core.orchestrator import SpecialistRole, TaskOrchestrator


class TaskOrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.orchestrator = TaskOrchestrator()

    def test_routes_foundation_request_to_structural_specialist(self):
        plan = self.orchestrator.plan("بررسی فونداسیون ساختمان")
        self.assertEqual(plan.status, "planned")
        self.assertEqual([s.specialist for s in plan.steps], [SpecialistRole.STRUCTURAL])
        self.assertFalse(plan.execution_ready)

    def test_multi_specialty_request_creates_ordered_dependencies(self):
        plan = self.orchestrator.plan("بررسی نقشه فونداسیون و متره میلگرد و زمان‌بندی اجرا")
        roles = [step.specialist for step in plan.steps]
        self.assertEqual(
            roles,
            [SpecialistRole.DRAWING, SpecialistRole.STRUCTURAL,
             SpecialistRole.ESTIMATION, SpecialistRole.PLANNING],
        )
        self.assertEqual(plan.steps[0].depends_on, ())
        for index in range(1, len(plan.steps)):
            self.assertEqual(plan.steps[index].depends_on, (plan.steps[index - 1].step_id,))

    def test_architecture_and_drawing_both_route(self):
        plan = self.orchestrator.plan("تهیه پلان معماری و ترسیم نقشه")
        self.assertEqual(
            [s.specialist for s in plan.steps],
            [SpecialistRole.ARCHITECTURE, SpecialistRole.DRAWING],
        )

    def test_english_terms_are_supported(self):
        plan = self.orchestrator.plan("Review foundation and reinforcement drawings")
        self.assertIn(SpecialistRole.STRUCTURAL, [s.specialist for s in plan.steps])
        self.assertIn(SpecialistRole.DRAWING, [s.specialist for s in plan.steps])

    def test_ambiguous_request_requires_clarification(self):
        plan = self.orchestrator.plan("لطفاً این کار را انجام بده")
        self.assertTrue(plan.needs_clarification)
        self.assertEqual(plan.steps, ())
        self.assertIsNotNone(plan.clarification_question)

    def test_empty_request_rejected(self):
        with self.assertRaises(ValueError):
            self.orchestrator.plan("   ")

    def test_oversized_request_rejected(self):
        with self.assertRaises(ValueError):
            self.orchestrator.plan("x" * 4001)

    def test_non_string_request_rejected(self):
        with self.assertRaises(TypeError):
            self.orchestrator.plan(None)


if __name__ == "__main__":
    unittest.main()
