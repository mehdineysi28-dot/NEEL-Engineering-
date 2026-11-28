import json
import unittest
from urllib.parse import urlsplit

from neel_core.providers import (
    ChatMessage, OpenAICompatibleChatProvider, ProviderConfig,
    ProviderConfigurationError, ProviderRequestError,
)


class ProviderTests(unittest.TestCase):
    def config(self, **overrides):
        values = dict(
            endpoint="https://api.example.test/v1/chat/completions",
            api_key="test-secret-not-for-logs",
            model="test-model",
        )
        values.update(overrides)
        return ProviderConfig(**values)

    def test_https_chat_completion_round_trip(self):
        captured = {}
        def transport(request, timeout, limit):
            captured["url"] = request.full_url
            captured["auth"] = request.get_header("Authorization")
            captured["body"] = json.loads(request.data)
            captured["timeout"] = timeout
            captured["limit"] = limit
            return b'{"choices":[{"message":{"content":"  \\u0633\\u0644\\u0627\\u0645  "}}]}'
        provider = OpenAICompatibleChatProvider(self.config(), transport=transport)
        answer = provider.complete([ChatMessage("user", "سلام")])
        self.assertEqual(answer, "سلام")
        self.assertEqual(captured["auth"], "Bearer test-secret-not-for-logs")
        self.assertEqual(captured["body"]["stream"], False)
        self.assertEqual(captured["body"]["messages"][0]["role"], "user")

    def test_rejects_non_https_endpoint(self):
        with self.assertRaises(ProviderConfigurationError):
            OpenAICompatibleChatProvider(self.config(endpoint="http://api.example.test/v1/chat/completions"))

    def test_rejects_endpoint_with_embedded_credentials_or_query(self):
        for endpoint in (
            "https://user:pass@api.example.test/v1/chat/completions",
            "https://api.example.test/v1/chat/completions?debug=1",
        ):
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(ProviderConfigurationError):
                    OpenAICompatibleChatProvider(self.config(endpoint=endpoint))

    def test_rejects_tool_and_unknown_roles(self):
        provider = OpenAICompatibleChatProvider(self.config(), transport=lambda *args: b"{}")
        for role in ("tool", "developer", "system_override"):
            with self.subTest(role=role):
                with self.assertRaises(ValueError):
                    provider.complete([ChatMessage(role, "x")])

    def test_rejects_oversized_input_before_transport(self):
        called = []
        provider = OpenAICompatibleChatProvider(
            self.config(max_input_chars=1024),
            transport=lambda *args: called.append(True) or b"{}",
        )
        with self.assertRaises(ValueError):
            provider.complete([ChatMessage("user", "x" * 1025)])
        self.assertEqual(called, [])

    def test_sanitizes_provider_failures(self):
        secret_detail = "provider-secret-url-and-token"
        def fail(*args):
            raise RuntimeError(secret_detail)
        provider = OpenAICompatibleChatProvider(self.config(), transport=fail)
        with self.assertRaises(ProviderRequestError) as caught:
            provider.complete([ChatMessage("user", "hello")])
        self.assertNotIn(secret_detail, str(caught.exception))

    def test_rejects_invalid_provider_payload(self):
        provider = OpenAICompatibleChatProvider(self.config(), transport=lambda *args: b'{"choices":[]}')
        with self.assertRaises(ProviderRequestError):
            provider.complete([ChatMessage("user", "hello")])

    def test_environment_configuration_requires_all_secrets(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ProviderConfigurationError):
                OpenAICompatibleChatProvider.from_environment()


if __name__ == "__main__":
    unittest.main()
