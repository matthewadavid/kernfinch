"""Drawings for covers, handouts and announcements that have no picture of their own.

A drawing is made of filled shapes in the colors of the imprint, so it prints sharp at every
size and stays editable. The words of the title choose it. A title that names nothing drawable
gets an ornament. The title also decides the chance details, such as the place of the stars, so
two books with the same subject differ and one book always looks the same."""

import re
from hashlib import sha256
from math import acos, atan2, cos, hypot, pi, sin

from .styles import contrast

# The subjects, and the words in a title that call for each. Without the German article "die",
# and without words such as "keep" and "late" that seldom mean a castle or a clock.
SUBJECTS = dict(
    lantern="lantern|lamp|beacon|lighthouse",
    ship="ship|sail|boat|ferry|voyage|captain|pirate|fleet|galleon",
    bridge="bridge|canal|crossing",
    tide="tid(?:e|al)|sea|ocean|estuary|coast|shore|harbou?r|beach|island|isle|water|wave|river|lake"
    "|drown|marsh|swamp|bay",
    snow="snow|winter|frost|ice|icy|frozen|cold",
    forest="forest|wood|woods|woodland|grove|wild|wilderness|pine|wolf|wolves",
    mountain="mountain|peak|summit|hill|cliff|valley|stone|giant|dragon",
    city="city|cities|town|street|urban|noir|detective|alley|rooftop|metropolis|cape|capes",
    tower="tower|castle|fortress|citadel|knight|siege|battlement|ruin",
    orbit="star|stars|space|planet|orbit|galaxy|cosmic|nova|supernova|void|alien|comet|sky",
    moon="moon|night|midnight|dream|shadow|dark|darkness|dusk|sleep",
    compass="compass|map|atlas|expedition|explorer|journey|travel|north|south|east|west|quest|road",
    maze="maze|labyrinth|puzzle|riddle|mystery|mysteries|secret",
    door="door|gate|threshold|arch|cathedral|church|crypt|tomb|vault|temple",
    flame="flame|fire|candle|ember|burn|burning|ash|ashes|hearth|torch",
    bird="bird|raven|crow|finch|swan|owl|hawk|eagle|wing|feather|gull|heron|flight",
    key="key|lock|prison|heist|thief|treasure",
    crown="crown|king|queen|prince|princess|throne|royal|empire|emperor",
    sword="sword|blade|war|battle|dagger|soldier|hero|duel|blood",
    eye="eye|witch|seer|oracle|vision|ghost|haunt|haunted|curse|magic|spell",
    clock="clock|time|hour|minute|watch|century|centuries|history|histories|day|year",
    house="house|home|cottage|village|inn|manor|farm|hollow",
    tree="tree|oak|root|orchard|autumn|branch|yew",
    flower="flower|rose|garden|bloom|spring|summer|thorn|lily|love|heart|kiss",
    skull="skull|death|dead|dying|grave|graveyard|bone|corpse|murder|kill|killer|hearse|plague",
    mask="mask|masquerade|theatre|theater|play|stage|opera|carnival|jester|disguise|spy",
    bottle="bottle|potion|poison|poisoner|alchemy|alchemist|elixir|tavern|cure|medicine",
    bell="bell|toll|chime|alarm|curfew|warning",
    book="book|story|stories|tale|tales|library|letter|letters|poem|poems|diary|chronicle",
)
ORNAMENTS = ("rosette", "fan", "tiles")
FORMS = (*SUBJECTS, *ORNAMENTS)
DRAWINGS = {}


def mix(a, b, share):
    """A color share of the way from a to b."""
    pairs = [(int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * share):02X}" for x, y in pairs)


def tones(ground, heading, rule, accent, paper, dark):
    """What the drawings call their colors, on the paper or on the heading color."""

    def clear(color, back, toward):
        """A color that can be told from what is behind it."""
        for step in range(11):
            tint = mix(color, toward, step / 10)
            if contrast(tint, back) >= 2.2:
                return tint
        return toward

    if dark:
        shades = [mix(heading, ground, v) for v in (0.34, 0.2, 0.09)]
        return dict(
            zip(("far", "mid", "near"), shades),
            back=heading,
            front=mix(heading, "#000000", 0.5),
            light=paper,
            glow=clear(rule, heading, paper),
            spot=clear(accent, heading, paper),
            line=paper,
            shade=mix(clear(rule, heading, paper), "#000000", 0.32),
        )
    shades = [mix(ground, heading, v) for v in (0.13, 0.32, 0.6)]
    return dict(
        zip(("far", "mid", "near"), shades),
        back=ground,
        front=heading,
        light=paper if contrast(paper, heading) >= 3 else ground,
        glow=clear(rule, ground, heading),
        spot=clear(accent, ground, heading),
        line=heading,
        shade=mix(clear(rule, ground, heading), "#000000", 0.32),
    )


def choose(title):
    """The drawing for a title: its first word that names a subject, or an ornament. The title
    alone decides, so that a cover, its wrap and its announcements have the same drawing."""
    places = {}
    for name, words in SUBJECTS.items():
        if m := re.search(rf"\b(?:{words})(?:'s|’s|s|es|ed|ing)?\b", title, re.I):
            places[name] = m.start()
    if places:
        return min(places, key=places.get)
    return ORNAMENTS[seeded(title) % len(ORNAMENTS)]


def seeded(text):
    return int.from_bytes(sha256(" ".join(text.split()).casefold().encode()).digest()[:6], "big")


def oval(x, y, rx, ry=None, start=0.0, end=2 * pi, count=72):
    """Points on an ellipse, clockwise from the angle start. 0 is at the right."""
    ry = rx if ry is None else ry
    steps = count if end - start >= 2 * pi - 1e-9 else count + 1
    return [
        (
            x + rx * cos(start + (end - start) * i / count),
            y + ry * sin(start + (end - start) * i / count),
        )
        for i in range(steps)
    ]


