"""Reproduce the exact synthetic JPEGs and COCO-format annotations outside Git."""

import base64
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from dev import scene_wire
from tools import dev_ha, pi_bench

CATEGORIES = ("person", "vehicle")


def coco(truth):
    images, annotations = [], []
    for scene in truth:
        index = scene["id"]
        images.append(
            {
                "id": index,
                "file_name": f"images/{index:02d}.jpg",
                "width": 1280,
                "height": 720,
                "scale": scene["scale"],
                "condition": scene["condition"],
                "sha256": scene_wire.HASHES[index],
            }
        )
        for label, (x1, y1, x2, y2) in scene["objects"]:
            if not (0 <= x1 < x2 <= 1280 and 0 <= y1 < y2 <= 720):
                raise ValueError("Invalid ground truth")
            annotations.append(
                {
                    "id": len(annotations) + 1,
                    "image_id": index,
                    "category_id": CATEGORIES.index(label) + 1,
                    "bbox": [x1, y1, x2 - x1, y2 - y1],
                    "area": (x2 - x1) * (y2 - y1),
                    "iscrowd": 0,
                }
            )
    return {
        "images": images,
        "annotations": annotations,
        "categories": [{"id": i, "name": name} for i, name in enumerate(CATEGORIES, 1)],
    }


def export(destination):
    if (
        destination.resolve().is_relative_to(pi_bench.DEV.parent)
        or destination.suffix != ".zip"
    ):
        raise ValueError("Choose a new zip outside this checkout")
    # Use the same encoder and renderer as the isolated HA replay.
    program = (
        (pi_bench.DEV / "scenes.py").read_text()
        + """
import base64, json
for i in range(COUNT):
    frame, labels = render(i)
    print(json.dumps([base64.b64encode(frame).decode(), labels]))
"""
    )
    data = subprocess.check_output(
        dev_ha.command(pi_bench.local_socket()),
        input=program.encode(),
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    frames, truth = [], []
    for index, line in enumerate(data.splitlines()):
        encoded, annotation = json.loads(line)
        jpeg = base64.b64decode(encoded, validate=True)
        if scene_wire.identify(jpeg) != index or annotation["id"] != index:
            raise ValueError("Unexpected fixture")
        frames.append(jpeg)
        truth.append(annotation)
    if len(frames) != len(scene_wire.HASHES):
        raise ValueError("Incomplete export")
    manifest = coco(truth)
    with ZipFile(destination, "x") as archive:
        for image, jpeg in zip(manifest["images"], frames, strict=True):
            archive.writestr(ZipInfo(image["file_name"]), jpeg)
        archive.writestr(ZipInfo("annotations.json"), json.dumps(manifest, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Supply a new external zip destination")
    try:
        export(Path(sys.argv[1]))
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Check Docker, the pinned encoder and external destination.")
