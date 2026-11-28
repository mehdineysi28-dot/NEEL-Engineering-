import unittest

from neel_core.agent_registry import (
    AgentManifest,
    AgentRegistryError,
    SpecialistAgentRegistry,
    build_default_registry,
)


class SpecialistAgentRegistryTests(unittest.TestCase):
    def manifest(self, **overrides):
        values = dict(
            agent_id="drawing_reader",
            version="0.1.0",
            name_fa="نقشه‌خوان",
            name_en="Drawing Reader",
            domain="drawing",
            scope="Read-only drawing explanation",
            input_types=("text", "pdf"),
        )
        values.update(overrides)
        return AgentManifest(**values)

    def test_default_registry_contains_eight_disabled_tool_specialists(self):
        registry = build_default_registry()
        agents = registry.list_enabled()
        self.assertEqual(len(agents), 8)
        self.assertTrue(all(not agent.allowed_tools for agent in agents))
        self.assertTrue(all(agent.owner_project_scoped for agent in agents))

    def test_register_and_get_manifest(self):
        registry = SpecialistAgentRegistry()
        saved = registry.register(self.manifest())
        self.assertEqual(registry.get("drawing_reader"), saved)

    def test_duplicate_agent_id_rejected(self):
        registry = SpecialistAgentRegistry()
        registry.register(self.manifest())
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest())

    def test_unknown_tool_rejected(self):
        registry = SpecialistAgentRegistry(allowed_tools={"safe_read"})
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(allowed_tools=("shell",)))

    def test_only_explicitly_allowlisted_tool_is_accepted(self):
        registry = SpecialistAgentRegistry(allowed_tools={"read_project_file"})
        saved = registry.register(self.manifest(allowed_tools=("read_project_file",)))
        self.assertEqual(saved.allowed_tools, ("read_project_file",))

    def test_tier_two_requires_owner_approval(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(risk_tier=2))

    def test_tier_three_disabled_by_default(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(
                risk_tier=3, owner_approval_required=True
            ))

    def test_tier_three_requires_explicit_approval_even_when_enabled(self):
        registry = SpecialistAgentRegistry(allow_tier3=True)
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(risk_tier=3))

    def test_unscoped_agent_rejected(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(owner_project_scoped=False))

    def test_unknown_input_type_rejected(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(input_types=("pdf", "executable")))

    def test_disabled_agent_is_not_retrievable(self):
        registry = SpecialistAgentRegistry()
        registry.register(self.manifest())
        registry.disable("drawing_reader")
        with self.assertRaises(AgentRegistryError):
            registry.get("drawing_reader")
        self.assertEqual(registry.list_enabled(), ())

    def test_invalid_manifest_type_rejected(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register({"agent_id": "not-a-dataclass"})


    def test_non_string_agent_id_rejected(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(agent_id=None))

    def test_invalid_semver_rejected(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(version="v1"))

    def test_non_string_input_item_rejected_cleanly(self):
        registry = SpecialistAgentRegistry()
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(input_types=("pdf", object())))

    def test_non_string_tool_item_rejected_cleanly(self):
        registry = SpecialistAgentRegistry(allowed_tools={"safe"})
        with self.assertRaises(AgentRegistryError):
            registry.register(self.manifest(allowed_tools=("safe", object())))


if __name__ == "__main__":
    unittest.main()
