"""Offline RF-DETR lab artifacts. Imports of native code occur only inside the Pi sandbox."""

import hashlib
import io
import math
import os
from pathlib import Path
import struct
import sys
from time import perf_counter_ns
import zipfile

WHEELS = {
    "flatbuffers-25.12.19-py2.py3-none-any.whl": "7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4",
    "protobuf-6.33.6-cp39-abi3-manylinux2014_aarch64.whl": "e2afbae9b8e1825e3529f88d514754e094278bb95eadc0e199751cdd9a2e82a2",
    "onnxruntime-1.32.0-cp313-cp313-manylinux_2_28_aarch64.whl": "54d02baff2df38777b4c3cc7af326406fe8b8a48f54720f4c446d2d327920a79",
}
MODELS = {
    "fp32": (
        "model.onnx",
        "9cbac6b11ce34a03034e4d5a24cfac5f18632fd6761d1311dd640232088d7fee",
    ),
    "int8": (
        "model_int8.onnx",
        "b7ac65b911fdb07b2f3f17b4a4e3bfada76e202f8b9c536b91159945c9fea7e1",
    ),
    "small": (
        "small_448_int8.onnx",
        "ac826d8b228bab78ab2d203bdac11860f191907309a1dfc9abd67479a039e905",
    ),
}
LIMIT = 110_000_000
CLASSES = (1, 3, 4, 6, 8)
THRESHOLD = 0.5
CANDIDATE = 0.25
PROPOSAL = 0.05
FRAME = (1280, 720)
REGION_SUMMARY = struct.Struct("!3I")


def artifacts(mode):
    return [*WHEELS.items(), MODELS[mode]]


def verify(data, digest):
    if not 0 < len(data) <= LIMIT or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Unapproved artifact")
    return data


def bundle(folder, mode):
    parts = []
    for name, digest in artifacts(mode):
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError("Expected a local artifact")
        data = verify(path.read_bytes(), digest)
        parts.append(struct.pack("!I", len(data)) + data)
    return b"".join(parts)


def receive(source, digest):
    (size,) = struct.unpack("!I", source.read(4))
    if not 0 < size <= LIMIT:
        raise ValueError("Invalid artifact size")
    data = source.read(size)
    if len(data) != size:
        raise EOFError("Short artifact")
    return verify(data, digest)


def classify(scores, threshold=THRESHOLD):
    if len(scores) != len(CLASSES) or not all(math.isfinite(score) for score in scores):
        raise ValueError("Invalid target scores")
    index = max(range(len(scores)), key=scores.__getitem__)
    best = float(scores[index])
    z = math.exp(-abs(best))
    confidence = (1 if best >= 0 else z) / (1 + z)
    return (2 if confidence < threshold else int(index != 0)), confidence


def target_box(box):
    """Convert normalized center format to clipped half-open corners."""
    cx, cy, width, height = map(float, box)
    if width < 0 or height < 0:
        raise ValueError("Invalid predicted dimensions")
    return tuple(
        min(1.0, max(0.0, n))
        for n in (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)
    )


