"""Generate invalid examples in memory or a temporary, disconnected repository."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import privacy

MARKER = b"fixture" + b"@" + b"example.invalid"


class PrivacyTests(unittest.TestCase):
    def test_rejected_input_is_never_echoed(self):
        candidates = [
            b"@" + b"fixture",
            b"fixture" + b"@" + b"host",
            b"https:" + b"//fixture.invalid",
            b'"camera.' + b'fixture"',
            b"username" + b"=fixture",
            MARKER,
            b"/" + b"Users" + b"/fixture",
            b"C:" + b"\\Users" + b"\\fixture",
            b".".join([b"192", b"0", b"2", b"1"]),
            b"2001:" + b"db8:" + b":1",
            b"-".join([b"00"] * 6),
            b"camera." + b"local",
            b"rtsp" + b"://fixture",
            b"api_key" + b" = 'redacted'",
            b"Bearer" + b" synthetic",
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"ghp" + b"_" + b"x" * 30,
            b"lat" + b"=0",
            b"0" * 11,
            b"a" * 101,
            b"\0binary",
            "\u202e".encode(),
            b" " * (privacy.MAX_BYTES + 1),
        ]
        for index, value in enumerate(candidates):
            with self.subTest(index=index):
                with self.assertRaises(privacy.Blocked) as blocked:
                    privacy.scan(value, "fixture")
                self.assertNotIn(value, str(blocked.exception).encode())

    def test_paths(self):
        for name in (
            b".env",
            b"config/secrets.yaml",
            b"image.jpg",
            b"state.db",
            b"weights.onnx",
            b"clip.mp4",
            b"archive.zip",
            b"notes.log",
            b"requirements.txt",
            b".github/workflows/unreviewed.yml",
        ):
            with self.assertRaises(privacy.Blocked):
                privacy.check_path(name)
        privacy.check_path(b"docs/OVERVIEW.md")

    def test_public_project_address_only(self):
        privacy.scan(privacy.EMAIL.encode(), "fixture")
        with self.assertRaises(privacy.Blocked):
            privacy.scan(b"other" + privacy.EMAIL.encode(), "fixture")


class HookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": tmp.name,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", privacy.NAME)
        self.git("config", "user.email", privacy.EMAIL)
        self.git("commit", "--allow-empty", "-qm", "Start")
        (self.root / "tools").mkdir()
        (self.root / "tools/privacy.py").write_bytes(
            (privacy.ROOT / "tools/privacy.py").read_bytes()
        )
        self.file = self.root / "fixture.md"

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, env=self.env)

    def hook(self, name, *args, stdin=b"", blocked=True):
        process = subprocess.run(
            [privacy.ROOT / ".githooks" / name, *args],
            input=stdin,
            cwd=self.root,
            env=self.env,
            capture_output=True,
        )
        self.assertNotIn(MARKER, process.stderr + process.stdout)
        self.assertEqual(process.returncode, int(blocked))
        if blocked:
            self.assertIn(b"Privacy check blocked", process.stderr)

    def test_staged_leak_survives_worktree_cleanup(self):
        self.file.write_bytes(MARKER)
        self.git("add", "fixture.md")
        self.file.write_text("clean")
        self.hook("pre-commit")
        self.git("add", "fixture.md")
        self.hook("pre-commit", blocked=False)

    def test_rejects_link(self):
        self.file.symlink_to("README.md")
        self.git("add", "fixture.md")
        self.hook("pre-commit")

    def test_rejects_attribution_and_message(self):
        self.git("config", "user.name", "Fixture")
        self.hook("pre-commit")
        self.file.write_bytes(MARKER)
        self.hook("commit-msg", "fixture.md")

    def push(self, blocked):
        ref = b"refs/heads/fixture"
        oid = self.git("rev-parse", "HEAD").strip()
        self.hook(
            "pre-push",
            stdin=b" ".join([ref, oid, ref, b"0" * 40]) + b"\n",
            blocked=blocked,
        )

    def test_deleted_file_still_in_history(self):
        self.push(False)
        self.file.write_bytes(MARKER)
        self.git("add", "fixture.md")
        self.git("commit", "-qm", "Temporary fixture")
        self.git("rm", "-q", "fixture.md")
        self.git("commit", "-qm", "Cleanup")
        self.push(True)

    def test_committed_message(self):
        self.git("commit", "--allow-empty", "-qm", MARKER.decode())
        self.push(True)

    def test_committed_identity(self):
        self.git("config", "user.name", "Fixture")
        self.git("commit", "--allow-empty", "-qm", "Change")
        self.push(True)