def window(shape, x, y, w, h):
    """The outline that a drawing is cut to."""
    if shape == "round":
        return oval(x + w / 2, y + h / 2, w / 2, h / 2, count=96)
    if shape == "arch":
        r = min(w / 2, h)
        return [*oval(x + w / 2, y + r, w / 2, r, pi, 2 * pi, 48), (x + w, y + h), (x, y + h)]
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


class Pen:
    """Draws in units of a hundredth of the shorter side of the focus, from its middle. What is
    drawn may reach past the focus but not past the panel."""

    def __init__(self, panel, seed, shape="rect", focus=None):
        x, y, w, h = focus or panel
        px, py, pw, ph = panel
        self.unit = min(w, h) / 100
        self.x, self.y = x + w / 2, y + h / 2
        self.left, self.right = ((v - self.x) / self.unit for v in (px, px + pw))
        self.top, self.bottom = (y - self.y) / self.unit, (py + ph - self.y) / self.unit
        self.window = window(shape, *panel)
        self.state = seed or 1
        self.shapes = []
        self.light = True  # On the paper and not on the heading color.
        self.filled = False

    def chance(self, low=0.0, high=1.0):
        # A generator of its own, so that a new Python cannot move the stars.
        self.state = (self.state * 1103515245 + 12345) % 2**31
        return low + (high - low) * (self.state / 2**31)

    def poly(self, points, color):
        points = [(self.x + u * self.unit, self.y + v * self.unit) for u, v in points]
        edges = list(zip(self.window, [*self.window[1:], self.window[0]]))
        for (ax, ay), (bx, by) in edges:
            if len(points) < 3:
                return
            side = [(bx - ax) * (v - ay) - (by - ay) * (u - ax) for u, v in points]
            if min(side) >= -1e-9:
                continue
            kept = []
            for i, (u, v) in enumerate(points):
                before, (pu, pv) = side[i - 1], points[i - 1]
                if (before < 0) != (side[i] < 0):
                    t = before / (before - side[i])
                    kept.append((pu + (u - pu) * t, pv + (v - pv) * t))
                if side[i] >= 0:
                    kept.append((u, v))
            points = kept
        if len(points) < 3:
            return
        xs, ys = zip(*points)
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        if w < 0.02 or h < 0.02:
            return
        place = [
            [round(min(1, max(0, (u - x) / w)), 5), round(min(1, max(0, (v - y) / h)), 5)]
            for u, v in points
        ]
        self.shapes.append(
            dict(kind="path", x=x, y=y, w=w, h=h, fill=color, points=place, closed=True)
        )

    def box(self, x, y, w, h, color):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], color)

    def disc(self, x, y, r, color, ry=None):
        self.poly(oval(x, y, r, ry), color)

    def ring(self, x, y, r, weight, color, start=0.0, end=2 * pi):
        """A ring or a part of one, in pieces, as one with a hole would not fill."""
        inner, pieces = r - weight, max(1, round((end - start) / pi * 2))
        for i in range(pieces):
            a, b = (start + (end - start) * k / pieces for k in (i, i + 1))
            b = min(end, b + 0.004)  # No hairline between two pieces.
            self.poly(
                [*oval(x, y, r, None, a, b, 24), *oval(x, y, inner, None, a, b, 24)[::-1]], color
            )

    def line(self, x1, y1, x2, y2, weight, color, end=None):
        """A line, with another weight at its end if it tapers."""
        length = hypot(x2 - x1, y2 - y1) or 1
        u, v = (y1 - y2) / length / 2, (x2 - x1) / length / 2
        end = weight if end is None else end
        self.poly(
            [
                (x1 + u * weight, y1 + v * weight),
                (x1 - u * weight, y1 - v * weight),
                (x2 - u * end, y2 - v * end),
                (x2 + u * end, y2 + v * end),
            ],
            color,
        )

    def ripple(self, x, y, length, depth, color):
        """A flat lens: a wave, or light on water."""
        half = length / 2
        top = [(x - half + length * i / 12, y - depth / 2 * sin(pi * i / 12)) for i in range(13)]
        self.poly([*top, *[(u, 2 * y - v) for u, v in top[::-1][1:-1]]], color)

    def land(self, y, rise, color, waves=2.0):
        """Rolling ground across the panel, down to its foot."""
        phase, second = self.chance(0, 6), self.chance(0, 6)
        line = []
        for i in range(41):
            x = self.left + (self.right - self.left) * i / 40
            swell = sin(phase + i / 40 * waves * 2 * pi) + 0.45 * sin(second + i / 40 * waves * 5)
            line.append((x, y - rise * swell / 1.45))
        self.poly([*line, (self.right, self.bottom), (self.left, self.bottom)], color)
        return lambda x: line[
            min(40, max(0, round((x - self.left) / (self.right - self.left) * 40)))
        ][1]

    def stars(self, count, foot):
        color = "near" if self.light else "light"
        for _ in range(count):
            x, y = self.chance(self.left + 4, self.right - 4), self.chance(self.top + 4, foot)
            self.disc(x, y, self.chance(0.35, 1.0), color)

    def gulls(self, places, color):
        for x, y, size in places:
            for side in (-1, 1):
                wing = [
                    (0, 0),
                    (0.35, -0.42),
                    (0.75, -0.42),
                    (1, -0.18),
                    (0.72, -0.27),
                    (0.38, -0.24),
                ]
                self.poly([(x + side * u * size, y + v * size) for u, v in wing], color)

    def rays(self, x, y, inner, outer, count, width, color, turn=0.0, start=0.0, end=2 * pi):
        if not self.filled:
            outer = max(inner, min(outer, y - self.top))  # Not up into the words above.
        for i in range(count):
            a = turn + start + (end - start) * i / count
            u, v = cos(a), sin(a)
            self.line(
                x + inner * u, y + inner * v, x + outer * u, y + outer * v, width, color, 0.12
            )

    def water(self, y, glow=None):
        self.box(self.left, y, self.right - self.left, self.bottom - y, "mid")
        step = 5.5
        rows = int((self.bottom - y) / step)
        for i in range(rows):
            level = y + 4 + i * step
            for _ in range(3):
                length = self.chance(14, 34) + i * 2
                self.ripple(self.chance(self.left, self.right), level, length, 1.1, "near")
            if glow is not None:
                self.ripple(
                    glow + self.chance(-2, 2), level, 36 - 22 * i / max(1, rows), 1.7, "glow"
                )


