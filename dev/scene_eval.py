"""Headless native HA evaluation. Only generated, hash-pinned inputs are allowed."""

import asyncio
from bisect import bisect_right
from collections import deque
import json
import logging
import random
import sys
from time import monotonic

if sys.argv != ["-c"] or "__file__" in globals():
    raise SystemExit("Use the isolated scene launcher")

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import callback

import metrics
import scenes
import scene_wire
import worker
from custom_components.camera_intelligence.scheduler import (
    Confirmation,
    Scheduler,
    in_zone,
)

from smoke import SyntheticCamera, run_core
from custom_components.camera_intelligence.const import (
    CAMERA,
    DOMAIN,
    LAB,
    OBSERVATION,
    DETECTION,
)


fresh = globals()["HELD_OUT"] == "v3"
identify = scene_wire.identify
if globals()["VISITS"]:
    import visits

    if globals()["HELD_OUT"] == "v2" or fresh:
        import spatial_suite as replay

        identify = (
            scene_wire.identify_confidence if fresh else scene_wire.identify_spatial
        )
    elif globals()["HELD_OUT"]:
        import held_out as replay

        identify = scene_wire.identify_held_out
    else:
        replay = visits
        identify = scene_wire.identify_visit


def fixtures():
    images, truth = [], []
    for index in range(scenes.COUNT):
        frame, annotation = scenes.render(index)
        if scene_wire.identify(frame) != index or annotation["id"] != index:
            raise ValueError("Scene differs from the pinned renderer")
        images.append(frame)
        truth.append(annotation)
    return images, truth


class SceneCamera(SyntheticCamera):
    async def async_camera_image(self, width=None, height=None):
        if not self.playlist:
            await asyncio.Event().wait()
        return self.playlist.popleft()


def send(sequence, image):
    index = identify(image)
    sys.stdout.buffer.write(worker.REQUEST.pack(sequence, len(image)) + image)
    sys.stdout.buffer.flush()
    return index


class Evaluation:
    models = (globals()["MODEL"],)

    async def select(self, model):
        if model not in self.models:
            raise ValueError("Unpaired model")
        return self.infer

    def __init__(self, hass, camera, reader):
        self.hass = hass
        self.cameras = {CAMERA: camera}
        self.reader = reader
        self.sequence = 0
        self.replies = deque()

    async def infer(self, image):
        self.sequence += 1
        index = await self.hass.async_add_executor_job(send, self.sequence, image)
        packet = await self.reader.readexactly(worker.NANO_REPLY.size + scene_wire.SIZE)
        label, score, stages, predictions = worker.object_response(
            packet,
            self.sequence,
            index,
            scene_wire,
            scenes=True,
            held_out=globals()["HELD_OUT"],
        )
        self.replies.append((index, predictions, label, stages))
        return label, score, stages["inference"] / 1_000_000, predictions


async def measure(hass, entity, reader):
    images, truth = await hass.async_add_executor_job(fixtures)
    order = list(range(len(images)))
    random.Random(410).shuffle(order)
    # Separate first request. Every measured scene must reach its own HA callback.
    order.insert(0, 0)
    entity.playlist = deque(images[i] for i in order)
    session = hass.data[LAB] = Evaluation(hass, entity, reader)
    records = []
    arrivals = []
    events = [[] for _ in order]
    done = asyncio.get_running_loop().create_future()

    @callback
    def observed(event):
        end = monotonic()
        index, detections, label, stages = session.replies.popleft()
        reported = [
            (obj["label"], obj["score"], tuple(obj["box"]))
            for obj in event.data["objects"]
        ]
        counts = {
            kind: sum(obj[0] == kind for obj in reported) for kind in metrics.LABELS
        }
        if reported != detections or counts != event.data["counts"]:
            done.set_exception(ValueError("Mismatched observation objects"))
            return
        records.append(
            (
                index,
                detections,
                {kind for kind, _, _ in reported},
                stages,
                1000 * (end - entry.runtime_data.last_started),
            )
        )
        if label != event.data["label"] or index != order[len(records) - 1]:
            done.set_exception(ValueError("Mismatched event"))
            return
        if len(records) == len(order):
            done.set_result(None)

    @callback
    def arrived(event):
        end = monotonic()
        events[session.sequence - 1].append(event.data["label"])
        if session.sequence > 1:
            arrivals.append(1000 * (end - entry.runtime_data.last_started))

    entries = hass.config_entries
    flow = await entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await entries.flow.async_configure(
        flow["flow_id"],
        {
            "camera": CAMERA,
            "baseline": "2",
            "motion": "off",
        },
    )
    entry = result["result"]
    remove = hass.bus.async_listen(OBSERVATION, observed)
    remove_detection = hass.bus.async_listen(DETECTION, arrived)
    try:
        async with asyncio.timeout(75):
            while not done.done():
                if (
                    entry.runtime_data.errors
                    or entry.runtime_data.replaced
                    or entry.runtime_data.expired
                ):
                    raise RuntimeError("Incomplete run. No partial accuracy report.")
                await asyncio.sleep(0.02)
            await done
    finally:
        remove_detection()
        remove()
        await entries.async_unload(entry.entry_id)
    if [row[0] for row in records] != order:
        raise ValueError("Incomplete replay")
    for i, (_, _, present, _, _) in enumerate(records):
        recent = set().union(*(row[2] for row in records[max(0, i - 2) : i]))
        expected = present - recent
        if len(events[i]) != len(expected) or set(events[i]) != expected:
            raise ValueError("Missing or duplicate class arrival")
    first = records.pop(0)
    report = metrics.score_frames(
        (truth[i], boxes, present) for i, boxes, present, _, _ in records
    )
    report.update(
        {
            "frames": len(records),
            "arrival_events": len(arrivals),
            "arrivals_by_class": {
                kind: sum(kind in row for row in events[1:]) for kind in metrics.LABELS
            },
            "arrival_latency": metrics.timing(arrivals) if arrivals else None,
            "cold_ms": round(first[-1], 2),
            "end_to_end": metrics.timing([r[-1] for r in records]),
            "pi_stages": {
                key: metrics.timing([row[3][key] / 1_000_000 for row in records])
                for key in worker.STAGES
            },
        }
    )
    print("LAB " + json.dumps(report), file=sys.stderr, flush=True)


