import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from neel_core.chat_api import ChatStore, NEELChatAPI, hash_password
from neel_core.project_memory import ProjectMemoryStore
from neel_core.providers import ChatMessage


class FakeProvider:
    def __init__(self):
        self.calls = []
    def complete(self, messages):
        self.calls.append(messages)
        return "سلام، پاسخ آزمایشی نیل"


class ChatAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = 1_800_000_000
        self.store = ChatStore(Path(self.tmp.name) / "chat.sqlite3", clock=lambda: self.now)
        self.provider = FakeProvider()
        self.memory = ProjectMemoryStore(Path(self.tmp.name) / "memory.sqlite3", clock=lambda: self.now)
        self.password = "a-very-long-owner-password-2026"
        self.app = NEELChatAPI(
            self.store, self.provider, username="owner",
            password_verifier=hash_password(self.password, salt=b"s"*16),
            public_origin="https://neel.example.test",
            clock=lambda: self.now, project_memory=self.memory,
        )
        self.csrf = ""
        self.cookie = ""
        self.cookie_header = ""
        self.login()

    def tearDown(self):
        self.tmp.cleanup()

    def request(self, method, path, body=None, cookie=None, csrf=None, origin="https://neel.example.test", ip="127.0.0.1", content_type="application/json"):
        raw = b"" if body is None else json.dumps(body).encode()
        env = {
            "REQUEST_METHOD": method, "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
            "REMOTE_ADDR": ip, "HTTP_ORIGIN": origin,
            "HTTP_COOKIE": cookie or self.cookie,
            "CONTENT_TYPE": content_type,
        }
        if csrf is not None:
            env["HTTP_X_CSRF_TOKEN"] = csrf
        captured = {}
        def start(status, headers):
            captured["status"], captured["headers"] = status, dict(headers)
        result = b"".join(self.app(env, start))
        data = json.loads(result)
        return captured["status"], data, captured["headers"]

    def login(self):
        status, data, headers = self.request(
            "POST", "/api/v1/login",
            {"username": "owner", "password": self.password}, cookie="",
        )
        self.assertEqual(status, "200 OK")
        self.csrf = data["csrf_token"]
        self.cookie_header = headers["Set-Cookie"]
        self.cookie = self.cookie_header.split(";", 1)[0]

    def test_chat_store_secures_database_parent_directory(self):
        private_dir = Path(self.tmp.name) / "loose-state"
        private_dir.mkdir()
        private_dir.chmod(0o755)
        store = ChatStore(private_dir / "chat.sqlite3")
        self.assertEqual(private_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual(store.path.stat().st_mode & 0o777, 0o600)

    def test_login_sets_secure_httponly_cookie(self):
        status, data, headers = self.request("GET", "/api/v1/session")
        self.assertEqual(status, "200 OK")
        self.assertIn("Secure", self._cookie_header())
        self.assertIn("HttpOnly", self._cookie_header())

    def _cookie_header(self):
        return self.cookie_header

    def test_rejects_cross_origin_login(self):
        status, _, _ = self.request("POST", "/api/v1/login",
            {"username":"owner","password":self.password}, cookie="", origin="https://evil.test")
        self.assertEqual(status, "403 Forbidden")

    def test_chat_requires_csrf(self):
        status, _, _ = self.request("POST", "/api/v1/chat", {"message":"سلام"})
        self.assertEqual(status, "403 Forbidden")

    def test_chat_round_trip_persists_conversation(self):
        status, data, _ = self.request("POST", "/api/v1/chat", {"message":"سلام"}, csrf=self.csrf)
        self.assertEqual(status, "200 OK")
        self.assertEqual(data["reply"], "سلام، پاسخ آزمایشی نیل")
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(self.provider.calls[0][-1], ChatMessage("user", "سلام"))
        history = self.store.conversation_messages(data["conversation_id"], "owner")
        self.assertEqual([m.role for m in history], ["user", "assistant"])

    def test_legacy_conversation_database_migrates_without_losing_rows(self):
        import sqlite3
        legacy_path = Path(self.tmp.name) / "legacy.sqlite3"
        with sqlite3.connect(legacy_path) as db:
            db.execute("""
                CREATE TABLE conversations(
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
                )
            """)
            db.execute(
                "INSERT INTO conversations VALUES(?,?,?,?)",
                ("a" * 32, "owner", self.now, self.now),
            )
        migrated = ChatStore(legacy_path, clock=lambda: self.now)
        with migrated.connect() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(conversations)")}
            row = db.execute("SELECT id, project_id FROM conversations WHERE id=?", ("a" * 32,)).fetchone()
        self.assertIn("project_id", columns)
        self.assertEqual(row["id"], "a" * 32)
        self.assertIsNone(row["project_id"])

    def test_chat_includes_only_confirmed_memory_from_selected_project(self):
        self.memory.create_project("owner", "house-chat")
        self.memory.add_record(
            "owner", "house-chat", kind="project_fact", key="building.floors",
            value=4, source_type="user_confirmed", unit="floor",
        )
        self.memory.add_record(
            "owner", "house-chat", kind="assumption", key="beam.size",
            value="unknown", source_type="model_inferred",
        )
        status, data, _ = self.request(
            "POST", "/api/v1/chat",
            {"message": "مشخصات پروژه چیست؟", "project_id": "house-chat"},
            csrf=self.csrf,
        )
        self.assertEqual(status, "200 OK")
        system_text = self.provider.calls[-1][0].content
        self.assertIn("building.floors", system_text)
        self.assertIn("4", system_text)
        self.assertNotIn("beam.size", system_text)

    def test_conversation_cannot_switch_or_drop_project_scope(self):
        self.memory.create_project("owner", "house-bound")
        status, data, _ = self.request(
            "POST", "/api/v1/chat",
            {"message": "شروع پروژه", "project_id": "house-bound"},
            csrf=self.csrf,
        )
        self.assertEqual(status, "200 OK")
        conversation_id = data["conversation_id"]
        status, _, _ = self.request(
            "POST", "/api/v1/chat",
            {"message": "ادامه گفتگو", "conversation_id": conversation_id},
            csrf=self.csrf,
        )
        self.assertEqual(status, "404 Not Found")
        status, _, _ = self.request(
            "POST", "/api/v1/chat",
            {"message": "تغییر پروژه", "conversation_id": conversation_id, "project_id": "another"},
            csrf=self.csrf,
        )
        self.assertEqual(status, "404 Not Found")

    def test_unknown_project_is_rejected_before_conversation_creation(self):
        with self.store.connect() as db:
            before = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        status, _, _ = self.request(
            "POST", "/api/v1/chat",
            {"message": "سلام", "project_id": "does-not-exist"},
            csrf=self.csrf,
        )
        self.assertEqual(status, "404 Not Found")
        with self.store.connect() as db:
            after = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        self.assertEqual(before, after)

    def test_concurrent_chat_claims_cannot_exceed_owner_limit(self):
        with ThreadPoolExecutor(max_workers=16) as pool:
            outcomes = list(pool.map(
                lambda _: self.store.claim_chat_attempt("owner-key"),
                range(60),
            ))
        self.assertEqual(sum(outcomes), 20)

    def test_conversation_is_owner_scoped(self):
        with self.assertRaises(PermissionError):
            self.store.conversation_messages("a"*32, "someone-else")

    def test_previous_csrf_token_survives_concurrent_session_refresh(self):
        old_token = self.csrf
        status, data, _ = self.request("GET", "/api/v1/session")
        self.assertEqual(status, "200 OK")
        self.assertNotEqual(data["csrf_token"], old_token)
        status, _, _ = self.request(
            "POST", "/api/v1/chat", {"message": "old tab"},
            csrf=old_token,
        )
        self.assertEqual(status, "200 OK")

    def test_previous_csrf_token_expires_after_overlap_window(self):
        old_token = self.csrf
        status, _, _ = self.request("GET", "/api/v1/session")
        self.assertEqual(status, "200 OK")
        self.now += 61
        status, data, _ = self.request(
            "POST", "/api/v1/chat", {"message": "expired token"},
            csrf=old_token,
        )
        self.assertEqual(status, "403 Forbidden")
        self.assertEqual(data["error"], "csrf_rejected")

    def test_logout_revokes_session(self):
        status, _, _ = self.request("POST", "/api/v1/logout", {}, csrf=self.csrf)
        self.assertEqual(status, "200 OK")
        status, _, _ = self.request("POST", "/api/v1/chat", {"message":"again"}, csrf=self.csrf)
        self.assertEqual(status, "401 Unauthorized")

    def test_login_rate_limit_is_atomic_under_concurrency(self):
        with ThreadPoolExecutor(max_workers=20) as pool:
            outcomes = list(pool.map(
                lambda _: self.store.record_login_attempt(self.store.digest("10.0.0.55")),
                range(40),
            ))
        self.assertEqual(sum(outcomes), 5)

    def test_rejects_non_json_content_type_on_login(self):
        status, _, _ = self.request(
            "POST", "/api/v1/login",
            {"username": "owner", "password": self.password},
            cookie="", content_type="text/plain",
        )
        self.assertEqual(status, "400 Bad Request")

    def test_login_rate_limit(self):
        for i in range(5):
            status, _, _ = self.request("POST", "/api/v1/login",
                {"username":"wrong","password":"wrong"}, cookie="", ip="10.0.0.2")
            self.assertEqual(status, "401 Unauthorized")
        status, _, _ = self.request("POST", "/api/v1/login",
            {"username":"owner","password":self.password}, cookie="", ip="10.0.0.2")
        self.assertEqual(status, "429 Too Many Requests")

    def test_rejects_oversized_message(self):
        status, _, _ = self.request("POST", "/api/v1/chat",
            {"message":"x"*8001}, csrf=self.csrf)
        self.assertEqual(status, "400 Bad Request")

    def test_provider_error_is_sanitized(self):
        class Broken:
            def complete(self, messages):
                from neel_core.providers import ProviderRequestError
                raise ProviderRequestError("secret detail")
        self.app.provider = Broken()
        status, data, _ = self.request("POST", "/api/v1/chat",
            {"message":"hello"}, csrf=self.csrf)
        self.assertEqual(status, "502 Bad Gateway")
        self.assertEqual(data["error"], "model_provider_unavailable")

    def test_oversized_password_is_rejected_without_hashing(self):
        from neel_core.chat_api import _verify_password
        self.assertFalse(_verify_password("x" * 1025, "invalid"))
        with self.assertRaises(ValueError):
            hash_password("x" * 1025)

    def test_invalid_password_hash_is_rejected(self):
        with self.assertRaises(Exception):
            NEELChatAPI(self.store, self.provider, username="owner",
                password_verifier="invalid", public_origin="https://neel.example.test")


    def test_owner_can_create_and_list_projects(self):
        status, data, _ = self.request("POST", "/api/v1/projects",
            {"project_id": "house-001"}, csrf=self.csrf)
        self.assertEqual(status, "201 Created")
        self.assertEqual(data["project"]["project_id"], "house-001")
        status, data, _ = self.request("GET", "/api/v1/projects")
        self.assertEqual(status, "200 OK")
        self.assertEqual([p["project_id"] for p in data["projects"]], ["house-001"])

    def test_project_metadata_sync_create_list_and_update(self):
        status, created, _ = self.request(
            "POST", "/api/v1/projects",
            {
                "project_id": "a" * 32,
                "name": "ساختمان مسکونی",
                "kind": "residential",
                "description": "سه طبقه",
                "status": "active",
            },
            csrf=self.csrf,
        )
        self.assertEqual(status, "201 Created")
        self.assertEqual(created["project"]["name"], "ساختمان مسکونی")
        self.assertEqual(created["project"]["description"], "سه طبقه")

        status, listing, _ = self.request("GET", "/api/v1/projects")
        self.assertEqual(status, "200 OK")
        self.assertEqual(listing["projects"][0]["kind"], "residential")

        status, updated, _ = self.request(
            "PUT", "/api/v1/projects/" + "a" * 32,
            {
                "name": "ساختمان اداری",
                "kind": "commercial",
                "description": "چهار طبقه",
                "status": "archived",
            },
            csrf=self.csrf,
        )
        self.assertEqual(status, "200 OK")
        self.assertEqual(updated["project"]["name"], "ساختمان اداری")
        self.assertEqual(updated["project"]["status"], "archived")

        status, listing, _ = self.request("GET", "/api/v1/projects")
        self.assertEqual(listing["projects"][0]["description"], "چهار طبقه")

    def test_project_metadata_update_requires_csrf_and_owner_scope(self):
        self.memory.create_project("owner", "owned-project")
        metadata = {
            "name": "پروژه من", "kind": "other",
            "description": "", "status": "active",
        }
        status, _, _ = self.request("PUT", "/api/v1/projects/owned-project", metadata)
        self.assertEqual(status, "403 Forbidden")
        status, data, _ = self.request(
            "PUT", "/api/v1/projects/not-owned",
            metadata, csrf=self.csrf,
        )
        self.assertEqual(status, "404 Not Found")
        self.assertEqual(data["error"], "project_not_found")

    def test_project_metadata_rejects_invalid_kind(self):
        status, data, _ = self.request(
            "POST", "/api/v1/projects",
            {
                "project_id": "b" * 32, "name": "پروژه",
                "kind": "unknown", "description": "", "status": "active",
            },
            csrf=self.csrf,
        )
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(data["error"], "invalid_project_request")

    def test_project_memory_write_and_read_are_owner_scoped(self):
        self.memory.create_project("owner", "house-002")
        status, data, _ = self.request("POST", "/api/v1/projects/house-002/memory", {
            "kind": "project_fact", "key": "building.floors", "value": 4,
            "source_type": "user_confirmed", "unit": "floor",
        }, csrf=self.csrf)
        self.assertEqual(status, "201 Created")
        self.assertEqual(data["memory"]["status"], "confirmed")
        status, data, _ = self.request("GET", "/api/v1/projects/house-002/memory")
        self.assertEqual(status, "200 OK")
        self.assertEqual(data["memory"][0]["value"], 4)

    def test_project_memory_requires_csrf_for_writes_and_delete(self):
        self.memory.create_project("owner", "house-003")
        status, _, _ = self.request("POST", "/api/v1/projects/house-003/memory", {
            "kind": "project_fact", "key": "floors", "value": 3,
            "source_type": "user_confirmed",
        })
        self.assertEqual(status, "403 Forbidden")
        status, _, _ = self.request("DELETE", "/api/v1/projects/house-003/memory")
        self.assertEqual(status, "403 Forbidden")

    def test_project_memory_does_not_allow_model_inference_to_be_confirmed(self):
        self.memory.create_project("owner", "house-004")
        status, data, _ = self.request("POST", "/api/v1/projects/house-004/memory", {
            "kind": "assumption", "key": "beam.size", "value": "unknown",
            "source_type": "model_inferred", "status": "confirmed",
        }, csrf=self.csrf)
        self.assertEqual(status, "400 Bad Request")

    def test_project_delete_requires_csrf_and_removes_owned_project(self):
        self.memory.create_project("owner", "house-005")
        status, data, _ = self.request("DELETE", "/api/v1/projects/house-005/memory", csrf=self.csrf)
        self.assertEqual(status, "200 OK")
        self.assertTrue(data["deleted"])
        status, _, _ = self.request("GET", "/api/v1/projects/house-005/memory")
        self.assertEqual(status, "404 Not Found")

    def test_unknown_project_is_not_disclosed(self):
        status, _, _ = self.request("GET", "/api/v1/projects/unknown/memory")
        self.assertEqual(status, "404 Not Found")


if __name__ == "__main__":
    unittest.main()
