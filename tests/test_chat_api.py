import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from neel_core.chat_api import ChatStore, NEELChatAPI, hash_password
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
        self.password = "a-very-long-owner-password-2026"
        self.app = NEELChatAPI(
            self.store, self.provider, username="owner",
            password_verifier=hash_password(self.password, salt=b"s"*16),
            public_origin="https://neel.example.test",
            clock=lambda: self.now,
        )
        self.csrf = ""
        self.cookie = ""
        self.cookie_header = ""
        self.login()

    def tearDown(self):
        self.tmp.cleanup()

    def request(self, method, path, body=None, cookie=None, csrf=None, origin="https://neel.example.test", ip="127.0.0.1"):
        raw = b"" if body is None else json.dumps(body).encode()
        env = {
            "REQUEST_METHOD": method, "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
            "REMOTE_ADDR": ip, "HTTP_ORIGIN": origin,
            "HTTP_COOKIE": cookie or self.cookie,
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

    def test_logout_revokes_session(self):
        status, _, _ = self.request("POST", "/api/v1/logout", {}, csrf=self.csrf)
        self.assertEqual(status, "200 OK")
        status, _, _ = self.request("POST", "/api/v1/chat", {"message":"again"}, csrf=self.csrf)
        self.assertEqual(status, "401 Unauthorized")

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


if __name__ == "__main__":
    unittest.main()
