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
