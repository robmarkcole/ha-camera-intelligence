"""Exercise the actual config and options flows in disposable, offline Core."""

import asyncio
import json
import logging
import math
import statistics
import sys

if sys.argv != ["-c"] or "__file__" in globals():
    raise SystemExit("Use the isolated HA lab launcher")

from homeassistant.components import camera as ha_camera
from homeassistant.config_entries import ConfigEntryState, SOURCE_USER
from homeassistant.core import callback

import probatio
import scene_wire
import worker
from benchmark import make_jpeg
from smoke import SyntheticCamera, run_core
from custom_components.camera_intelligence.const import (
    CAMERA,
    DETECTION,
    DOMAIN,
    LAB,
    MOTION,
    OBSERVATION,
)

CONNECTED = "binary_sensor.camera_intelligence_connected"
LATENCY = "sensor.camera_intelligence_latency"
ARRIVAL = "event.camera_intelligence_arrival"


class AlternatingCamera(SyntheticCamera):
    index = 0

    async def async_camera_image(self, width=None, height=None):
        self.index += 1
        return self.frames[self.index % 2]


class FixedCamera(SyntheticCamera):
    _attr_name = "Synthetic fixed view"
    _attr_unique_id = "synthetic_fixed"
    samples = 0

    async def async_camera_image(self, width=None, height=None):
        self.samples += 1
        return self.frame


def prepare(sequence, image):
    fixture = worker.identify(image)
    if fixture not in (2, 3):
        raise ValueError("Only generated 720p images")
    return worker.request(sequence, image, fixture), fixture


def send(packet):
    sys.stdout.buffer.write(packet)
    sys.stdout.buffer.flush()


class Session:
    """One outstanding reply across entry reloads and timeouts."""

    def __init__(self, hass, camera, fixed, reader):
        self.models = (
            ("scripted",)
            if SCRIPTED
            else (("nano", "small") if MODEL == "both" else (MODEL,))
        )
        self.active = self.models[0]
        self.hass = hass
        self.cameras = {CAMERA: camera, fixed.entity_id: fixed}
        self.reader = reader
        self.sequence = 0
        self.waiting = False

    async def select(self, model):
        if model not in self.models:
            raise ValueError("Unpaired model")
        if model != self.active:
            async with asyncio.timeout(60):
                if self.waiting:
                    await self.reader.readexactly(
                        worker.NANO_REPLY.size + scene_wire.SIZE
                    )
                    self.waiting = False
                packet = worker.REQUEST.pack(0, self.models.index(model) + 1)
                await self.hass.async_add_executor_job(send, packet)
                if await self.reader.readexactly(4) != worker.READY:
                    raise RuntimeError("Worker switch failed")
                self.active = model
        return self.infer

    async def infer(self, image):
        if self.waiting:
            # The previous call was cancelled. Drain its reply without publishing it.
            await self.reader.readexactly(worker.NANO_REPLY.size + scene_wire.SIZE)
            self.waiting = False
            raise RuntimeError("Discarded late result")
        packet, fixture = await self.hass.async_add_executor_job(
            prepare, self.sequence + 1, image
        )
        self.sequence += 1
        self.waiting = True
        await self.hass.async_add_executor_job(send, packet)
        reply = await self.reader.readexactly(worker.NANO_REPLY.size + scene_wire.SIZE)
        self.waiting = False
        label, score, stages, objects = worker.object_response(
            reply, self.sequence, fixture, scene_wire
        )
        return label, score, stages["inference"] / 1_000_000, objects


async def until(predicate, timeout=20):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.03)


def check_marketplace(metadata):
    """Run pinned Core's install checks on the extracted archive without GitHub."""
    from pathlib import Path
    from homeassistant.components.marketplace.repositories import base, integration

    root = Path("/config/custom_components") / DOMAIN
    manifest = json.loads((root / "manifest.json").read_text())
    package = base.RepositoryManifest.from_dict(json.loads(metadata))
    assert package.name == manifest["name"]
    assert package.homeassistant == "2026.12.2"
    assert integration._validated_domain(manifest["domain"]) == DOMAIN
    for key, validate in integration.INTEGRATION_MANIFEST_VALUES.items():
        validate(manifest[key])
    integration._check_loadable_manifest(root, DOMAIN)


