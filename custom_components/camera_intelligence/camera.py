"""Generated cameras for a standalone development install."""

import io
import random
from time import monotonic

from homeassistant.components.camera import Camera
from PIL import Image, ImageDraw

from .const import DEMO_CAMERAS, REMOTE_CAMERAS, DOMAIN


def texture(index):
    # Match the worker's pinned, generated 720p lab input.
    rng = random.Random(1280 + index)
    image = Image.frombytes("L", (320, 180), rng.randbytes(320 * 180))
    image = image.resize((1280, 720), Image.Resampling.BILINEAR).convert("RGB")
    image.paste("orange" if index else "blue", (320, 180, 640, 360))
    with io.BytesIO() as buf:
        image.save(buf, "JPEG", quality=80)
        return buf.getvalue()


def render(source):
    if source in REMOTE_CAMERAS:
        first = texture(0)
        return [first, texture(1) if source == "alternating" else first]
    frames = []
    for visible in (False, True):
        image = Image.new("RGB", (640, 360), "#a1c8db")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 160, 640, 360), fill="#455462")
        if source == "street":
            for x in range(0, 640, 100):
                draw.rectangle((x, 280, x + 60, 284), fill="white")
            if visible:
                draw.rounded_rectangle((160, 175, 352, 240), 12, fill="#ec994a")
                draw.rectangle((202, 144, 312, 180), fill="#ec994a")
                for x in (200, 310):
                    draw.ellipse((x - 16, 220, x + 16, 252), fill="#172335")
        elif visible:
            draw.ellipse((395, 90, 437, 132), fill="#ffce94")
            draw.rounded_rectangle((384, 134, 448, 215), 12, fill="#36bfad")
            for x in (400, 432):
                draw.line((x, 215, x, 288), fill="#172335", width=20)
        with io.BytesIO() as buf:
            image.save(buf, "JPEG")
            frames.append(buf.getvalue())
    return frames


class DemoCamera(Camera):
    def __init__(self, source, frames):
        super().__init__()
        self._attr_name = (DEMO_CAMERAS | REMOTE_CAMERAS)[source]
        self._attr_unique_id = f"{DOMAIN}_demo"
        self.source = source
        self.frames = frames

    async def async_camera_image(self, width=None, height=None):
        if self.source in REMOTE_CAMERAS:
            return self.frames[int(monotonic() * 2) % 2]
        return self.frames[int(monotonic() // 5) % 2]

    async def infer(self, content):
        if content == self.frames[0]:
            return "none", 0.0, 0.0, []
        if content != self.frames[1]:
            raise ValueError("Unexpected demo image")
        if self.source == "street":
            label, box = "vehicle", (0.25, 0.4, 0.55, 0.7)
        else:
            label, box = "person", (0.60, 0.25, 0.70, 0.80)
        return label, 1.0, 0.0, [(label, 1.0, box)]


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.runtime_data.demo_camera is not None:
        async_add_entities([entry.runtime_data.demo_camera])
