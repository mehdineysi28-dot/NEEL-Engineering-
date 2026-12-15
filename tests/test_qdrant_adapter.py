import unittest
from unittest.mock import patch

from neel_core.qdrant_adapter import QdrantRESTStore


class QdrantAdapterTests(unittest.TestCase):
    def test_rejects_remote_plain_http(self):
        with self.assertRaises(ValueError):
            QdrantRESTStore("http://example.com:6333")

    def test_rejects_credentials_in_endpoint(self):
        with self.assertRaises(ValueError):
            QdrantRESTStore("https://user:pass@example.com")

    def test_rejects_non_finite_vector(self):
        store = QdrantRESTStore()
        with self.assertRaises(ValueError):
            store.upsert("memory", "id-1", [float("nan")])

    def test_rejects_invalid_limit(self):
        store = QdrantRESTStore()
        with self.assertRaises(ValueError):
            store.search("memory", [0.1, 0.2], limit=0)

    @patch.object(QdrantRESTStore, "_request", return_value={"result": {"points": [{"id": 1}]}})
    def test_search_uses_qdrant_query_api(self, request):
        store = QdrantRESTStore()
        result = store.search("memory", [0.1, 0.2], limit=3)
        self.assertEqual(result, [{"id": 1}])
        self.assertEqual(request.call_args.args[0], "POST")
        self.assertIn("/points/query", request.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
