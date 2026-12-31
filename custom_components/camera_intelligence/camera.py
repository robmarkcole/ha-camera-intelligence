"""Generated sources and optional paired evaluation preview."""

import io
import random
from time import monotonic

from homeassistant.components.camera import Camera, get_camera_from_entity_id
from homeassistant.helpers import entity_registry as registry
from homeassistant.exceptions import HomeAssistantError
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


def source_id(hass, source):
    """The registry record survives restarts but changes on replacement."""
    record = registry.async_get(hass).async_get(source)
    if not record or record.domain != "camera" or record.platform == DOMAIN:
        return None
    return record.id


def checked_camera(hass, options):
    source = options["camera"]
    if not options.get("source_id") or source_id(hass, source) != options["source_id"]:
        raise ValueError("Select the camera again")
    try:
        selected = get_camera_from_entity_id(hass, source)
    except HomeAssistantError:
        raise ValueError("Camera unavailable") from None
    if isinstance(selected, (DetectionCamera, DemoCamera)) or not selected.available:
        raise ValueError("Camera unavailable")
    return selected


def prepare_snapshot(data, model):
    if not data or len(data) > 8 * 1024 * 1024:
        raise ValueError("Invalid snapshot size")
    side = {"nano": 384, "small": 448}[model]
    with Image.open(io.BytesIO(data), formats=("JPEG",)) as frame:
        if frame.width * frame.height > 12_000_000 or max(frame.size) > 8192:
            raise ValueError("Oversized snapshot")
        rgb = frame.convert("RGB")
    return rgb, rgb.resize((side, side), Image.Resampling.BILINEAR).tobytes()


def annotate(frame, objects):
    image = frame.copy()
    image.thumbnail((1280, 720))
    draw = ImageDraw.Draw(image)
    w, h = image.size
    size = max(12, min(w, h) // 45)
    for kind, score, (left, top, right, bottom) in objects:
        color = "#ffbf47" if kind == "person" else "#3be4ff"
        box = (
            int(left * (w - 1)),
            int(top * (h - 1)),
            int(right * (w - 1)),
            int(bottom * (h - 1)),
        )
        draw.rectangle(box, outline=color, width=3)
        label = f"{kind.title()} {score:.0%}"
        _, _, width, height = draw.textbbox((0, 0), label, font_size=size)
        x = max(0, min(box[0], w - width - 10))
        y = max(0, min(box[1] - height - 8, h - height - 8))
        draw.rectangle((x, y, x + width + 8, y + height + 6), fill=color)
        draw.text((x + 4, y + 1), label, font_size=size, fill="#071320")
    with io.BytesIO() as out:
        image.save(out, "JPEG", quality=88)
        return out.getvalue()


class DetectionCamera(Camera):
    _attr_name = "Camera intelligence detections"
    _attr_unique_id = f"{DOMAIN}_annotated"

    def __init__(self, runtime, blank, authorized):
        super().__init__()
        self.runtime = runtime
        self.blank = blank
        self.authorized = authorized

    async def async_camera_image(self, width=None, height=None):
        runtime = self.runtime
        if (
            runtime.online
            and self.authorized()
            and runtime.last_started is not None
            and runtime.clock() - runtime.last_started < 4
        ):
            return runtime.preview or self.blank
        return self.blank


def unavailable():
    image = Image.new("RGB", (640, 360), "#101920")
    ImageDraw.Draw(image).text(
        (320, 180),
        "Waiting for a current detection frame",
        fill="white",
        font_size=20,
        anchor="mm",
    )
    return annotate(image, [])