def visit_frames():
    frames = {}
    for i, pose in enumerate(replay.fixtures()):
        frame, annotation = (
            replay.render(scenes, pose, fresh=True)
            if fresh
            else replay.render(scenes, pose)
        )
        if identify(frame) != i:
            raise ValueError("Unreviewed visit fixture")
        if globals()["HELD_OUT"] == "v2" or fresh:
            replay.validate_pose(pose, annotation["objects"])
            frames[pose] = (i, frame)
            continue
        if globals()["HELD_OUT"]:
            expected = ["person"] * (int(pose[1] != 0) + int(pose[1] == 4)) + [
                "vehicle"
            ] * int(pose[2] != 0)
            if sorted(k for k, _ in annotation["objects"]) != expected:
                raise ValueError("Missing visit actor")
        for kind, (left, _, right, _) in annotation["objects"]:
            inside = 320 <= (left + right) / 2 < 960
            if inside != (pose[1 if kind == "person" else 2] >= 2):
                raise ValueError("Pose outside annotated region")
        frames[pose] = (i, frame)
    return frames


class VisitCamera(SyntheticCamera):
    """Select the current pose by elapsed time, independent of scheduler progress."""

    origin = None
    finished = False
    runtime = None

    async def async_camera_image(self, width=None, height=None):
        if self.finished:
            await asyncio.Event().wait()
        now = monotonic()
        if self.origin is None and self.samples:
            self.origin = now
        elapsed = now - self.origin if self.origin is not None else -1
        self.finished = elapsed >= replay.DURATION
        step = max(0, bisect_right(self.times, elapsed) - 1)
        index, image = self.frames[self.poses[step]]
        self.samples.append((elapsed, index))
        # Read at capture time. Another request may start before HA gets the reply.
        self.burst_counts.append(self.runtime.burst_captures if self.runtime else 0)
        return image


