"""In-memory protocol regressions. No network access or stored frames."""

import hashlib
import io
import shlex
import struct
import unittest
from unittest.mock import patch

from dev import worker
from tools import pi_bench


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.frames = (b"generated-a", b"generated-b")
        fixtures = tuple(hashlib.sha256(data).hexdigest() for data in self.frames)
        self.enterContext(patch.object(worker, "FIXTURES", fixtures))

    def test_two_correlated_observations(self):
        requests = b"".join(
            worker.request(index + 1, frame, index)
            for index, frame in enumerate(self.frames)
        )
        out = io.BytesIO()
        worker.serve(io.BytesIO(requests), out)
        out.seek(0)
        self.assertEqual(out.read(4), worker.READY)
        for number, label in enumerate(("person", "vehicle"), 1):
            packet = out.read(worker.REPLY.size)
            self.assertEqual(worker.response(packet, number, number - 1)[0], label)
        self.assertEqual(out.read(), b"")

    def test_unknown_frame_blocked_at_both_ends(self):
        with self.assertRaises(ValueError):
            worker.request(1, b"unknown", 0)
        with self.assertRaises(ValueError):
            worker.request(1, self.frames[0], 1)
        out = io.BytesIO()
        with self.assertRaises(ValueError):
            worker.serve(io.BytesIO(worker.REQUEST.pack(1, 1) + b"x"), out)
        self.assertEqual(out.getvalue(), worker.READY)

    def test_length_checked_before_read(self):
        for size in (0, worker.MAX_BYTES + 1):
            source = io.BytesIO(worker.REQUEST.pack(1, size) + b"x")
            with self.assertRaises(ValueError):
                worker.serve(source, io.BytesIO())
            self.assertEqual(source.read(), b"x")

    def test_truncated_packets(self):
        with self.assertRaises(EOFError):
            worker.serve(io.BytesIO(worker.REQUEST.pack(1, 10) + b"x"), io.BytesIO())
        with self.assertRaises(struct.error):
            worker.serve(io.BytesIO(b"x"), io.BytesIO())
        with self.assertRaises(struct.error):
            worker.response(b"x", 1, 0)

    def test_replay_fails_closed_then_fresh_session_recovers(self):
        request = worker.request(1, self.frames[0], 0)
        out = io.BytesIO()
        with self.assertRaises(ValueError):
            worker.serve(io.BytesIO(request * 2), out)
        self.assertEqual(len(out.getvalue()), len(worker.READY) + worker.REPLY.size)
        worker.serve(io.BytesIO(request), io.BytesIO())

    def test_replies_cannot_cross_requests(self):
        packet = worker.REPLY.pack(1, 0, 0, 1, 1, 1)
        with self.assertRaises(ValueError):
            worker.response(packet, 2, 0)
        with self.assertRaises(ValueError):
            worker.response(packet, 1, 1)
        with self.assertRaises(ValueError):
            worker.response(worker.REPLY.pack(1, 0, 1, 1, 1, 1), 1, 0)


class LabTests(unittest.TestCase):
    def test_ssh_destination_is_one_argument(self):
        for invalid in ("", "-V", "host name", "host\n", "host;exit", "host/child"):
            with self.assertRaises(ValueError):
                pi_bench.worker_command(invalid)
        cmd = pi_bench.worker_command("fixture")
        self.assertEqual(cmd[-2], "fixture")
        self.assertIn("StrictHostKeyChecking=yes", cmd)
        self.assertIn("ClearAllForwardings=yes", cmd)
        self.assertIn("ForwardAgent=no", cmd)
        self.assertEqual(cmd[cmd.index("-S") + 1], "none")
        sandbox = shlex.split(cmd[-1].split("&& exec ")[1])
        self.assertEqual(sandbox[0], "bwrap")
        self.assertIn("--unshare-all", sandbox)
        self.assertIn("--die-with-parent", sandbox)
        self.assertIn("--clearenv", sandbox)
        self.assertNotIn("--share-net", sandbox)
        self.assertNotIn("--bind", sandbox)

    def test_container_keeps_network_disabled(self):
        cmd = pi_bench.ha_command("unix:///fixture.sock")
        self.assertIn("--network=none", cmd)
        self.assertIn("--read-only", cmd)
        self.assertFalse(
            any(arg.startswith(("--volume", "--mount", "--publish")) for arg in cmd)
        )
        with self.assertRaises(SystemExit):
            pi_bench.ha_command("tcp://fixture")
