"""Synthetic worker geometry and region budget tests."""

import unittest
from unittest.mock import Mock, patch

from dev import nano
from tools import ha_lab, pi_bench

SMALL = (0.45, 0.45, 0.55, 0.55)
WEAK = (0, 0.3, SMALL)
STRONG = (0, 0.8, SMALL)
VEHICLE = (1, 0.9, SMALL)


class RegionTests(unittest.TestCase):
    def test_small_person_only_and_unambiguous(self):
        self.assertEqual(nano.select_person([WEAK, VEHICLE]), WEAK)
        for excluded in (
            [],
            [VEHICLE],
            [STRONG],
            [WEAK, STRONG],
            [(0, 0.04, SMALL)],
            [(0, 0.3, (0, 0, 0.1, 0.4))],
            [(0, 0.3, (0, 0, 0, 0.1))],
        ):
            self.assertIsNone(nano.select_person(excluded))

    def test_crop_keeps_full_extent_even_at_edges(self):
        for box, expected in (
            (SMALL, (320, 180, 960, 540)),
            ((0, 0, 0.02, 0.1), (0, 0, 640, 360)),
            ((0.98, 0.9, 1, 1), (640, 360, 1280, 720)),
        ):
            crop = nano.region_bounds(box)
            self.assertEqual(crop, expected)
            x, y = crop[:2]
            local = tuple(
                (v * size - start) / (size / 2)
                for v, size, start in zip(box, (1280, 720) * 2, (x, y) * 2, strict=True)
            )
            for got, want in zip(nano.project(local, crop), box, strict=True):
                self.assertAlmostEqual(got, want)

    def test_budget_and_rank_are_per_worker(self):
        policy = nano.Regions()
        weaker = (0, 0.1, (0.1, 0.1, 0.15, 0.2))
        self.assertIsNone(policy.choose([STRONG]))
        self.assertEqual(policy.choose([weaker, WEAK]), WEAK)
        self.assertIsNone(policy.choose([WEAK]))
        self.assertEqual(policy.choose([STRONG, WEAK, weaker]), weaker)
        self.assertIsNone(policy.choose([WEAK]))
        self.assertEqual(policy.runs, 2)
        self.assertEqual(nano.Regions().choose([WEAK]), WEAK)

    def test_merge_only_matched_person_preserves_other_detections(self):
        policy = nano.Regions()
        proposal = policy.choose([WEAK])
        crop = nano.region_bounds(SMALL)
        person = (0, 0.8, (0.4, 0.4, 0.6, 0.6))
        companion = (0, 0.6, (0.2, 0.2, 0.25, 0.3))
        actual = policy.merge(
            [WEAK, VEHICLE, companion],
            proposal,
            crop,
            [person, (0, 0.6, person[2]), (1, 0.95, person[2])],
        )
        self.assertEqual(actual, [VEHICLE, companion, STRONG])
        self.assertEqual(nano.REGION_SUMMARY.unpack(policy.summary()), (1, 1, 0))

    def test_proposal_below_ha_floor_needs_strong_correspondence(self):
        policy = nano.Regions()
        proposal = policy.choose([(0, 0.05, SMALL)])
        crop = nano.region_bounds(SMALL)
        local = (0.4, 0.4, 0.6, 0.6)
        for predictions in (
            [],
            [(0, 0.49, local)],
            [(1, 0.8, local)],
            [(0, 0.99, (0.1, 0.1, 0.2, 0.2))],
            [(0, 0.99, (0, 0, 1, 1))],
        ):
            self.assertEqual(policy.merge([], proposal, crop, predictions), [])
        self.assertEqual(policy.merge([], proposal, crop, [(0, 0.8, local)]), [STRONG])
        self.assertEqual(nano.REGION_SUMMARY.unpack(policy.summary()), (1, 1, 1))

    def test_never_displace_strong_matches_or_exceed_wire_limit(self):
        crop = nano.region_bounds(SMALL)
        local = [(0, 0.9, (0.4, 0.4, 0.6, 0.6))]
        for detections in ([STRONG], [VEHICLE] * 300):
            self.assertIsNone(nano.refine_person(detections, WEAK, crop, local))

    def test_native_mode_requires_real_multi_object_worker(self):
        with self.assertRaises(ValueError):
            ha_lab.run(regions=True)
        with self.assertRaises(ValueError):
            pi_bench.worker_command("fixture", "int8", regions=True)
        cmd = pi_bench.worker_command("fixture", "int8", multi=True, regions=True)
        self.assertIn("regions = nano.Regions() if True", cmd[-1])
        self.assertNotIn("regions.summary()", cmd[-1])

    def test_scope_requires_fixed_confidence_replay(self):
        for version in (False, "v1", "v2"):
            with self.assertRaises(ValueError):
                pi_bench.worker_command(
                    "fixture",
                    "int8",
                    scenes=True,
                    visits=True,
                    held_out=version,
                    regions=True,
                )
        with self.assertRaises(ValueError):
            ha_lab.run(held_out="v3", adaptive=True, regions=True)
        with self.assertRaises(ValueError):
            nano.load("fp32", temporal=True, regions=nano.Regions())
        cmd = pi_bench.worker_command(
            "fixture", "int8", scenes=True, visits=True, held_out="v3", regions=True
        )
        self.assertIn("scene_wire.CONFIDENCE", cmd[-1])
        self.assertIn("--unshare-all", cmd[-1])

    def test_summary_requires_clean_exit_and_bounded_counts(self):
        peer = Mock()
        peer.wait.return_value = 0
        with patch.object(pi_bench, "read_exact") as read:
            read.return_value = nano.REGION_SUMMARY.pack(3, 2, 1)
            self.assertEqual(pi_bench.region_summary(peer, 5)["refined"], 2)
            peer.stdin.close.assert_called_once()
            for invalid in [(4, 2, 1), (3, 4, 1), (3, 2, 3)]:
                read.return_value = nano.REGION_SUMMARY.pack(*invalid)
                with self.assertRaises(ValueError):
                    pi_bench.region_summary(peer, 5)
            peer.wait.return_value = 1
            read.return_value = nano.REGION_SUMMARY.pack(0, 0, 0)
            with self.assertRaises(ValueError):
                pi_bench.region_summary(peer, 5)