async def measure_visits(hass, entity, reader):
    entity.frames = await hass.async_add_executor_job(visit_frames)
    transitions, truth = replay.schedule()
    entity.times, entity.poses = zip(*transitions)
    entity.samples = []
    entity.burst_counts = []
    session = hass.data[LAB] = Evaluation(hass, entity, reader)
    events, results = [], []
    starts = []
    entries = hass.config_entries
    flow = await entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await entries.flow.async_configure(
        flow["flow_id"],
        {
            "camera": CAMERA,
            "baseline": str(globals()["VISIT_HZ"]),
            "motion": "off",
            "zone": "center",
            "adaptive": "3" if globals()["ADAPTIVE"] else "off",
        },
    )
    entry = result["result"]
    runtime = entry.runtime_data
    entity.runtime = runtime
    if runtime.adaptive != globals()["ADAPTIVE"]:
        raise ValueError("Unexpected sampling mode")

    @callback
    def observed(event):
        results.append((monotonic(), session.replies.popleft(), event.data))
        starts.append(runtime.last_started)

    @callback
    def arrived(event):
        # A queued frame can already be in flight while this callback runs.
        # Only completed observations can have emitted an arrival.
        events.append((monotonic(), runtime.completed, event.data))

    remove = hass.bus.async_listen(OBSERVATION, observed)
    remove_detection = hass.bus.async_listen(DETECTION, arrived)
    try:
        async with asyncio.timeout(replay.DURATION + 6):
            while not entity.finished or len(results) < len(entity.samples):
                if runtime.errors or runtime.expired or runtime.replaced:
                    raise RuntimeError("Incomplete visit run")
                await asyncio.sleep(0.02)
            await hass.async_block_till_done()
    finally:
        remove_detection()
        remove()
        await entries.async_unload(entry.entry_id)
    if (
        runtime.errors
        or runtime.expired
        or runtime.replaced
        or session.replies
        or len(entity.samples) != len(results)
        or len(results) != session.sequence
    ):
        raise ValueError("Incomplete visit replay")
    origin = entity.origin
    service, inference = [], []
    outside = 0
    confirmation = Confirmation("center")
    for start, (elapsed, index), (end, reply, data) in zip(
        starts, entity.samples, results, strict=True
    ):
        actual, boxes, _, stages = reply
        reported = [
            (obj["label"], obj["score"], tuple(obj["box"])) for obj in data["objects"]
        ]
        if fresh:
            boxes = confirmation.filter(boxes, start)
        if index != actual or data["zone"] != "center" or boxes != reported:
            raise ValueError("Mismatched observation")
        if 0 <= elapsed < replay.DURATION:
            for obj in data["objects"]:
                x1, _, x2, _ = obj["box"]
                inside = 0.25 <= (x1 + x2) / 2 < 0.75
                if obj["in_zone"] != inside:
                    raise ValueError("Wrong zone membership")
                outside += not inside
            service.append((end - origin - elapsed) * 1000)
            inference.append(stages["inference"] / 1_000_000)
    alerts = []
    for end, sequence, data in events:
        elapsed = entity.samples[sequence - 1][0]
        expected = [
            obj
            for obj in results[sequence - 1][2]["objects"]
            if obj["label"] == data["label"] and obj["in_zone"]
        ]
        if (
            data["zone"] != "center"
            or not expected
            or data["objects"] != expected
            or data["count"] != len(expected)
        ):
            raise ValueError("Mismatched alert")
        alerts.append((data["label"], elapsed, end - origin))
    report = visits.score(truth, alerts, metrics.timing)
    if globals()["HELD_OUT"]:
        report.update(replay.breakdown(truth, alerts))
    if fresh:
        baseline = Scheduler(None, None, None, 2, 0, zone="center")
        previous = []
        evidence = []
        for start, (t, _), (_, reply, _) in zip(
            starts, entity.samples, results, strict=True
        ):
            boxes = reply[1]
            strong = [obj for obj in boxes if obj[1] >= 0.5]
            previous.extend((kind, t, t) for kind in baseline.arrivals(strong, start))
            evidence.append((t, [(k, s, in_zone(b, "center")) for k, s, b in boxes]))
        report["evidence"] = replay.evidence_counts(truth, evidence)
        report["weak_alerts"] = sum(
            max(obj["score"] for obj in data["objects"]) < 0.5 for _, _, data in events
        )
    if globals()["HELD_OUT"] == "v2":
        # Score the previous decision rule after unloading, on identical samples.
        samples = (
            (start, t, {obj["label"] for obj in data["objects"] if obj["in_zone"]})
            for start, (t, _), (_, _, data) in zip(
                starts, entity.samples, results, strict=True
            )
        )
        previous = replay.previous_alerts(samples)
    if globals()["HELD_OUT"] == "v2" or fresh:
        comparison = visits.score(truth, previous, metrics.timing)
        report["previous_policy"] = {
            key: comparison[key]
            for key in (
                "matched",
                "by_class",
                "duplicates",
                "false_alerts",
                "short_matched",
            )
        }
        report["previous_policy"].update(replay.breakdown(truth, previous))
    opportunities = sum(
        any(start <= t < end for t, _ in entity.samples) for _, start, end in truth
    )
    detected = sum(
        any(
            start <= t < end
            and any(obj["in_zone"] and obj["label"] == kind for obj in data["objects"])
            for (t, _), (_, _, data) in zip(entity.samples, results, strict=True)
        )
        for kind, start, end in truth
    )
    if fresh:
        intervals = []
        for i, (t, _) in enumerate(entity.samples):
            if (
                i
                and 0 <= t < replay.DURATION
                and entity.burst_counts[i] > entity.burst_counts[i - 1]
            ):
                intervals.append((starts[i] - starts[i - 1]) * 1000)
        report["sampling"] = {
            "adaptive": runtime.adaptive,
            "bursts": runtime.bursts,
            "burst_captures": len(intervals),
            "effective_hz": round(len(service) / replay.DURATION, 3),
            "burst_interval": metrics.timing(intervals) if intervals else None,
        }
    report.update(
        {
            "duration_s": round(replay.DURATION, 2),
            "frames": len(service),
            "outside_boxes": outside,
            "sample_hz": runtime.baseline,
            "visits_sampled": opportunities,
            "visits_with_in_zone_detection": detected,
            "sample_to_observation": metrics.timing(service),
            "inference": metrics.timing(inference),
        }
    )
    print("LAB " + json.dumps(report), file=sys.stderr, flush=True)


async def main():
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
    )
    try:
        if globals()["VISITS"]:
            entity = VisitCamera()
            await run_core(entity, lambda hass: measure_visits(hass, entity, reader))
        else:
            entity = SceneCamera()
            await run_core(entity, lambda hass: measure(hass, entity, reader))
    finally:
        transport.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(asyncio.wait_for(main(), 355 if globals()["HELD_OUT"] else 95))
