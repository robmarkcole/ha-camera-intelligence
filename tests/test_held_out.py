"""Held-out visit fixtures must stay separate from the development replays."""

from collections import Counter
import hashlib
import json
import unittest

from dev import held_out, scene_wire, worker
from tools import ha_lab, pi_bench


class HeldOutTests(unittest.TestCase):
    def test_frozen_suite(self):
        manifest = [held_out.schedule(), held_out.DURATION, scene_wire.HELD_OUT_HASHES]
        digest = hashlib.sha256(
            json.dumps(manifest, separators=(",", ":")).encode()
        ).hexdigest()
        self.assertEqual(
            digest, "623527f3a45601586bce539e745daaebf2f7c9e62ea2bba0367f9789a4e73d36"
        )

    def test_schedule_and_partition(self):
        steps, truth = held_out.schedule()
        self.assertEqual(len(truth), 72)
        self.assertEqual(len(set(truth)), 72)
        self.assertEqual(len(held_out.fixtures()), len(scene_wire.HELD_OUT_HASHES))
        self.assertTrue(
            set(scene_wire.HELD_OUT_HASHES).isdisjoint(
                scene_wire.HASHES + scene_wire.VISIT_HASHES
            )
        )
        self.assertTrue(all(a[0] < b[0] for a, b in zip(steps, steps[1:])))
        for kind, start, end in truth:
            self.assertLess(start, end)
            self.assertGreaterEqual(start, 30)
            self.assertLess(end, held_out.DURATION - 30)
            column = 1 if kind == "person" else 2
            self.assertTrue(any(t == start and pose[column] >= 2 for t, pose in steps))
            self.assertTrue(any(t == end and pose[column] < 2 for t, pose in steps))

    def test_intervals_and_controls(self):
        steps, truth = held_out.schedule()
        self.assertEqual(steps[0][0], 0)
        self.assertEqual(Counter(k for k, _, _ in truth), {"person": 36, "vehicle": 36})
        hidden = Counter()
        negative = 0
        for (t, pose), (end, _) in zip(steps, steps[1:] + [(held_out.DURATION, None)]):
            if t < 30:
                self.assertEqual(pose[1:], (0, 0))
            if t >= held_out.DURATION - 30:
                self.assertEqual(pose[1:], (1, 1))
            occupants = [kind for kind, start, stop in truth if start <= t < stop]
            if not occupants:
                negative += end - t
            for kind, code in zip(("person", "vehicle"), pose[1:], strict=True):
                if code == 0 and kind in occupants:
                    hidden[kind, round(end - t, 2)] += 1
                else:
                    self.assertEqual(occupants.count(kind), int(code >= 2))
        self.assertAlmostEqual(negative, 176.944)
        self.assertEqual(
            hidden,
            {
                (kind, d): 4
                for kind in ("person", "vehicle")
                for d in (0.63, 1.24, 1.86)
            },
        )

    def test_breakdown_excludes_control_alerts_and_preserves_duplicates(self):
        _, truth = held_out.schedule()
        events = [(kind, start, start + 0.3) for kind, start, _ in truth]
        events.extend([events[0], ("person", 0, 0.2), ("vehicle", 300, 300.3)])
        report = held_out.breakdown(truth, events)
        self.assertEqual(report["empty_control_alerts"], 1)
        self.assertEqual(report["outside_control_alerts"], 1)
        for group in ("by_condition", "by_episode"):
            self.assertEqual(sum(row["matched"] for row in report[group].values()), 72)
            self.assertEqual(
                sum(row["duplicates"] for row in report[group].values()), 1
            )

    def test_extended_fixture_ids_are_scoped_to_held_out(self):
        count = len(scene_wire.HELD_OUT_HASHES)
        self.assertEqual(count, len(set(scene_wire.HELD_OUT_HASHES)))
        self.assertLessEqual(count, 256)

        def reply(index, **options):
            header = worker.NANO_REPLY.pack(1, index, 2, 10, 1, 1, 1, 1, 1, 1, 1, 0.1)
            return worker.object_response(
                header + scene_wire.pack([]), 1, index, scene_wire, **options
            )

        self.assertEqual(reply(count - 1, scenes=True, held_out=True)[0], "none")
        with self.assertRaises(ValueError):
            reply(count - 1, scenes=True)
        with self.assertRaises(ValueError):
            reply(count, scenes=True, held_out=True)
        with self.assertRaises(ValueError):
            reply(2, held_out=True)
        with self.assertRaises(ValueError):
            scene_wire.identify_held_out(b"unknown")

    def test_held_out_requires_real_worker_and_fixed_cadence(self):
        for scripted, disconnect, hz in [
            (True, False, 2),
            (False, True, 2),
            (False, False, 1),
        ]:
            with self.assertRaises(ValueError):
                ha_lab.core_command(
                    "unix:///fixture.sock",
                    scripted,
                    disconnect,
                    0,
                    scenes=True,
                    visits=True,
                    visit_hz=hz,
                    held_out=True,
                )
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", "int8", scenes=True, held_out=True)
