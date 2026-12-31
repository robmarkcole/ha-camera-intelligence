"""Single producer, one replaceable pending frame and one inference consumer."""

import asyncio
import math
from time import monotonic

MAX_AGE = 2.0
LABELS = ("person", "vehicle")
ZONES = {"full": (0, 1), "left": (0, 0.5), "center": (0.25, 0.75), "right": (0.5, 1)}
ABSENCE_SECONDS = 2.0
MAX_TRACKS = 24
MAX_STEP = 0.14
EXIT_MARGIN = 0.006
COOLDOWN = 2.0
CANDIDATE = 0.25
IMMEDIATE = 0.5
CONFIRM_SECONDS = 1.25
BURST_HZ = 3
BURST_CAPTURES = 3
BURST_COOLDOWN = 2.0


def in_zone(box, zone):
    """Use the horizontal midpoint of the box for full-height zones."""
    left, right = ZONES[zone]
    x = (box[0] + box[2]) / 2
    return left <= x < right or x == right == 1


def distance(previous, current):
    """Reject unlikely matches before sorting by normalized center distance."""
    ax, ay, ar, ab = previous
    bx, by, br, bb = current
    for a, b in ((ar - ax, br - bx), (ab - ay, bb - by)):
        if min(a, b) <= 0 or max(a, b) > 2 * min(a, b):
            return None
    dx = (ax + ar - bx - br) / 2
    dy = (ay + ab - by - bb) / 2
    if abs(dx) <= MAX_STEP and abs(dy) <= 0.1:
        return dx * dx + dy * dy
    return None


def associate(previous, boxes):
    """Match each box at most once, including strong competitors."""
    candidates = []
    for i, old in enumerate(previous):
        for j, box in enumerate(boxes):
            cost = distance(old, box)
            if cost is not None:
                candidates.append((cost, i, j))
    matches, used = {}, set()
    for _, i, j in sorted(candidates):
        if i not in matches and j not in used:
            matches[i] = j
            used.add(j)
    return matches


class Confirmation:
    """Hold at most one sample of geometry per class, never pixels."""

    def __init__(self, zone):
        self.zone = zone
        self.reset()

    def reset(self):
        self.previous = {}
        self.last = None

    def filter(self, objects, start):
        recent = self.last is not None and 0 < start - self.last <= CONFIRM_SECONDS
        self.last = start
        accepted = {i for i, (_, score, _) in enumerate(objects) if score >= IMMEDIATE}
        for kind in LABELS:
            indices = [i for i, obj in enumerate(objects) if obj[0] == kind]
            if len(indices) > MAX_TRACKS:
                self.previous.pop(kind, None)
                continue
            boxes = [objects[i][2] for i in indices]
            old = self.previous.get(kind, [])
            if recent and len(indices) and any(i not in accepted for i in indices):
                for i, j in associate(old, boxes).items():
                    if in_zone(old[i], self.zone) == in_zone(boxes[j], self.zone):
                        accepted.add(indices[j])
            self.previous[kind] = boxes
        return [obj for i, obj in enumerate(objects) if i in accepted]


