"""Environment-driven NEEL application factories and same-origin WSGI router."""

import json
import os
from pathlib import Path

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge
from .chat_api import ChatStore, NEELChatAPI
from .engine import TaskEngine
from .files import SecureFileStore
from .providers import OpenAICompatibleChatProvider
from .project_memory import ProjectMemoryStore
from .security import ApprovalAuthority
from .workspace import WorkspaceGuard


def build_bridge_from_environment() -> NEELBridge:
    """Build the private HMAC-authenticated Bridge."""
    owner_id = os.environ.get("NEEL_OWNER_ID", "").strip()
    approval_hex = os.environ.get("NEEL_APPROVAL_SECRET_HEX", "").strip()
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "./neel-state")).expanduser()
    if not owner_id:
        raise RuntimeError("NEEL_OWNER_ID is required")
    try:
        approval_secret = bytes.fromhex(approval_hex)
    except ValueError as exc:
        raise RuntimeError("NEEL_APPROVAL_SECRET_HEX must be valid hexadecimal") from exc
    if len(approval_secret) < 32:
        raise RuntimeError("NEEL_APPROVAL_SECRET_HEX must decode to at least 32 bytes")

    workspace_guard = WorkspaceGuard(state_dir)
    audit = JsonlAuditLog("audit.jsonl", workspace_guard=workspace_guard)
    database_path = Path(os.environ.get("NEEL_BRIDGE_DB", "bridge.sqlite3")).expanduser()
    store = BridgeStore(database_path, workspace_guard=workspace_guard)
    engine = TaskEngine(
        audit,
        owner_id=owner_id,
        approval_authority=ApprovalAuthority(approval_secret),
    )
    return NEELBridge.from_environment(engine, store, audit)


def build_chat_api_from_environment() -> NEELChatAPI:
    """Build owner-authenticated Chat API with provider secrets kept server-side."""
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "./neel-state")).expanduser()
    store = ChatStore(state_dir / "chat.sqlite3")
    provider = OpenAICompatibleChatProvider.from_environment()
    file_store = SecureFileStore(state_dir / "files")
    project_memory = ProjectMemoryStore(state_dir / "projects.sqlite3")
    return NEELChatAPI.from_environment(
        store, provider, file_store=file_store, project_memory=project_memory
    )


class NEELApplication:
    """Route chat independently; keep the private device Bridge disabled by default."""

    def __init__(self, bridge: NEELBridge | None, chat_api: NEELChatAPI):
        self.bridge, self.chat_api = bridge, chat_api

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "/")
        if path == "/api/v1" or path.startswith("/api/v1/"):
            return self.chat_api(environ, start_response)
        if self.bridge is None:
            body = json.dumps(
                {"error": "bridge_disabled", "message": "NEEL Bridge is disabled"},
                separators=(",", ":"),
            ).encode("utf-8")
            start_response(
                "404 Not Found",
                [("Content-Type", "application/json; charset=utf-8"),
                 ("Content-Length", str(len(body)))],
            )
            return [body]
        return self.bridge(environ, start_response)


def build_application_from_environment() -> NEELApplication:
    """Build the integrated app; Bridge requires an explicit opt-in environment flag."""
    bridge_enabled = os.environ.get("NEEL_BRIDGE_ENABLED", "").strip().lower() in {
        "1", "true", "yes", "on"
    }
    bridge = build_bridge_from_environment() if bridge_enabled else None
    return NEELApplication(bridge, build_chat_api_from_environment())
