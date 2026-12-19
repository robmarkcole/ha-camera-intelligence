"""Visit scoring, temporal ground truth and isolation independent of Core."""

import hashlib
import unittest
from unittest.mock import patch

from dev import metrics, scene_wire, visits
from tools import ha_lab, pi_bench


class VisitTests(unittest.TestCase):
    def test_annotations_cover_entries_and_only_brief_gaps(self):
        frames, truth = visits.schedule()
        self.assertEqual(len(truth), 20)
        self.assertEqual(frames, sorted(frames))
        for kind, start, end in truth:
            self.assertLess(start, end)
            self.assertLess(end, visits.DURATION)
            i = 1 if kind == "person" else 2
            self.assertTrue(any(t == start and pose[i] >= 2 for t, pose in frames))
            self.assertTrue(any(t == end and pose[i] == 1 for t, pose in frames))
        for (time, pose), (next_time, _) in zip(frames, frames[1:]):
            for i, kind in enumerate(("person", "vehicle"), 1):
                matched = [v for v in truth if v[0] == kind and v[1] <= time < v[2]]
                if matched and pose[i] == 0:
                    self.assertLess(next_time - time, 0.75)
                else:
                    self.assertEqual(len(matched), int(pose[i] >= 2))

    def test_late_delivery_duplicate_wrong_class_and_boundary(self):
        truth = [("person", 1, 2), ("vehicle", 1, 2), ("person", 4, 5)]
        events = [
            ("person", 0.9, 1.2),
            ("person", 1, 1.25),
            ("person", 1.5, 1.75),
            ("vehicle", 1.75, 2.25),
            ("person", 2, 2.25),
            ("vehicle", 4.1, 4.5),
        ]
        report = visits.score(truth, events, metrics.timing)
        self.assertEqual(report["matched"], 2)
        self.assertEqual(report["missed"], 1)
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(report["false_alerts"], 3)
        self.assertEqual(report["first_alerts_after_exit"], 1)
        self.assertEqual(report["arrival_to_event"]["median_ms"], 750)
        self.assertEqual(report["arrival_to_event"]["p95_ms"], 1250)
        self.assertEqual(report["arrival_to_triggering_sample"]["median_ms"], 375)
        with self.assertRaises(ValueError):
            visits.score(truth, [("person", 1.5, 1.25)], metrics.timing)

    def test_no_detections_preserve_denominators(self):
        _, truth = visits.schedule()
        report = visits.score(truth, [], metrics.timing)
        self.assertEqual(report["short_visits"], 4)
        self.assertEqual(report["missed"], 20)
        self.assertEqual(report["recall"], 0)
        self.assertIsNone(report["arrival_to_event"])

    def test_replay_allowlists_and_modes_are_separate(self):
        self.assertEqual(len(visits.fixtures()), len(set(scene_wire.VISIT_HASHES)))
        self.assertLessEqual(len(scene_wire.VISIT_HASHES), 64)
        # Unoccupied streets can be identical to the still evaluation backgrounds.
        for pose, digest in zip(
            visits.fixtures(), scene_wire.VISIT_HASHES, strict=True
        ):
            if digest in scene_wire.HASHES:
                self.assertEqual(pose[1:], (0, 0))
        data = b"test visit"
        with patch.object(
            scene_wire, "VISIT_HASHES", (hashlib.sha256(data).hexdigest(),)
        ):
            self.assertEqual(scene_wire.VISITS.identify(data), 0)
            with self.assertRaises(ValueError):
                scene_wire.identify(data)
            with self.assertRaises(ValueError):
                scene_wire.identify_visit(b"unreviewed")
        with self.assertRaises(ValueError):
            ha_lab.core_command("unix:///fixture.sock", False, False, 0, visits=True)
        with self.assertRaises(ValueError):
            ha_lab.core_command(
                "unix:///fixture.sock", True, False, 0, scenes=True, visits=True
            )
        with self.assertRaises(ValueError):
            ha_lab.core_command(
                "unix:///fixture.sock",
                False,
                False,
                0,
                scenes=True,
                visits=True,
                visit_hz=3,
            )
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", "int8", visits=True)