def draws(work):
    DRAWINGS[work.__name__] = work
    return work


@draws
def tide(p):
    sun = p.chance(-14, 14)
    p.disc(sun, -6, 25, "glow")
    p.gulls([(sun - 38, -30, 7), (sun - 27, -37, 5), (sun + 36, -26, 6)], "front")
    p.water(6, sun)
    x = sun + (30 if sun < 0 else -30)
    p.poly([(x - 9, 11), (x + 10, 11), (x + 6, 16), (x - 7, 16)], "front")
    p.line(x, 11, x, -9, 0.9, "front")
    p.poly([(x + 1.2, -8), (x + 1.2, 9), (x + 11, 9)], "line")
    p.poly([(x - 1.2, -4), (x - 1.2, 9), (x - 8, 9)], "near" if p.light else "light")


@draws
def ship(p):
    p.disc(0, -6, 38, "far")
    p.water(27)
    p.poly([(-31, 17), (31, 14), (25, 29), (20, 34), (-21, 34), (-27, 28)], "front")
    p.poly([(22, 14), (31, 14), (34, 7), (24, 9)], "front")
    p.line(30, 13, 45, 4, 1.5, "front", 0.5)
    for x, top, width in ((-17, -29, 9), (2, -40, 12), (19, -27, 8)):
        p.line(x, 17, x, top, 1.5, "front", 0.8)
        height = (14 - top) / 3
        for i in range(3):
            y, half = top + 2 + i * height, width * (0.62 + 0.19 * i)
            sail = [(x - half, y), (x + half, y), (x + half * 1.18, y + height * 0.84)]
            foot = [(x + half * 0.4, y + height * 0.7), (x - half * 0.5, y + height * 0.7)]
            p.poly(
                [*sail, *foot, (x - half * 0.95, y + height * 0.84)], "glow" if i == 1 else "light"
            )
        p.poly([(x, top), (x + 8, top + 1.6), (x, top + 3.4)], "spot")
    for i in range(7):
        p.ripple(p.left + (p.right - p.left) * (i + 0.5) / 7, 35 + (i % 2) * 2, 22, 2.6, "mid")


@draws
def bridge(p):
    p.disc(p.chance(-20, 20), -20, 17, "glow")
    p.land(0, 6, "far")
    p.water(24)
    span = (p.right - p.left) / 3
    outline = [(p.left, 0), (p.right, 0), (p.right, 30)]
    for i in (2, 1, 0):
        middle, half = p.left + span * (i + 0.5), span / 2 - 4
        outline += [
            (middle + half, 30),
            *oval(middle, 27, half, 18, 0, -pi, 18),
            (middle - half, 30),
        ]
    p.poly([*outline, (p.left, 30)], "front")
    p.box(p.left, -4.6, p.right - p.left, 1.6, "front")
    for i in range(int((p.right - p.left) / 5)):
        p.box(p.left + 2 + i * 5, -4, 0.8, 5, "front")
    for x in (p.left + span, p.left + 2 * span):
        p.line(x, 0, x, -16, 1.1, "front")
        p.disc(x, -17.5, 2.6, "glow")
        p.ring(x, -17.5, 3.4, 0.7, "front")


@draws
def lantern(p):
    p.rays(0, 6, 25, 70, 28, 2.6, "far")
    p.ring(0, -27, 9, 1.8, "front")
    p.poly([(-5, -20), (5, -20), (17, -10), (-17, -10)], "front")
    p.box(-19, -10, 38, 3.4, "front")
    p.poly([(-16, -6.6), (16, -6.6), (13, 28), (-13, 28)], "glow")
    p.poly([(0, 1), (5, 11), (4.4, 17), (0, 20), (-4.4, 17), (-5, 11)], "light")
    p.box(-1.6, 20, 3.2, 8, "front")
    for a, b in ((-16, -13), (16, 13), (-5.6, -4.6), (5.6, 4.6)):
        p.line(a, -7, b, 28, 1.5, "front")
    p.box(-17, 28, 34, 4, "front")
    p.poly([(-13, 32), (13, 32), (19, 38), (-19, 38)], "front")


def pine(p, x, foot, height, color):
    half = height * 0.23
    right = []
    for i in range(4):
        y, reach = foot - height * (0.8 - 0.22 * i), half * (0.4 + 0.2 * i)
        right += [(reach, y), (reach * 0.52, y - height * 0.015)]
    tree = [(0, foot - height), *right[:-1], (half * 0.12, right[-2][1]), (half * 0.12, foot + 2)]
    p.poly([*[(x + u, v) for u, v in tree], *[(x - u, v) for u, v in tree[:0:-1]]], color)


@draws
def forest(p):
    p.disc(p.chance(-22, 22), -22, 16, "glow")
    p.stars(10, -10)
    for y, size, gap, color in (
        (8, 34, 9, "far"),
        (22, 42, 12, "mid"),
        (34, 50, 17, "near"),
        (47, 58, 27, "front"),
    ):
        x = p.left - p.chance(0, gap)
        while x < p.right + gap:
            pine(p, x, y, size * p.chance(0.72, 1.12), color)
            x += gap * p.chance(0.75, 1.2)
        p.box(p.left, y, p.right - p.left, p.bottom - y, color)


@draws
def snow(p):
    def flake(x, y, r, weight, color):
        for i in range(6):
            a = pi / 6 + i * pi / 3
            p.line(x, y, x + r * cos(a), y + r * sin(a), weight, color)
            for at, size in ((0.45, 0.3), (0.72, 0.22)):
                for side in (-1, 1):
                    u, v = x + r * at * cos(a), y + r * at * sin(a)
                    b = a + side * pi / 3.4
                    p.line(u, v, u + r * size * cos(b), v + r * size * sin(b), weight * 0.8, color)

    p.ring(0, -2, 43, 0.8, "glow")
    flake(0, -2, 34, 2.1, "line")
    for i in range(9):
        a = i * 2.4 + p.chance(0, 0.6)
        reach = p.chance(47, 62)
        size = p.chance(4, 9)
        if p.filled or reach * sin(a) - size > p.top:
            flake(reach * cos(a), reach * sin(a), size, 0.8, "mid" if i % 3 else "glow")
    p.disc(0, -2, 3.6, "glow")


