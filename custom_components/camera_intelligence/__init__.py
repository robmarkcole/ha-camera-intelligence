"""Native Home Assistant adapter for generated and opt-in camera samples."""

import asyncio
from contextlib import suppress

from homeassistant.components import camera as ha_camera
from homeassistant.const import Platform, STATE_ON
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event

from .pairing import detect
from .camera import (
    DemoCamera,
    DetectionCamera,
    checked_camera,
    render,
    prepare_snapshot,
    annotate,
    unavailable,
)
from .const import DETECTION, LAB, MOTION, OBSERVATION, SIGNAL, available
from .scheduler import LABELS, ZONES, Scheduler, in_zone

PLATFORMS = (Platform.CAMERA, Platform.SENSOR, Platform.BINARY_SENSOR, Platform.EVENT)


async def async_setup_entry(hass, entry):
    lab = hass.data.get(LAB)
    zone = entry.options.get("zone", "full")
    remote = entry.data.get("worker")
    if lab is not None and remote is not None:
        return False
    evaluation = bool(remote and remote.get("evaluation") is True)
    enabled = (
        evaluation
        and entry.options.get("consent") is True
        and bool(entry.options.get("source_id"))
    )
    preview = enabled and entry.options.get("preview") is True
    cameras, models = available(lab, remote)
    source = entry.options.get("camera", entry.data.get("camera"))
    model = entry.options.get("model", "nano")
    if (
        (not evaluation and source not in cameras)
        or (
            evaluation
            and (
                not isinstance(source, str)
                or not source.startswith("camera" + ".")
                or zone != "full"
                or entry.options.get("adaptive", "off") != "off"
            )
        )
        or model not in models
        or (lab is None and entry.options.get("motion", "off") != "off")
        or zone not in ZONES
        or entry.options.get("baseline") not in ("1", "2")
        or entry.options.get("adaptive", "off") not in ("off", "3")
        or entry.options.get("motion", "off") not in ("off", "2", "4")
    ):
        return False

    # A reload can replace entry.options while a capture is in flight.
    approved = entry.options

    def authorized():
        if not enabled or entry.options != approved:
            return False
        try:
            checked_camera(hass, approved)
        except (ValueError, RuntimeError):
            return False
        return True

    async def draw(frame, objects):
        if not authorized():
            raise ValueError("Source changed")
        if not preview:
            return None
        return await hass.async_add_executor_job(annotate, frame[0], objects)

    if evaluation:
        entity = None

        async def infer(frame):
            if not authorized():
                raise ValueError("Source changed")
            return await detect(remote, model, frame[1])
    elif lab is None:
        frames = await hass.async_add_executor_job(render, source)
        entity = DemoCamera(source, frames)
        if remote:

            async def infer(image):
                if image not in frames:
                    raise ValueError("Unexpected generated frame")
                return await detect(remote, model, image)
        else:
            infer = entity.infer
    else:
        entity = lab.cameras[source]
        infer = await lab.select(model)

    async def capture():
        try:
            if evaluation:
                if not authorized():
                    raise ValueError("Source changed")
                selected = checked_camera(hass, approved)
                snapshot = await ha_camera.async_get_image(hass, source)
                if not authorized() or checked_camera(hass, approved) is not selected:
                    raise ValueError("Camera changed")
                original, pixels = await hass.async_add_executor_job(
                    prepare_snapshot, snapshot.content, model
                )
                return (original if preview else None), pixels
            key = entity.entity_id if lab is None else source
            if not key or ha_camera.get_camera_from_entity_id(hass, key) is not entity:
                raise ValueError("Unpaired input")
            return (await ha_camera.async_get_image(hass, key)).content
        except TimeoutError:
            raise
        except Exception:
            raise RuntimeError("Source unavailable") from None

    @callback
    def publish(result, arrivals):
        if evaluation or result is None:
            async_dispatcher_send(hass, SIGNAL, None)
            return
        label, score, detections = result
        objects = [
            {
                "label": kind,
                "score": confidence,
                "box": list(box),
                "in_zone": in_zone(box, zone),
            }
            for kind, confidence, box in detections
        ]
        grouped = {
            kind: [obj for obj in objects if obj["label"] == kind] for kind in LABELS
        }
        common = {"zone": zone, "synthetic": True, "latency_ms": runtime.latency_ms}
        hass.bus.async_fire(
            OBSERVATION,
            {
                **common,
                "label": label,
                "score": round(score, 5),
                "objects": objects,
                "counts": {k: len(v) for k, v in grouped.items()},
            },
        )
        if not arrivals:
            async_dispatcher_send(hass, SIGNAL, None)
        for kind in arrivals:
            matches = [obj for obj in grouped[kind] if obj["in_zone"]]
            payload = {
                **common,
                "label": kind,
                "score": round(max(item["score"] for item in matches), 5),
                "count": len(matches),
                "objects": matches,
            }
            hass.bus.async_fire(DETECTION, payload)
            async_dispatcher_send(hass, SIGNAL, payload)

    motion = entry.options.get("motion", "off")
    runtime = Scheduler(
        capture,
        infer,
        publish,
        int(entry.options["baseline"]),
        0 if motion == "off" else int(motion),
        zone=zone,
        renderer=draw if evaluation else None,
        adaptive=entry.options.get("adaptive") == "3",
    )
    runtime.demo_camera = entity if lab is None else None
    if preview:
        runtime.demo_camera = DetectionCamera(
            runtime, await hass.async_add_executor_job(unavailable), authorized
        )
    runtime.platforms = PLATFORMS[:-1] if evaluation else PLATFORMS
    runtime.task = None
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, runtime.platforms)
    if evaluation and not enabled:
        return True

    @callback
    def update_motion(event=None):
        runtime.set_motion(hass.states.is_state(MOTION, STATE_ON))

    if runtime.motion:
        entry.async_on_unload(
            async_track_state_change_event(hass, [MOTION], update_motion)
        )
        update_motion()
    runtime.task = entry.async_create_background_task(
        hass, runtime.run(), "camera sampling"
    )
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(
        entry, entry.runtime_data.platforms
    ):
        return False
    task = entry.runtime_data.task
    if task is None:
        return True
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    return True
