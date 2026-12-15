"""Environment-driven NEEL application factories and same-origin WSGI router."""

import os
from pathlib import Path

from .audit import JsonlAuditLog
from .bridge import BridgeStore, NEELBridge
from .chat_api import ChatStore, NEELChatAPI
from .engine import TaskEngine
from .files import SecureFileStore
from .providers import OpenAICompatibleChatProvider
from .project_memory import ProjectMemoryStore
from .security import ApprovalAuthority, ApprovalNonceStore
from .worker_queue import PersistentTaskQueue, QueueStore
from .task_api import NEELTaskAPI
from .sandbox_gateway import NEELSandboxGateway
from .workspace import WorkspaceGuard
from .development_store import DevelopmentTaskStore
from .development_task_api import NEELDevelopmentTaskAPI
from .development_agent import DevelopmentMissionManager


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
        approval_authority=ApprovalAuthority(
            approval_secret,
            nonce_store=ApprovalNonceStore(
                "approval-nonces.sqlite3", workspace_guard=workspace_guard
            ),
        ),
    )
    queue_database_path = Path(
        os.environ.get("NEEL_QUEUE_DB", "queue/worker.sqlite3")
    ).expanduser()
    queue_store = QueueStore(queue_database_path, workspace_guard=workspace_guard)
    queue = PersistentTaskQueue(queue_store)
    return NEELBridge.from_environment(engine, store, audit, queue=queue)


def build_chat_api_from_environment() -> NEELChatAPI:
    """Build owner-authenticated Chat API with provider secrets kept server-side."""
    state_dir = Path(os.environ.get("NEEL_STATE_DIR", "./neel-state")).expanduser()
    # Do not rely on the Bridge factory having run first to privatize shared state.
    state_dir = WorkspaceGuard(state_dir).root
    store = ChatStore(state_dir / "chat.sqlite3")
    provider = OpenAICompatibleChatProvider.from_environment()
    file_store = SecureFileStore(state_dir / "files")
    project_memory = ProjectMemoryStore(state_dir / "projects.sqlite3")
    return NEELChatAPI.from_environment(
        store, provider, file_store=file_store, project_memory=project_memory
    )


class NEELApplication:
    """Route browser task/chat APIs separately from the private Bridge protocol."""

    def __init__(
        self, bridge: NEELBridge, chat_api: NEELChatAPI,
        task_api: NEELTaskAPI | None = None,
        sandbox_gateway: NEELSandboxGateway | None = None,
        development_task_api: NEELDevelopmentTaskAPI | None = None,
    ):
        self.bridge, self.chat_api, self.task_api = bridge, chat_api, task_api
        self.sandbox_gateway = sandbox_gateway
        self.development_task_api = development_task_api

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "/")
        if path in {"/api/v1/sandbox/health", "/api/v1/sandbox/execute"}:
            if self.sandbox_gateway is None:
                return self.chat_api._respond(start_response, "503 Service Unavailable", {"error": "sandbox_gateway_unavailable"})
            return self.sandbox_gateway(environ, start_response)
        if path == "/api/v1/development/tasks" or path.startswith("/api/v1/development/tasks/"):
            if self.development_task_api is None:
                return self.chat_api._respond(start_response, "503 Service Unavailable", {"error": "development_task_service_unavailable"})
            return self.development_task_api(environ, start_response)
        if path == "/api/v1/tasks" or path.startswith("/api/v1/tasks/"):
            if self.task_api is None:
                return self.chat_api._respond(start_response, "503 Service Unavailable", {"error": "task_service_unavailable"})
            return self.task_api(environ, start_response)
        if path == "/api/v1" or path.startswith("/api/v1/"):
            return self.chat_api(environ, start_response)
        return self.bridge(environ, start_response)


def build_application_from_environment() -> NEELApplication:
    """Build the integrated WSGI application; all credentials come from server env."""
    bridge = build_bridge_from_environment()
    chat_api = build_chat_api_from_environment()
    queue = bridge.queue
    if queue is None:
        raise RuntimeError("NEEL task queue is not configured")
    task_api = NEELTaskAPI(chat_api, queue)
    state_dir = WorkspaceGuard(Path(os.environ.get("NEEL_STATE_DIR", "./neel-state")).expanduser()).root
    development_store = DevelopmentTaskStore(state_dir / "development.sqlite3")
    development_mission_manager = DevelopmentMissionManager(queue)
    development_task_api = NEELDevelopmentTaskAPI(chat_api, development_store, development_mission_manager)
    gateway = NEELSandboxGateway(
        queue,
        os.environ.get("NEEL_SANDBOX_GATEWAY_TOKEN"),
        wait_seconds=float(os.environ.get("NEEL_SANDBOX_GATEWAY_WAIT_SECONDS", "22")),
    )
    return NEELApplication(bridge, chat_api, task_api, gateway, development_task_api)
