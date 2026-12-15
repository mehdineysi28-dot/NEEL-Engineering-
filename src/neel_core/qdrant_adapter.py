"""Dependency-free Qdrant REST adapter for NEEL's memory layer.

This adapter talks only to an explicitly configured Qdrant endpoint. It never
starts a server, downloads models, or selects a cloud provider.
"""
from __future__ import annotations

import json
import math
from typing import Any, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


class QdrantError(RuntimeError):
    """Raised when Qdrant returns an error or cannot be reached."""


class QdrantRESTStore:
    def __init__(
        self,
        endpoint: str = "http://127.0.0.1:6333",
        *,
        api_key: str | None = None,
        timeout: float = 5.0,
    ) -> None:
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Qdrant endpoint must be an absolute http(s) URL.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Endpoint must not contain credentials, query, or fragment.")
        if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Non-local Qdrant endpoints must use HTTPS.")
        if timeout <= 0 or timeout > 30:
            raise ValueError("timeout must be greater than 0 and at most 30 seconds.")
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if self.api_key:
            headers["api-key"] = self.api_key
        request = Request(self.endpoint + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise QdrantError("Qdrant response exceeded the 2 MB safety limit.")
                return json.loads(raw.decode("utf-8")) if raw else {}
        except HTTPError as exc:
            # Do not include request headers or API key in error text.
            detail = exc.read(2048).decode("utf-8", errors="replace")
            raise QdrantError(f"Qdrant HTTP {exc.code}: {detail}") from None
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise QdrantError(f"Qdrant request failed: {type(exc).__name__}") from None

    def health(self) -> bool:
        result = self._request("GET", "/")
        return isinstance(result, dict) and result.get("title") == "qdrant"

    def create_collection(self, name: str, vector_size: int, distance: str = "Cosine") -> Any:
        if not name or len(name) > 128:
            raise ValueError("Collection name must contain 1 to 128 characters.")
        if vector_size < 1 or vector_size > 65536:
            raise ValueError("vector_size must be between 1 and 65536.")
        if distance not in {"Cosine", "Euclid", "Dot", "Manhattan"}:
            raise ValueError("Unsupported Qdrant distance metric.")
        collection = quote(name, safe="")
        return self._request(
            "PUT",
            f"/collections/{collection}",
            {"vectors": {"size": vector_size, "distance": distance}},
        )

    def upsert(
        self,
        name: str,
        point_id: str | int,
        vector: Sequence[float],
        payload: Mapping[str, Any] | None = None,
    ) -> Any:
        if not vector or len(vector) > 65536:
            raise ValueError("Vector must contain 1 to 65536 values.")
        clean_vector = [float(value) for value in vector]
        if not all(math.isfinite(value) for value in clean_vector):
            raise ValueError("Vector values must be finite.")
        point: dict[str, Any] = {"id": point_id, "vector": clean_vector}
        if payload is not None:
            point["payload"] = dict(payload)
        collection = quote(name, safe="")
        return self._request(
            "PUT",
            f"/collections/{collection}/points?wait=true",
            {"points": [point]},
        )

    def search(
        self,
        name: str,
        vector: Sequence[float],
        *,
        limit: int = 5,
        with_payload: bool = True,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100.")
        clean_vector = [float(value) for value in vector]
        if not clean_vector or not all(math.isfinite(value) for value in clean_vector):
            raise ValueError("Query vector must contain finite values.")
        collection = quote(name, safe="")
        result = self._request(
            "POST",
            f"/collections/{collection}/points/query",
            {"query": clean_vector, "limit": limit, "with_payload": with_payload},
        )
        points = result.get("result", {}).get("points", []) if isinstance(result, dict) else []
        return points if isinstance(points, list) else []
