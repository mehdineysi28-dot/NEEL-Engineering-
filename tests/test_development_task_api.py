import io,json,tempfile,unittest
from pathlib import Path
from neel_core.development_store import DevelopmentTaskStore
from neel_core.development_core import ArtifactKind, DevelopmentArtifact, DevelopmentStage
from neel_core.development_task_api import NEELDevelopmentTaskAPI
from neel_core.development_agent import DevelopmentMissionManager
from neel_core.worker_queue import QueueStore, PersistentTaskQueue

class SessionStore:
    def session(self,token): return {"token":token} if token=="ok" else None
class Chat:
    public_origin="https://neel.test"; username="owner-a"; store=SessionStore()
    @staticmethod
    def _cookie(e): return "ok" if e.get("HTTP_COOKIE")=="session=ok" else ""
    @staticmethod
    def _csrf_matches(s,v): return v=="csrf"
    @staticmethod
    def _json_body(e): return json.loads(e["wsgi.input"].read(int(e.get("CONTENT_LENGTH") or 0)))
    @staticmethod
    def _respond(start,status,data):
        raw=json.dumps(data).encode(); start(status,[("Content-Type","application/json"),("Content-Length",str(len(raw)))]); return [raw]

class DevelopmentTaskAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.api=NEELDevelopmentTaskAPI(Chat(),DevelopmentTaskStore(Path(self.tmp.name)/"db.sqlite"))
    def tearDown(self): self.tmp.cleanup()
    def req(self,method,path,body=None,owner="owner-a",extra=None,csrf=True):
        raw=json.dumps(body or {}).encode()
        env={"REQUEST_METHOD":method,"PATH_INFO":path,"QUERY_STRING":"","CONTENT_LENGTH":str(len(raw)),
             "wsgi.input":io.BytesIO(raw),"HTTP_COOKIE":"session=ok","HTTP_ORIGIN":"https://neel.test",
             "HTTP_X_CSRF_TOKEN":"csrf" if csrf else "bad"}
        env.update(extra or {}); old=Chat.username; Chat.username=owner; out={}
        try: result=b"".join(self.api(env,lambda s,h:out.update(status=s)))
        finally: Chat.username=old
        return out["status"],json.loads(result)
    def test_create_read_and_owner_isolation(self):
        s,b=self.req("POST","/api/v1/development/tasks",{"task_id":"dev-api-0001","request":"Inspect safely"})
        self.assertEqual(s,"201 Created"); self.assertEqual(b["task"]["stage"],"planned")
        self.assertFalse(b["capabilities"]["git_write"])
        self.assertEqual(self.req("GET","/api/v1/development/tasks/dev-api-0001")[0],"200 OK")
        self.assertEqual(self.req("GET","/api/v1/development/tasks/dev-api-0001",owner="owner-b")[0],"404 Not Found")
    def test_idempotent_create_and_conflict(self):
        p={"task_id":"dev-api-0002","request":"Inspect"}
        a=self.req("POST","/api/v1/development/tasks",p,extra={"HTTP_IDEMPOTENCY_KEY":"key-0002"})
        b=self.req("POST","/api/v1/development/tasks",p,extra={"HTTP_IDEMPOTENCY_KEY":"key-0002"})
        self.assertEqual(a[1]["task"],b[1]["task"])
        c=self.req("POST","/api/v1/development/tasks",{"task_id":"dev-api-0003","request":"Other"},
                   extra={"HTTP_IDEMPOTENCY_KEY":"key-0002"})
        self.assertEqual(c[0],"409 Conflict")
    def test_events_are_owner_scoped(self):
        self.req("POST","/api/v1/development/tasks",{"task_id":"dev-api-0004","request":"Audit"})
        s,b=self.req("GET","/api/v1/development/tasks/dev-api-0004/events")
        self.assertEqual(s,"200 OK"); self.assertEqual(b["events"][0]["event"],"task_created")
        self.assertEqual(self.req("GET","/api/v1/development/tasks/dev-api-0004/events",owner="owner-b")[0],"404 Not Found")
    def test_mission_api_enqueues_on_shared_worker_queue_and_supports_status_cancel(self):
        queue = PersistentTaskQueue(QueueStore(Path(self.tmp.name) / "worker.sqlite3"))
        manager = DevelopmentMissionManager(queue, clock=lambda: 1000)
        self.api = NEELDevelopmentTaskAPI(
            Chat(), DevelopmentTaskStore(Path(self.tmp.name) / "integrated.sqlite3"), manager
        )
        status, created = self.req(
            "POST", "/api/v1/development/tasks",
            {"task_id": "dev-queue-0001", "request": "Inspect repository safely"},
        )
        self.assertEqual(status, "202 Accepted")
        self.assertEqual(created["worker"]["state"], "queued")
        self.assertFalse(created["capabilities"]["patch_apply"])
        status, fetched = self.req("GET", "/api/v1/development/tasks/dev-queue-0001")
        self.assertEqual(status, "200 OK")
        self.assertEqual(fetched["worker"]["state"], "queued")
        status, cancelled = self.req("POST", "/api/v1/development/tasks/dev-queue-0001/cancel")
        self.assertEqual(status, "200 OK")
        self.assertEqual(cancelled["worker"]["state"], "cancelled")
        self.assertEqual(cancelled["task"]["revision"], 2)
        self.assertEqual(cancelled["task"]["stage"], "planned")
        status, events = self.req("GET", "/api/v1/development/tasks/dev-queue-0001/events")
        self.assertEqual(status, "200 OK")
        self.assertEqual(events["events"][-1]["event"], "worker_queue_cancelled")
        self.assertEqual(events["events"][-1]["revision"], 2)
        # Replaying the audit reconciliation is safe and does not append duplicates.
        _, replay_revision = self.api.store.record_queue_cancellation(
            "dev-queue-0001", "owner-a"
        )
        self.assertEqual(replay_revision, 2)
        status, replayed_events = self.req(
            "GET", "/api/v1/development/tasks/dev-queue-0001/events"
        )
        self.assertEqual(
            [e["event"] for e in replayed_events["events"]].count("worker_queue_cancelled"), 1
        )
        self.assertIsNone(manager.get("dev-queue-0001", owner_id="owner-b"))

    def test_mission_api_owner_list_is_scoped(self):
        queue = PersistentTaskQueue(QueueStore(Path(self.tmp.name) / "list-worker.sqlite3"))
        manager = DevelopmentMissionManager(queue, clock=lambda: 1000)
        self.api = NEELDevelopmentTaskAPI(
            Chat(), DevelopmentTaskStore(Path(self.tmp.name) / "list.sqlite3"), manager
        )
        self.req("POST", "/api/v1/development/tasks",
                 {"task_id": "dev-list-0001", "request": "List me"})
        status, result = self.req("GET", "/api/v1/development/tasks")
        self.assertEqual(status, "200 OK")
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["worker"]["state"], "queued")

    def test_owner_decision_endpoint_records_approval_without_execution_capabilities(self):
        store = DevelopmentTaskStore(Path(self.tmp.name) / "decision.sqlite3")
        self.api = NEELDevelopmentTaskAPI(Chat(), store)
        self.req("POST", "/api/v1/development/tasks",
                 {"task_id": "dev-decision-0001", "request": "Prepare a reviewable patch"})
        task, revision = store.get("dev-decision-0001", "owner-a")
        evidence = (
            (DevelopmentStage.INSPECTED, ArtifactKind.INSPECTION_REPORT, "inspection.json"),
            (DevelopmentStage.PATCHED, ArtifactKind.PATCH, "proposal.patch"),
            (DevelopmentStage.TESTED, ArtifactKind.TEST_REPORT, "tests.json"),
            (DevelopmentStage.DIFF_READY, ArtifactKind.DIFF, "proposal.diff"),
        )
        for stage, kind, path in evidence:
            task, revision = store.advance(
                task.task_id, task.owner_id, revision, stage,
                DevelopmentArtifact(kind, path, "a" * 64, 10),
            )
        task, revision = store.request_owner_decision(task.task_id, task.owner_id, revision)
        self.assertEqual(task.stage, DevelopmentStage.AWAITING_OWNER)
        status, response = self.req(
            "POST", "/api/v1/development/tasks/dev-decision-0001/decision",
            {"approved": True, "note": "Reviewed", "expected_revision": revision},
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(response["task"]["stage"], "approved")
        self.assertEqual(response["task"]["revision"], revision + 1)
        self.assertFalse(response["capabilities"]["patch_apply"])
        self.assertFalse(response["capabilities"]["git_write"])
        self.assertEqual(store.events("dev-decision-0001", "owner-a")[-1]["event"],
                         "owner_decision_recorded")

    def test_owner_decision_rejects_stale_revision_and_other_owner(self):
        store = DevelopmentTaskStore(Path(self.tmp.name) / "decision-scope.sqlite3")
        self.api = NEELDevelopmentTaskAPI(Chat(), store)
        self.req("POST", "/api/v1/development/tasks",
                 {"task_id": "dev-decision-0002", "request": "Wait for owner"})
        task, revision = store.get("dev-decision-0002", "owner-a")
        evidence = (
            (DevelopmentStage.INSPECTED, ArtifactKind.INSPECTION_REPORT, "inspection.json"),
            (DevelopmentStage.PATCHED, ArtifactKind.PATCH, "proposal.patch"),
            (DevelopmentStage.TESTED, ArtifactKind.TEST_REPORT, "tests.json"),
            (DevelopmentStage.DIFF_READY, ArtifactKind.DIFF, "proposal.diff"),
        )
        for stage, kind, path in evidence:
            task, revision = store.advance(
                task.task_id, task.owner_id, revision, stage,
                DevelopmentArtifact(kind, path, "c" * 64, 10),
            )
        task, revision = store.request_owner_decision(task.task_id, task.owner_id, revision)
        payload = {"approved": False, "expected_revision": revision}
        self.assertEqual(self.req(
            "POST", "/api/v1/development/tasks/dev-decision-0002/decision",
            payload, owner="owner-b"
        )[0], "404 Not Found")
        self.assertEqual(self.req(
            "POST", "/api/v1/development/tasks/dev-decision-0002/decision",
            {**payload, "expected_revision": revision - 1}
        )[0], "409 Conflict")
        self.assertEqual(store.get("dev-decision-0002", "owner-a")[0].stage,
                         DevelopmentStage.AWAITING_OWNER)

    def test_csrf_and_client_owner_spoofing_rejected(self):
        p={"task_id":"dev-api-0005","request":"No spoof"}
        self.assertEqual(self.req("POST","/api/v1/development/tasks",p,csrf=False)[0],"403 Forbidden")
        p["owner_id"]="admin"
        self.assertEqual(self.req("POST","/api/v1/development/tasks",p)[0],"400 Bad Request")

if __name__=="__main__": unittest.main()
