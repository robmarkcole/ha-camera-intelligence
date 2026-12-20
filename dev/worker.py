"""Single-flight scripted lab worker and binary protocol. No sockets or files."""

import hashlib
import math
import resource
import struct
import sys
import time

# SHA-256 of the six synthetic JPEGs generated in the pinned dev environment.
# Adjacent pairs represent two different scripted labels at the same size.
FIXTURES = (
    "a177dfb0eba7e12f3303c7e074d6276a3afd48b06c1bdcb21e5b89bf500b0fa7",
    "0bec17cce7077840c688e1a73366465725f640a889d99438ac81ced412f66038",
    "1af25112435cdef9913102370ecb42ed069d8fdd807008df5f30eb997854f4ad",
    "678d00b5c95ca30730147711d9014c7d325688784abce349b4548cabb5f1d32c",
    "14512df80858a80190f8f97166d84439b95c95e0f6e3a80e75f6b062ea3f1106",
    "e2216f315af414057286cab6f35b94d457792424b26b60ccacc7f5f5e4deba14",
)
LABELS = ("person", "vehicle")
MAX_BYTES = 512 * 1024
REQUEST = struct.Struct("!II")
REPLY = struct.Struct("!IBBQQI")
READY = b"LAB1"
NANO_REPLY = struct.Struct("!IBBQQI5Qf")
STAGES = ("verify", "decode", "preprocess", "inference", "postprocess")


def nano_response(packet, sequence, expected, *, scenes=False, scene_count=64):
    returned, fixture, label, service, cpu, rss, *timings, score = NANO_REPLY.unpack(
        packet
    )
    if (
        returned != sequence
        or fixture != expected
        or fixture not in (range(scene_count) if scenes else (2, 3))
        or label > 2
        or not math.isfinite(score)
        or not 0 <= score <= 1
        or sum(timings) > service
        or not timings[3]
    ):
        raise ValueError("Invalid inference reply")
    return (
        (*LABELS, "none")[label],
        service,
        cpu,
        rss,
        dict(zip(STAGES, timings)),
        score,
    )


def object_response(packet, sequence, expected, wire, *, scenes=False, held_out=False):
    """Validate the full frame before forwarding or publishing any detections."""
    if held_out and not scenes:
        raise ValueError("Held-out data requires scene mode")
    if len(packet) != NANO_REPLY.size + wire.SIZE:
        raise ValueError("Invalid observation size")
    if held_out not in (False, True, "v1", "v2", "v3"):
        raise ValueError("Unknown visit suite")
    scene_count = 64
    if held_out:
        scene_count = len(
            {"v2": wire.SPATIAL_HASHES, "v3": wire.CONFIDENCE_HASHES}.get(
                held_out, wire.HELD_OUT_HASHES
            )
        )
    label, _, _, _, stages, score = nano_response(
        packet[: NANO_REPLY.size],
        sequence,
        expected,
        scenes=scenes,
        scene_count=scene_count,
    )
    minimum = 0.25 if not scenes or held_out == "v3" else 0.5
    objects = wire.unpack(packet[NANO_REPLY.size :], minimum=minimum)
    if objects:
        if score != objects[0][1] or not any(
            kind == label and confidence == score for kind, confidence, _ in objects
        ):
            raise ValueError("Inconsistent primary detection")
    elif label != "none" or score > minimum:
        raise ValueError("Inconsistent empty result")
    return label, score, stages, objects


def identify(frame):
    if not 0 < len(frame) <= MAX_BYTES:
        raise ValueError("Invalid size")
    digest = hashlib.sha256(frame).hexdigest()
    if digest not in FIXTURES:
        raise ValueError("Unknown synthetic fixture")
    return FIXTURES.index(digest)


def request(sequence, frame, expected):
    if identify(frame) != expected:
        raise ValueError("Wrong frame")
    return REQUEST.pack(sequence, len(frame)) + frame


def response(packet, sequence, expected):
    returned, fixture, label, service, cpu, rss = REPLY.unpack(packet)
    if (
        returned != sequence
        or fixture != expected
        or fixture >= len(FIXTURES)
        or label != fixture % 2
    ):
        raise ValueError("Unexpected reply")
    return LABELS[label], service, cpu, rss


def serve(source, sink, detect=None, wire=None, *, scenes=False):
    if (scenes and wire is None) or (wire is not None and detect is None):
        raise ValueError("Invalid worker mode")
    sink.write(READY)
    sink.flush()
    previous = 0
    while header := source.read(REQUEST.size):
        sequence, length = REQUEST.unpack(header)
        if sequence != previous + 1 or not 0 < length <= MAX_BYTES:
            raise ValueError("Invalid request")
        previous = sequence
        frame = source.read(length)
        if len(frame) != length:
            raise EOFError("Truncated frame")
        start = time.perf_counter_ns()
        cpu_start = time.process_time_ns()
        fixture = wire.identify(frame) if scenes else identify(frame)
        verified = time.perf_counter_ns() - start
        if detect is None:
            label = fixture % 2
        elif not scenes and fixture not in (2, 3):
            raise ValueError("Only 720p fixtures are permitted")
        elif wire is not None:
            label, score, stages, boxes = detect(frame, localized=True)
        else:
            label, score, stages = detect(frame)
        cpu = time.process_time_ns() - cpu_start
        service = time.perf_counter_ns() - start
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        fields = (sequence, fixture, label, service, cpu, peak)
        sink.write(
            REPLY.pack(*fields)
            if detect is None
            else NANO_REPLY.pack(*fields, verified, *stages, score)
        )
        if wire is not None:
            sink.write(wire.pack(boxes))
        sink.flush()


if __name__ == "__main__":
    serve(sys.stdin.buffer, sys.stdout.buffer)