def region_bounds(box):
    """Double the linear sampling resolution without padding near frame edges."""
    x, y = (
        min(size // 2, max(0, round((a + b) * size / 2) - size // 4))
        for a, b, size in zip(box[:2], box[2:], FRAME, strict=True)
    )
    return x, y, x + FRAME[0] // 2, y + FRAME[1] // 2


def project(box, crop):
    """Map normalized crop corners back to the original JPEG."""
    left, top, right, bottom = crop
    return tuple(
        (offset + value * extent) / size
        for value, offset, extent, size in zip(
            box,
            (left, top) * 2,
            (right - left, bottom - top) * 2,
            FRAME * 2,
            strict=True,
        )
    )


def same_person(a, b):
    """Require overlap of at least half the larger extent along both axes."""
    for axis in (0, 1):
        overlap = min(a[axis + 2], b[axis + 2]) - max(a[axis], b[axis])
        extent = max(a[axis + 2] - a[axis], b[axis + 2] - b[axis])
        if extent <= 0 or overlap < extent / 2:
            return False
    return True


def select_person(proposals):
    """Choose one weak, small person without an existing strong match."""
    strong = [box for kind, score, box in proposals if kind == 0 and score >= THRESHOLD]
    candidates = []
    for kind, score, box in proposals:
        x, y, right, bottom = box
        if (
            kind == 0
            and PROPOSAL <= score < THRESHOLD
            and 0 < right - x <= 0.15
            and 0.025 <= bottom - y <= 0.20
        ):
            candidates.append((kind, score, box))
    for candidate in sorted(candidates, key=lambda obj: -obj[1]):
        if not any(same_person(candidate[2], box) for box in strong):
            return candidate
    return None


def refine_person(detections, proposal, crop, predictions):
    """Return a new list for a matching strong person, otherwise leave the reply alone."""
    matches = []
    for kind, score, local in predictions:
        if kind == 0 and score >= THRESHOLD:
            box = project(local, crop)
            if same_person(proposal[2], box):
                matches.append((kind, score, box))
    if not matches:
        return None
    refined = max(matches, key=lambda obj: obj[1])
    duplicates = [
        obj
        for obj in detections
        if obj[0] == 0 and (obj == proposal or same_person(obj[2], refined[2]))
    ]
    if any(obj[1] >= THRESHOLD for obj in duplicates):
        return None
    kept = [obj for obj in detections if obj not in duplicates]
    if len(kept) >= 300:
        return None
    return [*kept, refined]


class Regions:
    """Budget one extra pass every other request at most. No retained images."""

    def __init__(self):
        self.skip = False
        self.runs = self.refined = self.added = 0

    def merge(self, detections, proposal, crop, predictions):
        merged = refine_person(detections, proposal, crop, predictions)
        if merged is None:
            return detections
        self.refined += 1
        self.added += proposal[1] < CANDIDATE
        return merged

    def summary(self):
        return REGION_SUMMARY.pack(self.runs, self.refined, self.added)

    def choose(self, proposals):
        if self.skip:
            self.skip = False
            return None
        proposal = select_person(proposals)
        if proposal is not None:
            self.runs += 1
            self.skip = True
        return proposal


def load(mode, *, temporal=False, regions=None):
    if regions is not None and (mode != "int8" or not temporal):
        raise ValueError("Regions require confidence-aware INT8 inference")
    if os.environ.get("ORT_DISABLE_TELEMETRY") != "1":
        raise RuntimeError("Telemetry must be disabled before imports")
    packages = Path("/tmp/packages")
    packages.mkdir()
    for digest in WHEELS.values():
        with zipfile.ZipFile(io.BytesIO(receive(sys.stdin.buffer, digest))) as wheel:
            wheel.extractall(packages)
    model = receive(sys.stdin.buffer, MODELS[mode][1])
    sys.path.insert(0, str(packages))
    import numpy as np
    import onnxruntime as ort
    import packaging
    from PIL import Image

    ort.disable_telemetry_events()
    if (np.__version__, ort.__version__, packaging.__version__, Image.__version__) != (
        "2.2.4",
        "1.32.0",
        "25.0",
        "11.1.0",
    ):
        raise RuntimeError("Unreviewed runtime")
    return build_detector(mode, model, ort, np, Image, temporal, regions)


def build_detector(mode, model, ort, np, Image, temporal, regions):
    small = mode == "small"
    side = 448 if small else 384
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3 if small else 4
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    if small:
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    else:
        for name, size in (("batch_size", 1), ("height", side), ("width", side)):
            opts.add_free_dimension_override_by_name(name, size)
    start = perf_counter_ns()
    session = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
    elapsed = perf_counter_ns() - start
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("Unexpected provider")

    if small and session.get_inputs()[0].shape != [1, 3, side, side]:
        raise RuntimeError("Expected a fixed 448 pixel input")
    threshold = CANDIDATE if temporal else THRESHOLD

    def predict(rgb, localized, floor):
        start = perf_counter_ns()
        resized = rgb.resize((side, side), Image.Resampling.BILINEAR)
        pixels = np.asarray(resized, dtype=np.float32) / np.float32(255)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        prepared = perf_counter_ns()
        logits, boxes = session.run(["logits", "pred_boxes"], {"pixel_values": tensor})
        inferred = perf_counter_ns()
        if (
            logits.shape != (1, 300, 91)
            or boxes.shape != (1, 300, 4)
            or not np.isfinite(logits).all()
            or not np.isfinite(boxes).all()
        ):
            raise ValueError("Invalid model output")
        targets = logits[0][:, CLASSES]
        label, confidence = classify(targets.max(axis=0), threshold)
        predictions = []
        if localized:
            logit_floor = math.log(floor / (1 - floor))
            for index in np.flatnonzero(targets.max(axis=1) >= logit_floor):
                kind, score = classify(targets[index], floor)
                if score >= floor:
                    predictions.append((kind, score, target_box(boxes[0, index])))
        return label, confidence, predictions, prepared - start, inferred - prepared

    def detect(frame, localized=False, *, pixels=False):
        start = perf_counter_ns()
        if pixels:
            if regions is not None or len(frame) != side * side * 3:
                raise ValueError("Invalid RGB frame")
            rgb = Image.frombytes("RGB", (side, side), frame)
        else:
            with Image.open(io.BytesIO(frame)) as image:
                if image.format != "JPEG" or image.size != FRAME:
                    raise ValueError("Expected generated 720p JPEG")
                rgb = image.convert("RGB")
        decoded = perf_counter_ns()
        floor = PROPOSAL if regions is not None else threshold
        label, score, proposals, prep, inference = predict(rgb, localized, floor)
        detections = [obj for obj in proposals if obj[1] >= threshold]
        if regions is not None:
            proposal = regions.choose(proposals)
            if proposal is not None:
                crop = region_bounds(proposal[2])
                before_crop = perf_counter_ns()
                patch = rgb.crop(crop)
                prep += perf_counter_ns() - before_crop
                _, _, people, extra_prep, extra_inference = predict(
                    patch, True, THRESHOLD
                )
                prep += extra_prep
                inference += extra_inference
                detections = regions.merge(detections, proposal, crop, people)
                if detections:
                    label, score, _ = max(detections, key=lambda obj: obj[1])
        post = perf_counter_ns() - decoded - prep - inference
        result = (label, float(score), (decoded - start, prep, inference, post))
        return (*result, detections) if localized else result

    return detect, elapsed