async def exercise_install(hass, begin):
    """Install and reconfigure without injecting a session."""
    entries = hass.config_entries
    form = await begin()
    assert form["type"] == "form"
    for invalid in ({"camera": CAMERA}, {"model": "small"}):
        try:
            form["data_schema"](invalid)
        except probatio.MultipleInvalid:
            pass
        else:
            raise AssertionError("Unavailable source or model accepted")
    config = {"camera": "street", "model": "demo", "baseline": "2", "motion": "off"}
    result = await entries.flow.async_configure(form["flow_id"], config)
    entry = result["result"]
    await until(lambda: entry.state == ConfigEntryState.LOADED)
    first = entry.runtime_data
    await until(lambda: first.completed >= 2)
    assert first.demo_camera.source == "street"
    assert (await begin())["type"] == "abort"
    options = await entries.options.async_init(entry.entry_id)
    await entries.options.async_configure(
        options["flow_id"], {**config, "camera": "walk"}
    )
    await until(
        lambda: (
            first.task.done()
            and entry.state == ConfigEntryState.LOADED
            and entry.runtime_data is not first
        )
    )
    second = entry.runtime_data
    await until(lambda: second.completed >= 2)
    assert second.demo_camera.source == "walk"
    assert second.errors == 0
    assert await entries.async_reload(entry.entry_id)
    restored = entry.runtime_data
    await until(lambda: restored.completed >= 1)
    assert restored.demo_camera.source == "walk" and second.task.done()
    await entries.async_remove(entry.entry_id)
    assert restored.task.done() and entries.async_get_entry(entry.entry_id) is None


async def exercise_evaluation(hass, begin, entity):
    """Exercise the packaged integration with a generated source and stub transport."""
    from unittest.mock import patch
    from custom_components.camera_intelligence import pairing
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    assert registry.async_get(entity.entity_id) is not None

    calls = []

    async def exchange(config, path, body=None, model=None):
        if path == "/pair":
            return {"models": ["small"], "evaluation": True, "key": "a" * 64}
        assert path == "/evaluate" and model == "small"
        assert len(body) == 448 * 448 * 3
        calls.append(model)
        return {
            "model": model,
            "label": "vehicle",
            "score": 0.9,
            "objects": [["vehicle", 0.9, [0.1, 0.1, 0.4, 0.5]]],
            "inference_ms": 5,
        }

    entries = hass.config_entries
    with patch.object(pairing, "request", exchange):
        form = await begin()
        configure = entries.flow.async_configure
        flow = form["flow_id"]
        form = await configure(flow, {"connect_worker": True})
        assert form["step_id"] == "pair"
        form = await configure(
            flow,
            {
                "address": ".".join(map(str, (127, 0, 0, 1))),
                "invitation": "b" * 64 + "." + "c" * 48,
            },
        )
        assert form["step_id"] == "evaluation"
        config = {"camera": entity.entity_id, "model": "small", "baseline": "1"}
        result = await configure(flow, config)
        entry = result["result"]
        await until(lambda: entry.state == ConfigEntryState.LOADED)
        assert not calls and entry.runtime_data.task is None
        for invalid in (
            {"preview": True},
            {"camera": "camera" + ".missing", "consent": True},
        ):
            bad = await entries.options.async_init(entry.entry_id)
            result = await entries.options.async_configure(
                bad["flow_id"], {**config, **invalid}
            )
            assert result["errors"] and entry.runtime_data.task is None
            entries.options.async_abort(bad["flow_id"])

        async def change(**extra):
            before = entry.runtime_data
            form = await entries.options.async_init(entry.entry_id)
            await entries.options.async_configure(form["flow_id"], {**config, **extra})
            await until(
                lambda: (
                    entry.state == ConfigEntryState.LOADED
                    and entry.runtime_data is not before
                )
            )
            return entry.runtime_data

        live = await change(consent=True)
        await until(lambda: live.completed >= 2)
        assert live.counts["vehicle"] == 1 and len(calls) >= 2
        from custom_components.camera_intelligence.sensor import Latency

        assert {"counts", "total_boxes"} <= Latency._unrecorded_attributes
        assert hass.states.get(ARRIVAL) is None
        assert live.preview is None and live.demo_camera is None
        assert await entries.async_reload(entry.entry_id)
        restored = entry.runtime_data
        await until(lambda: restored.completed >= 1)
        assert restored.demo_camera is None
        assert live.task.done()
        live = await change(consent=True, preview=True)
        await until(lambda: live.completed > 0)
        camera = live.demo_camera
        assert await camera.async_camera_image() == live.preview != camera.blank
        assert {"counts", "total_boxes"} <= hass.states.get(LATENCY).attributes.keys()
        with patch(
            "custom_components.camera_intelligence.camera.source_id",
            return_value="replacement",
        ):
            previous = len(calls)
            assert await camera.async_camera_image() == camera.blank
            await until(lambda: live.errors > 0)
            assert live.preview is None and len(calls) == previous
        await until(lambda: live.online)
        # Change identity while the snapshot is being fetched. No upload is allowed.
        original = ha_camera.async_get_image
        replaced = False

        async def substitute(*args, **kwargs):
            nonlocal replaced
            image = await original(*args, **kwargs)
            replaced = True
            return image

        expected = entry.options["source_id"]
        failures = live.errors
        previous = len(calls)
        with (
            patch.object(ha_camera, "async_get_image", substitute),
            patch(
                "custom_components.camera_intelligence.camera.source_id",
                side_effect=lambda *_: "different" if replaced else expected,
            ),
        ):
            await until(lambda: live.errors > failures)
            assert replaced and len(calls) == previous and live.preview is None
        await until(lambda: live.online)
        live.last_started -= 5
        assert await camera.async_camera_image() == camera.blank
        # Without the new binding an older consent must never start sampling.
        entries.async_update_entry(
            entry, options={k: v for k, v in entry.options.items() if k != "source_id"}
        )
        assert await entries.async_reload(entry.entry_id)
        assert (
            entry.runtime_data.task is None and entry.runtime_data.demo_camera is None
        )
        paused = await change(consent=False)
        assert paused.task is None and live.task.done() and live.preview is None
        assert await entries.async_reload(entry.entry_id)
        assert entry.runtime_data.task is None
        await entries.async_remove(entry.entry_id)


