import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from neel_core import (
    ApprovalAuthority, ApprovalDecision, JsonlAuditLog, RiskLevel, Task, TaskEngine, TaskStatus,
    WorkspaceGuard, WorkspaceViolation, classify_risk,
)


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

    def test_controlled_task_is_blocked_without_approval(self):
        task = Task("Write workspace file", "write_workspace_file")
        called = []
        result = self.engine.execute(task, lambda _: called.append(True))
        self.assertEqual(result.status, TaskStatus.BLOCKED)
        self.assertEqual(called, [])

    def test_valid_approval_allows_controlled_task(self):
        task = Task("Create branch", "create_branch")
        approval = self.authority.issue(task, "owner-1")
        result = self.engine.execute(task, lambda _: "branch-created", approval)
        self.assertEqual(result.status, TaskStatus.SUCCEEDED)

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

    def test_audit_fields_cannot_spoof_reserved_metadata(self):
        with self.assertRaises(ValueError):
            self.audit.record("legitimate_event", event="forged_event")
        with self.assertRaises(ValueError):
            self.audit.record("legitimate_event", timestamp="1900-01-01T00:00:00Z")

    def test_audit_rejects_symlink_log_target(self):
        outside = self.root / "outside-audit.jsonl"
        outside.write_text("untouched\\n", encoding="utf-8")
        link = self.root / "audit-link.jsonl"
        link.symlink_to(outside)
        audit = JsonlAuditLog(link)
        with self.assertRaises(OSError):
            audit.record("should_not_escape")
        self.assertEqual(outside.read_text(encoding="utf-8"), "untouched\\n")

    def test_audit_rejects_empty_event_name(self):
        with self.assertRaises(ValueError):
            self.audit.record("  ")

    def test_workspace_open_file_reads_regular_file(self):
        guard = WorkspaceGuard(self.root / "secure-workspace")
        with guard.open_file("note.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC) as stream:
            stream.write(b"safe")
        with guard.open_file("note.txt") as stream:
            self.assertEqual(stream.read(), b"safe")

    def test_workspace_open_file_rejects_final_symlink(self):
        outside = self.root / "outside-secret.txt"
        outside.write_text("secret")
        guard = WorkspaceGuard(self.root / "secure-workspace")
        (guard.root / "link.txt").symlink_to(outside)
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("link.txt")

    def test_workspace_open_file_rejects_parent_symlink(self):
        outside = self.root / "outside-dir"
        outside.mkdir()
        (outside / "secret.txt").write_text("secret")
        guard = WorkspaceGuard(self.root / "secure-workspace")
        (guard.root / "link-dir").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("link-dir/secret.txt")

    def test_workspace_open_file_rejects_directory_target(self):
        guard = WorkspaceGuard(self.root / "secure-workspace")
        (guard.root / "subdir").mkdir()
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("subdir")

    def test_workspace_open_file_rejects_unsupported_flags(self):
        guard = WorkspaceGuard(self.root / "secure-workspace")
        unsupported = getattr(os, "O_PATH", 0)
        if not unsupported:
            self.skipTest("O_PATH is not available")
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("note.txt", unsupported)

    def test_workspace_root_is_pinned_against_path_replacement(self):
        root = self.root / "pinned-workspace"
        guard = WorkspaceGuard(root)
        with guard.open_file("safe.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC) as stream:
            stream.write(b"inside")
        moved = self.root / "moved-workspace"
        root.rename(moved)
        outside = self.root / "outside-workspace"
        outside.mkdir()
        (outside / "safe.txt").write_bytes(b"outside")
        root.symlink_to(outside, target_is_directory=True)
        with guard.open_file("safe.txt") as stream:
            self.assertEqual(stream.read(), b"inside")
        self.assertEqual((outside / "safe.txt").read_bytes(), b"outside")
        guard.close()

    def test_workspace_guard_rejects_open_after_close(self):
        guard = WorkspaceGuard(self.root / "closed-workspace")
        guard.close()
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("file.txt")

    def test_workspace_ensure_parent_rejects_symlink_component(self):
        outside = self.root / "outside-parent"
        outside.mkdir()
        guard = WorkspaceGuard(self.root / "parent-guard")
        (guard.root / "link").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(WorkspaceViolation):
            guard.ensure_parent("link/new-file.txt")
        self.assertFalse((outside / "new-file.txt").exists())

    def test_workspace_ensure_parent_creates_nested_directories(self):
        guard = WorkspaceGuard(self.root / "parent-create")
        result = guard.ensure_parent("one/two/file.txt")
        self.assertTrue((guard.root / "one" / "two").is_dir())
        self.assertEqual(result, guard.root / "one" / "two" / "file.txt")

    def test_workspace_open_file_rejects_parent_traversal(self):
        guard = WorkspaceGuard(self.root / "secure-workspace")
        with self.assertRaises(WorkspaceViolation):
            guard.open_file("../outside.txt")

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

    def test_approval_rejects_payload_mutation_after_issuance(self):
        task = Task("Deploy", "deploy", {"environment": "staging"})
        approval = self.authority.issue(task, "owner-1")
        task.payload["environment"] = "production"
        result = self.engine.execute(task, lambda _: "unsafe", approval)
        self.assertEqual(result.status, TaskStatus.BLOCKED)

    def test_approval_rejects_operation_mutation_after_issuance(self):
        task = Task("Network", "network_request", {"host": "example.test"})
        approval = self.authority.issue(task, "owner-1")
        from dataclasses import replace
        changed = replace(task, operation="deploy")
        self.assertFalse(self.authority.verify_and_consume(changed, approval, "owner-1"))

    def test_approval_rejects_title_and_requester_mutation(self):
        from dataclasses import replace
        task = Task("Deploy", "deploy", {"environment": "staging"})
        approval = self.authority.issue(task, "owner-1")
        self.assertFalse(self.authority.verify_and_consume(
            replace(task, title="Delete"), approval, "owner-1"))
        self.assertFalse(self.authority.verify_and_consume(
            replace(task, requested_by="attacker"), approval, "owner-1"))

    def test_approval_rejects_non_json_payload(self):
        task = Task("Deploy", "deploy", {"bad": object()})
        with self.assertRaises(ValueError):
            self.authority.issue(task, "owner-1")

    def test_approval_replay_is_blocked_across_authority_instances(self):
        replay_db = self.root / "approval-replay.sqlite3"
        issuer = ApprovalAuthority(b"z" * 32, replay_db_path=replay_db)
        worker_a = ApprovalAuthority(b"z" * 32, replay_db_path=replay_db)
        worker_b = ApprovalAuthority(b"z" * 32, replay_db_path=replay_db)
        task = Task("Deploy", "deploy", {"environment": "staging"})
        approval = issuer.issue(task, "owner-1")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(
                lambda worker: worker.verify_and_consume(task, approval, "owner-1"),
                (worker_a, worker_b),
            ))
        self.assertEqual(sum(outcomes), 1)

    def test_approval_replay_survives_authority_recreation(self):
        replay_db = self.root / "approval-restart.sqlite3"
        issuer = ApprovalAuthority(b"q" * 32, replay_db_path=replay_db)
        task = Task("Deploy", "deploy")
        approval = issuer.issue(task, "owner-1")
        first_process = ApprovalAuthority(b"q" * 32, replay_db_path=replay_db)
        self.assertTrue(first_process.verify_and_consume(task, approval, "owner-1"))
        restarted_process = ApprovalAuthority(b"q" * 32, replay_db_path=replay_db)
        self.assertFalse(restarted_process.verify_and_consume(task, approval, "owner-1"))

    def test_owner_approval_is_single_use_under_concurrency(self):
        task = Task("Deploy", "deploy")
        approval = self.authority.issue(task, "owner-1", now=1000)
        def consume(_):
            return self.authority.verify_and_consume(task, approval, "owner-1", now=1001)
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(consume, range(24)))
        self.assertEqual(sum(results), 1)


class DurableTaskQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "queue.sqlite3"
        self.now = [1000]
        from neel_core import TaskQueue
        self.queue = TaskQueue(self.path, clock=lambda: self.now[0])

    def tearDown(self):
        self.temp.cleanup()

    def test_task_survives_queue_recreation(self):
        task = Task("Read drawing", "read_file", {"path": "plan.pdf"})
        self.queue.enqueue(task)
        from neel_core import TaskQueue
        restarted = TaskQueue(self.path, clock=lambda: self.now[0])
        stored = restarted.get(task.task_id)
        self.assertEqual(stored.task, task)
        self.assertEqual(stored.status, "pending")

    def test_claim_is_atomic_across_workers(self):
        task = Task("Calculate", "calculate", {"a": 2, "b": 3})
        self.queue.enqueue(task)
        from neel_core import TaskQueue
        queues = [TaskQueue(self.path, clock=lambda: self.now[0]) for _ in range(8)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(lambda pair: pair[1].claim(f"worker-{pair[0]}"), enumerate(queues)))
        successful = [item for item in claims if item is not None]
        self.assertEqual(len(successful), 1)
        self.assertEqual(successful[0].task.task_id, task.task_id)

    def test_expired_worker_lease_is_recovered_after_restart(self):
        task = Task("Inspect", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        claimed = self.queue.claim("worker-old", lease_seconds=5)
        self.assertEqual(claimed.status, "running")
        self.now[0] += 6
        from neel_core import TaskQueue
        restarted = TaskQueue(self.path, clock=lambda: self.now[0])
        recovered = restarted.claim("worker-new", lease_seconds=10)
        self.assertEqual(recovered.task.task_id, task.task_id)
        self.assertEqual(recovered.worker_id, "worker-new")
        self.assertEqual(recovered.attempts, 2)

    def test_queue_transition_history_is_persistent_and_ordered(self):
        task = Task("Audit transitions", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        self.queue.claim("worker", lease_seconds=10)
        self.queue.renew_lease(task.task_id, "worker", lease_seconds=20)
        self.queue.finish(task.task_id, "worker", result={"ok": True})
        events = self.queue.events(task.task_id)
        self.assertEqual(
            [event["event"] for event in events],
            ["enqueued", "claimed", "lease_renewed", "succeeded"],
        )
        from neel_core import TaskQueue
        restarted = TaskQueue(self.path, clock=lambda: self.now[0])
        self.assertEqual(len(restarted.events(task.task_id)), 4)

    def test_crashed_worker_cannot_reclaim_forever_after_attempt_budget(self):
        task = Task("Crash loop", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        self.queue.claim("worker-1", lease_seconds=2, max_attempts=1)
        self.now[0] += 3
        self.assertIsNone(self.queue.claim("worker-2", lease_seconds=2, max_attempts=1))
        stored = self.queue.get(task.task_id)
        self.assertEqual(stored.status, "failed")
        self.assertIn("maximum attempts", stored.error)
        self.assertEqual(
            [event["event"] for event in self.queue.events(task.task_id)],
            ["enqueued", "claimed", "lease_expired", "failed"],
        )

    def test_expired_owner_approval_does_not_make_task_claimable(self):
        task = Task("Deploy", "deploy", {"environment": "staging"})
        self.queue.enqueue(task)
        expired = ApprovalDecision(
            task_id=task.task_id, owner_id="owner", expires_at=999,
            nonce="expired-nonce", signature="0" * 64, task_fingerprint="0" * 64,
        )
        self.queue.store_approval(task.task_id, expired, "owner")
        self.assertIsNone(self.queue.claim("worker"))
        self.assertEqual(self.queue.get(task.task_id).status, "pending")
        self.assertIn("owner_approval_expired", [e["event"] for e in self.queue.events(task.task_id)])

    def test_terminal_task_clears_stored_owner_approval(self):
        task = Task("Deploy", "deploy", {"environment": "staging"})
        self.queue.enqueue(task)
        decision = ApprovalDecision(
            task_id=task.task_id, owner_id="owner", expires_at=2000,
            nonce="valid-nonce", signature="0" * 64, task_fingerprint="0" * 64,
        )
        self.queue.store_approval(task.task_id, decision, "owner")
        claimed = self.queue.claim("worker")
        self.assertIsNotNone(claimed)
        self.queue.finish(task.task_id, "worker", error="rejected")
        self.assertIsNone(self.queue.take_approval(task.task_id, "worker"))

    def test_owner_approval_can_only_be_consumed_by_active_lease_owner(self):
        task = Task("Deploy", "deploy", {"environment": "staging"})
        self.queue.enqueue(task)
        decision = ApprovalDecision(
            task_id=task.task_id, owner_id="owner", expires_at=2000,
            nonce="lease-bound-nonce", signature="0" * 64, task_fingerprint="0" * 64,
        )
        self.queue.store_approval(task.task_id, decision, "owner")
        self.assertIsNone(self.queue.take_approval(task.task_id, "worker-a"))
        claimed = self.queue.claim("worker-a")
        self.assertIsNotNone(claimed)
        self.assertIsNone(self.queue.take_approval(task.task_id, "worker-b"))
        consumed = self.queue.take_approval(task.task_id, "worker-a")
        self.assertEqual(consumed, decision)
        self.assertIsNone(self.queue.take_approval(task.task_id, "worker-a"))

    def test_only_active_lease_owner_can_renew(self):
        task = Task("Long calculation", "calculate", {"a": 1, "b": 2})
        self.queue.enqueue(task)
        self.queue.claim("worker-a", lease_seconds=5)
        renewed = self.queue.renew_lease(task.task_id, "worker-a", lease_seconds=20)
        self.assertEqual(renewed.lease_until, self.now[0] + 20)
        with self.assertRaises(ValueError):
            self.queue.renew_lease(task.task_id, "worker-b", lease_seconds=20)
        self.now[0] += 21
        with self.assertRaises(ValueError):
            self.queue.renew_lease(task.task_id, "worker-a", lease_seconds=20)

    def test_retry_is_bounded_and_delayed(self):
        task = Task("Transient", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        self.queue.claim("worker", lease_seconds=10)
        pending = self.queue.retry(task.task_id, "worker", error="temporary", max_attempts=2, delay_seconds=5)
        self.assertEqual(pending.status, "pending")
        self.assertEqual(pending.error, "temporary")
        self.assertEqual(self.queue.claim("worker-2"), None)
        self.now[0] += 5
        claimed = self.queue.claim("worker-2")
        self.assertEqual(claimed.attempts, 2)
        failed = self.queue.retry(task.task_id, "worker-2", error="still temporary",
                                  max_attempts=2, delay_seconds=5)
        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.attempts, 2)

    def test_only_lease_owner_can_finish(self):
        task = Task("Inspect", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        self.queue.claim("worker-a", lease_seconds=10)
        with self.assertRaises(ValueError):
            self.queue.finish(task.task_id, "worker-b", result={"ok": True})
        done = self.queue.finish(task.task_id, "worker-a", result={"ok": True})
        self.assertEqual(done.status, "succeeded")
        self.assertEqual(done.result_json, '{"ok":true}')

    def test_duplicate_task_and_invalid_lease_are_rejected(self):
        task = Task("Inspect", "analyze_text", {"text": "hello"})
        self.queue.enqueue(task)
        with self.assertRaises(ValueError):
            self.queue.enqueue(task)
        with self.assertRaises(ValueError):
            self.queue.claim("worker", lease_seconds=0)


if __name__ == "__main__":
    unittest.main()
