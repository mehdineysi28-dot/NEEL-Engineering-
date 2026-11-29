"""Fail-closed test execution for a bounded source-and-test snapshot.

The host stages a single ZIP input. The sandbox independently validates every
member, extracts only src/, tests/ and scripts/ Python files into private /tmp, then runs
fixed unittest discovery. No shell, network, host fallback, or Git capability.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePosixPath
from typing import Mapping

from .docker_sandbox import DockerSandbox
from .sandbox import (
    MAX_INPUT_FILE_BYTES,
    BubblewrapSandbox,
    SandboxPolicyError,
    SandboxUnavailable,
)

_TEST_NAME = re.compile(r"^test_[A-Za-z0-9_]{1,120}\.py$")
_REPOSITORY_PATH = re.compile(r"^(?:src|tests|scripts)/[A-Za-z0-9_.@/-]{1,220}\.py$")
MAX_TEST_FILES = 8
MAX_TEST_FILE_BYTES = 128 * 1024
MAX_TEST_TOTAL_BYTES = 1024 * 1024
MAX_REPOSITORY_FILES = 128
MAX_REPOSITORY_FILE_BYTES = 256 * 1024
MAX_REPOSITORY_TOTAL_BYTES = 8 * 1024 * 1024
_SUPPORTED_SANDBOXES = (BubblewrapSandbox, DockerSandbox)

# This script is constant application code, not model-controlled input.
# The ZIP is treated as hostile even though the host validates it first.
_REPOSITORY_TEST_SCRIPT = r"""
import os, stat, sys, tempfile, zipfile
from pathlib import PurePosixPath
archive = "/workspace/neel-source.zip"
root = tempfile.mkdtemp(prefix="neel-repo-", dir="/tmp")
total = 0
count = 0
with zipfile.ZipFile(archive, "r") as bundle:
    if len(bundle.infolist()) > 128:
        raise SystemExit("repository_file_count_limit_exceeded")
    for item in bundle.infolist():
        name = item.filename
        path = PurePosixPath(name)
        mode = (item.external_attr >> 16) & 0xFFFF
        if (not name or name.startswith("/") or "\\" in name
            or str(path) != name or any(part in ("", ".", "..") for part in path.parts)
            or path.parts[0] not in ("src", "tests", "scripts")
            or path.suffix != ".py" or stat.S_ISLNK(mode)):
            raise SystemExit("repository_archive_path_rejected")
        if item.file_size > 262144:
            raise SystemExit("repository_file_size_limit_exceeded")
        total += item.file_size
        count += 1
        if total > 8388608:
            raise SystemExit("repository_total_size_limit_exceeded")
        target = os.path.join(root, *path.parts)
        os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        data = bundle.read(item)
        if len(data) != item.file_size:
            raise SystemExit("repository_archive_size_mismatch")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
if count == 0 or not os.path.isdir(os.path.join(root, "tests")):
    raise SystemExit("repository_snapshot_missing_tests")
sys.path.insert(0, os.path.join(root, "src"))
sys.path.insert(0, root)
import unittest
loader = unittest.TestLoader()
# Discover from the tests directory itself so repositories do not need
# to turn tests/ into an importable package with an __init__.py file.
suite = loader.discover(os.path.join(root, "tests"), pattern="test_*.py")
if suite.countTestCases() == 0:
    raise SystemExit("repository_snapshot_contains_no_tests")
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
"""


class SandboxedTestRunner:
    """Run bounded standalone unittest files in a fresh verified sandbox."""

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
        """Preflight, then run only fixed unittest discovery; return bounded evidence."""
        self._validate_tests(test_files)
        preflight = self.sandbox.verify_runtime(self.python_executable)
        if preflight.cancelled or preflight.timed_out or preflight.returncode != 0:
            raise SandboxUnavailable("sandbox runtime preflight did not succeed; refusing test execution")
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
            "status": "cancelled" if result.cancelled else "timed_out" if result.timed_out else "passed" if result.returncode == 0 else "failed",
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


class SandboxedRepositoryExecutionAdapter:
    """Adapt the repository runner to IndependentDeveloper's explicit executor API."""

    def __init__(self, runner: "SandboxedRepositoryTestRunner") -> None:
        if not callable(getattr(runner, "run", None)):
            raise TypeError("runner must provide a callable run method")
        self.runner = runner
        self.last_report: dict | None = None
        self.execution_reports: list[dict] = []

    def execute(self, workspace, changed_files) -> dict:
        # Reuse the repository scanner's descriptor-relative no-follow policy;
        # never walk or read candidate paths supplied by the model.
        from .independent_developer import scan_repository

        if not isinstance(changed_files, (list, tuple)) or any(
            not isinstance(path, str) for path in changed_files
        ):
            raise SandboxPolicyError("changed_files_must_be_a_sequence_of_paths")
        snapshot = scan_repository(workspace)
        repository_files = {
            path: content.encode("utf-8")
            for path, content in snapshot.files.items()
            if path.startswith(("src/", "tests/", "scripts/"))
        }
        report = self.runner.run(repository_files)
        self.last_report = report
        self.execution_reports.append(report)
        return {
            "returncode": report["returncode"],
            "stdout": report["stdout"],
            "stderr": report["stderr"],
            "timed_out": bool(report["timed_out"] or report["cancelled"]),
            "output_truncated": report["output_truncated"],
        }


