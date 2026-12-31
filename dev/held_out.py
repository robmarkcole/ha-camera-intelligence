"""Frozen synthetic stress suite. Labels and timing stay inside isolated Core."""

STREETS = 12
PERIOD = 20.37
QUIET = 30
DURATION = 2 * QUIET + STREETS * PERIOD
CONDITIONS = ("day", "shade", "dusk", "rail")
# Pose codes: hidden, outside, just inside, inside, two people inside.
PERSON_X = (210, 305, 337, 424, 391)
VEHICLE_X = (1065, 973, 944, 863)


def schedule():
    steps, truth = [], []
    for i in range(STREETS):
        steps.append((i * QUIET / STREETS, (i, 0, 0)))
    for i in range(STREETS):
        base = QUIET + PERIOD * i
        # Vary sampling phase, absence, occlusion and brief passes independently.
        shift = (i * 7 % 13) * 0.027
        hidden = (0.63, 1.24, 1.86)[(i // 2) % 3]
        again = 7.10 if i % 2 == 0 else 8.34
        brief = (0.32, 0.72, 1.28)[(i + i // 3) % 3]
        other = (0.72, 1.28, 0.32)[(i + i // 3) % 3]
        for offset, person, vehicle in (
            (0, 0, 0),
            (0.38, 1, 1),
            (1.1 + shift, 2, 1),
            (1.82, 3, 2),
            (2.51, 4, 3),
            (3.48, 0, 3),
            (3.48 + hidden, 3, 3),
            (5.54, 2, 1),
            (6.20, 1, 1),
            (again, 3, 2),
            (8.98, 4, 0),
            (8.98 + hidden, 4, 3),
            (11.14, 2, 2),
            (11.86, 1, 1),
            (14.1 + shift, 3, 1),
            (14.1 + shift + brief, 1, 1),
            (16.61 + shift, 1, 3),
            (16.61 + shift + other, 1, 1),
            (18.87, 0, 0),
        ):
            steps.append((base + offset, (i, person, vehicle)))
        # A visit is class presence. A second person joining never splits a visit.
        for kind, start, end in (
            ("person", 1.1 + shift, 6.20),
            ("vehicle", 1.82, 5.54),
            ("person", again, 11.86),
            ("vehicle", again, 11.86),
            ("person", 14.1 + shift, 14.1 + shift + brief),
            ("vehicle", 16.61 + shift, 16.61 + shift + other),
        ):
            truth.append((kind, base + start, base + end))
    for i in range(STREETS):
        steps.append((DURATION - QUIET + i * QUIET / STREETS, (i, 1, 1)))
    return steps, truth


def fixtures():
    return sorted({pose for _, pose in schedule()[0]})


def render(renderer, pose):
    i, person, vehicle = pose
    condition, scale = divmod(i, 3)
    group = condition * 4 + scale + 1
    index = 4 * group + int(bool(person)) + 2 * int(bool(vehicle))
    return renderer.render(
        index,
        positions=(PERSON_X[person], VEHICLE_X[vehicle]),
        street_seed=51031 + i,
        companion=person == 4,
        mirror=bool(i % 2),
    )


def breakdown(truth, alerts):
    """Count visits by street condition and episode, and isolate negative controls."""
    by_condition = {}
    by_episode = {}
    for i, (kind, start, end) in enumerate(truth):
        condition = CONDITIONS[i // 18]
        episode = ("first", "return", "brief")[i % 6 // 2]
        count = sum(label == kind and start <= t < end for label, t, _ in alerts)
        for table, name in ((by_condition, condition), (by_episode, episode)):
            group = table.setdefault(name, {"visits": 0, "matched": 0, "duplicates": 0})
            group["visits"] += 1
            group["matched"] += count > 0
            group["duplicates"] += max(0, count - 1)
    return {
        "by_condition": by_condition,
        "by_episode": by_episode,
        "empty_control_alerts": sum(0 <= t < QUIET for _, t, _ in alerts),
        "outside_control_alerts": sum(
            DURATION - QUIET <= t < DURATION for _, t, _ in alerts
        ),
    }