@draws
def mountain(p):
    p.disc(p.chance(-24, 24), -20, 15, "glow")

    def range_of(foot, count, height, color, snowy):
        width = (p.right - p.left) / count
        line, caps = [(p.left - width, foot)], []
        for i in range(count + 1):
            x, top = (
                p.left + width * i + p.chance(-0.2, 0.2) * width,
                foot - height * p.chance(0.62, 1.1),
            )
            line += [(x, top), (x + width * 0.5, foot - height * p.chance(0.1, 0.32))]
            caps.append((x, top))
        p.poly([*line, (p.right + width, p.bottom), (p.left - width, p.bottom)], color)
        for x, top in caps if snowy else ():
            drop, half = (foot - top) * 0.32, width * 0.17
            left = [(x - half, top + drop), (x - half * 0.45, top + drop * 0.72)]
            p.poly(
                [
                    (x, top),
                    *left,
                    (x, top + drop * 1.1),
                    (x + half * 0.5, top + drop * 0.75),
                    (x + half * 0.95, top + drop),
                ],
                "light",
            )

    range_of(14, 5, 34, "far", False)
    range_of(28, 3, 52, "near", True)
    range_of(44, 4, 26, "front", False)
    p.gulls([(-30, -34, 5), (-22, -30, 4)], "front")


@draws
def city(p):
    p.disc(p.chance(-24, 24), -24, 15, "glow")
    for foot, low, high, color, lit in ((50, 40, 72, "mid", 0), (50, 22, 56, "front", 1)):
        x = p.left - p.chance(0, 5)
        while x < p.right:
            wide, tall = p.chance(9, 17), p.chance(low, high)
            top = foot - tall
            p.box(x, top, wide, p.bottom - top, color)
            roof = p.chance()
            if roof < 0.25:
                p.poly([(x, top + 0.1), (x + wide / 2, top - 8), (x + wide, top + 0.1)], color)
            elif roof < 0.55:
                p.box(x + wide * 0.25, top - 4, wide * 0.5, 4.2, color)
                p.box(x + wide * 0.48, top - 12, 0.7, 9, color)
            for i in range(int(tall / 7)) if lit else ():
                for j in range(int((wide - 3) / 4)):
                    if p.chance() < 0.42:
                        p.box(x + 2.4 + j * 4, top + 4 + i * 7, 1.9, 3.1, "glow")
            x += wide + (p.chance(-1, 3) if lit else 0)


@draws
def tower(p):
    p.disc(4, -12, 31, "glow")
    p.land(26, 6, "mid")
    for x, half, top in ((0, 10, -30), (-17, 6, -6), (17, 6, -12)):
        p.box(x - half, top, 2 * half, 60, "front")
        p.box(x - half - 2, top - 5, 2 * half + 4, 5.2, "front")
        for i in range(3):
            p.box(
                x - half - 2 + i * (2 * half + 4 - half * 0.5) / 2,
                top - 9,
                half * 0.5,
                4.2,
                "front",
            )
    p.box(-20, 6, 40, 60, "front")
    p.line(0, -38, 0, -50, 0.8, "front")
    p.poly([(0, -50), (12, -47), (0, -44)], "spot")
    for x, y in ((0, -20), (0, 0), (-17, 4), (17, -2)):
        p.poly([*oval(x, y, 1.8, 2, pi, 2 * pi, 10), (x + 1.8, y + 6), (x - 1.8, y + 6)], "light")
    p.land(38, 5, "front", 1.4)
    p.gulls([(-32, -26, 6), (-24, -33, 4.5), (34, -34, 5)], "front")


@draws
def orbit(p):
    p.stars(26, p.bottom - 4)
    turn = p.chance(-0.5, 0.5)

    def tilted(rx, ry, a):
        x, y = rx * cos(a), ry * sin(a)
        return x * cos(turn) - y * sin(turn), x * sin(turn) + y * cos(turn)

    def path(rx, ry, weight, start, end, color):
        steps = [start + (end - start) * i / 40 for i in range(41)]
        outer = [tilted(rx, ry, a) for a in steps]
        inner = [tilted(rx - weight, ry - weight * ry / rx, a) for a in steps[::-1]]
        p.poly([*outer, *inner], color)

    for r in (47, 62):
        for half in (0, pi):
            path(r, r * 0.36, 0.7, half, half + pi, "mid")
        x, y = tilted(r, r * 0.36, p.chance(0, 6))
        p.disc(x, y, p.chance(2, 3.6), "spot")
    path(39, 11, 5, pi, 2 * pi, "glow")
    p.disc(0, 0, 23, "front" if p.light else "far")
    shade = [
        *oval(0, 0, 23, 23, -pi / 2, pi / 2, 30),
        *oval(0, 0, 11, 23, -pi / 2, pi / 2, 30)[::-1],
    ]
    p.poly(shade, "near")
    path(39, 11, 5, 0, pi, "glow")


@draws
def moon(p):
    p.stars(24, 8)
    x = p.chance(-16, 16)
    # Two circles: the second takes a bite from the first.
    r, bite, dx, dy = 21, 18, 9, -5
    away = hypot(dx, dy)
    along = (r * r - bite * bite + away * away) / (2 * away)
    aim = atan2(dy, dx)
    outer, inner = acos(along / r), acos((along - away) / bite)
    p.poly(
        [
            *oval(x, -17, r, r, aim + outer, aim + 2 * pi - outer, 50),
            *oval(x + dx, -17 + dy, bite, bite, aim + inner, aim + 2 * pi - inner, 50)[::-1],
        ],
        "glow",
    )
    p.land(19, 7, "mid", 1.4)
    p.land(29, 6, "near", 1.8)
    ground = p.land(39, 4, "front", 1.2)
    at = -28 if x > 0 else 28
    for dx, size in ((0, 21), (9, 15), (-8, 13)):
        pine(p, at + dx, ground(at + dx) + 2, size, "front")


