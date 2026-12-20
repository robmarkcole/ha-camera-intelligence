"""Second held-out replay. New street seeds, paths, intervals and control poses."""

STREETS = 16
PERIOD = 17.47
QUIET = 16
DURATION = 2 * QUIET + STREETS * PERIOD
CONDITIONS = ("day", "shade", "dusk", "rail")
# Person poses include an in-zone companion (4), an outside bystander (5),
# and the bystander alone (-1). Vehicles move from the opposite side.
PERSON_X = {0: 175, 1: 290, 2: 351, 3: 438, 4: 363, 5: 379, -1: 134}
VEHICLE_X = (1040, 994, 922, 835)


def schedule():
    steps, truth = [], []
    for i in range(STREETS):
        steps.append((i * QUIET / STREETS, (i, 0, 0)))
    for i in range(STREETS):
        base = QUIET + PERIOD * i
        phase = (i * 11 % 17) * 0.021
        gap = (0.72, 1.06, 1.46, 1.83)[(i + i // 4) % 4]
        hidden = (0.84, 1.34, 1.78, 2.06)[(i // 2 + i // 4) % 4]
        p_length = (0.36, 0.67, 1.09, 1.45)[(i + i // 4) % 4]
        v_length = (1.09, 1.45, 0.36, 0.67)[(i + i // 4) % 4]
        for offset, person, vehicle in (
            (0, 1, 1),
            (0.66 + phase, 1, 2),
            (1.24, 2, 3),
            (1.91, 4, 2),
            (2.63, 3, 0),
            (2.63 + hidden, 3, 3),
            (4.91, 2, 2),
            (5.34, 1, 1),
            (5.34 + gap, 5, 2),
            (7.91, -1, 3),
            (7.91 + hidden, 5, 2),
            (10.30, 2, 2),
            (10.89, 1, 1),
            (12.54 + phase, 1, 3),
            (12.54 + phase + v_length, 1, 1),
            (14.73 + phase, 3, 1),
            (14.73 + phase + p_length, 1, 1),
            (16.74, 0, 0),
        ):
            steps.append((base + offset, (i, person, vehicle)))
        for kind, start, end in (
            ("person", 1.24, 5.34),
            ("vehicle", 0.66 + phase, 5.34),
            ("person", 5.34 + gap, 10.89),
            ("vehicle", 5.34 + gap, 10.89),
            ("person", 14.73 + phase, 14.73 + phase + p_length),
            ("vehicle", 12.54 + phase, 12.54 + phase + v_length),
        ):
            truth.append((kind, base + start, base + end))
    for i in range(STREETS):
        steps.append((DURATION - QUIET + i * QUIET / STREETS, (i, 1, 1)))
    return steps, truth


def fixtures():
    return sorted({pose for _, pose in schedule()[0]})


def render(renderer, pose, *, fresh=False):
    i, person, vehicle = pose
    index = 4 * i + int(bool(person)) + 2 * int(bool(vehicle))
    if fresh:
        return renderer.render(
            index,
            positions=(
                {0: 160, 1: 281, 2: 370, 3: 417, 4: 349, 5: 387, -1: 156}[person],
                (1055, 1008, 907, 849)[vehicle],
            ),
            street_seed=153047 + i,
            companion=person in (4, 5),
            companion_x=156 if person == 5 else 522,
            mirror=not (i + i // 4) % 2,
        )
    return renderer.render(
        index,
        positions=(PERSON_X[person], VEHICLE_X[vehicle]),
        street_seed=82811 + i,
        companion=person in (4, 5),
        companion_x=134 if person == 5 else 535,
        mirror=bool((i + i // 4) % 2),
    )


def validate_pose(pose, objects):
    _, person, vehicle = pose
    expected = []
    if person:
        expected.append(("person", person >= 2))
    if person in (4, 5):
        expected.append(("person", person == 4))
    if vehicle:
        expected.append(("vehicle", vehicle >= 2))
    actual = [
        (kind, 320 <= (left + right) / 2 < 960) for kind, (left, _, right, _) in objects
    ]
    if sorted(actual) != sorted(expected):
        raise ValueError("Incorrect spatial fixture")


def breakdown(truth, alerts):
    """Count visits by street condition and episode, and isolate negative controls."""
    by_condition = {}
    by_episode = {}
    people_by_scale = {}
    for i, (kind, start, end) in enumerate(truth):
        condition = CONDITIONS[i // 24]
        episode = ("first", "return", "brief")[i % 6 // 2]
        count = sum(label == kind and start <= t < end for label, t, _ in alerts)
        groups = [(by_condition, condition), (by_episode, episode)]
        if kind == "person":
            # Six visits per street, four sprite heights per condition.
            scale = ("large", "medium", "small", "distant")[i // 6 % 4]
            groups.append((people_by_scale, scale))
        for table, name in groups:
            group = table.setdefault(name, {"visits": 0, "matched": 0, "duplicates": 0})
            group["visits"] += 1
            group["matched"] += count > 0
            group["duplicates"] += max(0, count - 1)
    return {
        "by_condition": by_condition,
        "by_episode": by_episode,
        "people_by_scale": people_by_scale,
        "empty_control_alerts": sum(0 <= t < QUIET for _, t, _ in alerts),
        "outside_control_alerts": sum(
            DURATION - QUIET <= t < DURATION for _, t, _ in alerts
        ),
    }


def previous_alerts(samples):
    """Reference for the former center-zone rule on a complete, fault-free run."""
    active, cooldown = {}, {}
    alerts = []
    for start, captured, present in samples:
        for kind in ("person", "vehicle"):
            if kind in present:
                if kind not in active:
                    if start < cooldown.get(kind, 0):
                        continue
                    # Only counts are compared. There is no baseline bus callback.
                    alerts.append((kind, captured, captured))
                    cooldown[kind] = start + 2
                active[kind] = None
            elif kind in active:
                if active[kind] is None:
                    active[kind] = start
                elif start - active[kind] >= 1:
                    del active[kind]
    return alerts


def evidence_counts(truth, samples):
    """Assign each visit to its strongest same-class evidence before confirmation."""
    counts = dict.fromkeys(("unsampled", "absent", "outside_only", "weak", "strong"), 0)
    for kind, start, end in truth:
        frames = [objects for t, objects in samples if start <= t < end]
        matches = [(s, inside) for row in frames for k, s, inside in row if k == kind]
        scores = [s for s, inside in matches if inside]
        if scores:
            key = "strong" if max(scores) >= 0.5 else "weak"
        elif matches:
            key = "outside_only"
        else:
            key = "absent" if frames else "unsampled"
        counts[key] += 1
    return counts
