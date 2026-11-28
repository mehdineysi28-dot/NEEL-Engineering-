"""Deny-by-default registry for NEEL specialist-agent manifests.

The registry validates metadata and permissions only. It does not load plugins,
execute agent code, call models, or grant access to project data.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


_AGENT_ID = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$")
_ALLOWED_INPUTS = frozenset({"text", "pdf", "image", "structured_data"})
_MAX_TEXT = 500


class AgentRegistryError(ValueError):
    """Raised when an agent manifest violates the registry contract."""


@dataclass(frozen=True)
class AgentManifest:
    agent_id: str
    version: str
    name_fa: str
    name_en: str
    domain: str
    scope: str
    input_types: tuple[str, ...] = ("text",)
    allowed_tools: tuple[str, ...] = ()
    risk_tier: int = 0
    owner_approval_required: bool = False
    owner_project_scoped: bool = True
    enabled: bool = True


class SpecialistAgentRegistry:
    """In-memory manifest registry with explicit tool allowlisting.

    Registering a manifest never executes its implementation. Tool names are
    inert metadata until a separately reviewed orchestrator grants capabilities.
    """

    def __init__(
        self,
        *,
        allowed_tools: Iterable[str] = (),
        allow_tier3: bool = False,
    ) -> None:
        self._allowed_tools = frozenset(allowed_tools)
        self._allow_tier3 = bool(allow_tier3)
        self._agents: dict[str, AgentManifest] = {}

    @staticmethod
    def _required_text(value: object, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT:
            raise AgentRegistryError(f"{field} must be a non-empty string of at most {_MAX_TEXT} characters")
        return value.strip()

    def validate(self, manifest: AgentManifest) -> AgentManifest:
        if not isinstance(manifest, AgentManifest):
            raise AgentRegistryError("manifest must be an AgentManifest")
        if not isinstance(manifest.agent_id, str) or not _AGENT_ID.fullmatch(manifest.agent_id):
            raise AgentRegistryError("agent_id has an invalid format")
        if not isinstance(manifest.version, str) or not _SEMVER.fullmatch(manifest.version):
            raise AgentRegistryError("version must use semantic versioning")
        for field in ("name_fa", "name_en", "domain", "scope"):
            self._required_text(getattr(manifest, field), field)
        if (not isinstance(manifest.input_types, tuple) or not manifest.input_types
                or any(not isinstance(item, str) for item in manifest.input_types)):
            raise AgentRegistryError("input_types must be a non-empty tuple of strings")
        if len(set(manifest.input_types)) != len(manifest.input_types):
            raise AgentRegistryError("input_types cannot contain duplicates")
        if any(item not in _ALLOWED_INPUTS for item in manifest.input_types):
            raise AgentRegistryError("input_types contains an unsupported type")
        if (not isinstance(manifest.allowed_tools, tuple)
                or any(not isinstance(tool, str) or not tool.strip() for tool in manifest.allowed_tools)):
            raise AgentRegistryError("allowed_tools must be a tuple of non-empty strings")
        if len(set(manifest.allowed_tools)) != len(manifest.allowed_tools):
            raise AgentRegistryError("allowed_tools cannot contain duplicates")
        unknown = set(manifest.allowed_tools) - self._allowed_tools
        if unknown:
            raise AgentRegistryError("manifest requests tools not allowlisted by the registry")
        if type(manifest.risk_tier) is not int or manifest.risk_tier not in (0, 1, 2, 3):
            raise AgentRegistryError("risk_tier must be an integer from 0 to 3")
        if type(manifest.owner_approval_required) is not bool:
            raise AgentRegistryError("owner_approval_required must be boolean")
        if type(manifest.owner_project_scoped) is not bool or not manifest.owner_project_scoped:
            raise AgentRegistryError("agents must be scoped to the authenticated owner and selected project")
        if type(manifest.enabled) is not bool:
            raise AgentRegistryError("enabled must be boolean")
        if manifest.risk_tier >= 2 and not manifest.owner_approval_required:
            raise AgentRegistryError("risk tier 2 or higher requires explicit owner approval")
        if manifest.risk_tier == 3 and not self._allow_tier3:
            raise AgentRegistryError("risk tier 3 is disabled by default")
        return manifest

    def register(self, manifest: AgentManifest) -> AgentManifest:
        self.validate(manifest)
        if manifest.agent_id in self._agents:
            raise AgentRegistryError("agent_id is already registered")
        self._agents[manifest.agent_id] = manifest
        return manifest

    def get(self, agent_id: str) -> AgentManifest:
        try:
            manifest = self._agents[agent_id]
        except (KeyError, TypeError) as exc:
            raise AgentRegistryError("agent is not registered") from exc
        if not manifest.enabled:
            raise AgentRegistryError("agent is disabled")
        return manifest

    def list_enabled(self) -> tuple[AgentManifest, ...]:
        return tuple(
            self._agents[key]
            for key in sorted(self._agents)
            if self._agents[key].enabled
        )

    def disable(self, agent_id: str) -> AgentManifest:
        current = self._agents.get(agent_id)
        if current is None:
            raise AgentRegistryError("agent is not registered")
        from dataclasses import replace
        updated = replace(current, enabled=False)
        self._agents[agent_id] = updated
        return updated


def build_default_registry() -> SpecialistAgentRegistry:
    """Create metadata-only Persian specialist entries with no tool grants."""
    registry = SpecialistAgentRegistry()
    entries = (
        ("civil_tutor", "آموزش عمران", "Civil Engineering Tutor", "education",
         "آموزش مفاهیم و اصطلاحات؛ بدون صدور تأییدیه حرفه‌ای", ("text",)),
        ("drawing_reader", "نقشه‌خوان", "Drawing Reader", "drawing",
         "استخراج و توضیح اطلاعات نقشه با ارجاع به صفحه و جزئیات", ("text", "pdf", "image")),
        ("structural_assistant", "دستیار سازه", "Structural Assistant", "structural",
         "مرتب‌سازی ورودی‌ها و بررسی مقدماتی؛ بدون تأیید طراحی", ("text", "pdf", "image", "structured_data")),
        ("foundation_assistant", "دستیار فونداسیون", "Foundation Assistant", "geotechnical",
         "بررسی مدارک ژئوتکنیک و شناسایی داده‌های مفقود", ("text", "pdf", "image")),
        ("architecture_assistant", "دستیار معماری", "Architecture Assistant", "architecture",
         "بررسی نیازهای فضایی و هماهنگی مدارک معماری", ("text", "pdf", "image")),
        ("mep_coordinator", "هماهنگ‌کننده تأسیسات", "MEP Coordinator", "mep",
         "شناسایی و هماهنگی اطلاعات قابل مشاهده تأسیسات", ("text", "pdf", "image")),
        ("quantity_surveyor", "دستیار متره", "Quantity Surveying Assistant", "quantity_surveying",
         "استخراج اقلام و مقادیر با حفظ واحد و منبع", ("text", "pdf", "image", "structured_data")),
        ("construction_planner", "برنامه‌ریز ساخت", "Construction Planner", "planning",
         "تنظیم فعالیت‌ها و وابستگی‌های برنامه ساخت", ("text", "structured_data")),
        ("site_quality_assistant", "دستیار نظارت و کیفیت", "Site Quality Assistant", "site_quality",
         "تهیه چک‌لیست‌های نظارت و کنترل کیفیت؛ بدون صدور تأییدیه اجرایی", ("text", "pdf", "image")),
    )
    for agent_id, name_fa, name_en, domain, scope, inputs in entries:
        registry.register(AgentManifest(
            agent_id=agent_id,
            version="0.1.0",
            name_fa=name_fa,
            name_en=name_en,
            domain=domain,
            scope=scope,
            input_types=inputs,
        ))
    return registry
