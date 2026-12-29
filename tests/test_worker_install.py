"""Offline tests for isolated worker packaging and lifecycle."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from tools import workerctl as ctl


class InstallTests(unittest.TestCase):
    def test_wheels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            wheel = path / "runtime.whl"
            wheel.write_bytes(b"approved")
            expected = {hashlib.sha256(b"approved").hexdigest()}
            self.assertEqual(ctl.wheels(path, expected), [wheel])
            wheel.write_bytes(b"different")
            with self.assertRaises(ValueError):
                ctl.wheels(path, expected)
            wheel.unlink()
            with self.assertRaises(ValueError):
                ctl.wheels(path, expected)

    def test_unrelated_files_stay_out_of_context(self):
        from unittest.mock import patch

        def inspect(*args):
            if args[0] == "build":
                self.assertEqual(args[args.index("--network") + 1], "none")
                stage = Path(args[-1])
                self.assertEqual(
                    {
                        str(p.relative_to(stage))
                        for p in stage.rglob("*")
                        if p.is_file()
                    },
                    {
                        "worker/Dockerfile",
                        "worker/requirements.txt",
                        "dev/worker.py",
                        "dev/nano.py",
                        "dev/https_worker.py",
                        "runtime.whl",
                    },
                )
            return "built"

        with tempfile.TemporaryDirectory() as folder:
            wheel = Path(folder) / "runtime.whl"
            wheel.touch()
            (Path(folder) / "unrelated").touch()
            with (
                patch.object(ctl, "wheels", return_value=[wheel]),
                patch.object(ctl, "docker", side_effect=inspect) as runner,
                patch("builtins.print"),
            ):
                ctl.build(Path(folder))
                self.assertEqual(runner.call_count, 2)

    def test_private_bind_requires_explicit_client(self):
        host, client = (bytes([10, 0, 0, i]) for i in (2, 3))
        from ipaddress import IPv4Address

        host, client = map(lambda ip: str(IPv4Address(ip)), (host, client))
        self.assertEqual(ctl.network(None, None), ["--network", "none"])
        for a, b in (
            (host, None),
            (None, client),
            (host, host),
            ("localhost", client),
            ("0", client),
        ):
            with self.assertRaises(ValueError):
                ctl.network(a, b)
        args = ctl.network(host, client)
        self.assertIn("WORKER_CLIENT=" + client, args)
        self.assertIn("WORKER_BIND=" + host, args)

    def test_preserve_foreign_resources(self):
        from unittest.mock import patch

        with patch.object(ctl, "docker", return_value="foreign"):
            with self.assertRaises(ValueError):
                ctl.owned("container", ctl.NAME)

    def test_install_preserves_state_and_only_mounts_model(self):
        from unittest.mock import patch

        calls = []

        def run(*args):
            calls.append(args)
            if args[:2] == ("image", "inspect"):
                return "2 sha256:" + "a" * 64
            if args[:2] == ("volume", "ls"):
                return ctl.VOLUME
            if args[:2] == ("volume", "inspect"):
                return "1"
            return ""

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "model_int8.onnx").touch()
            (path / "unrelated").touch()
            with (
                patch.object(ctl, "docker", side_effect=run),
                patch.object(ctl, "wait_ready"),
            ):
                ctl.install(path, None, None)
                self.assertNotIn("WORKER_EVALUATION=1", calls[-1])
                ctl.install(path, None, None, evaluation=True)
                self.assertIn("WORKER_EVALUATION=1", calls[-1])
        self.assertFalse(any(c[:2] == ("volume", "create") for c in calls))
        args = calls[-1]
        self.assertEqual(args[0], "run")
        self.assertIn(ctl.VOLUME + ":/state", args)
        self.assertIn("unless-stopped", args)
        self.assertIn("--pull=never", args)
        self.assertIn("--read-only", args)
        self.assertIn("--health-cmd", args)
        self.assertEqual(args.count("--mount"), 1)
        self.assertTrue(
            args[args.index("--mount") + 1].endswith(
                "dst=/models/model_int8.onnx,readonly"
            )
        )
