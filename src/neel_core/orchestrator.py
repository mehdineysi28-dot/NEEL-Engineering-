"""Deterministic specialist routing and dependency planning for NEEL.

This module creates reviewable work plans only. It never executes engineering
calculations, edits files, contacts external services, or claims completion.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
from uuid import uuid4

from .agent_registry import AgentRegistryError, SpecialistAgentRegistry, build_default_registry


class SpecialistRole(str, Enum):
    ARCHITECTURE = "architect"
    STRUCTURAL = "structure"
    DRAWING = "draftsman"
    ESTIMATION = "estimator"
    SITE_QUALITY = "supervisor"
    PLANNING = "planner"


@dataclass(frozen=True)
class WorkStep:
    step_id: str
    specialist: SpecialistRole
    title: str
    scope: str
    depends_on: tuple[str, ...] = ()
    agent_id: str | None = None


@dataclass(frozen=True)
class TaskPlan:
    plan_id: str
    original_request: str
    steps: tuple[WorkStep, ...]
    status: str
    needs_clarification: bool = False
    clarification_question: str | None = None
    execution_ready: bool = False


# Persian and English terms are intentionally explicit and conservative.
# A keyword match proposes a specialist; it is not a technical interpretation.
_ROLE_RULES: tuple[tuple[SpecialistRole, tuple[str, ...]], ...] = (
    (SpecialistRole.ARCHITECTURE, (
        "معماری", "معمار", "پلان معماری", "فضا", "نما", "طراحی داخلی",
        "architecture", "architectural", "floor plan", "facade",
    )),
    (SpecialistRole.DRAWING, (
        "نقشه", "نقشه خوانی", "نقشه‌خوانی", "ترسیم", "اتوکد", "مقطع",
        "drawing", "blueprint", "autocad", "drafting", "detail drawing",
    )),
    (SpecialistRole.STRUCTURAL, (
        "سازه", "فونداسیون", "پی", "ستون", "تیر", "سقف", "آرماتور",
        "بتن", "میلگرد", "باربری", "زلزله", "structural", "foundation",
        "column", "beam", "slab", "reinforcement", "rebar",
    )),
    (SpecialistRole.ESTIMATION, (
        "متره", "برآورد", "صورت وضعیت", "فهرست بها", "مقدار مصالح",
        "هزینه", "قیمت تمام شده", "estimation", "quantity takeoff",
        "bill of quantities", "cost estimate",
    )),
    (SpecialistRole.SITE_QUALITY, (
        "نظارت", "ناظر", "کارگاه", "اجرای", "کنترل کیفیت", "بازرسی",
        "ایمنی", "site inspection", "construction quality", "site supervision",
    )),
    (SpecialistRole.PLANNING, (
        "زمان بندی", "زمان‌بندی", "برنامه ریزی", "برنامه‌ریزی",
        "گانت", "پیشرفت پروژه", "زمان اجرا", "schedule", "project planning",
        "critical path", "gantt",
    )),
)

_ROLE_TITLES = {
    SpecialistRole.ARCHITECTURE: ("بررسی معماری", "بررسی نیاز فضایی و ملاحظات معماری"),
    SpecialistRole.DRAWING: ("بررسی نقشه و ترسیم", "شناسایی مدارک، علائم، مقیاس و جزئیات نقشه"),
    SpecialistRole.STRUCTURAL: ("بررسی سازه", "شناسایی سیستم سازه‌ای و موضوعات تحلیل/طراحی موردنیاز"),
    SpecialistRole.ESTIMATION: ("متره و برآورد", "تعیین اقلام، مقادیر موردنیاز و مبانی برآورد"),
    SpecialistRole.SITE_QUALITY: ("کنترل اجرا و کیفیت", "تهیه موارد کنترل و چک‌لیست‌های اجرایی مرتبط"),
    SpecialistRole.PLANNING: ("برنامه‌ریزی پروژه", "شناسایی فعالیت‌ها، توالی و وابستگی‌های زمانی"),
}

def _term_matches(normalized_request: str, term: str) -> bool:
    normalized_term = term.casefold()
    # Very short Persian tokens such as «پی» must match whole words, not
    # arbitrary substrings like «پیام» or «پیگیری».
    if len(normalized_term) <= 2:
        return re.search(
            rf"(?<!\\w){re.escape(normalized_term)}(?!\\w)",
            normalized_request,
            flags=re.UNICODE,
        ) is not None
    return normalized_term in normalized_request


# Default review order. Dependencies are generated only when both roles
# were selected for this request.
_REVIEW_ORDER = (
    SpecialistRole.ARCHITECTURE,
    SpecialistRole.DRAWING,
    SpecialistRole.STRUCTURAL,
    SpecialistRole.ESTIMATION,
    SpecialistRole.PLANNING,
    SpecialistRole.SITE_QUALITY,
)


class TaskOrchestrator:
    """Routes requests only to enabled, registered specialist manifests."""

    _ROLE_AGENT_IDS = {
        SpecialistRole.ARCHITECTURE: "architecture_assistant",
        SpecialistRole.DRAWING: "drawing_reader",
        SpecialistRole.STRUCTURAL: "structural_assistant",
        SpecialistRole.ESTIMATION: "quantity_surveyor",
        SpecialistRole.SITE_QUALITY: "site_quality_assistant",
        SpecialistRole.PLANNING: "construction_planner",
    }

    def __init__(self, registry: SpecialistAgentRegistry | None = None) -> None:
        self.registry = registry if registry is not None else build_default_registry()

    def plan(self, request: str) -> TaskPlan:
        if not isinstance(request, str):
            raise TypeError("request must be a string")
        normalized = " ".join(request.casefold().split())
        if not normalized:
            raise ValueError("request cannot be empty")
        if len(request) > 4000:
            raise ValueError("request exceeds 4000 characters")

        matched: list[SpecialistRole] = []
        for role, terms in _ROLE_RULES:
            if any(_term_matches(normalized, term) for term in terms):
                matched.append(role)

        if not matched:
            return TaskPlan(
                plan_id=str(uuid4()),
                original_request=request,
                steps=(),
                status="needs_clarification",
                needs_clarification=True,
                clarification_question=(
                    "برای ارجاع درست، مشخص کن درخواستت مربوط به معماری، نقشه، "
                    "سازه، متره و برآورد، نظارت اجرا یا برنامه‌ریزی پروژه است؟"
                ),
            )

        selected: list[SpecialistRole] = []
        for role in _REVIEW_ORDER:
            if role not in matched:
                continue
            agent_id = self._ROLE_AGENT_IDS[role]
            try:
                self.registry.get(agent_id)
            except AgentRegistryError:
                continue
            selected.append(role)

        if not selected:
            return TaskPlan(
                plan_id=str(uuid4()),
                original_request=request,
                steps=(),
                status="needs_clarification",
                needs_clarification=True,
                clarification_question=(
                    "عامل تخصصی مربوط به این درخواست در حال حاضر فعال نیست؛ "
                    "لطفاً موضوع دیگری انتخاب کن یا عامل را پس از بررسی مالک فعال کن."
                ),
            )
        steps: list[WorkStep] = []
        previous_id: str | None = None
        for role in selected:
            title, scope = _ROLE_TITLES[role]
            step_id = str(uuid4())
            dependencies = (previous_id,) if previous_id else ()
            steps.append(WorkStep(
                step_id=step_id,
                specialist=role,
                title=title,
                scope=scope,
                depends_on=dependencies,
                agent_id=self._ROLE_AGENT_IDS[role],
            ))
            previous_id = step_id

        return TaskPlan(
            plan_id=str(uuid4()),
            original_request=request,
            steps=tuple(steps),
            status="planned",
            execution_ready=False,
        )