async def exercise(hass, entity, reader, scripted, disconnect, seconds):
    entity.frames = [
        await hass.async_add_executor_job(make_jpeg, 1280, 720, i) for i in range(2)
    ]
    hass.states.async_set(MOTION, "off")
    entries = hass.config_entries

    async def begin():
        return await entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    if scripted:
        check_marketplace(globals()["MARKETPLACE"])
        await exercise_install(hass, begin)
        await exercise_evaluation(hass, begin, entity)
    fixed = FixedCamera()
    fixed.frame = entity.frames[0]
    await hass.data[ha_camera.DATA_COMPONENT].async_add_entities([fixed])
    hass.data[LAB] = Session(hass, entity, fixed, reader)
    observations, detections = [], []
    initial = []

    @callback
    def observe(event):
        if not observations:
            initial.append(event.data)
        observations.append(event.data["latency_ms"])

    @callback
    def detect(event):
        detections.append(event.data)

    remove_observer = hass.bus.async_listen(OBSERVATION, observe)
    remove_detector = hass.bus.async_listen(DETECTION, detect)
    flow = await begin()
    assert flow["type"] == "form"
    result = await entries.flow.async_configure(
        flow["flow_id"],
        {
            "camera": CAMERA,
            "baseline": "2",
            "motion": "4",
        },
    )
    entry = result["result"]
    await until(lambda: entry.state == ConfigEntryState.LOADED)
    runtime = entry.runtime_data
    assert not runtime.adaptive
    await until(lambda: runtime.completed >= 6)
    assert hass.states.is_state(CONNECTED, "on")
    assert hass.states.get(LATENCY).attributes["target_hz"] == 2
    assert hass.states.get(ARRIVAL) is not None
    if scripted:
        assert initial[0]["counts"] == {"person": 2, "vehicle": 1}
        assert [d["label"] for d in detections] == ["person", "vehicle", "person"]
        assert [d["count"] for d in detections] == [2, 1, 1]
        for d in detections:
            assert len(d["objects"]) == d["count"]
            assert all(obj["label"] == d["label"] for obj in d["objects"])
        assert (
            detections[0]["objects"] + detections[1]["objects"] == initial[0]["objects"]
        )
        assert hass.states.get(ARRIVAL).attributes["event_type"] == "person"
        for kind, score in (("person", 0.9), ("vehicle", 0.7)):
            state = hass.states.get(f"event.camera_intelligence_{kind}_arrival")
            assert state.attributes["event_type"] == kind
            assert state.attributes["score"] == score
            assert state.attributes["count"] == 1
    baseline = observations[1:6]
    if disconnect:
        await until(lambda: hass.states.is_state(CONNECTED, "off"))
        assert hass.states.is_state(LATENCY, "unavailable")
        await until(lambda: hass.states.is_state(CONNECTED, "on"), 65)
        assert runtime.errors > 0
    hass.states.async_set(MOTION, "on")
    await until(lambda: runtime.rate == 4)
    count = runtime.completed
    await until(lambda: runtime.completed >= count + 14)
    assert runtime.frames.qsize() <= 1
    if scripted:
        # Only the scripted worker is guaranteed to take longer than 250 ms.
        assert runtime.replaced > 0
    hass.states.async_set(MOTION, "off")
    await until(lambda: runtime.rate == 2)
    # Exclude the last burst frames before recording steady-state latency.
    await until(lambda: runtime.completed >= count + 17)
    steady = {}
    if seconds:
        first = len(observations)
        replaced = runtime.replaced
        await asyncio.sleep(seconds)
        samples = sorted(observations[first:])
        assert samples
        steady = {
            "count": len(samples),
            "replaced": runtime.replaced - replaced,
            "median_ms": round(statistics.median(samples), 2),
            "p95_ms": samples[math.ceil(len(samples) * 0.95) - 1],
        }
    stats = runtime.diagnostics()
    assert stats["online"]
    if not disconnect:
        assert stats["errors"] == 0

    options = await entries.options.async_init(entry.entry_id)
    assert options["type"] == "form"
    await entries.options.async_configure(
        options["flow_id"],
        {
            "baseline": "1",
            "motion": "off",
            "zone": "right",
            "adaptive": "3",
            "camera": fixed.entity_id,
            "model": hass.data[LAB].models[-1],
        },
    )
    await until(
        lambda: (
            runtime.task.done()
            and entry.state == ConfigEntryState.LOADED
            and entry.runtime_data is not runtime
        ),
        timeout=70,
    )
    updated = entry.runtime_data
    assert hass.data[LAB].active == hass.data[LAB].models[-1]
    hass.states.async_set(MOTION, "on")
    await until(lambda: updated.completed >= 2)
    assert fixed.samples >= 2 and entry.options["camera"] == fixed.entity_id
    assert updated.adaptive and updated.rate == 1 and updated.zone == "right"
    unloaded = await entries.async_unload(entry.entry_id)
    assert unloaded
    assert updated.task.done()
    assert entry.state == ConfigEntryState.NOT_LOADED
    assert hass.states.get(LATENCY) is None or hass.states.is_state(
        LATENCY, "unavailable"
    )
    finished = len(observations)
    hass.states.async_set(MOTION, "off")
    await asyncio.sleep(0.6)
    assert len(observations) == finished
    remove_observer()
    remove_detector()
    print(
        "LAB "
        + json.dumps(
            {
                "mode": "scripted" if scripted else "worker",
                "baseline_median_ms": round(statistics.median(baseline), 2),
                "disconnect_recovered": disconnect,
                "observations": finished,
                "arrivals": len(detections),
                "before_reload": stats,
                "steady": steady,
                "options_and_unload": True,
                "evaluation_checks": scripted,
                "marketplace_manifest": scripted,
            }
        ),
        file=sys.stderr,
        flush=True,
    )


async def main(scripted, disconnect, seconds):
    reader = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
    )
    try:
        entity = AlternatingCamera()
        await run_core(
            entity,
            lambda hass: exercise(hass, entity, reader, scripted, disconnect, seconds),
        )
    finally:
        transport.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    seconds = globals()["SECONDS"]
    asyncio.run(
        asyncio.wait_for(
            main(globals()["SCRIPTED"], globals()["DISCONNECT"], seconds), 170 + seconds
        )
    )
