import unittest

from neel_core.mission_control import (
    MissionBudget, MissionPolicy, MissionPolicyError, MissionSpec,
    MissionState, transition_mission,
)


class MissionControlTests(unittest.TestCase):
    def setUp(self):
        self.policy = MissionPolicy(allowed_path_roots=("src/neel_core", "tests"))

    def test_accepts_bounded_versioned_mission(self):
        mission = MissionSpec(
            mission_id="mission-001",
            request="Add safe regression coverage",
            allowed_paths=("src/neel_core/mission_control.py", "tests/test_mission_control.py"),
            acceptance_criteria=("All tests pass", "No repository writes are performed"),
            policy=self.policy,
        )
        self.assertEqual(mission.schema_version, 1)
        self.assertEqual(len(mission.allowed_paths), 2)

    def test_rejects_unknown_schema_and_missing_acceptance_criteria(self):
        with self.assertRaises(MissionPolicyError):
            MissionSpec("mission-001", "Review", ("tests/test.py",), ("ok",), self.policy, schema_version=2)
        with self.assertRaises(MissionPolicyError):
            MissionSpec("mission-001", "Review", ("tests/test.py",), (), self.policy)

    def test_rejects_bad_identity_and_unbounded_request(self):
        for mission_id, request in (("../escape", "ok"), ("mission-01", " " * 2), ("mission-02", "x" * 4001)):
            with self.subTest(mission_id=mission_id), self.assertRaises(MissionPolicyError):
                MissionSpec(mission_id, request, ("tests/test.py",), ("ok",), self.policy)

    def test_path_allowlist_blocks_traversal_absolute_and_protected_paths(self):
        for path in ("../outside.py", "/etc/passwd", "tests/../../outside.py",
                     ".git/config", "tests/.git/config", "src/neel_core/.github/workflows/ci.yml",
                     "tests/credentials/token.txt", "tests\\\\evil.py", "tests//test.py"):
            with self.subTest(path=path), self.assertRaises(MissionPolicyError):
                self.policy.validate_path(path)
        with self.assertRaises(MissionPolicyError):
            self.policy.validate_path("src/other_module.py")

    def test_rejects_duplicate_and_oversized_path_sets(self):
        with self.assertRaises(MissionPolicyError):
            self.policy.validate_paths(("tests/test_a.py", "tests/test_a.py"))
        limited = MissionPolicy(("tests",), MissionBudget(max_files=1))
        with self.assertRaises(MissionPolicyError):
            limited.validate_paths(("tests/a.py", "tests/b.py"))

    def test_path_budget_stops_consuming_oversized_iterables(self):
        limited = MissionPolicy(("tests",), MissionBudget(max_files=1))
        visited = []

        def oversized_paths():
            for path in ("tests/a.py", "tests/b.py", "tests/c.py"):
                visited.append(path)
                yield path

        with self.assertRaises(MissionPolicyError):
            limited.validate_paths(oversized_paths())
        self.assertEqual(visited, ["tests/a.py", "tests/b.py"])

    def test_rejects_bool_as_integer_budget_and_budget_overflow(self):
        for kwargs in ({"max_files": True}, {"max_runtime_seconds": 0},
                       {"max_patch_bytes": 2_000_001}, {"max_repair_attempts": 6}):
            with self.subTest(kwargs=kwargs), self.assertRaises(MissionPolicyError):
                MissionBudget(**kwargs)

    def test_capabilities_fail_closed(self):
        with self.assertRaises(MissionPolicyError):
            MissionPolicy(("tests",), allow_network=True)
        with self.assertRaises(MissionPolicyError):
            MissionPolicy(("tests",), allow_shell=True)
        with self.assertRaises(MissionPolicyError):
            MissionPolicy(("tests",), allow_git_write=True)

    def test_mission_rejects_empty_or_malformed_criteria_and_duplicate_paths(self):
        for criteria in (("",), ("x" * 501,), ("ok",) * 21):
            with self.subTest(criteria=criteria), self.assertRaises(MissionPolicyError):
                MissionSpec("mission-001", "Review", ("tests/a.py",), criteria, self.policy)
        with self.assertRaises(MissionPolicyError):
            MissionSpec("mission-001", "Review", ("tests/a.py", "tests/a.py"), ("ok",), self.policy)

    def test_lifecycle_supports_cancel_and_timeout_and_blocks_terminal_reopen(self):
        self.assertEqual(transition_mission(MissionState.PLANNED, MissionState.CANCELLED), MissionState.CANCELLED)
        budget = MissionBudget(max_runtime_seconds=10)
        self.assertEqual(
            transition_mission(MissionState.RUNNING, MissionState.TIMED_OUT,
                               elapsed_seconds=10, budget=budget),
            MissionState.TIMED_OUT,
        )
        with self.assertRaises(MissionPolicyError):
            transition_mission(MissionState.CANCELLED, MissionState.RUNNING)
        with self.assertRaises(MissionPolicyError):
            transition_mission(MissionState.RUNNING, MissionState.COMPLETED,
                               elapsed_seconds=10, budget=budget)

    def test_lifecycle_rejects_invalid_edges_and_elapsed_values(self):
        with self.assertRaises(MissionPolicyError):
            transition_mission(MissionState.PLANNED, MissionState.COMPLETED)
        with self.assertRaises(MissionPolicyError):
            transition_mission(MissionState.RUNNING, MissionState.TIMED_OUT)
        with self.assertRaises(MissionPolicyError):
            transition_mission(MissionState.RUNNING, MissionState.COMPLETED,
                               elapsed_seconds=-1, budget=MissionBudget())
        for invalid_elapsed in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(invalid_elapsed=invalid_elapsed), self.assertRaises(MissionPolicyError):
                transition_mission(
                    MissionState.RUNNING, MissionState.COMPLETED,
                    elapsed_seconds=invalid_elapsed, budget=MissionBudget(),
                )

    def test_planned_mission_cannot_be_timed_out_before_execution(self):
        budget = MissionBudget(max_runtime_seconds=10)
        with self.assertRaises(MissionPolicyError):
            transition_mission(
                MissionState.PLANNED, MissionState.TIMED_OUT,
                elapsed_seconds=10, budget=budget,
            )


if __name__ == "__main__":
    unittest.main()
