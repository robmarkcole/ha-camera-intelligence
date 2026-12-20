"""Native Home Assistant adapter restricted to an injected development session."""

import asyncio
from contextlib import suppress

from homeassistant.components import camera
from homeassistant.const import Platform, STATE_ON
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event

from .const import CAMERA, DETECTION, LAB, MOTION, OBSERVATION, SIGNAL
from .scheduler import LABELS, ZONES, Scheduler, in_zone

PLATFORMS = (Platform.SENSOR, Platform.BINARY_SENSOR, Platform.EVENT)


async def async_setup_entry(hass, entry):
    lab = hass.data.get(LAB)
    zone = entry.options.get("zone", "full")
    if (
        lab is None
        or zone not in ZONES
        or entry.data.get("camera") != CAMERA
        or entry.options.get("baseline") not in ("1", "2")
        or entry.options.get("adaptive", "off") not in ("off", "3")
        or entry.options.get("motion") not in ("off", "2", "4")
    ):
        return False

    async def capture():
        try:
            if camera.get_camera_from_entity_id(hass, CAMERA) is not lab.camera:
                raise ValueError("Unpaired input")
            return (await camera.async_get_image(hass, CAMERA)).content
        except HomeAssistantError as exc:
            raise RuntimeError("Synthetic source unavailable") from exc

    @callback
    def publish(result, arrivals):
        if result is None:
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

    motion = entry.options["motion"]
    runtime = Scheduler(
        capture,
        lab.infer,
        publish,
        int(entry.options["baseline"]),
        0 if motion == "off" else int(motion),
        zone=zone,
        adaptive=entry.options.get("adaptive") == "3",
    )
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def update_motion(event=None):
        runtime.set_motion(hass.states.is_state(MOTION, STATE_ON))

    if runtime.motion:
        entry.async_on_unload(
            async_track_state_change_event(hass, [MOTION], update_motion)
        )
        update_motion()
    runtime.task = entry.async_create_background_task(
        hass, runtime.run(), "synthetic sampling"
    )
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    task = entry.runtime_data.task
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    return True
