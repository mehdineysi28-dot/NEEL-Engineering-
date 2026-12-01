"""Provider-neutral bridge for optional LlamaIndex retrieval.

NEEL owns model/provider selection and injects an already-created LlamaIndex
index. This bridge deliberately does not construct an LLM, embedding model,
download assets, or execute arbitrary tools.
"""
from __future__ import annotations

from typing import Any, Iterable


class LlamaIndexBridgeError(RuntimeError):
    """Raised when an injected LlamaIndex object cannot serve retrieval."""


class LlamaIndexRetrievalBridge:
    def __init__(self, index: Any, *, similarity_top_k: int = 5) -> None:
        if index is None:
            raise ValueError("An explicitly configured LlamaIndex index is required.")
        if not 1 <= similarity_top_k <= 100:
            raise ValueError("similarity_top_k must be between 1 and 100.")
        self._index = index
        self._top_k = similarity_top_k

    def retrieve(self, query: str) -> list[dict[str, Any]]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string.")
        factory = getattr(self._index, "as_retriever", None)
        if not callable(factory):
            raise LlamaIndexBridgeError("Injected index does not expose as_retriever().")
        retriever = factory(similarity_top_k=self._top_k)
        retrieve = getattr(retriever, "retrieve", None)
        if not callable(retrieve):
            raise LlamaIndexBridgeError("LlamaIndex retriever does not expose retrieve().")
        try:
            nodes: Iterable[Any] = retrieve(query.strip())
            results: list[dict[str, Any]] = []
            for item in nodes:
                node = getattr(item, "node", item)
                metadata = getattr(node, "metadata", {}) or {}
                results.append({
                    "text": getattr(node, "text", ""),
                    "score": getattr(item, "score", None),
                    "metadata": dict(metadata) if isinstance(metadata, dict) else {},
                    "node_id": getattr(node, "node_id", None),
                })
            return results
        except Exception as exc:
            raise LlamaIndexBridgeError(
                f"LlamaIndex retrieval failed: {type(exc).__name__}"
            ) from None
