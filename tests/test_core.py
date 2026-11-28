import json
import multiprocessing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from neel_core import (
    ApprovalAuthority, JsonlAuditLog, RiskLevel, Task, TaskEngine, TaskStatus,
    WorkspaceGuard, WorkspaceViolation, classify_risk,
)





def _consume_approval_in_process(state_path, task, approval, barrier, result_queue):
    from neel_core.security import ApprovalNonceStore
    from neel_core.workspace import WorkspaceGuard
    try:
        barrier.wait(timeout=10)
        store = ApprovalNonceStore(
            "approvals.sqlite3",
            workspace_guard=WorkspaceGuard(state_path),
        )
        authority = ApprovalAuthority(b"p" * 32, nonce_store=store)
        result_queue.put(authority.verify_and_consume(task, approval, "owner-1", now=1001))
    except BaseException as exc:
        result_queue.put({"error": type(exc).__name__, "message": str(exc)})


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.audit = JsonlAuditLog(self.root / "logs" / "events.jsonl")
        self.authority = ApprovalAuthority(b"x" * 32, ttl_seconds=120)
        self.engine = TaskEngine(self.audit, owner_id="owner-1", approval_authority=self.authority)

    def tearDown(self):
        self.temp.cleanup()

    def test_safe_task_executes(self):
        task = Task("Sum", "calculate", {"a": 2, "b": 3})
        result = self.engine.execute(task, lambda _: 5)
        self.assertEqual(result.status, TaskStatus.SUCCEEDED)
        self.assertEqual(result.output, 5)

    def test_sensitive_task_is_blocked_without_approval(self):
        task = Task("Deploy", "deploy")
        called = []
        result = self.engine.execute(task, lambda _: called.append(True))
        self.assertEqual(result.status, TaskStatus.BLOCKED)
        self.assertEqual(called, [])

    def test_valid_signed_approval_allows_sensitive_task(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1")
        result = self.engine.execute(task, lambda _: "deployed", approval)
        self.assertEqual(result.status, TaskStatus.SUCCEEDED)

    def test_approval_is_bound_to_exact_task_content(self):
        original = Task(
            "Deploy production", "deploy", {"target": "production"},
            task_id="fixed-task-id",
        )
        approval = self.authority.issue(original, "owner-1")
        altered = Task(
            "Deploy production", "deploy", {"target": "attacker-controlled"},
            task_id="fixed-task-id",
        )
        called = []
        result = self.engine.execute(altered, lambda _: called.append(True), approval)
        self.assertEqual(result.status, TaskStatus.BLOCKED)
        self.assertEqual(called, [])

    def test_wrong_owner_approval_is_rejected(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "other")
        result = self.engine.execute(task, lambda _: "unsafe", approval)
        self.assertEqual(result.status, TaskStatus.BLOCKED)

    def test_tampered_signature_is_rejected(self):
        from dataclasses import replace
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1")
        tampered = replace(approval, signature="0" * 64)
        result = self.engine.execute(task, lambda _: "unsafe", tampered)
        self.assertEqual(result.status, TaskStatus.BLOCKED)

    def test_approval_is_single_use(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1")
        first = self.engine.execute(task, lambda _: "ok", approval)
        second = self.engine.execute(task, lambda _: "should-not-run", approval)
        self.assertEqual(first.status, TaskStatus.SUCCEEDED)
        self.assertEqual(second.status, TaskStatus.BLOCKED)

    def test_expired_approval_is_rejected(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1", now=100)
        self.assertFalse(self.authority.verify_and_consume(task, approval, "owner-1", now=221))

    def test_unknown_operation_fails_closed(self):
        task = Task("Mystery", "execute_shell")
        self.assertEqual(classify_risk(task), RiskLevel.SENSITIVE)

    def test_workspace_blocks_traversal(self):
        guard = WorkspaceGuard(self.root / "workspace")
        with self.assertRaises(WorkspaceViolation):
            guard.resolve("../outside.txt")

    def test_audit_log_is_valid_jsonl(self):
        self.engine.execute(Task("Read", "read_file"), lambda _: "ok")
        rows = [json.loads(line) for line in self.audit.path.read_text().splitlines()]
        self.assertEqual(rows[0]["event"], "task_received")
        self.assertEqual(rows[-1]["event"], "task_succeeded")

    def test_workspace_blocks_symlink_escape(self):
        outside = self.root / "outside"
        outside.mkdir()
        workspace = WorkspaceGuard(self.root / "workspace")
        link = workspace.root / "escape"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not supported in this environment")
        with self.assertRaises(WorkspaceViolation):
            workspace.resolve("escape/secret.txt")

    def test_durable_approval_nonce_survives_authority_restart(self):
        from neel_core.security import ApprovalNonceStore
        state = WorkspaceGuard(self.root / "approval-state")
        task = Task("Deploy", "deploy")
        first_store = ApprovalNonceStore("approvals.sqlite3", workspace_guard=state)
        first_authority = ApprovalAuthority(b"z" * 32, nonce_store=first_store)
        approval = first_authority.issue(task, "owner-1", now=1000)
        self.assertTrue(first_authority.verify_and_consume(task, approval, "owner-1", now=1001))
        reopened_store = ApprovalNonceStore("approvals.sqlite3", workspace_guard=state)
        restarted_authority = ApprovalAuthority(b"z" * 32, nonce_store=reopened_store)
        self.assertFalse(restarted_authority.verify_and_consume(task, approval, "owner-1", now=1002))
        self.assertEqual((state.root / "approvals.sqlite3").stat().st_mode & 0o777, 0o600)

    def test_durable_approval_nonce_is_single_use_across_store_instances(self):
        from neel_core.security import ApprovalNonceStore
        state = WorkspaceGuard(self.root / "approval-race-state")
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1", now=1000)
        stores = [
            ApprovalAuthority(b"x" * 32, nonce_store=ApprovalNonceStore("approvals.sqlite3", workspace_guard=state))
            for _ in range(2)
        ]
        def consume(index):
            return stores[index % 2].verify_and_consume(task, approval, "owner-1", now=1001)
        with ThreadPoolExecutor(max_workers=16) as pool:
            outcomes = list(pool.map(consume, range(32)))
        self.assertEqual(sum(outcomes), 1)

    def test_durable_approval_nonce_is_single_use_across_processes(self):
        from neel_core.security import ApprovalNonceStore
        state = WorkspaceGuard(self.root / "approval-process-state")
        task = Task("Deploy", "deploy")
        issuer = ApprovalAuthority(b"p" * 32)
        approval = issuer.issue(task, "owner-1", now=1000)
        # Initialize the database before workers start.
        ApprovalNonceStore("approvals.sqlite3", workspace_guard=state)
        ctx = multiprocessing.get_context("fork")
        worker_count = 8
        barrier = ctx.Barrier(worker_count)
        results = ctx.Queue()
        workers = [
            ctx.Process(
                target=_consume_approval_in_process,
                args=(str(state.root), task, approval, barrier, results),
            )
            for _ in range(worker_count)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=15)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertTrue(all(worker.exitcode == 0 for worker in workers))
        outcomes = [results.get(timeout=5) for _ in workers]
        self.assertFalse(any(isinstance(item, dict) for item in outcomes), outcomes)
        self.assertEqual(sum(bool(item) for item in outcomes), 1)

    def test_owner_approval_is_single_use_under_concurrency(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1", now=1000)
        def consume(_):
            return self.authority.verify_and_consume(task, approval, "owner-1", now=1001)
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(consume, range(24)))
        self.assertEqual(sum(results), 1)


    def test_guarded_audit_log_writes_inside_workspace(self):
        workspace = WorkspaceGuard(self.root / "guarded-state")
        audit = JsonlAuditLog("audit/events.jsonl", workspace_guard=workspace)
        audit.record("guarded_event", detail="safe")
        rows = [json.loads(line) for line in (workspace.root / "audit/events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[0]["event"], "guarded_event")

    def test_audit_log_rotates_and_bounds_retained_history(self):
        path = self.root / "rotating" / "audit.jsonl"
        audit = JsonlAuditLog(path, max_bytes=180, backup_count=2)
        for index in range(10):
            audit.record("rotation_event", index=index, detail="bounded")
        self.assertTrue(path.exists())
        self.assertTrue(Path(str(path) + ".1").exists())
        self.assertTrue(Path(str(path) + ".2").exists())
        self.assertFalse(Path(str(path) + ".3").exists())
        all_lines = []
        for candidate in (path, Path(str(path) + ".1"), Path(str(path) + ".2")):
            all_lines.extend(candidate.read_text(encoding="utf-8").splitlines())
            self.assertEqual(candidate.stat().st_mode & 0o777, 0o600)
        for line in all_lines:
            self.assertEqual(json.loads(line)["event"], "rotation_event")

    def test_guarded_audit_log_rotates_using_workspace_descriptors(self):
        workspace = WorkspaceGuard(self.root / "guarded-rotation")
        audit = JsonlAuditLog(
            "audit/events.jsonl", workspace_guard=workspace,
            max_bytes=150, backup_count=2,
        )
        for index in range(8):
            audit.record("guarded_rotation", index=index)
        current = workspace.root / "audit/events.jsonl"
        self.assertTrue(current.exists())
        self.assertTrue(Path(str(current) + ".1").exists())
        self.assertTrue(Path(str(current) + ".2").exists())
        self.assertEqual(current.stat().st_mode & 0o777, 0o600)
        for candidate in (current, Path(str(current) + ".1"), Path(str(current) + ".2")):
            for line in candidate.read_text(encoding="utf-8").splitlines():
                self.assertEqual(json.loads(line)["event"], "guarded_rotation")

    def test_audit_rotation_configuration_is_validated(self):
        with self.assertRaises(ValueError):
            JsonlAuditLog(self.root / "bad.jsonl", max_bytes=-1)
        with self.assertRaises(ValueError):
            JsonlAuditLog(self.root / "bad.jsonl", backup_count=0)

    def test_guarded_audit_log_rejects_final_symlink(self):
        workspace = WorkspaceGuard(self.root / "guarded-state")
        outside = self.root / "outside-audit.jsonl"
        outside.write_text("outside\n", encoding="utf-8")
        audit = JsonlAuditLog("audit.jsonl", workspace_guard=workspace)
        (workspace.root / "audit.jsonl").symlink_to(outside)
        with self.assertRaises(WorkspaceViolation):
            audit.record("must_not_escape")
        self.assertEqual(outside.read_text(encoding="utf-8"), "outside\n")

    def test_guarded_audit_log_rejects_path_outside_workspace(self):
        workspace = WorkspaceGuard(self.root / "guarded-state")
        with self.assertRaises(PermissionError):
            JsonlAuditLog(self.root / "outside.jsonl", workspace_guard=workspace)


if __name__ == "__main__":
    unittest.main()
