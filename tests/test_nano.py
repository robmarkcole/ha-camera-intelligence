"""Offline negative and boundary tests. No weights or external runtime required."""

import hashlib
import io
import os
import struct
import unittest
from unittest.mock import Mock, patch

from dev import nano, worker
from tools import ha_lab, pi_bench


class NanoTests(unittest.TestCase):
    def test_small_is_explicit_and_stays_selected_after_reconnect(self):
        for mode in ("int8", "small"):
            with (
                patch.object(
                    pi_bench, "worker_payload", return_value=b"data"
                ) as payload,
                patch.object(pi_bench, "connect", return_value=(None, 0, 0)) as connect,
            ):
                options = {} if mode == "int8" else {"mode": mode}
                relay = ha_lab.Relay("fixture", False, **options)
                relay.start()
                relay.start()
                payload.assert_called_once_with(mode)
                self.assertEqual(len(connect.call_args_list), 2)
                for call in connect.call_args_list:
                    self.assertEqual(call.args[2:4], (mode, b"data"))
        self.assertEqual(nano.artifacts("small")[-1][0], "small_448_int8.onnx")
        with self.assertRaises(ValueError):
            ha_lab.run(model="small")
        with self.assertRaises(ValueError):
            ha_lab.run("fixture", model="small", regions=True)
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", "small", multi=True, regions=True)
        for scenes in (False, True):
            command = pi_bench.worker_command(
                "fixture", "small", multi=True, scenes=scenes
            )
            self.assertIn("temporal=" + str(not scenes), command[-1])

    def test_small_runtime_shape_and_thread_count(self):
        ort = Mock()
        session = ort.InferenceSession.return_value
        session.get_providers.return_value = ["CPUExecutionProvider"]
        input_spec = Mock(shape=[1, 3, 384, 384])
        session.get_inputs.return_value = [input_spec]
        with self.assertRaises(RuntimeError):
            nano.build_detector("small", b"", ort, None, None, True, None)
        input_spec.shape = [1, 3, 448, 448]
        nano.build_detector("small", b"", ort, None, None, True, None)
        self.assertEqual(ort.SessionOptions.return_value.intra_op_num_threads, 3)
        ort.SessionOptions.return_value.add_free_dimension_override_by_name.assert_not_called()
        nano.build_detector("int8", b"", ort, None, None, True, None)
        self.assertEqual(ort.SessionOptions.return_value.intra_op_num_threads, 4)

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
