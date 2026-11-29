"""Fixed-command Python test runner over NEEL's verified sandbox boundary.

Only unittest discovery is exposed. Callers cannot choose a shell, command,
module, working directory, environment, or arbitrary interpreter arguments.
A failed sandbox preflight blocks the test run; there is no host fallback.
"""
from __future__ import annotations

import re
from typing import Mapping

from .docker_sandbox import DockerSandbox
from .sandbox import (
    MAX_INPUT_FILES,
    BubblewrapSandbox,
    SandboxPolicyError,
    SandboxUnavailable,
)

_TEST_NAME = re.compile(r"^test_[A-Za-z0-9_]{1,120}\\.py$")
MAX_TEST_FILES = MAX_INPUT_FILES
MAX_TEST_FILE_BYTES = 128 * 1024
MAX_TEST_TOTAL_BYTES = 1024 * 1024
_SUPPORTED_SANDBOXES = (BubblewrapSandbox, DockerSandbox)


class SandboxedTestRunner:
    """Run bounded unittest files in a fresh no-network Docker/Bubblewrap sandbox."""

    def __init__(self, sandbox: BubblewrapSandbox | DockerSandbox, *, python_executable: str = "/usr/bin/python3") -> None:
        if not isinstance(sandbox, _SUPPORTED_SANDBOXES):
            raise TypeError("sandbox must be a verified BubblewrapSandbox or DockerSandbox instance")
        if python_executable not in sandbox.policy.allowed_executables:
            raise SandboxPolicyError("python_executable_must_be_explicitly_allowlisted")
        self.sandbox = sandbox
        self.python_executable = python_executable

    @staticmethod
    def _validate_tests(test_files: Mapping[str, bytes]) -> None:
        if not isinstance(test_files, Mapping) or not test_files:
            raise SandboxPolicyError("at least one test file is required")
        if len(test_files) > MAX_TEST_FILES:
            raise SandboxPolicyError("test_file_count_limit_exceeded")
        total = 0
        for name, content in test_files.items():
            if not isinstance(name, str) or not _TEST_NAME.fullmatch(name):
                raise SandboxPolicyError("test_file_name_not_allowlisted")
            if not isinstance(content, bytes):
                raise SandboxPolicyError("test_file_content_must_be_bytes")
            if len(content) > MAX_TEST_FILE_BYTES:
                raise SandboxPolicyError("test_file_size_limit_exceeded")
            total += len(content)
            if total > MAX_TEST_TOTAL_BYTES:
                raise SandboxPolicyError("test_bundle_size_limit_exceeded")

    def run(self, test_files: Mapping[str, bytes], *, cancel_event=None) -> dict:
        """Preflight, then run only unittest discovery; return bounded evidence."""
        self._validate_tests(test_files)
        preflight = self.sandbox.verify_runtime(self.python_executable)
        # A backend must prove a successful isolated launch before receiving
        # any test payload. Never interpret a returned failure as permission
        # to continue, and never fall back to host execution.
        if preflight.cancelled or preflight.timed_out or preflight.returncode != 0:
            raise SandboxUnavailable(
                "sandbox runtime preflight did not succeed; refusing test execution"
            )
        result = self.sandbox.run_with_input_files(
            self.python_executable,
            ["-B", "-m", "unittest", "discover", "-s", "/workspace", "-p", "test_*.py", "-v"],
            test_files,
            cancel_event=cancel_event,
        )
        return {
            "schema_version": 1,
            "runner": "neel_sandboxed_unittest",
            "sandbox_backend": "docker" if isinstance(self.sandbox, DockerSandbox) else "bubblewrap",
            "status": (
                "cancelled" if result.cancelled else
                "timed_out" if result.timed_out else
                "passed" if result.returncode == 0 else
                "failed"
            ),
            "preflight": "passed",
            "preflight_returncode": preflight.returncode,
            "returncode": result.returncode,
            "stdout": result.stdout.decode("utf-8", "replace"),
            "stderr": result.stderr.decode("utf-8", "replace"),
            "output_truncated": result.output_truncated,
            "timed_out": result.timed_out,
            "cancelled": result.cancelled,
            "network_access": False,
            "host_fallback": False,
            "test_file_count": len(test_files),
            "test_file_names": sorted(test_files),
        }


