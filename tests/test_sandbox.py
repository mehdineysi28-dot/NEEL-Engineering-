import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from neel_core.sandbox import (
    BubblewrapSandbox, SandboxError, SandboxUnavailableError,
)


class BubblewrapSandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sandbox = BubblewrapSandbox(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_existing_real_directory(self):
        with self.assertRaises(SandboxError):
            BubblewrapSandbox(self.root / "missing")
        link = self.root / "link"
        target = self.root / "target"
        target.mkdir()
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(SandboxError):
            BubblewrapSandbox(link)

    def test_rejects_relative_shell_and_parent_traversal_commands(self):
        for argv in (["python"], ["/bin/sh", "-c", "echo unsafe"], ["/usr/bin/../bin/python3"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                self.sandbox._validate_argv(argv)

    def test_rejects_malformed_and_oversized_arguments(self):
        for argv in ([], ["/usr/bin/python3", "bad\x00arg"], ["/usr/bin/python3", "x" * 8193]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                self.sandbox._validate_argv(argv)
        with self.assertRaises(ValueError):
            self.sandbox._validate_argv(["/usr/bin/python3"] * 129)

    def test_fails_closed_when_bubblewrap_is_missing(self):
        with patch("neel_core.sandbox.shutil.which", return_value=None):
            with self.assertRaises(SandboxUnavailableError):
                self.sandbox.run(["/usr/bin/python3", "-c", "print('must-not-run')"])

    def test_command_has_network_namespace_and_only_workspace_writable_bind(self):
        command = self.sandbox._build_command("/usr/bin/bwrap", ("/usr/bin/python3", "-c", "print(1)"))
        self.assertIn("--unshare-all", command)
        self.assertIn("--die-with-parent", command)
        self.assertIn("--ro-bind", command)
        self.assertIn("--bind", command)
        bind_index = command.index("--bind")
        self.assertEqual(command[bind_index + 1], str(self.root))
        self.assertEqual(command[bind_index + 2], "/workspace")
        self.assertEqual(command[-4:], ["-c", "print(1)"][-4:]) if False else None
        self.assertEqual(command[-3:], ["/usr/bin/python3", "-c", "print(1)"])

    def test_bounds_timeout_and_output_configuration(self):
        with self.assertRaises(ValueError):
            BubblewrapSandbox(self.root, timeout_seconds=0)
        with self.assertRaises(ValueError):
            BubblewrapSandbox(self.root, max_output_bytes=0)


if __name__ == "__main__":
    unittest.main()
