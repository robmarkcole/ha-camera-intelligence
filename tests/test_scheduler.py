"""Test the scheduling policy without importing Home Assistant or any model."""

import asyncio
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

# Import only the dependency-free module, bypassing the HA package initializer.
spec = importlib.util.spec_from_file_location(
    "scheduler",
    Path(__file__).resolve().parents[1]
    / "custom_components/camera_intelligence/scheduler.py",
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def observation(*labels):
    objects = [
        (label, 0.9 - 0.05 * i, (0.1 * i, 0.1, 0.5 + 0.1 * i, 0.9))
        for i, label in enumerate(labels)
    ]
    return (labels[0] if labels else "none", 0.9 if labels else 0.1, 30, objects)


def sample(*centers):
    return (
        "person",
        0.9,
        30,
        [("person", 0.9, (x - 0.03, 0.4, x + 0.03, 0.8)) for x in centers],
    )


class SchedulingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 0.0
        self.seen = []
        self.received = []

        async def infer(image):
            self.seen.append(image)
            if isinstance(image, Exception):
                raise image
            if isinstance(image, tuple):
                return image
            return observation() if image == "none" else observation(image)

        self.runtime = policy.Scheduler(
            None,
            infer,
            lambda *result: self.received.append(result),
            2,
            4,
            lambda: self.now,
        )
        self.task = asyncio.create_task(self.runtime.consume())

    async def asyncTearDown(self):
        self.task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await self.task

    async def process(self, value):
        self.runtime.offer(self.now, value)
        await asyncio.wait_for(self.runtime.frames.join(), 1)

    async def test_preview_uses_matching_frame_and_confirmed_objects_only(self):
        frame = ("vehicle", 0.9, 20, [
            ("vehicle", 0.9, (0.1, 0.1, 0.5, 0.9)),
            ("person", 0.3, (0.5, 0.1, 0.8, 0.7)),
        ])
        rendered = []

        async def draw(image, objects):
            rendered.append((image, objects))
            return b"preview"

        self.runtime.renderer = draw
        await self.process(frame)
        self.assertIs(rendered[0][0], frame)
        self.assertEqual(rendered[0][1], frame[3][:1])
        self.assertEqual(self.runtime.preview, b"preview")
        first = self.runtime.diagnostics()
        self.now += 1
        await self.process(frame)
        self.assertEqual(rendered[1][1], frame[3])
        self.assertEqual(first["counts"], {"person": 0, "vehicle": 1})
        self.assertEqual(first["total_boxes"], first["counts"])
        self.assertEqual(self.runtime.totals, {"person": 1, "vehicle": 2})
        await self.process(OSError())
        self.assertIsNone(self.runtime.preview)
        self.assertFalse(self.runtime.online)

    async def test_render_failure_and_stale_results_never_publish(self):
        async def draw(image, objects):
            if image == "person":
                raise ValueError()
            self.now += policy.MAX_AGE + 1
            return b"late"

        self.runtime.renderer = draw
        await self.process("person")
        await self.process("vehicle")
        self.assertEqual(self.runtime.errors, 1)
        self.assertEqual(self.runtime.expired, 1)
        self.assertEqual(self.runtime.completed, 0)
        self.assertIsNone(self.runtime.preview)
        self.assertFalse(any(self.runtime.totals.values()))

    async def test_zone_entry_occlusion_exit_and_cooldown(self):
        self.runtime.zone = "center"
        outside = ("person", 0.95, 30, [("person", 0.95, (0, 0, 0.4, 1))])
        inside = observation("person")
        for t, frame in enumerate([outside, inside, *([outside] * 5), inside, inside]):
            self.now = t / 4
            await self.process(frame)
        self.assertEqual(
            [i for i, (_, labels) in enumerate(self.received) if labels], [1]
        )
        self.now = 2.25
        await self.process(inside)
        self.assertEqual(self.received[-1][1], ("person",))
        self.assertEqual(self.received[0][0][2], outside[3])

    async def test_visible_exit_rearms_faster_than_occlusion(self):
        self.runtime.zone = "center"
        for t, frame in [
            (0, sample(0.33)),
            (1.5, sample(0.28)),
            (2, sample(0.21)),
            (2.5, sample(0.31)),
            (3, "none"),
            (3.5, "none"),
            (4, "none"),
            (4.5, "none"),
            (5, sample(0.33)),
        ]:
            self.now = t
            await self.process(frame)
        self.assertEqual(
            [i for i, (_, labels) in enumerate(self.received) if labels], [0, 3]
        )

    async def test_zone_absence_resets_on_fault(self):
        self.runtime.zone = "center"
        for t, frame in [
            (0, "person"),
            (1, "none"),
            (2, "none"),
            (3, "none"),
            (4, "person"),
            (5, "none"),
            (6, EOFError()),
            (11, "none"),
            (12, "person"),
        ]:
            self.now = t
            await self.process(frame)
        self.assertEqual(
            [i for i, (_, labels) in enumerate(self.received) if labels], [0, 4]
        )

    def test_bystander_jitter_and_multiple_occupants(self):
        def update(t, *xs):
            return history.update([obj[2] for obj in sample(*xs)[3]], "center", t)

        history = policy.ZoneHistory()
        self.assertFalse(update(0, 0.2, 0.28))
        self.assertFalse(update(0.5, 0.2))
        self.assertFalse(update(1, 0.2, 0.27))
        self.assertFalse(update(1.5, 0.2, 0.249))
        self.assertTrue(update(2, 0.2, 0.22))
        history.reset()
        self.assertFalse(update(3, 0.29, 0.35))
        self.assertFalse(update(3.5, 0.21))
        self.assertFalse(update(4, 0.21, 0.32))
        self.assertFalse(update(5.5, 0.21))
        self.assertFalse(update(6.5, 0.21))

    def test_history_is_bounded_and_matches_only_similar_boxes(self):
        history = policy.ZoneHistory()
        history.update([(0.22, 0.1, 0.34, 0.7)], "center", 0)
        self.assertFalse(history.update([(0.205, 0.2, 0.215, 0.22)], "center", 0.5))
        self.assertFalse(history.update([(0.2, 0.1, 0.3, 0.8)] * 300, "center", 1))
        self.assertFalse(history.tracks)
        self.assertFalse(history.update([(0.1, 0.1, 0.2, 0.8)], "center", 1.5))

    async def test_zone_edges_and_secondary_target(self):
        for x, expected in [(0.24, False), (0.25, True), (0.749, True), (0.75, False)]:
            self.assertEqual(policy.in_zone((x, 0, x, 1), "center"), expected)
        self.assertTrue(policy.in_zone((0.4, 0, 0.6, 1), "right"))
        self.assertFalse(policy.in_zone((0.4, 0, 0.6, 1), "left"))
        self.runtime.zone = "right"
        await self.process(observation("person", "person", "person", "vehicle"))
        self.assertEqual(self.received[-1][1], ("vehicle",))

    async def test_zone_misses_are_per_class_and_faults_do_not_advance_them(self):
        self.runtime.zone = "center"
        for t, frame in enumerate(
            [
                observation("person", "vehicle"),
                "vehicle",
                "vehicle",
                EOFError(),
                observation("person", "vehicle"),
                "person",
                "person",
                "person",
                "person",
                "person",
                observation("person", "vehicle"),
            ]
        ):
            self.now = t / 2
            await self.process(frame)
        self.assertEqual(
            [labels for _, labels in self.received if labels],
            [("person", "vehicle"), ("vehicle",)],
        )

    async def test_slow_worker_keeps_only_latest(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.runtime.infer

        async def blocked(value):
            entered.set()
            await release.wait()
            return await original(value)

        self.runtime.infer = blocked
        self.runtime.offer(self.now, "person")
        await asyncio.wait_for(entered.wait(), 1)
        for _ in range(20):
            self.runtime.offer(self.now, "none")
        self.runtime.offer(self.now, "vehicle")
        self.assertEqual(self.runtime.frames.qsize(), 1)
        self.assertEqual(self.runtime.replaced, 20)
        release.set()
        await asyncio.wait_for(self.runtime.frames.join(), 1)
        self.assertEqual(self.seen, ["person", "vehicle"])

    async def test_class_arrivals_rearm_independently(self):
        frames = [
            observation("vehicle", "person", "person"),
            observation("person", "vehicle"),
            observation("vehicle"),
            EOFError(),
            observation("vehicle"),
            observation("vehicle", "person"),
            observation("person"),
            observation("person"),
            observation("person", "vehicle"),
            observation(),
            observation(),
            observation("person", "vehicle"),
        ]
        for frame in frames:
            await self.process(frame)
        self.assertEqual(
            [labels for _, labels in self.received],
            [
                ("person", "vehicle"),
                (),
                (),
                (),
                (),
                ("person",),
                (),
                (),
                ("vehicle",),
                (),
                (),
                ("person", "vehicle"),
            ],
        )
        self.assertEqual(len(self.received[0][0][2]), 3)
        self.assertEqual(self.runtime.errors, 1)

    async def test_broken_secondary_object_rejects_entire_frame(self):
        for box in [(0, 0, float("nan"), 1), (0.6, 0, 0.4, 1), (0, 0, 1, 1.1)]:
            frame = observation("person")
            frame[3].append(("vehicle", 0.72, box))
            await self.process(frame)
        self.assertFalse(self.runtime.active)
        self.assertEqual(self.received, [(None, ())] * 3)
        await self.process(observation("person"))
        self.assertEqual(self.received[-1][1], ("person",))

    async def test_outage_never_clears_presence(self):
        for item in (
            "person",
            "person",
            EOFError(),
            "person",
            "none",
            "person",
            "none",
            "none",
            "person",
        ):
            await self.process(item)
        self.assertEqual(
            [bool(arrival) for _, arrival in self.received],
            [True, False, False, False, False, False, False, False, True],
        )
        self.assertEqual(self.received[2], (None, ()))
        self.assertEqual(self.runtime.errors, 1)
        self.assertTrue(self.runtime.online)

    async def test_expired_queue_and_late_reply(self):
        self.runtime.offer(self.now, "person")
        self.now += 3
        await asyncio.wait_for(self.runtime.frames.join(), 1)
        self.assertEqual(self.seen, [])

        async def slow(value):
            self.now += 3
            return observation(value)

        self.runtime.infer = slow
        await self.process("vehicle")
        self.assertEqual(self.received, [])
        self.assertEqual(self.runtime.expired, 2)

    async def test_timeout_and_capped_backoff(self):
        async def stalled(image):
            await asyncio.Event().wait()

        self.runtime.infer = stalled
        with patch.object(policy, "MAX_AGE", 0.01):
            await self.process("person")
        self.assertEqual(self.received, [(None, ())])
        self.assertFalse(self.runtime.online)
        self.assertEqual(self.runtime.timeouts, 1)
        self.assertEqual(self.runtime.retry_at, 0.5)
        for _ in range(10):
            self.runtime.fail()
        self.assertEqual(self.runtime.retry_at, 4)

    async def test_bad_reply_rejected(self):
        for value in ("other", "person"):

            async def invalid(image):
                return image, float("nan") if image == "person" else 0.9, 10, []

            self.runtime.infer = invalid
            await self.process(value)
        self.assertEqual(self.received, [(None, ()), (None, ())])

    async def test_motion_and_shutdown_in_flight(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def capture():
            return "person"

        async def blocked(image):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        subject = policy.Scheduler(capture, blocked, self.fail, 2, 4)
        subject.set_motion(True)
        self.assertEqual(subject.rate, 4)
        task = asyncio.create_task(subject.run())
        await asyncio.wait_for(started.wait(), 1)
        subject.set_motion(False)
        self.assertEqual(subject.rate, 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(cancelled.is_set())

    async def test_new_weak_detection_temporarily_raises_rate(self):
        weak = ("person", 0.25, 10, [("person", 0.25, (0, 0, 1, 1))])
        self.runtime.adaptive = True
        await self.process(weak)
        self.assertEqual(self.received[-1][1], ())
        self.assertEqual(self.runtime.rate, 3)
        self.assertEqual(self.runtime.diagnostics()["bursts"], 1)

    async def test_strong_empty_and_confirmed_samples_leave_rate_unchanged(self):
        self.runtime.adaptive = True
        await self.process(observation())
        self.now = 0.5
        await self.process(observation("person"))
        self.now = 1
        await self.process(("person", 0.4, 10, [("person", 0.4, (0, 0.1, 0.5, 0.9))]))
        self.assertEqual(self.runtime.rate, 2)
        self.assertEqual(self.runtime.bursts, 0)

    async def test_weak_secondary_can_accelerate_without_publishing_it(self):
        self.runtime.adaptive = True
        mixed = observation("vehicle")
        mixed[3].append(("person", 0.25, (0, 0, 1, 1)))
        await self.process(mixed)
        self.assertEqual(self.runtime.rate, 3)
        self.assertEqual(self.received[-1][1], ("vehicle",))
        self.assertEqual(len(self.received[-1][0][2]), 1)
        self.runtime.fail()
        self.assertEqual(self.runtime.rate, 2)
        self.runtime.set_motion(True)
        self.assertEqual(self.runtime.next_request(0), self.runtime.retry_at)
        self.assertGreater(self.runtime.retry_at, self.now)

    async def test_weak_reply_behind_newer_capture_does_not_trigger(self):
        self.runtime.adaptive = True

        async def infer(image):
            if image == "first":
                self.runtime.offer(0, "newer")
                return ("person", 0.4, 10, [("person", 0.4, (0, 0, 1, 1))])
            return observation()

        self.runtime.infer = infer
        await self.process("first")
        self.assertEqual(self.runtime.completed, 2)
        self.assertEqual(self.runtime.bursts, 0)

    async def test_producer_reschedules_wait_and_returns_to_baseline(self):
        # The first reply arrives 100 ms into a 500 ms wait. Simulate subsequent
        # timeouts without sleeping or depending on the test machine's speed.
        runtime = self.runtime
        runtime.adaptive = True
        starts = []
        waits = []

        async def capture():
            starts.append(self.now)
            if len(starts) == 5:
                raise asyncio.CancelledError
            return "none"

        async def wait_for(job, timeout):
            if timeout == 1:
                return await job
            job.close()
            waits.append(timeout)
            if len(waits) == 1:
                self.now += 0.1
                runtime.request_burst(starts[0])
            else:
                self.now += timeout
                raise TimeoutError

        runtime.capture = capture
        with patch.object(policy.asyncio, "wait_for", wait_for):
            with self.assertRaises(asyncio.CancelledError):
                await runtime.produce()
        self.assertAlmostEqual(waits[0], 0.5)
        self.assertAlmostEqual(waits[1], 1 / 3 - 0.1)
        for t, expected in zip(starts, [0, 1 / 3, 2 / 3, 1, 1.5], strict=True):
            self.assertAlmostEqual(t, expected)

    def test_burst_deadlines_limit_and_cooldown(self):
        runtime = self.runtime
        runtime.adaptive = True
        runtime.request_burst(0)
        for index in range(1, 4):
            self.assertEqual(runtime.rate, 3)
            self.assertAlmostEqual(runtime.next_request((index - 1) / 3), index / 3)
            runtime.begin_capture(index / 3)
            runtime.request_burst(index / 3)
        self.assertEqual(runtime.rate, 2)
        self.assertEqual(runtime.next_request(1), 1.5)
        self.assertEqual(runtime.burst_captures, 3)
        self.assertEqual(runtime.bursts, 1)
        runtime.request_burst(2.99)
        self.assertEqual(runtime.rate, 2)
        runtime.request_burst(3)
        self.assertEqual(runtime.rate, 3)
        self.assertEqual(runtime.bursts, 2)

    def test_motion_takes_priority_and_spends_the_same_budget(self):
        runtime = self.runtime
        runtime.adaptive = True
        runtime.request_burst(0)
        runtime.set_motion(True)
        self.assertEqual(runtime.rate, 4)
        self.assertEqual(runtime.next_request(0), 0)
        runtime.begin_capture(0.1)
        runtime.set_motion(False)
        self.assertEqual(runtime.rate, 3)
        runtime.begin_capture(0.5)
        runtime.begin_capture(0.9)
        self.assertEqual(runtime.burst_captures, 2)
        self.assertEqual(runtime.rate, 2)
        runtime.set_motion(True)
        runtime.request_burst(4)
        self.assertEqual(runtime.bursts, 1)

    async def test_two_samples_and_no_unconfirmed_payload(self):
        weak = ("person", 0.4, (0.3, 0.2, 0.4, 0.8))
        other = ("person", 0.3, (0.6, 0.2, 0.7, 0.8))
        for i, boxes in enumerate([[weak], [weak, other], [weak]]):
            self.now = i / 2
            await self.process(("person", 0.4, 10, boxes))
        self.assertEqual(self.runtime.errors, 0)
        self.assertEqual(self.runtime.bursts, 0)
        self.assertEqual(self.received[0], (("none", 0.0, []), ()))
        self.assertEqual(self.received[1], (("person", 0.4, [weak]), ("person",)))
        self.assertEqual(self.received[2][1], ())

    async def test_failed_or_skipped_capture_breaks_confirmation(self):
        weak = ("person", 0.25, 10, [("person", 0.25, (0, 0, 1, 1))])
        await self.process(weak)
        await self.process(EOFError())
        self.now = 0.5
        await self.process(weak)
        self.runtime.offer(0.75, weak)
        self.now = 1
        await self.process(weak)
        self.assertEqual(self.runtime.replaced, 1)
        self.runtime.offer(-2, weak)
        await self.runtime.frames.join()
        self.assertEqual(self.runtime.expired, 1)
        self.now = 1.5
        await self.process(weak)
        self.assertFalse(any(labels for _, labels in self.received))
        self.now = 2
        await self.process(weak)
        self.assertEqual(self.received[-1][1], ("person",))

    async def test_best_accepted_score_and_independent_classes(self):
        first = ("person", 0.25, (0, 0, 0.5, 1))
        other = ("person", 0.45, (0.7, 0, 1, 1))
        vehicle = ("vehicle", 0.5, (0, 0, 0.5, 1))
        await self.process(("vehicle", 0.5, 20, [vehicle, first]))
        self.assertEqual(self.received[-1], (("vehicle", 0.5, [vehicle]), ("vehicle",)))
        self.now = 0.5
        await self.process(("person", 0.45, 20, [other, first]))
        self.assertEqual(self.received[-1], (("person", 0.25, [first]), ("person",)))


class CandidateTests(unittest.TestCase):
    def test_same_class_side_shape_and_freshness_required(self):
        weak = ("person", 0.25, (0.23, 0.2, 0.33, 0.8))
        for prior, t in [
            (("vehicle", 0.3, weak[2]), 0.5),
            (("person", 0.3, (0.16, 0.2, 0.26, 0.8)), 0.5),
            (("person", 0.4, (0.55, 0.2, 0.65, 0.8)), 0.5),
            (("person", 0.4, (0.27, 0.2, 0.29, 0.8)), 0.5),
            (weak, 0),
            (weak, 1.26),
        ]:
            gate = policy.Confirmation("center")
            self.assertEqual(gate.filter([prior], 0), [])
            self.assertEqual(gate.filter([weak], t), [])
            self.assertEqual(gate.filter([weak], t + 1), [weak])
            gate.filter([], t + 1.25)
            self.assertEqual(gate.filter([weak], t + 1.5), [])

    def test_one_to_one_competition_and_crowd_limit(self):
        gate = policy.Confirmation("full")
        weak = ("person", 0.3, (0, 0, 0.3, 1))
        strong = ("person", 0.5, weak[2])
        adjacent = ("person", 0.4, (0.01, 0, 0.31, 1))
        gate.filter([weak], 0)
        self.assertEqual(gate.filter([adjacent, strong], 0.5), [strong])
        many = [weak] * policy.MAX_TRACKS + [strong]
        self.assertEqual(gate.filter(many, 1), [strong])
        self.assertEqual(gate.filter([weak], 1.5), [])
        self.assertEqual(gate.filter([weak, adjacent], 2), [weak])

    def test_low_or_nonfinite_secondary_invalidates_sample(self):
        for score in (0.249, float("nan"), float("inf")):
            frame = observation("vehicle")
            frame[3].append(("person", score, (0, 0, 1, 1)))
            with self.assertRaises(ValueError):
                policy.validate(frame)
