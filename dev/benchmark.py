"""Synthetic benchmark inside disposable Core. stdout is the binary request pipe."""

import asyncio
import io
import json
import logging
import math
import random
import statistics
import sys
from time import perf_counter_ns

if __name__ == "__main__" and (sys.argv != ["-c"] or "__file__" in globals()):
    raise SystemExit("Use the isolated Pi benchmark launcher")

from PIL import Image
from homeassistant.components import camera
from homeassistant.core import callback

import worker
from smoke import EVENT, SyntheticCamera, run_core

MODEL = globals().get("NANO_MODE")
SIZES = ((320, 240), (1280, 720), (1920, 1080))
COUNT = 100
INTERVAL = 0.2


def make_jpeg(width, height, index):
    # Deterministic textured geometry, independent of any camera or file.
    rng = random.Random(width + index)
    small = Image.frombytes(
        "L", (width // 4, height // 4), rng.randbytes(width * height // 16)
    )
    scene = small.resize((width, height), Image.Resampling.BILINEAR).convert("RGB")
    scene.paste(
        "orange" if index else "blue",
        (width // 4, height // 4, width // 2, height // 2),
    )
    with io.BytesIO() as buf:
        scene.save(buf, "JPEG", quality=80)
        return buf.getvalue()


class ReplayCamera(SyntheticCamera):
    content = b""

    async def async_camera_image(self, width=None, height=None):
        return self.content


def send(sequence, content, expected):
    before = perf_counter_ns()
    payload = worker.request(sequence, content, expected)
    prepared = perf_counter_ns() - before
    sys.stdout.buffer.write(payload)
    sys.stdout.buffer.flush()
    return prepared


async def sample(hass, reader, sequence, expected):
    received = asyncio.get_running_loop().create_future()

    @callback
    def on_event(event):
        if event.data.get("sequence") == sequence and not received.done():
            received.set_result((perf_counter_ns(), event.data))

    remove = hass.bus.async_listen(EVENT, on_event)
    try:
        async with asyncio.timeout(3):
            start = perf_counter_ns()
            image = await camera.async_get_image(hass, "camera.synthetic")
            retrieved = perf_counter_ns()
            prepared = await hass.async_add_executor_job(
                send, sequence, image.content, expected
            )
            stages = {}
            if MODEL:
                packet = await reader.readexactly(worker.NANO_REPLY.size)
                label, service, cpu, rss, stages, confidence = worker.nano_response(
                    packet, sequence, expected
                )
            else:
                packet = await reader.readexactly(worker.REPLY.size)
                label, service, cpu, rss = worker.response(packet, sequence, expected)
            replied = perf_counter_ns()
            observation = {"sequence": sequence, "label": label, "synthetic": True}
            if MODEL:
                observation["score"] = confidence
            if service + prepared > replied - retrieved:
                raise ValueError("Invalid timing")
            hass.bus.async_fire(EVENT, observation)
            end, data = await received
            if data != observation or service > replied - retrieved:
                raise ValueError("Invalid observation or interval")
            return {
                "total": end - start,
                "retrieval": retrieved - start,
                "worker": service,
                "cpu": cpu,
                "residual": replied - retrieved - service - prepared,
                "prepare_request": prepared,
                **stages,
                "positive": label != "none",
                "dispatch": end - replied,
                "rss_kib": rss,
            }
    finally:
        remove()


def summary(samples):
    result = {"peak_kib": max(row["rss_kib"] for row in samples)}
    if MODEL:
        result["mode"] = MODEL
        result["positive_events"] = sum(row["positive"] for row in samples)
    for key in (
        "total",
        "retrieval",
        "worker",
        "cpu",
        "residual",
        "dispatch",
        "prepare_request",
        *(worker.STAGES if MODEL else ()),
    ):
        values = sorted(row[key] for row in samples)
        result[key] = [
            round(ns / 1_000_000, 4)
            for ns in (
                statistics.median(values),
                values[math.ceil(len(values) * 0.95) - 1],
            )
        ]
    return result


async def measure(hass, entity, reader):
    sequence = 0
    results = []
    for group, (width, height) in enumerate(SIZES):
        if MODEL and height != 720:
            continue
        frames = [
            await hass.async_add_executor_job(make_jpeg, width, height, i)
            for i in range(2)
        ]
        rows = []
        overruns = 0
        for index in range(COUNT + 1):
            sequence += 1
            entity.content = frames[index % 2]
            before = asyncio.get_running_loop().time()
            if index == 1:
                warm_start = before
            row = await sample(hass, reader, sequence, 2 * group + index % 2)
            if index == 0:
                first = row["total"]
                first_service = row["worker"]
            else:
                rows.append(row)
            remaining = INTERVAL - (asyncio.get_running_loop().time() - before)
            if index and remaining < 0:
                overruns += 1
            if index < COUNT:
                await asyncio.sleep(max(0, remaining))
        elapsed = asyncio.get_running_loop().time() - warm_start
        results.append(
            {
                "width": width,
                "height": height,
                "bytes": list(map(len, frames)),
                "first_ms": round(first / 1_000_000, 4),
                "first_service_ms": round(first_service / 1_000_000, 4),
                "n": len(rows),
                "overruns": overruns,
                "warm_hz": round(len(rows) / elapsed, 3),
                "max_ms": round(max(r["total"] for r in rows) / 1_000_000, 4),
                **summary(rows),
            }
        )
    print("LAB " + json.dumps(results), file=sys.stderr, flush=True)


async def main():
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
    )
    try:
        entity = ReplayCamera()
        await run_core(entity, lambda hass: measure(hass, entity, reader))
    finally:
        transport.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(asyncio.wait_for(main(), timeout=150))
