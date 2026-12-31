"""Independent, time-based ground truth and scoring for generated street visits."""

from collections import Counter

# Four street backgrounds spanning day, shade, dusk and foreground obstruction.
GROUPS = (1, 6, 9, 14)
PERIOD = 16.37
DURATION = PERIOD * len(GROUPS)
# Poses progress from outside to just inside to farther inside the center strip.
# Zero hides the actor. Each pair indexes the pedestrian and vehicle separately.
X = (210, 210, 380, 457)
STEPS = (
    (0, (0, 0)),
    (0.6, (1, 1)),
    (1.19, (2, 1)),
    (1.92, (3, 1)),
    (2.46, (3, 2)),
    (3.20, (0, 3)),
    (3.91, (3, 3)),
    (4.98, (2, 3)),
    (5.62, (1, 3)),
    (6.30, (1, 2)),
    (6.94, (1, 1)),
    (8.87, (2, 2)),
    (9.62, (3, 3)),
    (10.75, (3, 0)),
    (11.39, (2, 2)),
    (12.04, (1, 1)),
    (14.26, (2, 1)),
    (14.96, (1, 1)),
    (15.73, (0, 0)),
)


def schedule():
    """Return sorted frame transitions and annotated [entry, exit) intervals."""
    transitions, truth = [], []
    for i, group in enumerate(GROUPS):
        base = i * PERIOD
        for offset, pose in STEPS:
            if i % 2 and offset == 14.26:
                pose = (1, 2)
            transitions.append((base + offset, (group, *pose)))
        # Occlusions are part of the visit. Annotations are independent of detections.
        for kind, start, end in (
            ("person", 1.19, 5.62),
            ("vehicle", 2.46, 6.94),
            ("person", 8.87, 12.04),
            ("vehicle", 8.87, 12.04),
            ("vehicle" if i % 2 else "person", 14.26, 14.96),
        ):
            truth.append((kind, base + start, base + end))
    return transitions, truth


def fixtures():
    transitions, _ = schedule()
    return sorted({pose for _, pose in transitions})


def render(renderer, pose):
    group, person, vehicle = pose
    index = 4 * group + int(bool(person)) + 2 * int(bool(vehicle))
    return renderer.render(index, positions=(X[person], 1280 - X[vehicle]))


def score(truth, events, timing):
    """Associate by triggering capture, measure delivery at the HA callback."""
    hits = set()
    duplicates = false_alerts = after_exit = 0
    waits, service, latency = [], [], []
    for kind, captured, delivered in events:
        if delivered < captured:
            raise ValueError("Invalid event clock")
        match = next(
            (
                visit
                for visit in truth
                if visit[0] == kind and visit[1] <= captured < visit[2]
            ),
            None,
        )
        if match is None:
            false_alerts += 1
        elif match in hits:
            duplicates += 1
        else:
            hits.add(match)
            after_exit += delivered >= match[2]
            waits.append((captured - match[1]) * 1000)
            service.append((delivered - captured) * 1000)
            latency.append((delivered - match[1]) * 1000)
    found = Counter(row[0] for row in hits)
    expected = Counter(row[0] for row in truth)
    return {
        "visits": len(truth),
        "matched": len(hits),
        "missed": len(truth) - len(hits),
        "recall": round(len(hits) / len(truth), 4),
        "by_class": {
            kind: {"matched": found[kind], "visits": count}
            for kind, count in expected.items()
        },
        "short_matched": sum(end - start < 1 for _, start, end in hits),
        "short_visits": sum(end - start < 1 for _, start, end in truth),
        "alerts": len(events),
        "duplicates": duplicates,
        "false_alerts": false_alerts,
        "first_alerts_after_exit": after_exit,
        "arrival_to_event": timing(latency) if hits else None,
        "arrival_to_triggering_sample": timing(waits) if hits else None,
        "triggering_sample_to_event": timing(service) if hits else None,
    }
