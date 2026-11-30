"""Translate NEEL's canonical specialist plan into a LangGraph-compatible spec.

This is an interoperability adapter, not a live LangGraph runtime. It delegates
routing to NEEL TaskOrchestrator and emits inert node/edge metadata. No node
functions, model calls, tools, network access, filesystem access, or execution
are created here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from neel_core.orchestrator import TaskOrchestrator


class LangGraphPlanRejected(ValueError):
    """Raised when a NEEL plan cannot safely be represented."""


@dataclass(frozen=True)
class GraphPlan:
    plan_id: str
    status: str
    request: str
    nodes: tuple[dict[str, Any], ...]
    edges: tuple[dict[str, str], ...]
    entrypoint: str | None
    needs_clarification: bool
    clarification_question: str | None
    execution_enabled: bool = False
    provider_enabled: bool = False
    tools_enabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LangGraphPlanAdapter:
    """Expose NEEL plans in a LangGraph-shaped, non-executable representation."""

    def __init__(self, orchestrator: TaskOrchestrator | None = None) -> None:
        self.orchestrator = orchestrator or TaskOrchestrator()
        if not isinstance(self.orchestrator, TaskOrchestrator):
            raise LangGraphPlanRejected("orchestrator must be NEEL TaskOrchestrator")

    def build_plan(self, request: str) -> GraphPlan:
        if not isinstance(request, str) or not request.strip():
            raise LangGraphPlanRejected("request must be a non-empty string")
        if len(request) > 4000:
            raise LangGraphPlanRejected("request exceeds NEEL's 4000 character limit")

        plan = self.orchestrator.plan(request)
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, str]] = []
        previous: str | None = None

        for step in plan.steps:
            if not step.agent_id or not step.step_id:
                raise LangGraphPlanRejected("NEEL returned a step without stable identifiers")
            node_id = "neel_" + step.step_id.replace("-", "_")
            nodes.append({
                "id": node_id,
                "agent_id": step.agent_id,
                "specialist": step.specialist.value,
                "title": step.title,
                "scope": step.scope,
                "depends_on": list(step.depends_on),
                "node_kind": "metadata_only",
            })
            if previous is not None:
                edges.append({"from": previous, "to": node_id})
            previous = node_id

        return GraphPlan(
            plan_id=plan.plan_id,
            status=plan.status,
            request=plan.original_request,
            nodes=tuple(nodes),
            edges=tuple(edges),
            entrypoint=nodes[0]["id"] if nodes else None,
            needs_clarification=plan.needs_clarification,
            clarification_question=plan.clarification_question,
        )
