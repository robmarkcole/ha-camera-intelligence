"""Original procedural street fixtures. No source files, fonts or external assets."""

import io
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

SIZE = (1280, 720)
SCALES = ("large", "medium", "small", "distant")
CONDITIONS = ("day", "shade", "dusk", "occluded")
COUNT = 64


def pedestrian(seed):
    """An adult walking in profile. Coordinates are local to the figure."""
    sprite = Image.new("RGBA", (240, 500))
    d = ImageDraw.Draw(sprite)
    shirt, shade = [
        ("#ad4532", "#642e28"),
        ("#e4e8e7", "#95a1a8"),
        ("#4078ab", "#224466"),
        ("#cea24b", "#81532c"),
    ][seed % 4]
    skin = ("#c08761", "#92604b", "#e4af85")[seed % 3]
    stride = (10, 34, 64, 78)[seed // 4 % 4]

    # Far arm and forward-swinging leg.
    d.line([(139, 104), (165, 185), (166 + stride // 2, 239)], "#493a36", 30)
    d.ellipse((153 + stride // 2, 224, 178 + stride // 2, 265), skin)
    for sign, denim, edge in [(1, "#1c2836", "#2e3b4b"), (-1, "#334960", "#485f77")]:
        knee = 133 + sign * (stride // 2)
        ankle = 119 + sign * stride
        foot = 472 - (12 if sign < 0 and stride > 40 else 0)
        d.polygon(
            [
                (83, 230),
                (154, 226),
                (knee + 22, 353),
                (ankle + 15, foot),
                (ankle - 19, foot),
                (knee - 23, 352),
                (88, 290),
            ],
            denim,
        )
        d.line([(91, 268), (knee - 18, 346), (ankle - 14, foot - 9)], edge, 6)
        d.polygon(
            [
                (ankle - 19, foot - 6),
                (ankle + 12, foot - 7),
                (ankle + 23, foot + 4),
                (ankle + 39, foot + 10),
                (ankle + 39, foot + 21),
                (ankle - 20, foot + 21),
            ],
            "#202127",
        )
        d.line([(ankle - 19, foot + 18), (ankle + 38, foot + 18)], "#d1cdc2", 6)

    d.rectangle((103, 49, 138, 103), skin)
    d.ellipse((94, 10, 159, 86), skin)
    d.polygon([(150, 31), (165, 53), (157, 56), (154, 75), (139, 84)], skin)
    d.polygon(
        [
            (90, 39),
            (95, 18),
            (111, 6),
            (138, 5),
            (157, 14),
            (164, 31),
            (132, 29),
            (117, 52),
            (110, 71),
            (97, 65),
        ],
        "#292321",
    )
    d.ellipse((110, 42, 123, 58), skin)
    d.line([(145, 39), (154, 40)], "#453535", 3)
    d.polygon(
        [
            (101, 82),
            (141, 87),
            (158, 108),
            (166, 158),
            (154, 220),
            (162, 258),
            (74, 258),
            (80, 191),
            (73, 132),
            (79, 102),
        ],
        shirt,
    )
    d.polygon([(77, 116), (103, 101), (107, 212), (154, 238), (78, 244)], shade)
    elbow = 92 - stride // 3
    wrist = 96 - stride * 3 // 4
    d.line([(101, 121), (elbow, 195), (wrist, 250)], shade, 36)
    d.ellipse((81, 95, 122, 149), shirt)
    d.line([(101, 123), (elbow + 3, 191), (wrist + 5, 248)], shirt, 26)
    d.ellipse((wrist - 11, 241, wrist + 12, 278), skin)
    if seed % 2:
        d.rounded_rectangle((48, 112, 85, 211), 14, "#292e32")
        d.line([(62, 123), (105, 97), (128, 118)], "#292e32", 8)
    return sprite


def vehicle(seed):
    """Unbranded road vehicle, with no plate, lettering or occupant."""
    van = bool(seed % 2)
    sprite = Image.new("RGBA", (760, 370))
    d = ImageDraw.Draw(sprite)
    paint, shade = [
        ("#b83c33", "#682625"),
        ("#e0e3e6", "#9dabb2"),
        ("#385983", "#192f48"),
        ("#939798", "#52585a"),
    ][seed // 2 % 4]
    roof = 28 if van else 77
    rear = 60 if van else 219
    d.polygon(
        [
            (27, 212),
            (47, 172),
            (rear, roof),
            (450, roof),
            (499, roof + 11),
            (609, 173),
            (706, 194),
            (737, 221),
            (740, 298),
            (33, 300),
        ],
        paint,
    )
    d.polygon([(40, 255), (711, 251), (740, 292), (707, 313), (53, 312)], shade)
    d.line([(45, 203), (603, 193), (706, 204)], "#e0dfe0", 3)
    d.polygon(
        [
            (rear + 10, roof + 9),
            (462, roof + 9),
            (489, roof + 20),
            (587, 175),
            (95 if van else 135, 180),
        ],
        "#172433",
    )
    d.polygon(
        [
            (rear + 15, roof + 16),
            (447, roof + 16),
            (464, roof + 22),
            (545, 151),
            (472, 143),
            (239, 142),
            (117 if van else 166, 165),
        ],
        "#566c80",
    )
    d.polygon([(327, roof + 15), (391, roof + 15), (300, 168), (264, 168)], "#7c90a0")
    for x in (203, 351, 469) if van else (333, 479):
        d.line([(x, roof + 7), (x - 7, 178)], "#18212b", 13)
    for x in (193, 362, 531):
        d.line([(x, 182), (x, 278)], shade, 3)
        d.rounded_rectangle((x + 9, 203, x + 43, 210), 3, "#333839")
    d.rounded_rectangle((510, 154, 553, 176), 6, shade)
    d.polygon([(37, 182), (88, 185), (81, 224), (31, 224)], "#af2017")
    d.polygon([(662, 205), (716, 208), (736, 234), (687, 229)], "#f7f2d5")
    d.rectangle((713, 255, 738, 277), "#191d22")
    d.line([(58, 302), (708, 302)], "#22242a", 11)
    for x in (159, 610):
        for radius, color in (
            (72, shade),
            (65, "#14161b"),
            (53, "#24272a"),
            (41, "#b3b5b6"),
            (33, "#444b50"),
            (12, "#cbced2"),
        ):
            d.ellipse((x - radius, 295 - radius, x + radius, 295 + radius), color)
        for radius in range(0, 180, 45):
            d.arc((x - 27, 268, x + 27, 322), radius, radius + 17, "#a1acb5", 10)
        d.line([(x - 34, 295), (x + 34, 295)], "#b6bdc5", 7)
        d.line([(x, 261), (x, 329)], "#b6bdc5", 7)
    return sprite


def street(rng):
    image = Image.new("RGB", SIZE, "#b0ccda")
    d = ImageDraw.Draw(image)
    for x in range(-30, 1300, 240):
        top = rng.randrange(5, 150)
        d.rectangle(
            (x, top, x + 240, 390),
            rng.choice(["#aa9582", "#c8bbae", "#948d85", "#b7a288"]),
        )
        d.rectangle((x, top, x + 240, top + 12), "#565557")
        for y in range(top + 35, 330, 96):
            for col in (x + 25, x + 133):
                d.rectangle((col - 4, y - 4, col + 76, y + 65), "#e0dad0")
                d.rectangle(
                    (col, y, col + 72, y + 60),
                    rng.choice(["#384752", "#62717b", "#414953"]),
                )
                d.line([(col + 36, y), (col + 36, y + 61)], "#c9c4b6", 4)
                d.line([(col, y + 18), (col + 72, y + 18)], "#c9c4b6", 3)
    for x in (
        rng.randrange(10, 250),
        rng.randrange(480, 830),
        rng.randrange(1020, 1280),
    ):
        d.line([(x, 400), (x - 10, 150)], "#504339", 24)
        for _ in range(240):
            px, py = x + rng.randrange(-115, 115), rng.randrange(30, 230)
            r = rng.randrange(7, 36)
            d.ellipse(
                (px - r, py - r, px + r, py + r),
                rng.choice(["#43513b", "#59704b", "#637849", "#768854"]),
            )
    d.rectangle((0, 390, 1280, 720), "#bdb8ac")
    d.rectangle((0, 422, 1280, 438), "#817f7b")
    d.rectangle((0, 439, 1280, 720), "#686b70")
    for x in range(-42, 1280, 305):
        d.polygon([(x, 613), (x + 155, 613), (x + 150, 624), (x - 12, 624)], "#d9d8cd")
    return image.filter(ImageFilter.GaussianBlur(1.5))


def render(
    index,
    *,
    positions=None,
    street_seed=None,
    companion=False,
    companion_x=573,
    mirror=False,
):
    if not 0 <= index < COUNT:
        raise ValueError("Unknown scene")
    group, content = divmod(index, 4)
    condition, scale = divmod(group, 4)
    rng = random.Random(1701 + group if street_seed is None else street_seed)
    image = street(rng)
    person_x = rng.randint(185, 300)
    car_x = rng.randint(760, 936)
    if group % 2:
        person_x, car_x = SIZE[0] - person_x, SIZE[0] - car_x
    if positions is not None:
        person_x, car_x = positions
    bottom = (657, 571, 505, 470)[scale]
    truth = []
    actors = [
        (1, "person", person_x, (405, 235, 125, 65)[scale], pedestrian),
        (2, "vehicle", car_x, (264, 171, 96, 54)[scale], vehicle),
    ]
    if companion:
        actors.append((1, "person", companion_x, actors[0][3], pedestrian))
    for actor, (bit, label, cx, height, draw) in enumerate(actors):
        if not content & bit:
            continue
        obj = draw((group * 5 + condition + (7 if actor == 2 else 0)) % 16)
        if (group + condition) % 3:
            obj = ImageOps.mirror(obj)
        obj = obj.resize(
            (round(obj.width * height / obj.height), height), Image.Resampling.LANCZOS
        )
        left, top = cx - obj.width // 2, bottom - height
        shadow = ImageDraw.Draw(image, "RGBA")
        shadow.ellipse(
            (left, bottom - 14, left + obj.width, bottom + 6), (15, 17, 21, 106)
        )
        image.paste(obj, (left, top), obj)
        # Visible silhouette, excluding cast shadows and the foreground rail.
        mask = obj.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        if condition == 3:
            ImageDraw.Draw(mask).rectangle((0, height * 3 // 4, obj.width, height), 0)
        x1, y1, x2, y2 = mask.getbbox()
        truth.append((label, (left + x1, top + y1, left + x2, top + y2)))
    if condition == 3:
        # Crop the visible bottom quarter at each possible object position.
        for _, label, cx, height, _ in actors:
            y = bottom - height + height * 3 // 4
            half = int(height * (0.28 if label == "person" else 1.04))
            ImageDraw.Draw(image).rectangle(
                (cx - half, y, cx + half, bottom + 16), "#868984"
            )
    elif condition == 1:
        image = ImageEnhance.Contrast(image).enhance(0.55)
    elif condition == 2:
        image = ImageEnhance.Brightness(image).enhance(0.38)
    if mirror:
        image = ImageOps.mirror(image)
        truth = [
            (kind, (SIZE[0] - x2, y1, SIZE[0] - x1, y2))
            for kind, (x1, y1, x2, y2) in truth
        ]
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return buffer.getvalue(), {
        "id": index,
        "condition": CONDITIONS[condition],
        "scale": SCALES[scale],
        "objects": truth,
    }