@draws
def compass(p):
    p.ring(0, 0, 45, 1.2, "line")
    p.ring(0, 0, 42, 0.5, "line")
    p.ring(0, 0, 29, 3.4, "glow")
    for i in range(72):
        a = i * pi / 36
        reach = 37.5 if i % 6 else 35
        p.line(reach * cos(a), reach * sin(a), 41.6 * cos(a), 41.6 * sin(a), 0.5, "line")
    for turn, reach, waist in ((pi / 4, 27, 7), (0, 42, 9)):
        for i in range(4):
            a = turn + i * pi / 2
            tip = reach * cos(a), reach * sin(a)
            for side, color in ((-1, "line"), (1, "near" if turn == 0 else "mid")):
                b = a + side * pi / 4
                p.poly([(0, 0), tip, (waist * cos(b), waist * sin(b))], color)
    p.disc(0, 0, 3, "glow")
    p.poly([(0, -52), (3.4, -46.5), (-3.4, -46.5)], "spot")


@draws
def maze(p):
    rings = 7
    step = 43 / (rings + 1)
    gaps = []
    for k in range(2, rings + 2):
        r = k * step
        gap = p.chance(0, 2 * pi)
        gaps.append(gap)
        half = step * 0.52 / r
        p.ring(0, 0, r, 1.7, "line", gap + half, gap - half + 2 * pi)
    for k in range(2, rings + 1):
        for turn in (1.7, 4.1):
            a = gaps[k - 2] + turn + p.chance(-0.5, 0.5)
            if min(abs((a - gaps[j] + pi) % (2 * pi) - pi) for j in (k - 2, k - 1)) > 3.2 / k:
                u, v = cos(a), sin(a)
                p.line(
                    k * step * u,
                    k * step * v,
                    ((k + 1) * step - 0.4) * u,
                    ((k + 1) * step - 0.4) * v,
                    1.7,
                    "line",
                )
    p.disc(0, 0, step * 1.05, "glow")


@draws
def door(p):
    def arch(half, top, foot, color):
        p.poly(
            [*oval(0, top + half, half, half, pi, 2 * pi, 36), (half, foot), (-half, foot)], color
        )

    foot = 32
    for half, top, color in (
        (33, -48, "mid"),
        (28, -43, "near"),
        (23, -38, "front"),
        (18, -33, "glow"),
    ):
        arch(half, top, foot, color)
    p.poly([(-18, foot), (-18, -14), (-7, -8), (-7, foot - 5)], "front")
    p.disc(-9.4, 10, 1.1, "glow")
    p.stars(7, -22)
    p.poly([(-7, foot - 0.2), (18, foot - 0.2), (34, p.bottom), (-22, p.bottom)], "glow")
    for i in range(3):
        y = foot + i * 6
        p.box(-36 - 5 * i, y, 72 + 10 * i, 2, "front")
    for i in range(9):
        a = pi + pi * (i + 0.5) / 9
        p.line(24 * cos(a), -15 + 24 * sin(a), 32.4 * cos(a), -15 + 32.4 * sin(a), 0.6, "back")


@draws
def flame(p):
    for r, color in ((44, "far"), (31, "mid")):
        p.disc(0, -14, r, color)

    def drop(half, top, foot, color, lean):
        steps = [i / 24 for i in range(25)]
        side = [(half * sin(pi * s**0.62) * (1 - 0.18 * s), foot - (foot - top) * s) for s in steps]
        bend = [lean * s**2 * 6 for s in steps]
        p.poly(
            [
                *[(u + b, v) for (u, v), b in zip(side, bend)],
                *[(b - u, v) for (u, v), b in zip(side, bend)][::-1],
            ],
            color,
        )

    lean = 1 if p.chance() < 0.5 else -1
    drop(13, -46, 5, "glow", lean)
    drop(7, -24, 4, "light", lean * 0.4)
    p.line(0, 9, 0.6, -1, 1.3, "front")
    p.poly(
        [(-10, 9), (-6, 7), (3, 8.6), (10, 8), (10, 41), (-10, 41)], "front" if p.light else "light"
    )
    p.poly([(4, 8.5), (10, 8), (10, 41), (4, 41)], "near" if p.light else "far")
    p.poly([(-10, 11), (-10, 24), (-8.6, 26), (-7.4, 23), (-6.6, 14), (-6, 9)], "mid")
    p.disc(0, 41, 23, "front", 4.4)
    p.disc(0, 40, 17, "near", 2.4)


@draws
def bird(p):
    p.disc(0, -4, 34, "glow")
    wing = [(2, -6), (10, -13), (22, -25), (36, -32), (52, -33), (49, -27), (53, -24), (47, -20)]
    wing += [(49, -15), (42, -13), (43, -7), (35, -6), (35, 0), (26, 0), (24, 5), (15, 5), (5, 9)]
    for side in (-1, 1):
        p.poly([(side * u, v) for u, v in wing], "front")
        for a, b in (((16, -15), (43, -21)), ((14, -10), (37, -12)), ((12, -5), (29, -3))):
            p.line(side * a[0], a[1], side * b[0], b[1], 0.9, "near", 0.3)
    p.poly(
        [
            (-6, -8),
            (6, -8),
            (7, 4),
            (3, 18),
            (11, 34),
            (4, 31),
            (0, 37),
            (-4, 31),
            (-11, 34),
            (-3, 18),
            (-7, 4),
        ],
        "front",
    )
    p.disc(0, -13, 5.8, "front")
    p.poly([(4.4, -16), (12, -12.6), (4.6, -10.6)], "spot")
    p.disc(2.2, -14.2, 1, "light")