class ZoneHistory:
    """Short-lived geometry for one class. No IDs or pixels leave the scheduler."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.tracks = []
        self.pending_exit = False

    def update(self, boxes, zone, now):
        if len(boxes) > MAX_TRACKS:
            # Never infer a crossing from a truncated crowd.
            self.reset()
            return False
        left, right = ZONES[zone]
        # Include outside tracks so a stationary bystander cannot explain an exit.
        previous = [
            (box, seen) for box, seen in self.tracks if now - seen <= ABSENCE_SECONDS
        ]
        matches = associate([box for box, _ in previous], boxes)

        ambiguous = set()
        missing = []
        crossed = False
        for i, (old, seen) in enumerate(previous):
            if not in_zone(old, zone):
                continue
            if i in matches:
                new = boxes[matches[i]]
                if in_zone(new, zone):
                    continue
                x = (new[0] + new[2]) / 2
                if x <= left - EXIT_MARGIN or x >= right + EXIT_MARGIN:
                    crossed = True
                    continue
                ambiguous.add(matches[i])
            # A brief disappearance or boundary jitter is ambiguous.
            missing.append((old, seen))
        self.tracks = [
            (box, now) for j, box in enumerate(boxes) if j not in ambiguous
        ] + missing
        if len(self.tracks) > MAX_TRACKS:
            self.reset()
            return False
        if any(in_zone(b, zone) for b in boxes):
            self.pending_exit = False
        elif crossed:
            # Wait for any other unseen occupants to return, cross or age out.
            self.pending_exit = True
        if self.pending_exit and not missing:
            self.pending_exit = False
            return True
        return False


def validate(result):
    """Reject the entire sample before any class state changes."""
    label, score, inference_ms, objects = result
    if (
        not 0 <= score <= 1
        or not math.isfinite(inference_ms)
        or inference_ms < 0
        or len(objects) > 300
    ):
        raise ValueError("Invalid observation")
    for kind, confidence, (x1, y1, x2, y2) in objects:
        if (
            kind not in LABELS
            or not CANDIDATE <= confidence <= 1
            or not 0 <= x1 <= x2 <= 1
            or not 0 <= y1 <= y2 <= 1
        ):
            raise ValueError("Invalid detection")
    if objects:
        best = max(item[1] for item in objects)
        if best != score or not any(k == label and s == best for k, s, _ in objects):
            raise ValueError("Inconsistent primary detection")
    elif label != "none" or score > 0.5:
        raise ValueError("Expected an empty observation")
    return label, score, inference_ms, objects


class Scheduler:
    def __init__(
        self,
        capture,
        infer,
        notify,
        baseline,
        motion,
        clock=monotonic,
        *,
        zone="full",
        adaptive=False,
        renderer=None,
    ):
        if zone not in ZONES:
            raise ValueError("Unknown alert zone")
        self.zone = zone
        self.confirmation = Confirmation(zone)
        self.cooldown_until = {}
        self.history = {kind: ZoneHistory() for kind in LABELS}
        self.capture = capture
        self.infer = infer
        self.notify = notify
        self.clock = clock
        self.baseline = baseline
        self.motion = motion
        self.motion_rate = 0
        self.motion_wake = False
        self.renderer = renderer
        self.preview = None
        self.counts = {k: 0 for k in LABELS}
        self.totals = self.counts.copy()
        self.adaptive = adaptive
        self.burst_remaining = 0
        self.burst_after = 0
        self.bursts = self.burst_captures = 0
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
            **(
                {"counts": self.counts.copy(), "total_boxes": self.totals.copy()}
                if self.renderer
                else {}
            ),
            "online": self.online,
            "target_hz": self.rate,
            "adaptive": self.adaptive,
            "bursts": self.bursts,
            "burst_captures": self.burst_captures,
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

    def _target_hz(self):
        return max(
            self.baseline, self.motion_rate, BURST_HZ if self.burst_remaining else 0
        )

    rate = property(_target_hz)

    def set_motion(self, enabled):
        prior = self.rate
        self.motion_rate = self.motion if enabled else 0
        if self.rate != prior:
            self.motion_wake = self.rate > prior
            self.changed.set()

    def request_burst(self, start):
        """Spend a fixed budget without extending it on repeated uncertainty."""
        if self.adaptive and self.rate < BURST_HZ and start >= self.burst_after:
            self.burst_remaining = BURST_CAPTURES
            self.bursts += 1
            self.changed.set()

    def begin_capture(self, start):
        self.motion_wake = False
        if self.burst_remaining:
            self.burst_captures += self.rate == BURST_HZ
            self.burst_remaining -= 1
            if not self.burst_remaining:
                self.burst_after = start + BURST_COOLDOWN

    def next_request(self, previous):
        if previous is None or self.motion_wake:
            return self.retry_at
        return max(self.retry_at, previous + 1 / self.rate)

    def offer(self, start, image):
        self.captured += 1
        if self.frames.full():
            self.frames.get_nowait()
            self.frames.task_done()
            self.replaced += 1
        self.frames.put_nowait((start, self.clock(), image, self.captured))

    def fail(self, error=None):
        self.preview = None
        self.counts = dict.fromkeys(LABELS, 0)
        if isinstance(error, TimeoutError):
            self.timeouts += 1
        self.online = False
        self.confirmation.reset()
        self.burst_remaining = 0
        self.generation += 1
        self.errors += 1
        self.failures += 1
        self.retry_at = self.clock() + min(4, 0.5 * 2 ** min(self.failures - 1, 3))
        self.changed.set()
        if not self.frames.empty():
            self.frames.get_nowait()
            self.frames.task_done()
            self.expired += 1
        # An outage never establishes absence. Restart any timed grace period.
        if self.zone != "full":
            self.active = dict.fromkeys(self.active)
            for history in self.history.values():
                history.reset()
        self.notify(None, ())

    async def produce(self):
        previous = None
        while True:
            self.changed.clear()
            start = self.clock()
            delay = self.next_request(previous) - start
            if delay > 0:
                # Recalculate from the last request on a confidence or motion change.
                # A fast reply must not cause an immediate, extra capture.
                try:
                    await asyncio.wait_for(self.changed.wait(), delay)
                except TimeoutError:
                    pass
                continue
            self.begin_capture(start)
            previous = start
            generation = self.generation
            try:
                image = await asyncio.wait_for(self.capture(), timeout=1)
            except (OSError, ValueError, RuntimeError) as exc:
                self.fail(exc)
            else:
                if generation == self.generation:
                    self.offer(start, image)
                image = None

    def arrivals(self, objects, start):
        """Advance only on valid samples. Keep the original full-frame policy."""

        arrivals = []
        for kind in LABELS:
            boxes = [box for label, _, box in objects if label == kind]
            exited = self.zone != "full" and self.history[kind].update(
                boxes, self.zone, start
            )
            if any(in_zone(box, self.zone) for box in boxes):
                if kind not in self.active:
                    if start < self.cooldown_until.get(kind, 0):
                        continue
                    arrivals.append(kind)
                    if self.zone != "full":
                        self.cooldown_until[kind] = start + COOLDOWN
                self.active[kind] = None
            elif kind in self.active:
                first_miss = self.active[kind]
                if exited:
                    del self.active[kind]
                elif first_miss is None:
                    self.active[kind] = start
                elif self.zone == "full" or start - first_miss >= ABSENCE_SECONDS:
                    del self.active[kind]
        return tuple(arrivals)

    async def consume(self):
        last_capture = 0
        while True:
            start, queued, image, number = await self.frames.get()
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
                    label, score, inference_ms, objects = validate(result)
                except (OSError, TypeError, ValueError, RuntimeError, EOFError) as exc:
                    self.fail(exc)
                    continue
                elapsed = self.clock() - start
                if generation != self.generation or elapsed > MAX_AGE:
                    self.expired += 1
                    continue
                if number != last_capture + 1:
                    self.confirmation.reset()
                last_capture = number
                confirmed = self.confirmation.filter(objects, start)
                if len(confirmed) != len(objects):
                    # A queued newer capture is already a follow-up.
                    if number == self.captured:
                        self.request_burst(start)
                    if confirmed:
                        label, score, _ = max(confirmed, key=lambda obj: obj[1])
                    else:
                        label, score = "none", 0.0
                    objects = confirmed
                if self.renderer:
                    try:
                        rendered = await asyncio.wait_for(
                            self.renderer(image, objects), MAX_AGE - elapsed
                        )
                    except (OSError, ValueError, RuntimeError) as exc:
                        self.fail(exc)
                        continue
                    elapsed = self.clock() - start
                    if generation != self.generation or elapsed > MAX_AGE:
                        self.expired += 1
                        continue
                    self.preview = rendered
                    for kind in LABELS:
                        self.counts[kind] = sum(obj[0] == kind for obj in objects)
                        self.totals[kind] += self.counts[kind]
                self.online = True
                self.completed += 1
                self.failures = 0
                self.last_started = start
                self.latency_ms = round(elapsed * 1000, 2)
                self.queue_ms = round((now - queued) * 1000, 2)
                self.inference_ms = round(inference_ms, 2)
                self.notify((label, score, objects), self.arrivals(objects, start))
            finally:
                image = None
                rendered = None
                self.frames.task_done()

    async def run(self):
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self.produce())
                tasks.create_task(self.consume())
        finally:
            self.preview = None
            self.online = False
            self.burst_remaining = 0
            if not self.frames.empty():
                self.frames.get_nowait()
                self.frames.task_done()
