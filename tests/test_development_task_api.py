import io,json,tempfile,unittest
from pathlib import Path
from neel_core.development_store import DevelopmentTaskStore
from neel_core.development_task_api import NEELDevelopmentTaskAPI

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
    def test_csrf_and_client_owner_spoofing_rejected(self):
        p={"task_id":"dev-api-0005","request":"No spoof"}
        self.assertEqual(self.req("POST","/api/v1/development/tasks",p,csrf=False)[0],"403 Forbidden")
        p["owner_id"]="admin"
        self.assertEqual(self.req("POST","/api/v1/development/tasks",p)[0],"400 Bad Request")

if __name__=="__main__": unittest.main()