@draws
def key(p):
    p.rays(0, 0, 14, 62, 36, 1.5, "far")
    for x, y in ((0, -36), (-10, -24), (10, -24)):
        p.ring(x, y, 9.6, 3.2, "line")
    p.disc(0, -26, 4.6, "glow")
    p.box(-7, -15.4, 14, 3.4, "line")
    p.box(-2.8, -14, 5.6, 56, "line")
    p.box(-4.6, -6, 9.2, 2.4, "line")
    for y, reach in ((20, 15), (27, 11), (34, 16)):
        p.box(2, y, reach, 4.6, "line")
    p.box(11.6, 21, 3, 17, "line")
    p.box(-1, -10, 1.1, 48, "glow")


@draws
def crown(p):
    p.rays(0, 24, 38, 74, 24, 3.4, "far", start=pi, end=2 * pi + pi / 24)
    points = [(-34, 18), (-40, -14), (-22, 2), (-15, -24), (-5, -1), (0, -34)]
    p.poly([*points, *[(-u, v) for u, v in points[-2::-1]]], "glow")
    p.poly([(0, -34), (5, -1), (15, -24), (22, 2), (40, -14), (34, 18), (0, 18)], "shade")
    for x, y in ((-40, -16), (-15, -26), (0, -37), (15, -26), (40, -16)):
        p.disc(x, y, 3.2, "front")
    p.poly([(-34, 18), (34, 18), (33, 30), (-33, 30)], "front")
    for i in range(-2, 3):
        p.poly([(i * 12, 20), (i * 12 + 3.4, 24), (i * 12, 28), (i * 12 - 3.4, 24)], "light")
    p.box(-35, 30, 70, 2, "glow")


@draws
def sword(p):
    p.ring(0, -4, 33, 1.3, "glow")
    p.ring(0, -4, 30, 0.5, "glow")
    p.rays(0, -4, 36, 48, 40, 1.2, "mid")
    p.poly([(0, -48), (4.4, -40), (4.4, 18), (0, 18)], "near" if p.light else "far")
    p.poly([(0, -48), (-4.4, -40), (-4.4, 18), (0, 18)], "line")
    p.poly(
        [(-19, 15), (-15, 17), (15, 17), (19, 15), (20, 21), (14, 22.6), (-14, 22.6), (-20, 21)],
        "line",
    )
    p.box(-2.2, 22, 4.4, 16, "spot")
    for i in range(4):
        p.box(-2.8, 24 + i * 3.6, 5.6, 1.1, "line")
    p.disc(0, 41, 4.4, "line")
    p.disc(0, 41, 1.9, "glow")


@draws
def eye(p):
    for i in range(24):
        a = 2 * pi * i / 24
        inner = 37 - 11 * abs(sin(a))
        outer = inner + (13 if i % 2 else 8)
        p.line(
            inner * 1.12 * cos(a),
            inner * sin(a),
            outer * 1.12 * cos(a),
            outer * sin(a),
            1.8,
            "glow",
            0.2,
        )

    def almond(half, rise, color):
        top = [(-half + 2 * half * i / 40, -rise * sin(pi * i / 40) ** 1.25) for i in range(41)]
        p.poly([*top, *[(u, -v) for u, v in top[::-1][1:-1]]], color)

    almond(37, 23, "front")
    almond(33, 19.4, "light")
    p.disc(0, 0, 16.6, "near")
    p.disc(0, 0, 13.4, "spot")
    p.rays(0, 0, 6, 13, 20, 1, "front")
    p.disc(0, 0, 7.4, "front")
    p.disc(3.4, -4, 2.5, "light")


@draws
def clock(p):
    p.disc(0, 0, 45, "front")
    p.disc(0, 0, 41.5, "far")
    p.ring(0, 0, 33, 0.7, "near")
    for i in range(60):
        a = i * pi / 30
        long = i % 5 == 0
        p.line(
            (34 if long else 37.4) * cos(a),
            (34 if long else 37.4) * sin(a),
            40 * cos(a),
            40 * sin(a),
            2 if long else 0.6,
            "front",
        )
    p.ring(0, 0, 18, 0.7, "near")
    p.rays(0, 0, 18, 30, 12, 1.4, "mid")
    hour, minute = p.chance(0, 12), p.chance(0, 1)
    for a, reach, weight, color in (
        (hour * pi / 6, 23, 3.2, "front"),
        (minute * 2 * pi, 35, 2.2, "spot"),
    ):
        u, v = cos(a - pi / 2), sin(a - pi / 2)
        p.line(-6 * u, -6 * v, reach * u, reach * v, weight, color, 0.6)
    p.disc(0, 0, 3.2, "glow")


@draws
def house(p):
    p.stars(16, -14)
    p.disc(27, -30, 9, "glow")
    p.land(22, 7, "mid", 1.2)
    p.poly([(-20, 32), (-20, 2), (0, -16), (20, 2), (20, 32)], "front")
    p.poly([(-26, 4.6), (0, -20.4), (26, 4.6), (22, 6.4), (0, -14.6), (-22, 6.4)], "front")
    p.box(9, -22, 6, 14, "front")
    p.box(7.8, -23.4, 8.4, 2.4, "front")
    for i in range(4):
        p.disc(13 + i * 3.4 + p.chance(-1, 1), -28 - i * 5, 2.2 + i * 0.8, "far")
    for x, y, w, h in ((-13.5, 10, 8, 9), (5.5, 10, 8, 9), (-2.6, -6, 5.2, 6)):
        p.box(x, y, w, h, "glow")
        p.box(x + w / 2 - 0.4, y, 0.8, h, "front")
        p.box(x, y + h / 2 - 0.4, w, 0.8, "front")
    p.poly([*oval(0, 20, 3.6, 3.6, pi, 2 * pi, 12), (3.6, 34), (-3.6, 34)], "spot")
    ground = p.land(34, 3, "near", 1.1)
    p.poly([(-3, 33.5), (3, 33.5), (13, p.bottom), (-9, p.bottom)], "light")
    for x, size in ((-37, 27), (36, 22), (-46, 19)):
        pine(p, x, ground(x) + 2, size, "front")


