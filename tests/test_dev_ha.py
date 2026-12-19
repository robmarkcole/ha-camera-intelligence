import unittest
from unittest.mock import patch

from tools import dev_ha


class IsolationTests(unittest.TestCase):
    def test_no_host_bindings_or_network(self):
        cmd = dev_ha.command("unix:///fixture.sock")
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--pull=never", cmd)
        self.assertIn("--rm", cmd)
        self.assertIn("--cap-drop=ALL", cmd)
        self.assertEqual(cmd.count("--tmpfs"), 2)
        for arg in cmd:
            self.assertFalse(
                arg.startswith(
                    (
                        "--mount",
                        "--volume",
                        "-v",
                        "-p",
                        "--publish",
                        "--env",
                        "--privileged",
                    )
                )
            )
        self.assertEqual(cmd[-4:], [dev_ha.IMAGE, "-I", "-B", "-"])

    def test_remote_daemon_rejected(self):
        with self.assertRaises(SystemExit):
            dev_ha.command("tcp://fixture")

    @patch("tools.dev_ha.subprocess.check_output")
    def test_no_target_arguments(self, docker):
        with self.assertRaises(SystemExit):
            dev_ha.main(["--url", "fixture"])
        docker.assert_not_called()
