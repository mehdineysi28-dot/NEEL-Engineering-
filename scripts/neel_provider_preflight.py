"""No-network preflight for NEEL's OpenAI-compatible provider configuration.

This checks configuration syntax only. It never opens a socket, prints secrets,
or activates a provider. Live model calls require a separate owner-controlled
GitHub repository variable: NEEL_LIVE_PROVIDER_APPROVED=true.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Mapping

from neel_core.providers import (
    OpenAICompatibleChatProvider,
    ProviderConfig,
    ProviderConfigurationError,
)


def build_report(env: Mapping[str, str]) -> dict:
    required = {
        "NEEL_MODEL_ENDPOINT": bool(env.get("NEEL_MODEL_ENDPOINT", "").strip()),
        "NEEL_MODEL_API_KEY": bool(env.get("NEEL_MODEL_API_KEY", "")),
        "NEEL_MODEL_NAME": bool(env.get("NEEL_MODEL_NAME", "").strip()),
    }
    missing = [name for name, present in required.items() if not present]
    approved = env.get("NEEL_LIVE_PROVIDER_APPROVED", "").strip().lower() == "true"

    report = {
        "schema_version": 1,
        "provider": "openai_compatible",
        "status": "blocked_missing_configuration" if missing else "pending_validation",
        "configuration_valid": False,
        "required_settings_present": not missing,
        "missing_settings": missing,
        "live_provider_approval_present": approved,
        "live_request_performed": False,
        "provider_activated": False,
        "credentials_or_endpoint_exposed": False,
        "network_accessed": False,
        "model_call_allowed_by_this_preflight": False,
    }
    if missing:
        report["activation_status"] = "blocked"
        report["activation_reason"] = "provider_configuration_incomplete"
        return report

    try:
        # Constructing the adapter validates endpoint, key and bounded limits.
        # No complete() call is made and no transport is invoked here.
        config = ProviderConfig(
            endpoint=env["NEEL_MODEL_ENDPOINT"].strip(),
            api_key=env["NEEL_MODEL_API_KEY"],
            model=env["NEEL_MODEL_NAME"].strip(),
            timeout_seconds=float(env.get("NEEL_MODEL_TIMEOUT_SECONDS", "25")),
            max_response_bytes=int(env.get("NEEL_MODEL_MAX_RESPONSE_BYTES", str(256 * 1024))),
            max_output_tokens=int(env.get("NEEL_MODEL_MAX_OUTPUT_TOKENS", "1200")),
        )
        OpenAICompatibleChatProvider(
            config,
            transport=lambda *_args: (_ for _ in ()).throw(
                AssertionError("preflight_must_never_invoke_transport")
            ),
        )
    except (ProviderConfigurationError, ValueError, TypeError):
        report["status"] = "blocked_invalid_configuration"
        report["activation_status"] = "blocked"
        report["activation_reason"] = "provider_configuration_invalid"
        return report

    report["status"] = "configuration_valid"
    report["configuration_valid"] = True
    if not approved:
        report["activation_status"] = "blocked_owner_approval_required"
        report["activation_reason"] = "set_NEEL_LIVE_PROVIDER_APPROVED_true_only_after_owner_approval"
    else:
        report["activation_status"] = "approved_but_not_activated"
        report["activation_reason"] = "preflight_never_activates_or_calls_provider"
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(os.environ)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
