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


class SchedulingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 0.0
        self.seen = []
        self.received = []

        async def infer(image):
            self.seen.append(image)
            if isinstance(image, Exception):
                raise image
            return image, 0.75, 30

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
            [arrival for _, arrival in self.received],
            [True, False, False, False, False, False, False, False, True],
        )
        self.assertEqual(self.received[2], (None, False))
        self.assertEqual(self.runtime.errors, 1)
        self.assertTrue(self.runtime.online)

    async def test_expired_queue_and_late_reply(self):
        self.runtime.offer(self.now, "person")
        self.now += 3
        await asyncio.wait_for(self.runtime.frames.join(), 1)
        self.assertEqual(self.seen, [])

        async def slow(value):
            self.now += 3
            return value, 1.0, 50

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
        self.assertEqual(self.received, [(None, False)])
        self.assertFalse(self.runtime.online)
        self.assertEqual(self.runtime.timeouts, 1)
        self.assertEqual(self.runtime.retry_at, 0.5)
        for _ in range(10):
            self.runtime.fail()
        self.assertEqual(self.runtime.retry_at, 4)

    async def test_bad_reply_rejected(self):
        for value in ("other", "person"):

            async def invalid(image):
                return image, float("nan") if image == "person" else 0.9, 10

            self.runtime.infer = invalid
            await self.process(value)
        self.assertEqual(self.received, [(None, False), (None, False)])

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
