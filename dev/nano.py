"""Offline Nano lab artifacts. Imports of native code occur only inside the Pi sandbox."""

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
}
LIMIT = 110_000_000
CLASSES = (1, 3, 4, 6, 8)
THRESHOLD = 0.5
CANDIDATE = 0.25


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


def load(mode, *, temporal=False):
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
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    for name, size in (("batch_size", 1), ("height", 384), ("width", 384)):
        opts.add_free_dimension_override_by_name(name, size)
    start = perf_counter_ns()
    session = ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
    elapsed = perf_counter_ns() - start
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("Unexpected provider")

    threshold = CANDIDATE if temporal else THRESHOLD
    logit_floor = math.log(threshold / (1 - threshold))

    def detect(frame, localized=False):
        start = perf_counter_ns()
        with Image.open(io.BytesIO(frame)) as image:
            if image.format != "JPEG" or image.size != (1280, 720):
                raise ValueError("Expected generated 720p JPEG")
            rgb = image.convert("RGB")
        decoded = perf_counter_ns()
        resized = rgb.resize((384, 384), Image.Resampling.BILINEAR)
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
        if localized:
            detections = []
            for index in np.flatnonzero(targets.max(axis=1) >= logit_floor):
                kind, score = classify(targets[index], threshold)
                if score >= threshold:
                    detections.append((kind, score, target_box(boxes[0, index])))
        end = perf_counter_ns()
        result = (
            label,
            float(confidence),
            (decoded - start, prepared - decoded, inferred - prepared, end - inferred),
        )

        return (*result, detections) if localized else result

    return detect, elapsed
