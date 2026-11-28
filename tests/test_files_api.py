import io
import json
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from neel_core.chat_api import ChatStore, NEELChatAPI, hash_password
from neel_core.files import SecureFileStore
from neel_core.project_memory import ProjectMemoryStore
from neel_core.sandbox import SandboxUnavailable


class FakeProvider:
    def complete(self, messages):
        return "ok"


class FileAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = ChatStore(root / "chat.sqlite3")
        self.files = SecureFileStore(root / "private-files")
        self.projects = ProjectMemoryStore(root / "projects.sqlite3")
        self.app = NEELChatAPI(
            self.store, FakeProvider(), username="owner",
            password_verifier=hash_password("a-long-test-password-2026", salt=b"p"*16),
            public_origin="https://neel.example.test",
            file_store=self.files, project_memory=self.projects,
        )
        self.cookie, self.csrf = self.login()

    def tearDown(self):
        self.temp.cleanup()

    def request(self, method, path, body=b"", content_type="application/json", csrf=None, cookie=None):
        parsed_path = urlsplit(path)
        env = {
            "REQUEST_METHOD": method, "PATH_INFO": parsed_path.path,
            "QUERY_STRING": parsed_path.query,
            "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": content_type,
            "wsgi.input": io.BytesIO(body), "REMOTE_ADDR": "127.0.0.1",
            "HTTP_ORIGIN": "https://neel.example.test",
            "HTTP_COOKIE": cookie if cookie is not None else getattr(self, "cookie", ""),
        }
        if csrf:
            env["HTTP_X_CSRF_TOKEN"] = csrf
        captured = {}
        def start(status, headers):
            captured["status"], captured["headers"] = status, dict(headers)
        raw = b"".join(self.app(env, start))
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            data = raw
        return captured["status"], data, captured["headers"]

    def login(self):
        body = json.dumps({"username":"owner","password":"a-long-test-password-2026"}).encode()
        status, data, headers = self.request("POST", "/api/v1/login", body,
            cookie="", csrf=None)
        self.assertEqual(status, "200 OK")
        return headers["Set-Cookie"].split(";",1)[0], data["csrf_token"]

    def multipart(self, content, filename="foundation.pdf", declared="application/pdf"):
        boundary = "neel-test-boundary"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {declared}\r\n\r\n"
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        return body, f"multipart/form-data; boundary={boundary}"

    def test_upload_is_quarantined_and_owner_can_list_download_delete(self):
        body, ctype = self.multipart(b"%PDF-1.7\nminimal")
        status, uploaded, _ = self.request("POST", "/api/v1/files", body, ctype, self.csrf)
        self.assertEqual(status, "201 Created")
        self.assertEqual(uploaded["status"], "quarantined")
        status, listing, _ = self.request("GET", "/api/v1/files")
        self.assertEqual(status, "200 OK")
        self.assertEqual(listing["files"][0]["id"], uploaded["id"])
        status, content, headers = self.request("GET", "/api/v1/files/" + uploaded["id"])
        self.assertEqual(status, "200 OK")
        self.assertEqual(content, b"%PDF-1.7\nminimal")
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertIn("attachment", headers["Content-Disposition"])
        status, result, _ = self.request("DELETE", "/api/v1/files/" + uploaded["id"], b"{}", csrf=self.csrf)
        self.assertEqual(status, "200 OK")
        self.assertTrue(result["deleted"])

    def test_upload_is_bound_to_an_existing_owner_project(self):
        self.projects.create_project("owner", "foundation-a")
        body, ctype = self.multipart(b"%PDF-1.7\\nminimal")
        status, uploaded, _ = self.request(
            "POST", "/api/v1/files?project_id=foundation-a", body, ctype, self.csrf
        )
        self.assertEqual(status, "201 Created")
        self.assertEqual(uploaded["project_id"], "foundation-a")
        status, listing, _ = self.request("GET", "/api/v1/files?project_id=foundation-a")
        self.assertEqual(status, "200 OK")
        self.assertEqual([item["id"] for item in listing["files"]], [uploaded["id"]])
        status, _, _ = self.request("GET", "/api/v1/files?project_id=another-project")
        self.assertEqual(status, "404 Not Found")

    def test_upload_rejects_project_owned_by_another_user_or_unknown(self):
        self.projects.create_project("different-owner", "private-project")
        body, ctype = self.multipart(b"%PDF-1.7\\nminimal")
        status, data, _ = self.request(
            "POST", "/api/v1/files?project_id=private-project", body, ctype, self.csrf
        )
        self.assertEqual(status, "404 Not Found")
        self.assertEqual(data["error"], "project_not_found")
    def test_pdf_extraction_requires_project_and_persists_page_provenance(self):
        self.projects.create_project("owner", "foundation-a")
        body, ctype = self.multipart(b"%PDF-1.7\\nplaceholder")
        status, uploaded, _ = self.request(
            "POST", "/api/v1/files?project_id=foundation-a", body, ctype, self.csrf
        )
        self.assertEqual(status, "201 Created")
        extracted = {
            "status": "extracted", "page_count": 1, "extracted_pages": 1,
            "character_count": 20, "pages": [{"page": 1, "text": "نقشه فونداسیون F1"}],
            "drawing_type_candidates": [{"type": "foundation", "matched_terms": ["فونداسیون"]}],
            "ocr_performed": False, "engineering_review_required": True,
        }
        with patch("neel_core.chat_api.extract_pdf_sandboxed", return_value=extracted):
            status, data, _ = self.request(
                "POST", "/api/v1/files/" + uploaded["id"] + "/extract", csrf=self.csrf
            )
        self.assertEqual(status, "200 OK")
        self.assertEqual(data["extraction"]["pages"][0]["page"], 1)
        self.assertTrue(data["extraction"]["engineering_review_required"])
        self.assertEqual(data["memory_record"]["source_type"], "document_extracted")
        self.assertEqual(data["memory_record"]["source_ref"], "file:" + uploaded["id"])

    def test_pdf_extraction_fails_closed_when_bubblewrap_is_unavailable(self):
        self.projects.create_project("owner", "foundation-a")
        body, ctype = self.multipart(b"%PDF-1.7\\nplaceholder")
        status, uploaded, _ = self.request(
            "POST", "/api/v1/files?project_id=foundation-a", body, ctype, self.csrf
        )
        self.assertEqual(status, "201 Created")
        with patch("neel_core.chat_api.extract_pdf_sandboxed", side_effect=SandboxUnavailable("bwrap unavailable")):
            status, data, _ = self.request(
                "POST", "/api/v1/files/" + uploaded["id"] + "/extract", csrf=self.csrf
            )
        self.assertEqual(status, "503 Service Unavailable")
        self.assertEqual(data["error"], "isolated_document_worker_unavailable")

    def test_pdf_extraction_rejects_non_pdf_and_missing_project_link(self):
        self.files.save("owner", "photo.png", b"\\x89PNG\\r\\n\\x1a\\nimage", now=100)
        file_id = self.files.list_for_owner("owner")[0]["id"]
        status, data, _ = self.request(
            "POST", "/api/v1/files/" + file_id + "/extract", csrf=self.csrf
        )
        self.assertEqual(status, "415 Unsupported Media Type")
        self.assertEqual(data["error"], "pdf_required")

    def test_upload_requires_csrf(self):
        body, ctype = self.multipart(b"%PDF-1.7\nminimal")
        status, data, _ = self.request("POST", "/api/v1/files", body, ctype)
        self.assertEqual(status, "403 Forbidden")

    def test_upload_rejects_mime_spoofing(self):
        body, ctype = self.multipart(b"<html>not a PDF</html>")
        status, data, _ = self.request("POST", "/api/v1/files", body, ctype, self.csrf)
        self.assertEqual(status, "400 Bad Request")
        self.assertEqual(data["error"], "invalid_upload")

    def test_concurrent_upload_claims_cannot_exceed_owner_limit(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            outcomes = list(pool.map(
                lambda _: self.store.claim_file_upload_attempt("owner-key"),
                range(20),
            ))
        self.assertEqual(sum(outcomes), 5)

    def test_upload_rejects_malformed_multipart_header(self):
        body, _ = self.multipart(b"%PDF-1.7\\nminimal")
        status, _, _ = self.request(
            "POST", "/api/v1/files", body,
            "multipart/form-data; boundary=bad\\r\\nX-Injected: yes",
            self.csrf,
        )
        self.assertEqual(status, "400 Bad Request")

    def test_upload_attempts_are_rate_limited_per_owner(self):
        for _ in range(5):
            body, ctype = self.multipart(b"<not a valid file>")
            status, _, _ = self.request("POST", "/api/v1/files", body, ctype, self.csrf)
            self.assertEqual(status, "400 Bad Request")
        body, ctype = self.multipart(b"%PDF-1.7\\nminimal")
        status, data, _ = self.request("POST", "/api/v1/files", body, ctype, self.csrf)
        self.assertEqual(status, "429 Too Many Requests")

    def test_download_is_not_public(self):
        body, ctype = self.multipart(b"%PDF-1.7\nminimal")
        _, uploaded, _ = self.request("POST", "/api/v1/files", body, ctype, self.csrf)
        status, _, _ = self.request("GET", "/api/v1/files/" + uploaded["id"], cookie="")
        self.assertEqual(status, "401 Unauthorized")


if __name__ == "__main__":
    unittest.main()
