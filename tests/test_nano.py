"""Offline negative and boundary tests. No weights or external runtime required."""

import hashlib
import io
import os
import struct
import unittest
from unittest.mock import patch

from dev import nano, worker
from tools import pi_bench


class NanoTests(unittest.TestCase):
    def test_only_pinned_artifacts(self):
        data = b"generated fixture"
        expected = hashlib.sha256(data).hexdigest()
        packet = struct.pack("!I", len(data)) + data
        self.assertEqual(nano.receive(io.BytesIO(packet), expected), data)
        with self.assertRaises(ValueError):
            nano.receive(io.BytesIO(packet), nano.MODELS["int8"][1])
        with self.assertRaises(EOFError):
            nano.receive(io.BytesIO(packet[:-1]), expected)
        for size in (0, nano.LIMIT + 1):
            with self.assertRaises(ValueError):
                nano.receive(io.BytesIO(struct.pack("!I", size)), expected)

    def test_providers_never_imported_without_opt_out(self):
        with patch.dict(os.environ, {"ORT_DISABLE_TELEMETRY": "0"}):
            with self.assertRaises(RuntimeError):
                nano.load("int8")
        for mode in nano.MODELS:
            cmd = pi_bench.worker_command("fixture", mode)[-1]
            self.assertIn("--setenv ORT_DISABLE_TELEMETRY 1", cmd)
            self.assertIn("--unshare-all", cmd)
            self.assertNotIn("--share-net", cmd)
            self.assertIn(
                "--network=none", pi_bench.ha_command("unix:///fixture.sock", mode)
            )
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", "other")

    def test_temporal_floor_retains_negative_logits_only_in_candidate_range(self):
        for index in range(len(nano.CLASSES)):
            logits = [-2] * len(nano.CLASSES)
            self.assertEqual(nano.classify(logits, nano.CANDIDATE)[0], 2)
            logits[index] = -1
            self.assertEqual(nano.classify(logits)[0], 2)
            kind, score = nano.classify(logits, nano.CANDIDATE)
            self.assertEqual(kind, int(index != 0))
            self.assertTrue(0.25 < score < 0.5)

    def test_labels_and_threshold(self):
        self.assertEqual(nano.classify([0, -1, -1, -1, -1]), (0, 0.5))
        self.assertEqual(nano.classify([-1, -1, -1, 1, -1])[0], 1)
        self.assertEqual(nano.classify([-1000] * 5), (2, 0.0))
        for bad in ([], [float("nan")] * 5, [float("inf")] * 5):
            with self.assertRaises(ValueError):
                nano.classify(bad)

    def test_real_mode_cannot_return_a_scripted_detection(self):
        frame = b"generated"
        digest = hashlib.sha256(frame).hexdigest()
        reply = io.BytesIO()

        def empty(content):
            self.assertEqual(content, frame)
            return 2, 0.1, (1, 2, 3, 4)

        with patch.object(worker, "FIXTURES", ("", "", digest)):
            worker.serve(io.BytesIO(worker.request(1, frame, 2)), reply, empty)
        packet = reply.getvalue()[len(worker.READY) :]
        label, _, _, _, stages, score = worker.nano_response(packet, 1, 2)
        self.assertEqual(label, "none")
        self.assertEqual(stages["inference"], 3)
        self.assertAlmostEqual(score, 0.1)
        for index, value in (
            (0, 2),
            (1, 3),
            (2, 4),
            (3, 0),
            (9, 0),
            (11, float("nan")),
        ):
            values = list(worker.NANO_REPLY.unpack(packet))
            values[index] = value
            with self.assertRaises(ValueError):
                worker.nano_response(worker.NANO_REPLY.pack(*values), 1, 2)

    def test_no_inference_before_fixture_validation(self):
        frame = b"untrusted"
        stream = io.BytesIO(worker.REQUEST.pack(1, len(frame)) + frame)
        with self.assertRaises(ValueError):
            worker.serve(stream, io.BytesIO(), self.fail)
