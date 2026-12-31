"""Offline scoring, protocol and negative-input tests with generated markers."""

import hashlib
import io
import unittest
from unittest.mock import patch

from dev import metrics, nano, scene_wire, worker
from tools import export_scenes, ha_lab, pi_bench


class ScoringTests(unittest.TestCase):
    def test_center_to_corners_and_clipping(self):
        self.assertEqual(nano.target_box((0.25, 0.75, 0.5, 0.5)), (0, 0.5, 0.5, 1))
        self.assertEqual(nano.target_box((0, 1, 1, 1)), (0, 0.5, 0.5, 1))
        with self.assertRaises(ValueError):
            nano.target_box((0, 0, -1, 1))

    def test_class_overlap_duplicates_and_thresholds(self):
        full = (0, 0, 1, 1)
        self.assertEqual(metrics.iou(full, (0, 0, 0.5, 1)), 0.5)
        self.assertEqual(metrics.iou(full, (1, 1, 1, 1)), 0)
        counts = metrics.match(
            [("person", full)],
            [
                ("person", 0.5, (0, 0, 0.5, 1)),
                ("person", 0.9, (0, 0, 0.49, 1)),
                ("person", 0.49, full),
                ("vehicle", 0.99, full),
                ("person", 0.51, full),
            ],
        )
        self.assertEqual(counts["person"], {"tp": 1, "fp": 2})
        self.assertEqual(counts["vehicle"], {"fp": 1})
        self.assertEqual(metrics.match([("vehicle", full)], [])["vehicle"]["fn"], 1)

    def test_mixed_scene_distinguishes_boxes_and_native_label(self):
        annotation = {
            "objects": [("person", (0, 0, 640, 720)), ("vehicle", (640, 0, 1280, 720))],
            "scale": "large",
            "condition": "day",
        }
        predictions = [
            ("person", 0.8, (0, 0, 0.5, 1)),
            ("vehicle", 0.7, (0.5, 0, 1, 1)),
        ]
        report = metrics.score_frames(
            [
                (annotation, predictions, {"person"}),
                ({**annotation, "objects": []}, predictions[:1], {"person"}),
            ]
        )
        self.assertEqual(report["mixed_exact"], 1)
        self.assertEqual(report["all"]["tp"], 2)
        self.assertEqual(report["all"]["fp"], 1)
        self.assertEqual(report["empty_false_alarms"], 1)
        self.assertEqual(report["native_class_set_exact"], 0)
        self.assertEqual(report["native_presence"]["vehicle"]["fn"], 1)
        self.assertIsNone(report["native_presence"]["vehicle"]["precision"])

        self.assertEqual(report["native_mixed_exact"], 0)
        full = metrics.score_frames([(annotation, predictions, {"person", "vehicle"})])
        self.assertEqual(full["native_mixed_exact"], 1)
        self.assertEqual(full["native_all"]["tp"], 2)
        self.assertEqual(full["native_class_set_exact"], 1)

    def test_nearest_rank(self):
        self.assertEqual(
            metrics.timing(range(1, 65)),
            {"median_ms": 32.5, "p95_ms": 61, "max_ms": 64},
        )


class AnnotationTests(unittest.TestCase):
    def test_visible_corners_to_coco(self):
        item = {
            "id": 1,
            "condition": "day",
            "scale": "medium",
            "objects": [("person", (9, 7, 20, 30))],
        }
        data = export_scenes.coco([item])
        box = data["annotations"][0]
        self.assertEqual(box["bbox"], [9, 7, 11, 23])
        self.assertEqual(box["area"], 253)
        self.assertEqual(data["images"][0]["id"], box["image_id"])
        self.assertEqual(
            data["categories"][0], {"id": box["category_id"], "name": "person"}
        )
        with self.assertRaises(ValueError):
            export_scenes.coco([{**item, "objects": [("person", (-1, 0, 40, 55))]}])


class SceneProtocolTests(unittest.TestCase):
    def test_only_reviewed_images(self):
        self.assertEqual(len(set(scene_wire.HASHES)), 64)
        for digest in scene_wire.HASHES:
            self.assertEqual(len(bytes.fromhex(digest)), 32)
        with self.assertRaises(ValueError):
            scene_wire.identify(b"unexpected")
        with self.assertRaises(ValueError):
            ha_lab.core_command("unix:///fixture.sock", True, False, 0, scenes=True)
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", None, scenes=True)

    def test_prediction_round_trip_and_scene_isolation(self):
        image = b"generated marker"
        stream = io.BytesIO(worker.REQUEST.pack(1, len(image)) + image)
        out = io.BytesIO()
        box = (0.5, 0.25, 1.0, 0.75)

        def detect(data, localized):
            self.assertTrue(localized)
            self.assertEqual(data, image)
            return 1, 0.75, (1, 1, 1, 1), [(1, 0.75, box)]

        with patch.object(scene_wire, "HASHES", (hashlib.sha256(image).hexdigest(),)):
            worker.serve(stream, out, detect, scene_wire, scenes=True)
        out.seek(len(worker.READY))
        reply = out.read(worker.NANO_REPLY.size)
        self.assertEqual(worker.nano_response(reply, 1, 0, scenes=True)[0], "vehicle")
        with self.assertRaises(ValueError):
            worker.nano_response(reply, 1, 0)
        self.assertEqual(scene_wire.unpack(out.read()), [("vehicle", 0.75, box)])

    def test_top_label_must_match_a_highest_scoring_object(self):
        header = worker.NANO_REPLY.pack(1, 2, 0, 10, 1, 1, 1, 1, 1, 1, 1, 0.75)
        box = (0, 0, 1, 1)
        tied = [(1, 0.75, box), (0, 0.75, box)]
        label, _, _, objects = worker.object_response(
            header + scene_wire.pack(tied), 1, 2, scene_wire
        )
        self.assertEqual(label, "person")
        self.assertEqual(len(objects), 2)
        for payload in (
            b"",
            scene_wire.pack([]),
            scene_wire.pack(tied[:1]),
            scene_wire.pack([*tied, (1, 0.875, box)]),
            scene_wire.pack([*tied, (0, 0.625, (0, 1, 1, 0))]),
        ):
            with self.assertRaises(ValueError):
                worker.object_response(header + payload, 1, 2, scene_wire)

    def test_multi_object_mode_keeps_the_normal_fixture_gate(self):
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", None, multi=True)
        frame = b"generated marker"
        stream = io.BytesIO(worker.REQUEST.pack(1, len(frame)) + frame)
        with (
            patch.object(worker, "identify", return_value=0),
            self.assertRaises(ValueError),
        ):
            worker.serve(stream, io.BytesIO(), self.fail, scene_wire)

    def test_malformed_data_rejected(self):
        self.assertEqual(scene_wire.unpack(scene_wire.pack([])), [])
        for detection in [
            (0, float("nan"), (0, 0, 1, 1)),
            (1, 0.9, (0.7, 0.5, 0.1, 1)),
            (2, 0.7, (0, 0, 1, 1)),
            (1, 0.9, (0, 0, 1, 1.5)),
        ]:
            with self.assertRaises(ValueError):
                scene_wire.unpack(scene_wire.pack([detection]))
        for data in (
            b"",
            bytes(scene_wire.SIZE - 1),
            bytes(scene_wire.SIZE - 1) + b"x",
        ):
            with self.assertRaises(ValueError):
                scene_wire.unpack(data)
        with self.assertRaises(ValueError):
            scene_wire.pack([(0, 0.7, (0, 0, 1, 1))] * 301)
