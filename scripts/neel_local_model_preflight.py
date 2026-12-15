"""Verify a real local model responds through NEEL's local provider adapter."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from neel_core.independent_developer import (  # noqa: E402
    LocalOpenAICompatibleProvider,
    ModelUnavailable,
    model_provider_from_env,
)


def main() -> int:
    if os.environ.get("NEEL_MODEL_PROVIDER", "").strip().lower() != "local":
        print(json.dumps({"status": "blocked", "reason": "set_NEEL_MODEL_PROVIDER_local_explicitly"}))
        return 3
    try:
        provider = model_provider_from_env()
    except ModelUnavailable as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False))
        return 3
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 1
    if not isinstance(provider, LocalOpenAICompatibleProvider):
        print(json.dumps({"status": "blocked", "reason": "provider_is_not_local"}))
        return 3

    prompt = (
        'Return exactly one valid JSON object with keys "status" and "message". '
        'Set status to "ready" and message to "NEEL local model connection successful". '
        "Do not use Markdown fences."
    )
    started = time.monotonic()
    try:
        raw = provider.complete(
            system="You are a local model connectivity test. Follow the requested JSON format.",
            user=prompt,
        )
        try:
            result = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            print(json.dumps({
                "status": "failed",
                "reason": "model_response_was_not_expected_json",
            }, ensure_ascii=False))
            return 1
    except Exception as exc:
        print(json.dumps({
            "status": "failed",
            "reason": type(exc).__name__,
            "detail": str(exc)[:240],
        }, ensure_ascii=False))
        return 1

    elapsed = round(time.monotonic() - started, 3)
    if not isinstance(result, dict) or result.get("status") != "ready":
        print(json.dumps({
            "status": "failed",
            "reason": "model_response_was_not_expected_json",
            "elapsed_seconds": elapsed,
        }, ensure_ascii=False))
        return 1

    print(json.dumps({
        "status": "success",
        "provider_mode": "local",
        "model": provider.model,
        "endpoint_host": "loopback",
        "elapsed_seconds": elapsed,
        "model_response_valid_json": True,
        "cloud_fallback": False,
        "message": str(result.get("message", ""))[:200],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