class SandboxedRepositoryTestRunner:
    """Execute tests against the exact bounded src/tests snapshot inside the sandbox."""

    def __init__(self, sandbox: BubblewrapSandbox | DockerSandbox, *, python_executable: str = "/usr/bin/python3") -> None:
        if not isinstance(sandbox, _SUPPORTED_SANDBOXES):
            raise TypeError("sandbox must be a verified BubblewrapSandbox or DockerSandbox instance")
        if python_executable not in sandbox.policy.allowed_executables:
            raise SandboxPolicyError("python_executable_must_be_explicitly_allowlisted")
        self.sandbox = sandbox
        self.python_executable = python_executable

    @staticmethod
    def _archive(repository_files: Mapping[str, bytes]) -> bytes:
        if not isinstance(repository_files, Mapping) or not repository_files:
            raise SandboxPolicyError("repository_snapshot_required")
        if len(repository_files) > MAX_REPOSITORY_FILES:
            raise SandboxPolicyError("repository_file_count_limit_exceeded")
        total = 0
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, content in sorted(repository_files.items()):
                if (not isinstance(name, str) or not _REPOSITORY_PATH.fullmatch(name)
                    or str(PurePosixPath(name)) != name
                    or any(part in ("", ".", "..") for part in PurePosixPath(name).parts)):
                    raise SandboxPolicyError("repository_path_not_allowlisted")
                if not isinstance(content, bytes):
                    raise SandboxPolicyError("repository_file_content_must_be_bytes")
                if len(content) > MAX_REPOSITORY_FILE_BYTES:
                    raise SandboxPolicyError("repository_file_size_limit_exceeded")
                total += len(content)
                if total > MAX_REPOSITORY_TOTAL_BYTES:
                    raise SandboxPolicyError("repository_snapshot_size_limit_exceeded")
                archive.writestr(name, content)
        payload = buffer.getvalue()
        if len(payload) > MAX_INPUT_FILE_BYTES:
            raise SandboxPolicyError("repository_archive_size_limit_exceeded")
        return payload

    def run(self, repository_files: Mapping[str, bytes], *, cancel_event=None) -> dict:
        """Preflight, stage a ZIP as one bounded input, and run fixed repo discovery."""
        payload = self._archive(repository_files)
        preflight = self.sandbox.verify_runtime(self.python_executable)
        if preflight.cancelled or preflight.timed_out or preflight.returncode != 0:
            raise SandboxUnavailable("sandbox runtime preflight did not succeed; refusing repository test execution")
        result = self.sandbox.run_with_input_files(
            self.python_executable,
            ["-B", "-c", _REPOSITORY_TEST_SCRIPT],
            {"neel-source.zip": payload},
            cancel_event=cancel_event,
        )
        return {
            "schema_version": 1,
            "runner": "neel_sandboxed_repository_tests",
            "sandbox_backend": "docker" if isinstance(self.sandbox, DockerSandbox) else "bubblewrap",
            "status": "cancelled" if result.cancelled else "timed_out" if result.timed_out else "passed" if result.returncode == 0 else "failed",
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
            "repository_file_count": len(repository_files),
            "repository_files": sorted(repository_files),
            "archive_sha256": __import__("hashlib").sha256(payload).hexdigest(),
        }
