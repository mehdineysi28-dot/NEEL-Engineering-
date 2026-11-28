import hashlib
import tempfile
import unittest
from pathlib import Path

from server import BridgeStore, sign_request, verify_signature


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

    def test_path_tampering_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", "/other", self.ts, self.nonce, self.body, self.sig, now=1800000000))

    def test_expired_timestamp_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body, self.sig, now=1800001000))

    def test_invalid_signature_rejected(self):
        self.assertFalse(verify_signature(self.secret, "POST", self.path, self.ts, self.nonce, self.body, "0" * 64, now=1800000000))

    def test_nonce_is_one_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BridgeStore(Path(tmp) / "bridge.db")
            self.assertTrue(store.consume_nonce("n-1", now=1800000000))
            self.assertFalse(store.consume_nonce("n-1", now=1800000001))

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


if __name__ == "__main__":
    unittest.main()
