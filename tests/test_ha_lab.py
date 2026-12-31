"""Lab isolation and reconnect tests without HA, network or camera hardware."""

import io
import json
from zipfile import ZipFile
import os
import unittest
from unittest.mock import patch

from dev import scene_wire, worker
from tools import ha_lab, package_component, pi_bench, privacy


class LabBoundaryTests(unittest.TestCase):
    def test_marketplace_contract(self):
        path = b"custom_components/camera_intelligence/manifest.json"
        privacy.check_path(b"hacs.json")
        metadata = json.loads((privacy.ROOT / "hacs.json").read_bytes())
        with ZipFile(io.BytesIO(package_component.archive())) as package:
            raw = package.read(path.decode())
        manifest = json.loads(raw)
        self.assertEqual(metadata["name"], manifest["name"])
        self.assertEqual(metadata["homeassistant"], "2026.12.2")
        self.assertEqual(manifest["version"], "0.5.0b1")
        self.assertEqual(
            manifest["issue_tracker"], manifest["documentation"] + "/issues"
        )
        self.assertEqual(len(manifest["codeowners"]), 1)
        for extra in (
            b'"codeowners": [],',
            b'"other": ' + json.dumps(manifest["documentation"]).encode() + b",",
        ):
            with self.assertRaises(privacy.Blocked):
                privacy.scan(
                    raw.replace(b"{", b"{" + extra, 1), privacy.check_path(path)
                )
        for field in ("codeowners", "documentation", "issue_tracker"):
            value = manifest[field]
            value = (value[0] if isinstance(value, list) else value).encode()
            with self.assertRaises(privacy.Blocked):
                privacy.scan(
                    raw.replace(value, value + b"other"), privacy.check_path(path)
                )
            with self.assertRaises(privacy.Blocked):
                privacy.scan(raw, "fixture")

    def test_archive_is_repeatable_and_self_contained(self):
        raw = package_component.archive()
        self.assertEqual(raw, package_component.archive())
        with ZipFile(io.BytesIO(raw)) as package:
            prefix = package_component.PREFIX
            self.assertEqual(
                set(package.namelist()),
                {
                    prefix + path
                    for path in (
                        "__init__.py",
                        "camera" + ".py",
                        "binary_sensor.py",
                        "event.py",
                        "sensor.py",
                        "pairing.py",
                        "const.py",
                        "config_flow.py",
                        "scheduler.py",
                        "entity.py",
                        "diagnostics.py",
                        "manifest.json",
                        "translations/en.json",
                    )
                },
            )
            translations = json.loads(package.read(prefix + "translations/en.json"))
            for flow, step in (("config", "user"), ("options", "init")):
                fields = translations[flow]["step"][step]["data"]
                self.assertTrue({"camera", "model"} <= fields.keys())

    def test_switch_requires_verified_payload_before_closing_worker(self):
        with patch.object(pi_bench, "worker_payload", return_value=b"nano"):
            relay = ha_lab.Relay("fixture", False)
        stopped = []
        relay.stack.callback(stopped.append, True)
        with patch.object(pi_bench, "worker_payload", side_effect=ValueError):
            with self.assertRaises(ValueError):
                relay.switch(2)
        self.assertFalse(stopped)
        with (
            patch.object(pi_bench, "worker_payload", return_value=b"small"),
            patch.object(relay, "start") as start,
        ):
            relay.switch(2)
            start.assert_called_once()
        self.assertEqual(stopped, [True])
        self.assertEqual((relay.mode, relay.payload), ("small", b"small"))
        with self.assertRaises(ValueError):
            relay.switch(0)

    def test_dual_model_lab_excludes_unpaired_and_scored_runs(self):
        for args in (
            {},
            {"target": "fixture", "scenes": True},
            {"target": "fixture", "regions": True},
        ):
            with self.assertRaises(ValueError):
                ha_lab.run(model="both", **args)

    def test_only_reviewed_component_paths_are_allowed(self):
        prefix = b"custom_components/camera_intelligence/"
        for suffix in (b"config_flow.py", b"manifest.json", b"translations/en.json"):
            privacy.check_path(prefix + suffix)
        for suffix in (
            b"secrets.json",
            b"translations/capture.json",
            b"source.jpg",
            b"nested/code.py",
        ):
            with self.assertRaises(privacy.Blocked):
                privacy.check_path(prefix + suffix)
        with self.assertRaises(privacy.Blocked):
            privacy.check_path(b"custom_components/other/manifest.json")

    def test_dev_core_stays_isolated(self):
        cmd = ha_lab.core_command("unix:///fixture.sock", False, True, 0)
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertIn("--log-driver=none", cmd)
        self.assertFalse(
            any(
                arg.startswith(("--mount", "--volume", "--publish", "--env"))
                for arg in cmd
            )
        )
        with self.assertRaises(SystemExit):
            ha_lab.core_command("tcp://fixture", False, False, 0)

    def test_adaptive_only_for_confidence_replay(self):
        args = ("unix:///fixture.sock", False, False, 0)
        for version in (False, "v1", "v2"):
            with self.assertRaises(ValueError):
                ha_lab.core_command(
                    *args, scenes=True, visits=True, held_out=version, adaptive=True
                )
        for adaptive in (False, True):
            cmd = ha_lab.core_command(
                *args, scenes=True, visits=True, held_out="v3", adaptive=adaptive
            )
            self.assertIn(f"ADAPTIVE = 2, 'v3', {adaptive}", cmd[-2])
            self.assertIn("--network=none", cmd)

    def test_unknown_content_never_forwarded(self):
        relay = ha_lab.Relay(None, False)
        with self.assertRaises(ValueError):
            relay.exchange(1, b"unknown")

    def test_partial_disconnect_and_timeout(self):
        read, write = os.pipe()
        with os.fdopen(read, "rb", buffering=0) as reader:
            with os.fdopen(write, "wb", buffering=0) as writer:
                with self.assertRaises(TimeoutError):
                    pi_bench.read_exact(reader, 1, 0.01)
                writer.write(b"x")
            with self.assertRaises(EOFError):
                pi_bench.read_exact(reader, 2, 1)

    @patch("tools.ha_lab.pi_bench.worker_payload", return_value=b"")
    @patch("tools.ha_lab.worker.identify", return_value=2)
    def test_restart_discards_triggering_frame(self, identify, payload):
        relay = ha_lab.Relay("fixture", False)
        with patch.object(relay, "start") as restart:
            reply = relay.exchange(5, b"fixture")
        restart.assert_called_once()
        with self.assertRaises(ValueError):
            worker.object_response(reply, 5, 2, scene_wire)

    @patch("tools.ha_lab.pi_bench.worker_payload", return_value=b"")
    @patch("tools.ha_lab.worker.identify", return_value=2)
    @patch("tools.ha_lab.pi_bench.upload")
    @patch("tools.ha_lab.pi_bench.read_exact")
    def test_relay_validates_before_resequencing(self, read, upload, identify, payload):
        relay = ha_lab.Relay("fixture", False)
        relay.peer = type("Peer", (), {"stdin": io.BytesIO(), "stdout": io.BytesIO()})()
        relay.number = 0
        read.return_value = worker.NANO_REPLY.pack(
            1, 2, 0, 10, 1, 1, 1, 1, 1, 1, 1, 0.9
        ) + scene_wire.pack([(0, 0.9, (0, 0, 1, 1))])
        reply = relay.exchange(10, b"fixture")
        self.assertEqual(worker.object_response(reply, 10, 2, scene_wire)[0], "person")
        stale = relay.exchange(11, b"fixture")
        with self.assertRaises(ValueError):
            worker.object_response(stale, 11, 2, scene_wire)
        self.assertIsNone(relay.peer)