@draws
def tree(p):
    p.disc(0, -10, 34, "glow")

    def grow(x, y, length, angle, weight, depth):
        u, v = x + length * cos(angle), y + length * sin(angle)
        p.line(x, y, u, v, weight, "front", weight * 0.68)
        if depth:
            for side in (-1, 1):
                turn = side * p.chance(0.28, 0.62)
                grow(u, v, length * p.chance(0.68, 0.82), angle + turn, weight * 0.66, depth - 1)

    grow(0, 34, 21, -pi / 2 + p.chance(-0.08, 0.08), 6.4, 5)
    p.poly([(-9, 36), (-3.4, 31), (-2.4, 22), (2.4, 22), (3.4, 31), (9, 36)], "front")
    p.land(36, 3, "front", 0.8)
    for _ in range(9):
        p.disc(p.chance(-34, 34), p.chance(20, 34), 1.1, "spot")


@draws
def flower(p):
    p.line(0, 4, -3, p.bottom, 2, "front")
    for side, y in ((1, 24), (-1, 33)):
        leaf = [(0, 0), (7, -7), (17, -9), (25, -5), (17, 1), (7, 2)]
        p.poly([(side * u - 1.6, y + v) for u, v in leaf], "near")
        p.line(-1.6, y, side * 21 - 1.6, y - 4.6, 0.6, "front")
    turn = p.chance(0, 1)
    for count, reach, half, color in (
        (11, 33, 10, "glow"),
        (8, 24, 9, "spot"),
        (6, 15, 7, "light"),
    ):
        for i in range(count):
            a = turn + 2 * pi * i / count
            petal = [
                (reach * s, half * sin(pi * s**0.8) * (1 if side else -1))
                for side in (1, 0)
                for s in (
                    [k / 12 for k in range(13)] if side else [1 - k / 12 for k in range(1, 12)]
                )
            ]
            p.poly(
                [(u * cos(a) - v * sin(a), u * sin(a) + v * cos(a) - 10) for u, v in petal], color
            )
            p.line(
                5 * cos(a),
                5 * sin(a) - 10,
                reach * 0.8 * cos(a),
                reach * 0.8 * sin(a) - 10,
                0.45,
                "front",
            )
        turn += pi / count
    p.disc(0, -10, 5.6, "front")
    for i in range(9):
        a = 2 * pi * i / 9
        p.disc(3.6 * cos(a), 3.6 * sin(a) - 10, 0.7, "glow")


@draws
def book(p):
    p.rays(0, 14, 22, 66, 20, 2.6, "far", start=pi, end=2 * pi + pi / 20)
    for i in range(9):
        a = pi + pi * (i + 0.5) / 9
        r = p.chance(24, 44)
        p.disc(r * cos(a), 6 + r * sin(a), p.chance(0.8, 2.2), "glow")
    for side in (-1, 1):

        def turned(points):
            return [(side * u, v) for u, v in points]

        p.poly(
            turned([(0, 34), (0, 12), (14, 7), (28, 8), (42, 13), (42, 35), (28, 30), (14, 29)]),
            "front",
        )
        p.poly(
            turned(
                [
                    (0.8, 30),
                    (0.8, 9),
                    (14, 3.6),
                    (27, 4.6),
                    (39.4, 9),
                    (39.4, 31),
                    (27, 26.6),
                    (14, 25.6),
                ]
            ),
            "light",
        )
        for i in range(4):
            y = 10 + i * 4.4
            p.poly(
                turned(
                    [
                        (5, y + 1.4),
                        (14, y - 1.6),
                        (26, y - 0.8),
                        (34, y + 1.7),
                        (34, y + 2.5),
                        (26, y),
                        (14, y - 0.8),
                        (5, y + 2.2),
                    ]
                ),
                "mid",
            )
    p.box(-0.8, 9, 1.6, 25, "front")
    p.poly([(3, 24), (8, 22.4), (8, 43), (5.5, 40), (3, 43)], "spot")


@draws
def skull(p):
    p.disc(0, -4, 42, "far")
    p.ring(0, -4, 45, 0.9, "glow")

    def bone(grow, color):
        top = oval(0, -10, 27 + grow, 25 + grow, pi * 0.88, pi * 2.12, 40)
        jaw = [(18, 9), (16, 14), (15, 28), (11, 31)]
        foot = [(u + (grow if u > 0 else -grow), v + grow) for u, v in jaw]
        p.poly([*top, *foot, *[(-u, v) for u, v in foot[::-1]]], color)

    bone(2, "front")
    bone(0, "light")
    for side in (-1, 1):
        p.disc(side * 11, -5, 7.6, "front", 8.4)
        p.disc(side * 11, -4, 2, "glow")
        p.poly([(side * 0.8, 6), (side * 3.8, 13), (side * 0.8, 12)], "front")
    for x in (-7.5, -2.5, 2.5, 7.5):
        p.box(x - 0.6, 20, 1.2, 11, "front")
    p.box(-13.5, 24.4, 27, 1, "front")


@draws
def mask(p):
    p.rays(0, -4, 30, 62, 32, 2, "far")
    for side in (-1, 1):
        band = [(27, -14), (38, -4), (34, 14), (44, 34), (37, 33), (28, 15), (31, 0), (25, -7)]
        p.poly([(side * u, v) for u, v in band], "spot")
    edge = [(0, -29), (10, -31), (20, -30), (30, -25), (29, -6), (24, 14), (14, 29), (0, 37)]
    p.poly([*edge, *[(-u, v) for u, v in edge[-2:0:-1]]], "glow")
    p.poly(edge, "shade")
    for side in (-1, 1):
        eye = [(5, -7), (11, -13), (18, -13), (23, -8), (17, -6), (10, -5)]
        p.poly([(side * u, v) for u, v in eye], "front")
        brow = [(4, -14), (12, -20), (22, -20), (25, -16), (12, -17.4)]
        p.poly([(side * u, v) for u, v in brow], "front")
    p.poly([(0, -6), (3.6, 7), (0, 9), (-3.6, 7)], "front")
    lips = [(16 * i / 8, 15 + 10 * (1 - (i / 8) ** 2)) for i in range(-8, 9)]
    p.poly(
        [
            (-16, 13),
            *[(16 * i / 8, 13.4 + 3 * (1 - (i / 8) ** 2)) for i in range(-7, 8)],
            (16, 13),
            *lips[::-1][1:-1],
        ],
        "front",
    )


