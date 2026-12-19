"""Freeze the second evaluation independently of the tracker and first replay."""

from collections import Counter
import hashlib
import json
import unittest

from dev import scene_wire, spatial_suite as suite, worker
from tools import ha_lab


class SpatialSuiteTests(unittest.TestCase):
    def test_frozen_manifest(self):
        steps, truth = suite.schedule()
        manifest = [(steps, truth), suite.DURATION, scene_wire.SPATIAL_HASHES]
        self.assertEqual(
            hashlib.sha256(
                json.dumps(manifest, separators=(",", ":")).encode()
            ).hexdigest(),
            "04c75bafa4e1e8b6de53dcef3aa508bf71330b552f68ae91c6f9df19da1184ee",
        )
        hashes = set(scene_wire.SPATIAL_HASHES)
        self.assertEqual(len(hashes), len(suite.fixtures()))
        self.assertEqual(len(hashes), 192)
        self.assertTrue(
            hashes.isdisjoint(
                scene_wire.HASHES + scene_wire.VISIT_HASHES + scene_wire.HELD_OUT_HASHES
            )
        )
        self.assertEqual(Counter(k for k, _, _ in truth), {"person": 48, "vehicle": 48})
        self.assertEqual(len(set(truth)), 96)
        self.assertTrue(all(a[0] < b[0] for a, b in zip(steps, steps[1:])))

    def test_labelled_intervals_and_gaps(self):
        steps, truth = suite.schedule()
        hidden = Counter()
        for (t, pose), (end, _) in zip(steps, steps[1:] + [(suite.DURATION, None)]):
            for label, code in zip(("person", "vehicle"), pose[1:], strict=True):
                active = sum(k == label and a <= t < b for k, a, b in truth)
                if code in (-1, 0) and active:
                    hidden[label, round(end - t, 2)] += 1
                else:
                    self.assertEqual(active, int(code >= 2))
        self.assertEqual(
            hidden,
            {
                (label, d): 4
                for label in ("person", "vehicle")
                for d in (0.84, 1.34, 1.78, 2.06)
            },
        )

    def test_fixture_ids_and_cadence_remain_scoped(self):
        def parse(index, version):
            header = worker.NANO_REPLY.pack(1, index, 2, 10, 1, 1, 1, 1, 1, 1, 1, 0.1)
            return worker.object_response(
                header + scene_wire.pack([]),
                1,
                index,
                scene_wire,
                scenes=True,
                held_out=version,
            )

        self.assertEqual(parse(191, "v2")[0], "none")
        for index, version in [(192, "v2"), (132, "v1"), (64, False)]:
            with self.assertRaises(ValueError):
                parse(index, version)
        with self.assertRaises(ValueError):
            scene_wire.SPATIAL.identify(b"unexpected")
        for suite_name, hz in [("v2", 1), ("unknown", 2)]:
            with self.assertRaises(ValueError):
                ha_lab.core_command(
                    "unix:///fixture.sock",
                    False,
                    False,
                    0,
                    scenes=True,
                    visits=True,
                    held_out=suite_name,
                    visit_hz=hz,
                )

    def test_bystander_counts_are_checked_separately(self):
        outside = ("person", (103, 200, 209, 400))
        inside = ("person", (367, 200, 430, 400))
        suite.validate_pose((0, 5, 0), [outside, inside])
        suite.validate_pose((0, -1, 0), [outside])
        for objects in ([inside, inside], [outside], [inside, outside, outside]):
            with self.assertRaises(ValueError):
                suite.validate_pose((0, 5, 0), objects)

    def test_baseline_uses_snapshot_times_and_class_cooldown(self):
        samples = [
            (0, 0.1, {"person"}),
            (0.5, 0.6, set()),
            (1, 1.1, {"person"}),
            (1.5, 1.6, set()),
            (2.5, 2.6, {"vehicle"}),
            (3, 3.1, {"vehicle", "person"}),
            (3.25, 3.3, set()),
            (4.25, 4.3, set()),
            (4.6, 4.7, {"person", "vehicle"}),
            (5.1, 5.2, {"person", "vehicle"}),
        ]
        self.assertEqual(
            [(k, t) for k, t, _ in suite.previous_alerts(samples)],
            [
                ("person", 0.1),
                ("vehicle", 2.6),
                ("person", 3.1),
                ("vehicle", 4.7),
                ("person", 5.2),
            ],
        )

    def test_breakdown_keeps_false_alerts_out_of_duplicates(self):
        _, truth = suite.schedule()
        alerts = [(kind, t, t + 0.3) for kind, t, _ in truth]
        alerts += [
            alerts[2],
            ("person", 0, 0.3),
            ("vehicle", suite.DURATION - 1, suite.DURATION),
        ]
        summary = suite.breakdown(truth, alerts)
        self.assertEqual(summary["empty_control_alerts"], 1)
        self.assertEqual(summary["outside_control_alerts"], 1)
        self.assertEqual(
            summary["by_episode"]["return"],
            {"visits": 32, "matched": 32, "duplicates": 1},
        )
        self.assertEqual(
            summary["by_condition"]["day"],
            {"visits": 24, "matched": 24, "duplicates": 1},
        )
