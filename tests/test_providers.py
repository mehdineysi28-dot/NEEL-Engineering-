import json
import unittest
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import urllib.request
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

    def test_transport_rejects_cross_host_redirect_without_forwarding_credentials(self):
        source_hits = []
        destination_hits = []

        class DestinationHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                destination_hits.append((self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"unsafe"}}]}')

            def log_message(self, *_args):
                pass

        destination = HTTPServer(("127.0.0.1", 0), DestinationHandler)
        destination_thread = threading.Thread(target=destination.serve_forever, daemon=True)
        destination_thread.start()

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                source_hits.append((self.path, self.headers.get("Authorization")))
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{destination.server_port}/target")
                self.end_headers()

            def log_message(self, *_args):
                pass

        source = HTTPServer(("127.0.0.1", 0), RedirectHandler)
        source_thread = threading.Thread(target=source.serve_forever, daemon=True)
        source_thread.start()
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{source.server_port}/start",
                data=b"{}",
                headers={"Authorization": "Bearer redirect-test-secret"},
                method="POST",
            )
            with self.assertRaises(ProviderRequestError):
                OpenAICompatibleChatProvider._https_transport(request, 2.0, 1024)
            self.assertEqual([path for path, _auth in source_hits], ["/start"])
            self.assertEqual(source_hits[0][1], "Bearer redirect-test-secret")
            self.assertEqual(destination_hits, [])
        finally:
            source.shutdown()
            source_thread.join(timeout=2)
            source.server_close()
            destination.shutdown()
            destination_thread.join(timeout=2)
            destination.server_close()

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
