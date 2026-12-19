"""Score per-frame object detections in normalized XYXY coordinates."""

from collections import Counter
import math
import statistics

LABELS = ("person", "vehicle")


def iou(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
    return intersection / union if union > 0 else 0


def match(objects, predictions):
    remaining = list(objects)
    counts = {label: Counter() for label in LABELS}
    for label, score, box in sorted(predictions, key=lambda p: -p[1]):
        if score < 0.5:
            continue
        candidates = [
            (iou(box, truth), i)
            for i, (kind, truth) in enumerate(remaining)
            if kind == label
        ]
        overlap, index = max(candidates, default=(0, -1))
        if overlap >= 0.5:
            remaining.pop(index)
            counts[label]["tp"] += 1
        else:
            counts[label]["fp"] += 1
    for label, _ in remaining:
        counts[label]["fn"] += 1
    return counts


def report(counts):
    tp, fp, fn = (counts[k] for k in ("tp", "fp", "fn"))
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None,
        "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "f1": round(2 * tp / (2 * tp + fp + fn), 4) if tp + fp + fn else None,
    }


def score_frames(rows):
    totals = {label: Counter() for label in LABELS}
    native = {label: Counter() for label in LABELS}
    mixed = both = native_mixed = 0
    breakdown = {}
    exact = empty = false_alarms = native_exact = 0
    for annotation, predictions, reported in rows:
        objects = [
            (kind, (x1 / 1280, y1 / 720, x2 / 1280, y2 / 720))
            for kind, (x1, y1, x2, y2) in annotation["objects"]
        ]
        counts = match(objects, predictions)
        total = sum(counts.values(), Counter())
        actual = {kind for kind, _ in objects}
        for kind in LABELS:
            totals[kind].update(counts[kind])
            if kind in actual:
                native[kind]["tp" if kind in reported else "fn"] += 1
            elif kind in reported:
                native[kind]["fp"] += 1
        if len(actual) == 2:
            mixed += 1
            both += not (total["fn"] or total["fp"])
            native_mixed += reported == actual
        for key in ("scale", "condition"):
            breakdown.setdefault(annotation[key], Counter()).update(total)
        exact += not (total["fp"] or total["fn"])
        empty += not objects
        false_alarms += bool(not objects and predictions)
        native_exact += reported == actual
    return {
        "all": report(sum(totals.values(), Counter())),
        "classes": {k: report(v) for k, v in totals.items()},
        "groups": {k: report(v) for k, v in breakdown.items()},
        "exact_frames": exact,
        "empty_frames": empty,
        "empty_false_alarms": false_alarms,
        "mixed_frames": mixed,
        "mixed_exact": both,
        "native_mixed_exact": native_mixed,
        "native_all": report(sum(native.values(), Counter())),
        "native_presence": {k: report(v) for k, v in native.items()},
        "native_class_set_exact": native_exact,
    }


def timing(samples):
    values = sorted(samples)
    return {
        "median_ms": round(statistics.median(values), 2),
        "p95_ms": round(values[math.ceil(len(values) * 0.95) - 1], 2),
        "max_ms": round(values[-1], 2),
    }
