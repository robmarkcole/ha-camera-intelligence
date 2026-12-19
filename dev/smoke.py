"""Run only inside the isolated container created by tools/dev_ha.py."""

import asyncio
import io
import logging
import statistics
import sys
from time import perf_counter_ns

if __name__ == "__main__" and (sys.argv != ["-"] or __file__ != "<stdin>"):
    raise SystemExit("Use tools/dev_ha.py for the isolated smoke test")

from homeassistant import bootstrap, loader
from homeassistant.components import camera
from homeassistant.core import HomeAssistant, callback
from PIL import Image

EVENT = "camera_intelligence_test_observation"


class SyntheticCamera(camera.Camera):
    _attr_name = "Synthetic"
    _attr_unique_id = "synthetic"

    async def async_camera_image(self, width=None, height=None):
        with io.BytesIO() as buffer:
            Image.new("RGB", (320, 240), "white").save(buffer, "JPEG")
            return buffer.getvalue()


def scripted_worker(content):
    """Check the synthetic marker. No model or transport is involved."""
    with Image.open(io.BytesIO(content)) as image:
        if image.size != (320, 240) or image.getpixel((0, 0)) != (255, 255, 255):
            raise ValueError("Unexpected synthetic frame")
    return {"label": "person", "synthetic": True}


async def sample(hass):
    received = asyncio.get_running_loop().create_future()

    @callback
    def on_event(event):
        received.set_result((perf_counter_ns(), event.data))

    hass.bus.async_listen_once(EVENT, on_event)
    start = perf_counter_ns()
    frame = await camera.async_get_image(hass, "camera.synthetic")
    result = await hass.async_add_executor_job(scripted_worker, frame.content)
    hass.bus.async_fire(EVENT, result)
    end, data = await asyncio.wait_for(received, 3)
    if data != {"label": "person", "synthetic": True}:
        raise ValueError("Unexpected event")
    return (end - start) / 1_000_000


async def run_core(entity, measure):
    hass = HomeAssistant("/config")
    loader.async_setup(hass)
    hass.config.skip_pip = True
    try:
        if not await bootstrap.async_from_config_dict({"camera": {}}, hass):
            raise RuntimeError("Core setup failed")
        await hass.data[camera.DATA_COMPONENT].async_add_entities([entity])
        await hass.async_start()
        await measure(hass)
    finally:
        await hass.async_stop(force=True)


async def smoke(hass):
    await sample(hass)
    times = sorted([await sample(hass) for _ in range(100)])
    print(
        f"Dev HA synthetic loop, scripted worker, n=100, "
        f"p50={statistics.median(times):.2f} ms, p95={times[94]:.2f} ms"
    )


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(asyncio.wait_for(run_core(SyntheticCamera(), smoke), 60))
