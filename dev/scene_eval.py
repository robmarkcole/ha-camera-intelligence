"""Headless native HA evaluation. Only generated, hash-pinned inputs are allowed."""

import asyncio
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
from smoke import SyntheticCamera, run_core
from custom_components.camera_intelligence.const import (
    CAMERA,
    DOMAIN,
    LAB,
    OBSERVATION,
    DETECTION,
)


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
    index = scene_wire.identify(image)
    sys.stdout.buffer.write(worker.REQUEST.pack(sequence, len(image)) + image)
    sys.stdout.buffer.flush()
    return index


class Evaluation:
    def __init__(self, hass, camera, reader):
        self.hass = hass
        self.camera = camera
        self.reader = reader
        self.sequence = 0
        self.replies = deque()

    async def infer(self, image):
        self.sequence += 1
        index = await self.hass.async_add_executor_job(send, self.sequence, image)
        packet = await self.reader.readexactly(worker.NANO_REPLY.size)
        predictions = scene_wire.unpack(await self.reader.readexactly(scene_wire.SIZE))
        label, _, _, _, stages, score = worker.nano_response(
            packet, self.sequence, index, scenes=True
        )
        if (label == "none") != (not predictions) or (
            predictions and abs(predictions[0][1] - score) > 1e-5
        ):
            raise ValueError("Inconsistent result")
        self.replies.append((index, predictions, label, stages))
        return label, score, stages["inference"] / 1_000_000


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
    done = asyncio.get_running_loop().create_future()

    @callback
    def observed(event):
        end = monotonic()
        index, detections, label, stages = session.replies.popleft()
        records.append(
            (
                index,
                detections,
                event.data["label"],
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
    first = records.pop(0)
    report = metrics.score_frames(
        (truth[i], boxes, label) for i, boxes, label, _, _ in records
    )
    report.update(
        {
            "frames": len(records),
            "arrival_events": len(arrivals),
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


async def main():
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
    )
    try:
        entity = SceneCamera()
        await run_core(entity, lambda hass: measure(hass, entity, reader))
    finally:
        transport.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(asyncio.wait_for(main(), 95))
