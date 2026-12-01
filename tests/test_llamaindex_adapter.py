import unittest
from types import SimpleNamespace

from neel_core.llamaindex_adapter import (
    LlamaIndexBridgeError,
    LlamaIndexRetrievalBridge,
)


class FakeRetriever:
    def __init__(self, nodes):
        self.nodes = nodes
        self.last_query = None

    def retrieve(self, query):
        self.last_query = query
        return self.nodes


class FakeIndex:
    def __init__(self, nodes):
        self.nodes = nodes
        self.top_k = None
        self.retriever = FakeRetriever(nodes)

    def as_retriever(self, *, similarity_top_k):
        self.top_k = similarity_top_k
        return self.retriever


class LlamaIndexAdapterTests(unittest.TestCase):
    def test_requires_explicit_index(self):
        with self.assertRaises(ValueError):
            LlamaIndexRetrievalBridge(None)

    def test_rejects_invalid_top_k(self):
        with self.assertRaises(ValueError):
            LlamaIndexRetrievalBridge(object(), similarity_top_k=0)

    def test_retrieves_from_injected_index(self):
        node = SimpleNamespace(
            text="NEEL test document",
            metadata={"source": "unit-test"},
            node_id="node-1",
        )
        scored = SimpleNamespace(node=node, score=0.9)
        index = FakeIndex([scored])
        bridge = LlamaIndexRetrievalBridge(index, similarity_top_k=3)
        result = bridge.retrieve("  foundation design  ")
        self.assertEqual(index.top_k, 3)
        self.assertEqual(index.retriever.last_query, "foundation design")
        self.assertEqual(result[0]["text"], "NEEL test document")
        self.assertEqual(result[0]["metadata"]["source"], "unit-test")

    def test_rejects_empty_query(self):
        bridge = LlamaIndexRetrievalBridge(FakeIndex([]))
        with self.assertRaises(ValueError):
            bridge.retrieve("  ")

    def test_rejects_non_index_object(self):
        with self.assertRaises(LlamaIndexBridgeError):
            LlamaIndexRetrievalBridge(object()).retrieve("hello")


if __name__ == "__main__":
    unittest.main()
