import unittest
from unittest.mock import patch

from scripts.neel_provider_preflight import build_report


class ProviderPreflightTests(unittest.TestCase):
    def test_missing_configuration_fails_closed_without_exposing_values(self):
        report = build_report({})
        self.assertEqual(report["status"], "blocked_missing_configuration")
        self.assertEqual(len(report["missing_settings"]), 3)
        self.assertFalse(report["network_accessed"])
        self.assertFalse(report["live_request_performed"])
        self.assertFalse(report["provider_activated"])

    def test_valid_configuration_does_not_activate_without_owner_approval(self):
        env = {
            "NEEL_MODEL_ENDPOINT": "https://provider.example.test/v1/chat/completions",
            "NEEL_MODEL_API_KEY": "secret-value-never-serialize",
            "NEEL_MODEL_NAME": "test-model",
        }
        report = build_report(env)
        serialized = str(report)
        self.assertEqual(report["status"], "configuration_valid")
        self.assertEqual(report["activation_status"], "blocked_owner_approval_required")
        self.assertNotIn("secret-value-never-serialize", serialized)
        self.assertNotIn("provider.example.test", serialized)
        self.assertFalse(report["network_accessed"])
        self.assertFalse(report["live_request_performed"])
        self.assertFalse(report["provider_activated"])

    def test_valid_configuration_with_approval_is_still_not_activated_by_preflight(self):
        env = {
            "NEEL_MODEL_ENDPOINT": "https://provider.example.test/v1/chat/completions",
            "NEEL_MODEL_API_KEY": "secret",
            "NEEL_MODEL_NAME": "test-model",
            "NEEL_LIVE_PROVIDER_APPROVED": "true",
        }
        report = build_report(env)
        self.assertEqual(report["activation_status"], "approved_but_not_activated")
        self.assertFalse(report["provider_activated"])
        self.assertFalse(report["live_request_performed"])
        self.assertFalse(report["network_accessed"])

    def test_invalid_http_endpoint_is_rejected(self):
        env = {
            "NEEL_MODEL_ENDPOINT": "http://provider.example.test/v1/chat/completions",
            "NEEL_MODEL_API_KEY": "secret",
            "NEEL_MODEL_NAME": "test-model",
        }
        report = build_report(env)
        self.assertEqual(report["status"], "blocked_invalid_configuration")
        self.assertFalse(report["configuration_valid"])
        self.assertFalse(report["network_accessed"])

    def test_transport_is_never_called(self):
        env = {
            "NEEL_MODEL_ENDPOINT": "https://provider.example.test/v1/chat/completions",
            "NEEL_MODEL_API_KEY": "secret",
            "NEEL_MODEL_NAME": "test-model",
        }
        with patch("scripts.neel_provider_preflight.OpenAICompatibleChatProvider.complete") as complete:
            report = build_report(env)
            complete.assert_not_called()
            self.assertEqual(report["status"], "configuration_valid")
            self.assertFalse(report["network_accessed"])


if __name__ == "__main__":
    unittest.main()