@draws
def bottle(p):
    p.disc(0, 2, 44, "far")
    p.poly(
        [(-6, -24), (6, -24), (6, -9), *oval(0, 13, 24, 24, -pi * 0.42, pi * 1.42, 60), (-6, -9)],
        "line",
    )
    p.poly([*oval(0, 13, 21, 21, -0.12, pi + 0.12, 50)], "glow")
    p.disc(0, 10.4, 20.8, "shade", 3.4)
    for _ in range(11):
        a, r = p.chance(0.3, pi - 0.3), p.chance(5, 17)
        p.disc(r * cos(a), 14 + r * sin(a), p.chance(0.7, 1.9), "light")
    p.box(-8, -27, 16, 4, "line")
    p.poly([(-5, -27), (5, -27), (6, -36), (-6, -36)], "spot")
    for x, y, r in ((3, -44, 3.4), (-5, -51, 2.4), (5, -57, 1.6)):
        x += p.chance(-2, 2)
        if p.filled or y - r > p.top:
            p.disc(x, y, r, "glow")


@draws
def bell(p):
    for r, color in ((60, "far"), (47, "mid")):
        for start in (-0.42, pi - 0.42):
            p.ring(0, 6, r, 2.6, color, start, start + 0.84)
    side = [(7, -29), (13, -24), (16, -12), (18, 6), (22, 17), (30, 25)]
    p.poly([(0, -31), *side, *[(-u, v) for u, v in side[::-1]]], "glow")
    p.poly([(0, -31), *side, (0, 25)], "shade")
    p.ring(0, -36, 7, 2.6, "line")
    p.disc(0, 29, 6.6, "line")
    p.poly([(-31, 23.6), (31, 23.6), (32, 29), (-32, 29)], "front")
    p.box(-17.2, 1, 34.4, 1.6, "front")
    p.box(-15.6, -14, 31.2, 1.2, "front")


@draws
def rosette(p):
    count = 12 + 2 * int(p.chance(0, 4))
    p.disc(0, 0, 46, "far")
    p.ring(0, 0, 46, 1, "front")
    turn = 0.0
    for reach, half, color in ((43, 8.4, "mid"), (34, 6.8, "glow"), (24, 5, "front")):
        for i in range(count):
            a = turn + 2 * pi * i / count
            petal = oval(reach / 2, 0, reach / 2, half, count=28)
            p.poly([(u * cos(a) - v * sin(a), u * sin(a) + v * cos(a)) for u, v in petal], color)
        turn += pi / count
    for i in range(count):
        a = 2 * pi * i / count + pi / count
        p.disc(40 * cos(a), 40 * sin(a), 1.5, "front")
    p.disc(0, 0, 9, "back")
    p.ring(0, 0, 9, 1, "front")
    p.disc(0, 0, 4.4, "spot")


@draws
def fan(p):
    foot = p.bottom
    reach = hypot(p.right, foot - p.top) + 2 if p.filled else foot - p.top
    count = 15 + 2 * int(p.chance(0, 4))
    shades = ("far", "mid")
    for i in range(count):
        a, b = (pi + pi * k / count for k in (i, i + 1))
        p.poly([(0, foot), *oval(0, foot, reach, reach, a, b, 8)], shades[i % 2])
    for r, color in (
        (62, "glow"),
        (57, "back"),
        (54, "near"),
        (40, "glow"),
        (37, "back"),
        (34, "front"),
        (17, "glow"),
        (12, "light"),
    ):
        p.poly([*oval(0, foot, r, r, pi, 2 * pi, 60)], color)
    for i in range(count):
        a = pi + pi * (i + 0.5) / count
        p.line(18 * cos(a), foot + 18 * sin(a), 33 * cos(a), foot + 33 * sin(a), 1.2, "glow")
        p.disc(47 * cos(a), foot + 47 * sin(a), 2, "light")


@draws
def tiles(p):
    size = 25
    colors = ("mid", "glow", "front", "near", "spot")
    across = int(-(-(p.right - p.left) // size))
    # From the foot up. Without a panel of its own, the pattern ends at the edge of a row.
    down = int((p.bottom - p.top) / size) + (1 if p.filled else 0)
    for i in range(across):
        for j in range(down):
            x = (p.left + p.right) / 2 + (i - across / 2) * size
            y = p.bottom - (j + 1) * size
            shade, corner = colors[int(p.chance(0, 5))], int(p.chance(0, 4))
            if p.chance() < 0.3:
                p.ring(x + size / 2, y + size / 2, size * 0.42, size * 0.22, shade)
                continue
            cx, cy = x + size * (corner in (1, 2)), y + size * (corner in (2, 3))
            start = (0, pi / 2, pi, 3 * pi / 2)[corner]
            # A band and a quarter disc. A disc in the color of the ground over a larger one
            # would leave a hairline.
            p.ring(cx, cy, size, size * 0.34, shade, start, start + pi / 2)
            middle = oval(cx, cy, size * 0.4, None, start, start + pi / 2, 20)
            p.poly([(cx, cy), *middle], "far" if shade != "far" else "mid")


def draw(name, title, panel, light=True, shape="rect", fill=None, focus=None):
    """The shapes of a drawing in a panel, in document points. light says that it stands on
    the paper and not on the heading color. fill is a color for the panel itself. The drawing
    keeps to the focus where the panel is larger, as under a title."""
    p = Pen(panel, seeded(title), shape, focus)
    p.light = light
    if fill:
        p.filled = True
        x, y, w, h = panel
        px, py = (x - p.x) / p.unit, (y - p.y) / p.unit
        p.box(px, py, w / p.unit, h / p.unit, fill)
    DRAWINGS[name](p)
    return p.shapes


assert set(DRAWINGS) == set(FORMS)
