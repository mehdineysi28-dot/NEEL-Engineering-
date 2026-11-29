"""Authenticated, read-only HTTP adapter for durable NEEL development tasks."""
from __future__ import annotations
import re
from typing import Any
from .chat_api import NEELChatAPI
from .development_core import DevelopmentTask
from .development_store import DevelopmentStoreError, DevelopmentTaskConflict, DevelopmentTaskNotFound, DevelopmentTaskStore

BASE="/api/v1/development/tasks"
ITEM=re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})$")
EVENTS=re.compile(r"^/api/v1/development/tasks/([A-Za-z0-9._:-]{1,128})/events$")

class NEELDevelopmentTaskAPI:
    """Session-authenticated intake/read adapter. No evidence or execution routes."""
    def __init__(self, chat_api: NEELChatAPI, store: DevelopmentTaskStore):
        if not isinstance(store, DevelopmentTaskStore):
            raise TypeError("store must be DevelopmentTaskStore")
        self.chat_api, self.store = chat_api, store

    @staticmethod
    def _respond(start_response, status: str, data: dict[str, Any]):
        return NEELChatAPI._respond(start_response, status, data)

    @staticmethod
    def _serialize(task: DevelopmentTask, revision: int):
        return {"task_id":task.task_id,"owner_id":task.owner_id,"project_id":task.project_id,
                "request":task.request,"stage":task.stage.value,"revision":revision,
                "artifacts":[{"kind":a.kind.value,"path":a.relative_path,"sha256":a.sha256,
                              "size_bytes":a.size_bytes} for a in task.artifacts],
                "owner_decision_by":task.owner_decision_by,"owner_decision_note":task.owner_decision_note}

    def __call__(self, environ, start_response):
        method=environ.get("REQUEST_METHOD","GET").upper()
        path=environ.get("PATH_INFO","/")
        item=ITEM.fullmatch(path); events=EVENTS.fullmatch(path)
        if path!=BASE and item is None and events is None:
            return self._respond(start_response,"404 Not Found",{"error":"not_found"})
        if method not in {"GET","POST"}:
            return self._respond(start_response,"405 Method Not Allowed",{"error":"method_not_allowed"})
        if method=="POST" and environ.get("HTTP_ORIGIN")!=self.chat_api.public_origin:
            return self._respond(start_response,"403 Forbidden",{"error":"origin_rejected"})
        token=self.chat_api._cookie(environ)
        session=self.chat_api.store.session(token) if token else None
        if not session:
            return self._respond(start_response,"401 Unauthorized",{"error":"authentication_required"})
        if method=="POST" and not self.chat_api._csrf_matches(session,environ.get("HTTP_X_CSRF_TOKEN","")):
            return self._respond(start_response,"403 Forbidden",{"error":"csrf_rejected"})
        owner=self.chat_api.username
        try:
            if method=="POST" and path==BASE:
                data=self.chat_api._json_body(environ)
                if set(data)-{"task_id","project_id","request"}:
                    raise ValueError("unexpected fields")
                task_id=data.get("task_id")
                if not isinstance(task_id,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}",task_id):
                    raise ValueError("invalid task id")
                task=DevelopmentTask.create(task_id,owner,data.get("project_id","general"),data.get("request"))
                stored,revision=self.store.create(task,idempotency_key=environ.get("HTTP_IDEMPOTENCY_KEY"))
                return self._respond(start_response,"201 Created",{
                    "task":self._serialize(stored,revision),
                    "capabilities":{"code_execution":False,"patch_apply":False,"git_write":False,"merge":False,"deploy":False}})
            if method=="GET" and item:
                task,revision=self.store.get(item.group(1),owner)
                return self._respond(start_response,"200 OK",{"task":self._serialize(task,revision)})
            if method=="GET" and events:
                params={}
                for part in filter(None,environ.get("QUERY_STRING","").split("&")):
                    k,sep,v=part.partition("=")
                    if not sep or k in params: raise ValueError("invalid query")
                    params[k]=v
                if set(params)-{"after_sequence","limit"}: raise ValueError("unexpected query")
                result=self.store.events(events.group(1),owner,
                    after_sequence=int(params.get("after_sequence","0")),limit=int(params.get("limit","100")))
                return self._respond(start_response,"200 OK",{"events":result})
        except DevelopmentTaskNotFound:
            return self._respond(start_response,"404 Not Found",{"error":"task_not_found"})
        except DevelopmentTaskConflict:
            return self._respond(start_response,"409 Conflict",{"error":"task_conflict"})
        except (ValueError,TypeError,KeyError,DevelopmentStoreError):
            return self._respond(start_response,"400 Bad Request",{"error":"invalid_development_task_request"})
        return self._respond(start_response,"404 Not Found",{"error":"not_found"})
