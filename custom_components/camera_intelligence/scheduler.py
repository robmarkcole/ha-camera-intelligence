"""Single producer, one replaceable pending frame and one inference consumer."""

import asyncio
import math
from time import monotonic

MAX_AGE = 2.0


class Scheduler:
    def __init__(self, capture, infer, notify, baseline, motion, clock=monotonic):
        self.capture = capture
        self.infer = infer
        self.notify = notify
        self.clock = clock
        self.baseline = baseline
        self.motion = motion
        self.rate = baseline
        self.changed = asyncio.Event()
        self.frames = asyncio.Queue(maxsize=1)
        self.online = False
        self.last_started = None
        self.latency_ms = None
        self.inference_ms = None
        self.queue_ms = None
        self.captured = self.completed = self.replaced = self.expired = self.errors = 0
        self.timeouts = 0
        self.active = {}
        self.generation = 0
        self.retry_at = 0
        self.failures = 0

    def diagnostics(self):
        return {
            "online": self.online,
            "target_hz": self.rate,
            "captured": self.captured,
            "completed": self.completed,
            "replaced": self.replaced,
            "expired": self.expired,
            "errors": self.errors,
            "timeouts": self.timeouts,
            "latency_ms": self.latency_ms,
            "inference_ms": self.inference_ms,
            "queue_ms": self.queue_ms,
        }

    def set_motion(self, enabled):
        rate = max(self.motion, self.baseline) if enabled else self.baseline
        if self.rate != rate:
            self.rate = rate
            self.changed.set()

    def offer(self, start, image):
        self.captured += 1
        if self.frames.full():
            self.frames.get_nowait()
            self.frames.task_done()
            self.replaced += 1
        self.frames.put_nowait((start, self.clock(), image))

    def fail(self, error=None):
        if isinstance(error, TimeoutError):
            self.timeouts += 1
        self.online = False
        self.generation += 1
        self.errors += 1
        self.failures += 1
        self.retry_at = self.clock() + min(4, 0.5 * 2 ** min(self.failures - 1, 3))
        if not self.frames.empty():
            self.frames.get_nowait()
            self.frames.task_done()
            self.expired += 1
        # An outage never establishes absence.
        self.notify(None, False)

    async def produce(self):
        while True:
            self.changed.clear()
            start = self.clock()
            if start >= self.retry_at:
                generation = self.generation
                try:
                    image = await asyncio.wait_for(self.capture(), timeout=1)
                except (OSError, ValueError, RuntimeError) as exc:
                    self.fail(exc)
                else:
                    if generation == self.generation:
                        self.offer(start, image)
            delay = max(self.retry_at, start + 1 / self.rate) - self.clock()
            try:
                await asyncio.wait_for(self.changed.wait(), max(0, delay))
            except TimeoutError:
                pass

    async def consume(self):
        while True:
            start, queued, image = await self.frames.get()
            try:
                generation = self.generation
                now = self.clock()
                remaining = MAX_AGE - (now - start)
                if remaining <= 0:
                    self.expired += 1
                    continue
                try:
                    result = await asyncio.wait_for(
                        self.infer(image), timeout=remaining
                    )
                    label, score, inference_ms = result
                    if (
                        label not in ("none", "person", "vehicle")
                        or not 0 <= score <= 1
                        or not math.isfinite(inference_ms)
                        or inference_ms < 0
                    ):
                        raise ValueError("Invalid observation")
                except (OSError, TypeError, ValueError, RuntimeError, EOFError) as exc:
                    self.fail(exc)
                    continue
                elapsed = self.clock() - start
                if generation != self.generation or elapsed > MAX_AGE:
                    self.expired += 1
                    continue
                self.online = True
                self.completed += 1
                self.failures = 0
                self.last_started = start
                self.latency_ms = round(elapsed * 1000, 2)
                self.queue_ms = round((now - queued) * 1000, 2)
                self.inference_ms = round(inference_ms, 2)
                # Require two successful misses before rearming either label.
                arrival = label != "none" and label not in self.active
                self.active = {
                    key: misses + 1
                    for key, misses in self.active.items()
                    if key != label and misses < 1
                }
                if label != "none":
                    self.active[label] = 0
                self.notify((label, score), arrival)
            finally:
                self.frames.task_done()

    async def run(self):
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self.produce())
                tasks.create_task(self.consume())
        finally:
            self.online = False
            if not self.frames.empty():
                self.frames.get_nowait()
                self.frames.task_done()
