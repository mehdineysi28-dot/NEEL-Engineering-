import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from neel_core.docker_sandbox import DockerSandbox, DockerSandboxConfig, create_sandbox
from neel_core.sandbox import SandboxPolicy, SandboxPolicyError, SandboxUnavailable


class DockerSandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        self.python = Path(sys.executable)
        self.policy = SandboxPolicy(
            allowed_executables=(str(self.python),),
            timeout_seconds=5,
            memory_limit_bytes=128 * 1024 * 1024,
            cpu_seconds=3,
            max_output_bytes=4096,
            max_processes=4,
            max_open_files=32,
        )

    def tearDown(self):
        self.temp.cleanup()

    def make_sandbox(self):
        with patch("neel_core.docker_sandbox.shutil.which", return_value="/usr/bin/docker"):
            return DockerSandbox(self.root, self.policy)

    def test_missing_docker_fails_closed(self):
        with patch("neel_core.docker_sandbox.shutil.which", return_value=None):
            with self.assertRaises(SandboxUnavailable):
                DockerSandbox(self.root, self.policy)

    def test_command_enforces_network_filesystem_capability_and_resource_limits(self):
        sandbox = self.make_sandbox()
        with tempfile.TemporaryDirectory(dir=sandbox.workspace) as task:
            command = sandbox._build_command(
                str(self.python),
                ("-I", "-S", "-B", "/workspace/main.py"),
                task,
                "neel-task-0123456789abcdef0123",
            )
        joined = " ".join(command)
        for required in (
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true", "--pids-limit 4",
            "--memory 134217728", "--memory-swap 134217728",
            "--user 65534:65534", "type=bind", "dst=/workspace,readonly",
            "--tmpfs /tmp:rw,noexec,nosuid,nodev,size=128m,mode=1777",
            "--ulimit cpu=3:3", "--ulimit fsize=4096:4096",
            "--ulimit nofile=32:32",
        ):
            self.assertIn(required, joined)
        self.assertNotIn("/var/run/docker.sock", joined)
        self.assertNotIn("--privileged", joined)

    def test_command_rejects_non_python_or_unapproved_program(self):
        sandbox = self.make_sandbox()
        with tempfile.TemporaryDirectory(dir=sandbox.workspace) as task:
            with self.assertRaises(SandboxPolicyError):
                sandbox._build_command("/usr/bin/true", (), task, "neel-task-0123456789abcdef0123")
            with self.assertRaises(SandboxPolicyError):
                sandbox._build_command(str(self.python), ("bad\x00arg",), task, "neel-task-0123456789abcdef0123")

    def test_image_reference_rejects_option_injection(self):
        with self.assertRaises(SandboxPolicyError):
            DockerSandboxConfig(image="--privileged")

    def test_factory_requires_explicit_supported_backend(self):
        with self.assertRaises(SandboxPolicyError):
            create_sandbox(self.root, self.policy, backend="host")
        with patch("neel_core.docker_sandbox.shutil.which", return_value="/usr/bin/docker"):
            self.assertIsInstance(create_sandbox(self.root, self.policy, backend="docker"), DockerSandbox)


if __name__ == "__main__":
    unittest.main()
