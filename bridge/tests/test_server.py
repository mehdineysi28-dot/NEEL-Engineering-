import hashlib
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

from server import (
    BridgeServer,
    BridgeStore,
    Handler,
    parse_task_document,
    sign_request,
    verify_signature,
)


class BridgeSecurityTests(unittest.TestCase):
    def setUp(self):
        self.secret = "test-secret-never-use-in-production"
        self.body = b'{"task_type":"system.status","payload":{}}'
        self.ts = "1800000000"
        self.nonce = "nonce-001"
        self.path = "/v1/tasks"
        self.sig = sign_request(self.secret, "POST", self.path, self.ts, self.nonce, self.body)

    def test_valid_signature(self):
        self.assertTrue(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body, self.sig, now=1800000000))

    def test_body_tampering_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body + b"x", self.sig, now=1800000000))

    def test_path_and_query_tampering_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", "/v1/tasks?x=1", self.ts, self.nonce, self.body, self.sig, now=1800000000))

    def test_expired_timestamp_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body, self.sig, now=1800001000))

    def test_invalid_signature_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body, "0" * 64, now=1800000000))

    def test_nonce_is_one_time_and_persistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "bridge.db"
            first = BridgeStore(db_path)
            self.assertTrue(first.consume_nonce("n-1", now=1800000000))
            second = BridgeStore(db_path)
            self.assertFalse(second.consume_nonce("n-1", now=1800000001))

    def test_idempotent_enqueue_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeStore(Path(tmp) / "bridge.db")
            digest = hashlib.sha256(self.body).hexdigest()
            state1, first = store.enqueue("system.status", {}, "idem-1", digest)
            state2, second = store.enqueue("system.status", {}, "idem-1", digest)
            state3, _ = store.enqueue("system.status", {"changed": True}, "idem-1", "different")
            self.assertEqual(state1, "created")
            self.assertEqual(state2, "replay")
            self.assertEqual(first, second)
            self.assertEqual(state3, "conflict")

    def test_strict_json_rejects_duplicate_keys(self):
        with self.assertRaises(ValueError):
            parse_task_document(b'{"task_type":"system.status","task_type":"development.request","payload":{}}')

    def test_strict_json_rejects_nan_and_infinity(self):
        for value in (b'NaN', b'Infinity', b'-Infinity'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_task_document(b'{"task_type":"system.status","payload":{"v":' + value + b'}}')

    def test_schema_rejects_wrong_types_and_extra_keys(self):
        invalid = [
            b'[]',
            b'{"task_type":[],"payload":{}}',
            b'{"task_type":"system.status","payload":[]}',
            b'{"task_type":"system.status","payload":{},"extra":1}',
        ]
        for body in invalid:
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_task_document(body)

    def test_schema_accepts_supported_task(self):
        task_type, payload = parse_task_document(self.body)
        self.assertEqual(task_type, "system.status")
        self.assertEqual(payload, {})


class BridgeHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_secret = os.environ.get("NEEL_BRIDGE_SECRET")
        os.environ["NEEL_BRIDGE_SECRET"] = "integration-test-secret"
        self.store = BridgeStore(Path(self.tmp.name) / "bridge.sqlite3")
        self.server = BridgeServer(("127.0.0.1", 0), Handler, self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        if self.old_secret is None:
            os.environ.pop("NEEL_BRIDGE_SECRET", None)
        else:
            os.environ["NEEL_BRIDGE_SECRET"] = self.old_secret
        self.tmp.cleanup()

    def request(self, body, nonce=None, idem=None, signature_override=None):
        nonce = nonce or str(uuid.uuid4())
        idem = idem or str(uuid.uuid4())
        timestamp = str(int(time.time()))
        signature = sign_request(os.environ["NEEL_BRIDGE_SECRET"], "POST", "/v1/tasks", timestamp, nonce, body)
        if signature_override is not None:
            signature = signature_override
        headers = {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            "X-NEEL-Timestamp": timestamp,
            "X-NEEL-Nonce": nonce,
            "X-NEEL-Signature": signature,
            "Idempotency-Key": idem,
            "Connection": "close",
        }
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request("POST", "/v1/tasks", body=body, headers=headers)
        response = conn.getresponse()
        result = response.status, response.read()
        conn.close()
        return result

    def test_health_endpoint(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request("GET", "/health")
        response = conn.getresponse()
        data = json.loads(response.read())
        conn.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(data["status"], "ok")

    def test_authenticated_task_is_queued(self):
        status, raw = self.request(b'{"task_type":"system.status","payload":{}}')
        self.assertEqual(status, 202)
        self.assertEqual(json.loads(raw)["state"], "queued")

    def test_replayed_nonce_is_rejected(self):
        nonce = "replay-" + str(uuid.uuid4())
        status1, _ = self.request(self_payload := b'{"task_type":"system.status","payload":{}}', nonce=nonce)
        status2, raw2 = self.request(self_payload, nonce=nonce)
        self.assertEqual(status1, 202)
        self.assertEqual(status2, 409)
        self.assertEqual(json.loads(raw2)["error"], "replayed_nonce")

    def test_same_idempotency_key_same_body_replays_result(self):
        body = b'{"task_type":"system.status","payload":{}}'
        idem = "idem-" + str(uuid.uuid4())
        status1, raw1 = self.request(body, idem=idem)
        status2, raw2 = self.request(body, idem=idem)
        self.assertEqual(status1, 202)
        self.assertEqual(status2, 200)
        self.assertEqual(json.loads(raw1)["task_id"], json.loads(raw2)["task_id"])

    def test_idempotency_key_with_different_body_conflicts(self):
        idem = "idem-" + str(uuid.uuid4())
        self.assertEqual(self.request(b'{"task_type":"system.status","payload":{}}', idem=idem)[0], 202)
        status, raw = self.request(b'{"task_type":"system.status","payload":{"x":1}}', idem=idem)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)["error"], "idempotency_key_payload_mismatch")

    def test_bad_signature_rejected(self):
        status, raw = self.request(b'{"task_type":"system.status","payload":{}}', signature_override="0" * 64)
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(raw)["error"], "unauthorized")

    def test_duplicate_json_keys_rejected_by_http(self):
        body = b'{"task_type":"system.status","task_type":"development.request","payload":{}}'
        status, raw = self.request(body)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw)["error"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
