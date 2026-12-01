import tempfile
import unittest
from pathlib import Path

from neel_core.development_agent import (
    DevelopmentMissionError,
    DevelopmentMissionManager,
    PersistedDevelopmentPlanHandler,
    build_read_only_development_plan,
)
from neel_core.worker_queue import PersistentTaskQueue, QueueStore
from neel_core.worker_runtime import WorkerContext, WorkerRuntime
from neel_core.development_core import DevelopmentTask
from neel_core.development_store import DevelopmentTaskStore
from neel_core.development_agent import build_read_only_development_plan as worker_planner
from neel_core.workspace import WorkspaceGuard


class DevelopmentMissionManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.guard = WorkspaceGuard(Path(self.temp.name) / "state")
        self.queue = PersistentTaskQueue(QueueStore("queue.sqlite3", workspace_guard=self.guard))
        self.now = 1_800_000_000
        self.manager = DevelopmentMissionManager(self.queue, clock=lambda: self.now)

    def tearDown(self):
        self.temp.cleanup()

    def submit(self, mission_id="mission-0001", owner="owner-0001", project="project-01"):
        return self.manager.submit(
            mission_id, owner_id=owner, project_id=project,
            request="Review the existing engineering core safely",
        )

    def test_submit_persists_owner_scoped_mission(self):
        result = self.submit()
        self.assertTrue(result["created"])
        self.assertEqual(result["state"], "queued")
        task = self.manager.get("mission-0001", owner_id="owner-0001")
        self.assertEqual(task["project_id"], "project-01")
        self.assertEqual(task["payload"]["operation"], "development_plan")

    def test_submit_is_idempotent_for_same_mission(self):
        first = self.submit()
        second = self.submit()
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["state"], "queued")

    def test_same_mission_id_cannot_be_reused_by_another_owner_or_project(self):
        self.submit()
        with self.assertRaises(Exception):
            self.manager.submit(
                "mission-0001", owner_id="owner-0002", project_id="project-01",
                request="Another request",
            )
        self.assertIsNone(self.manager.get("mission-0001", owner_id="owner-0002"))

    def test_invalid_inputs_are_rejected_before_enqueue(self):
        for args in (
            {"mission_id": "../escape", "owner_id": "owner-0001", "project_id": "project-01", "request": "ok"},
            {"mission_id": "mission-0002", "owner_id": "", "project_id": "project-01", "request": "ok"},
            {"mission_id": "mission-0003", "owner_id": "owner-0001", "project_id": "../outside", "request": "ok"},
            {"mission_id": "mission-0004", "owner_id": "owner-0001", "project_id": "project-01", "request": " "},
        ):
            with self.subTest(args=args), self.assertRaises(DevelopmentMissionError):
                self.manager.submit(
                    args["mission_id"], owner_id=args["owner_id"],
                    project_id=args["project_id"], request=args["request"],
                )
        self.assertEqual(self.manager.list(owner_id="owner-0001"), [])

    def test_get_and_list_are_owner_scoped_and_filtered_to_missions(self):
        self.submit()
        self.queue.enqueue(
            "other-task-0001",
            {"operation": "analyze_text", "payload": {"text": "hello"}},
            now=self.now, owner_id="owner-0001", project_id="project-01",
        )
        self.assertIsNone(self.manager.get("mission-0001", owner_id="owner-0002"))
        listed = self.manager.list(owner_id="owner-0001")
        self.assertEqual([item["task_id"] for item in listed], ["mission-0001"])

    def test_cancel_is_owner_scoped_and_idempotent(self):
        self.submit()
        self.assertFalse(self.manager.cancel("mission-0001", owner_id="owner-0002"))
        self.assertTrue(self.manager.cancel("mission-0001", owner_id="owner-0001"))
        self.assertFalse(self.manager.cancel("mission-0001", owner_id="owner-0001"))
        self.assertEqual(self.manager.get("mission-0001", owner_id="owner-0001")["state"], "cancelled")

    def test_admission_limits_bound_active_missions_and_preserve_idempotency(self):
        manager = DevelopmentMissionManager(
            self.queue, clock=lambda: self.now, max_active_missions=1,
            max_missions_per_window=3,
        )
        first = manager.submit(
            "mission-limit-01", owner_id="owner-limit", project_id="project-01",
            request="First bounded mission",
        )
        duplicate = manager.submit(
            "mission-limit-01", owner_id="owner-limit", project_id="project-01",
            request="First bounded mission",
        )
        blocked = manager.submit(
            "mission-limit-02", owner_id="owner-limit", project_id="project-01",
            request="Second active mission",
        )
        self.assertTrue(first["created"])
        self.assertFalse(duplicate["created"])
        self.assertEqual(duplicate["state"], "queued")
        self.assertFalse(blocked["created"])
        self.assertEqual(blocked["reason"], "capacity_reached")

    def test_admission_rate_limit_is_scoped_to_owner(self):
        manager = DevelopmentMissionManager(
            self.queue, clock=lambda: self.now, max_active_missions=5,
            max_missions_per_window=1,
        )
        first = manager.submit(
            "mission-rate-01", owner_id="owner-rate-01", project_id="project-01",
            request="First owner mission",
        )
        limited = manager.submit(
            "mission-rate-02", owner_id="owner-rate-01", project_id="project-01",
            request="Second owner mission",
        )
        other_owner = manager.submit(
            "mission-rate-03", owner_id="owner-rate-02", project_id="project-01",
            request="Other owner mission",
        )
        self.assertTrue(first["created"])
        self.assertFalse(limited["created"])
        self.assertEqual(limited["reason"], "rate_limited")
        self.assertTrue(other_owner["created"])

    def test_plan_is_read_only_and_explicitly_blocks_unavailable_capabilities(self):
        plan = build_read_only_development_plan({"request": "Inspect repository"})
        self.assertEqual(plan["mode"], "read_only_planning")
        self.assertFalse(plan["safety"]["repository_write"])
        self.assertFalse(plan["safety"]["shell_execution"])
        self.assertFalse(plan["safety"]["network_access"])
        self.assertFalse(plan["safety"]["automatic_commit_or_push"])
        self.assertTrue(any(step["status"] == "blocked" for step in plan["steps"]))
        self.assertIn("does not inspect repository contents", plan["limitations"][0])

    def test_plan_routes_requests_to_bounded_workstreams(self):
        cases = {
            "Please add regression tests for retry": "tests",
            "Review sandbox security and permissions": "security",
            "Document the API endpoint behavior": "api",
            "Improve worker queue lease recovery": "worker",
            "Fix PWA JavaScript UI state": "pwa",
            "Update documentation and README": "docs",
            "Integrate the existing queue with the API": "integration",
            "A new unrelated engineering task": "general",
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                plan = build_read_only_development_plan({"request": request})
                self.assertEqual(plan["workstream"], expected)
                self.assertTrue(plan["acceptance_criteria"])
                self.assertEqual(plan["execution_policy"]["max_patch_attempts"], 0)
                self.assertEqual(plan["execution_policy"]["test_execution"],
                                 "blocked_until_verified_sandbox")
                self.assertFalse(plan["safety"]["repository_write"])
                self.assertFalse(plan["safety"]["network_access"])

    def test_plan_normalizes_request_and_rejects_non_string_context(self):
        plan = build_read_only_development_plan({"request": "  Add tests  "})
        self.assertEqual(plan["request"], "Add tests")
        with self.assertRaises(DevelopmentMissionError):
            build_read_only_development_plan({"request": None})

    def test_plan_rejects_unbounded_or_malformed_payload(self):
        for payload in ({}, {"request": " "}, {"request": "x" * 4001}, {"request": "ok", "extra": True}):
            with self.subTest(payload_keys=list(payload)), self.assertRaises(DevelopmentMissionError):
                build_read_only_development_plan(payload)

    def test_persisted_worker_handler_connects_queue_to_owner_scoped_store(self):
        request = "Review the existing engineering core safely"
        recovery_manager = DevelopmentMissionManager(
            self.queue, clock=lambda: self.now, max_attempts=2,
        )
        recovery_manager.submit(
            "mission-persist-01", owner_id="owner-persist-01",
            project_id="project-persist-01", request=request,
        )
        database = Path(self.temp.name) / "development.sqlite3"
        store = DevelopmentTaskStore(database)
        store.create(DevelopmentTask.create(
            "mission-persist-01", "owner-persist-01", "project-persist-01", request,
        ))
        handler = PersistedDevelopmentPlanHandler(str(database))

        # Simulate a process crash after the checkpoint write but before the
        # queue completion transaction: the durable queue still says queued.
        abandoned_claim = self.queue.claim(
            "worker-crash-01", now=self.now + 1, lease_seconds=5
        )
        first_result = handler(
            abandoned_claim["payload"]["payload"],
            WorkerContext(
                task_id=abandoned_claim["task_id"],
                worker_id=abandoned_claim["worker_id"],
                fencing_token=abandoned_claim["fencing_token"],
                attempt=abandoned_claim["attempt"],
                lease_until=abandoned_claim["lease_until"],
                owner_id=abandoned_claim["owner_id"],
                project_id=abandoned_claim["project_id"],
            ),
        )
        self.assertEqual(first_result["execution"], "not_run")
        self.assertEqual(recovery_manager.get("mission-persist-01", owner_id="owner-persist-01")["state"], "running")

        runtime = WorkerRuntime(
            self.queue, "worker-recovery-01",
            {"development_plan": handler}, lease_seconds=5,
        )
        outcome = runtime.run_once(now=self.now + 7)
        self.assertEqual(outcome["status"], "completed")
        self.assertEqual(outcome["result"]["mode"], "read_only_planning")
        self.assertTrue(outcome["result"]["recovered_from_checkpoint"])
        self.assertEqual(outcome["result"]["artifact"]["size_bytes"], first_result["artifact"]["size_bytes"])
        self.assertEqual(outcome["result"]["artifact"]["sha256"], first_result["artifact"]["sha256"])
        self.assertFalse(first_result["recovered_from_checkpoint"])
        self.assertFalse(outcome["result"]["git_write"])
        self.assertFalse(outcome["result"]["merge"])
        self.assertFalse(outcome["result"]["deploy"])
        events = store.events("mission-persist-01", "owner-persist-01")
        self.assertEqual(len(events), 2)  # task_created + one deduplicated checkpoint
        self.assertEqual(events[-1]["event"], "mission_checkpoint")
        self.assertEqual(events[-1]["payload"]["phase"], "read_only_plan_artifact_persisted")
        self.assertIn("artifact", events[-1]["payload"])
        self.assertEqual(
            self.manager.get("mission-persist-01", owner_id="owner-persist-01")["state"],
            "completed",
        )

    def test_persisted_worker_handler_rejects_queue_store_scope_mismatch(self):
        request = "Review the existing engineering core safely"
        self.manager.submit(
            "mission-scope-01", owner_id="owner-scope-01",
            project_id="project-scope-01", request=request,
        )
        database = Path(self.temp.name) / "scope.sqlite3"
        store = DevelopmentTaskStore(database)
        store.create(DevelopmentTask.create(
            "mission-scope-01", "owner-scope-01", "project-other", request,
        ))
        handler = PersistedDevelopmentPlanHandler(str(database))
        runtime = WorkerRuntime(self.queue, "worker-scope-01", {"development_plan": handler})
        outcome = runtime.run_once(now=self.now + 1)
        self.assertEqual(outcome["status"], "failed")
        self.assertEqual(outcome["error"], "handler_failed")
        events = store.events("mission-scope-01", "owner-scope-01")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "task_created")

    def test_worker_executes_only_the_allowlisted_read_only_plan_handler(self):
        self.submit()
        runtime = WorkerRuntime(
            self.queue, "worker-dev-01",
            {"development_plan": worker_planner},
        )
        outcome = runtime.run_once(now=self.now + 1)
        self.assertEqual(outcome["status"], "completed")
        self.assertEqual(outcome["result"]["mode"], "read_only_planning")
        task = self.manager.get("mission-0001", owner_id="owner-0001")
        self.assertEqual(task["state"], "completed")
        self.assertFalse(task["result"]["safety"]["repository_write"])


if __name__ == "__main__":
    unittest.main()
