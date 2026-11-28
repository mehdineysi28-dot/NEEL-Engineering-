"""Deterministic specialist routing and dependency planning for NEEL.

This module creates reviewable work plans only. It never executes engineering
calculations, edits files, contacts external services, or claims completion.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from uuid import uuid4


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
    """Turns a request into a deterministic, auditable specialist work plan."""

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
            if any(term.casefold() in normalized for term in terms):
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

        selected = [role for role in _REVIEW_ORDER if role in matched]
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
            ))
            previous_id = step_id

        return TaskPlan(
            plan_id=str(uuid4()),
            original_request=request,
            steps=tuple(steps),
            status="planned",
            execution_ready=False,
        )
