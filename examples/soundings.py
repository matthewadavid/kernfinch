"""Build a fully editable four-page literary journal with original vector plates.
Run this file to print the source JSON. It never draws directly into a PDF.
"""

import json
from math import cos, pi, sin
from random import Random

rng = Random(901)
W, H = 480, 660
palette = dict(
    paper="#F7F0DE",
    cream="#FFF7E5",
    ink="#0A2936",
    deep="#073C48",
    sea="#04646D",
    bay="#218488",
    foam="#85C8B7",
    pale="#C2DFCA",
    red="#ED5029",
    rust="#B8391C",
    gold="#FFB041",
    night="#071F2C",
    shadow="#104956",
    mist="#7DA4A0",
)
styles = {}
pages = []
items = []
serial = 0


def style(name, font, size, leading, color="ink", align="left", tracking=0, after=0):
    styles[name] = dict(
        font=font,
        size=size,
        leading=leading,
        color=color,
        align=align,
        tracking=tracking,
        after=after,
    )


def page(name, parent=None):
    global items
    items = []
    pages.append(dict(id=name, items=items))
    if parent:
        pages[-1]["parent"] = parent


def obj(kind, x, y, w, h, name=None, **kw):
    global serial
    serial += 1
    items.append(
        dict(
            kind=kind,
            id=name or f"mark-{serial}",
            x=round(x, 3),
            y=round(y, 3),
            w=round(w, 3),
            h=round(h, 3),
            **kw,
        )
    )


def rect(x, y, w, h, color):
    obj("rect", x, y, w, h, fill=color)


def disk(x, y, r, color=None, stroke=None, weight=1):
    obj("ellipse", x - r, y - r, 2 * r, 2 * r, fill=color, stroke=stroke, weight=weight)


def path(points, fill=None, stroke=None, weight=1):
    x = min(pt[0] for pt in points)
    y = min(pt[1] for pt in points)
    w = max(0.01, max(pt[0] for pt in points) - x)
    h = max(0.01, max(pt[1] for pt in points) - y)
    obj(
        "path",
        x,
        y,
        w,
        h,
        points=[[round((a - x) / w, 5), round((b - y) / h, 5)] for a, b in points],
        closed=bool(fill),
        fill=fill,
        stroke=stroke,
        weight=weight,
    )


def line(x, y, u, v, color, weight=1):
    path([(x, y), (u, v)], stroke=color, weight=weight)


def label(name, x, y, w, text, st):
    obj("label", x, y, w, styles[st]["leading"], name, text=text, style=st)


def birds(x, y, s, color):
    for i, (a, b, k) in enumerate([(0, 0, 1), (28, -11, 0.7), (42, 9, 0.48), (-26, 13, 0.6)]):
        path(
            [
                (x + s * (a + u * k), y + s * (b + v * k))
                for u, v in [
                    (-10, -3),
                    (-5, -3),
                    (0, 1),
                    (4, -4),
                    (10, -6),
                    (5, -3),
                    (0, 3),
                    (-5, -1),
                ]
            ],
            color,
        )


def waves(y, index, color, detail, amplitude, tilt=0, levels=6):
    def f(x, offset=0):
        return (
            y
            + tilt * (x / W - 0.5)
            + amplitude
            * (
                sin(x / 70 + index + offset) * 0.72
                + sin(x / 37 + index * 1.6 + offset) * 0.2
                + cos(x / 19 + index + offset) * 0.08
            )
        )

    xs = [-9 + i * 498 / 64 for i in range(65)]
    path([(x, f(x)) for x in xs] + [(489, 669), (-9, 669)], color)
    for j in range(levels):
        path(
            [(x, f(x, 0.035 * j) + 2 + j * 4) for x in xs], stroke=detail, weight=0.65 if j else 1.6
        )


def lighthouse(x, y, s, light="paper"):
    def poly(coords, c):
        path([(x + s * a, y + s * b) for a, b in coords], c)

    poly([(-11, 0), (-5, -66), (5, -66), (11, 0)], "ink")
    poly([(-9, 0), (-4, -65), (2, -65), (2, 0)], light)
    poly([(-7, -44), (7, -44), (8, -32), (-8, -32)], "red")
    rect(x - 9 * s, y - 67 * s, 18 * s, 3 * s, "ink")
    rect(x - 5.5 * s, y - 77 * s, 11 * s, 10 * s, "ink")
    rect(x - 3.5 * s, y - 75 * s, 6 * s, 7 * s, "gold")
    poly([(-8, -77), (0, -84), (8, -77)], "ink")
    rect(x - 0.6 * s, y - 89 * s, 1.2 * s, 5 * s, "ink")
    for a in (10, 26, 56):
        rect(x - 3 * s, y - a * s, 1.8 * s, 3.5 * s, "ink")


for name, col, align in [
    ("tag", "ink", "left"),
    ("tagR", "ink", "right"),
    ("redTag", "rust", "left"),
    ("light", "paper", "left"),
    ("lightR", "paper", "right"),
    ("gold", "gold", "left"),
]:
    style(name, "mono", 8.7, 13, col, align, 1.05)
style("mast", "display", 91, 108)
style("deck", "italic", 19, 25)
style("head", "display", 63, 67)
style("turn", "displayItalic", 60, 70, "rust")
style("stand", "italic", 16, 21)
style("body", "roman", 11.6, 15.6, after=7)
style("back", "display", 47, 59, "paper")
style("backnote", "italic", 17, 24, "paper")
style("scale", "mono", 8, 14, "foam", "center", 0.45)
style("figure", "displayItalic", 30, 39, "paper")
style("caption", "italic", 11, 16, "deep")
style("code", "mono", 8, 13, "paper", "right", 0.5)
# Shared background, folios and running heads.
rect(-9, -9, 498, 678, "paper")
label("running", 37, 26, 240, "SOUNDINGS / FIELD NOTES", "tag")
label("number", 342, 26, 101, "Nº 04", "tagR")
rect(37, 49, 406, 0.65, "ink")
rect(37, 610, 406, 0.65, "ink")
label("section", 37, 620, 270, "BELL ISLAND", "redTag")
label("folio", 380, 620, 63, "0{page}", "tagR")
parent = items

page("cover")
rect(-9, -9, 498, 678, "paper")
label("series", 34, 23, 295, "A JOURNAL OF COASTAL LIFE", "tag")
label("issue", 335, 23, 111, "ISSUE 04", "tagR")
rect(34, 44, 412, 0.85, "ink")
label("name", 30, 45, 425, "Soundings", "mast")
label("subtitle", 37, 158, 310, "The island at low water", "deck")
disk(331, 324, 106, "red")
# Sun etched with quiet horizontal bands.
for j in range(9):
    y = 335 + j * 7
    w = (106**2 - (y - 324) ** 2) ** 0.5
    rect(331 - w, y, w * 2, 0.7 + j * 0.28, "paper")
birds(215, 246, 1.16, "ink")
path(
    [
        (-9, 344),
        (14, 341),
        (37, 350),
        (81, 355),
        (140, 374),
        (230, 373),
        (253, 388),
        (489, 388),
        (489, 440),
        (-9, 440),
    ],
    "foam",
)
rect(-9, 384, 498, 285, "bay")
for j in range(29):
    a = rng.randrange(242, 410)
    rect(a, 385 + rng.randrange(51), rng.randrange(4, 52), rng.uniform(0.5, 1.6), "gold")
lighthouse(104, 358, 1.23)
rect(64, 336, 26, 20, "cream")
path([(58, 337), (71, 324), (87, 324), (94, 337)], "red")
rect(69, 344, 5, 11, "ink")
path(
    [
        (-9, 352),
        (19, 355),
        (32, 346),
        (50, 350),
        (76, 349),
        (98, 353),
        (115, 349),
        (121, 358),
        (143, 359),
        (159, 378),
        (193, 389),
        (201, 401),
        (242, 411),
        (-9, 451),
    ],
    "ink",
)
for j in range(37):
    x = rng.uniform(-6, 153)
    y = 370 + max(x - 111, 0) * 0.48 + rng.uniform(0, 34)
    line(x, y, x + rng.uniform(2, 22), y - 5, "bay", 0.7)
waves(441, 1, "sea", "foam", 16, -33, 10)
waves(486, 3, "deep", "bay", 27, 16, 11)
waves(547, 6, "ink", "sea", 37, -46, 12)
waves(579, 2, "night", "sea", 17, 18, 4)
label("cover-credit", 35, 627, 260, "THE CROSSING", "light")
label("cover-season", 310, 627, 135, "WINTER 2026", "lightR")

page("essay", "inside")
label("kicker", 37, 76, 215, "01 / ESSAY", "redTag")
label("line-one", 34, 101, 253, "A road", "head")
label("line-two", 33, 168, 419, "under the sea", "turn")
disk(385, 119, 38, "red")
for j in range(7):
    y = 118 + j * 5
    w = (38**2 - (y - 119) ** 2) ** 0.5
    rect(385 - w, y, 2 * w, 1.6 + j * 0.3, "paper")
label(
    "standfirst", 37, 255, 405, "At Bell Island, the last person across carries the post.", "stand"
)
rect(37, 297, 32, 2, "red")
obj("frame", 37, 317, 406, 277, "first", story="essay", columns=2, gutter=21, order=1)

page("return", "inside")
# A miniature landscape framed like a woodcut.
rect(37, 73, 406, 224, "pale")
disk(159, 162, 56, "gold")
birds(258, 120, 0.7, "ink")
path(
    [
        (37, 168),
        (85, 180),
        (113, 182),
        (150, 194),
        (230, 198),
        (321, 183),
        (393, 176),
        (443, 154),
        (443, 280),
        (37, 280),
    ],
    "foam",
)
rect(37, 200, 406, 97, "bay")
for j in range(90):
    x = rng.randrange(39, 416)
    y = rng.randrange(202, 295)
    rect(
        x,
        y,
        rng.randrange(3, 26),
        rng.uniform(0.35, 1.35),
        "foam" if x > 210 or x < 112 else "gold",
    )
lighthouse(333, 191, 0.89)
path(
    [
        (235, 205),
        (256, 195),
        (287, 197),
        (293, 185),
        (337, 181),
        (361, 190),
        (389, 194),
        (405, 202),
        (433, 206),
    ],
    "ink",
)
path(
    [
        (62, 297),
        (160, 261),
        (281, 236),
        (337, 211),
        (328, 200),
        (338, 200),
        (358, 211),
        (312, 238),
        (228, 264),
        (161, 297),
    ],
    "deep",
)
path(
    [
        (68, 297),
        (160, 261),
        (281, 236),
        (337, 211),
        (328, 200),
        (334, 200),
        (350, 211),
        (304, 236),
        (213, 261),
        (132, 297),
    ],
    "paper",
)
for x, y, s in [
    (151, 278, 1),
    (222, 254, 0.7),
    (280, 240, 0.5),
    (325, 226, 0.34),
    (348, 215, 0.25),
]:
    rect(x, y - s * 23, s * 3, s * 26, "ink")
    rect(x, y - s * 22, s * 3, s * 6, "red")
label("plate", 37, 304, 406, "The crossing, looking east from the mainland.", "caption")
obj("frame", 37, 350, 406, 188, "last", story="essay", columns=2, gutter=21, order=2)

page("plate")
rect(-9, -9, 498, 678, "night")
label("series-end", 37, 26, 245, "SOUNDINGS / PLATES", "light")
label("number-end", 330, 26, 113, "Nº 04", "lightR")
rect(37, 49, 406, 0.65, "foam")
label("end-kicker", 37, 81, 310, "02 / A DAY AT BELL ISLAND", "gold")
label("end-title", 35, 111, 413, "The crossing", "back")
label("end-subtitle", 37, 180, 406, "The road keeps its own hours.", "backnote")
for i in range(5):
    x = 53 + i * 93.5
    for j in range(20):
        rect(x, 252 + j * 8, 0.6, 3, "mist")
    label("tick-" + str(i), x - 25, 424, 50, f"{6 * i:02d} h", "scale")
for i in range(3):
    rect(53, 265 + i * 66, 374, 0.55, "mist")
xs = [53 + j * 374 / 160 for j in range(161)]


def level(x):
    return 329 - 61 * cos((x - 53) * 4 * pi / 374)


path([(x, level(x)) for x in xs] + [(427, 411), (53, 411)], "sea")
for j in range(1, 12):
    path([(x, level(x) + (411 - level(x)) * j / 12) for x in xs], stroke="bay", weight=0.65)
path([(x, level(x)) for x in xs], stroke="foam", weight=1.6)
for i in range(47):
    rect(53 + 8 * i, 355, 4, 1, "gold")
for x in [146.5, 333.5]:
    disk(x, 390, 5, "red", "paper", 1)
for x in [53, 240, 427]:
    disk(x, 268, 5, "paper")
label("key", 37, 483, 195, "THE WATER", "light")
label("key-two", 250, 483, 191, "THE ROAD", "gold")
label("phrase", 36, 503, 200, "Rises twice.", "figure")
label("phrase-two", 250, 503, 195, "Returns twice.", "figure")
rect(37, 610, 406, 0.65, "foam")
label("disclaimer", 37, 620, 335, "FICTIONAL STUDY / NOT FOR NAVIGATION", "light")
label("end-folio", 394, 620, 49, "04", "lightR")

copy = """My mother kept the tide table on the back of the pantry door, pinned through January with a brass drawing pin. On Sunday nights she drew a pencil circle around each hour that the post van could get across. Some weeks the circles fell before breakfast. Those were the weeks we ate our toast in the van.

I sat on a mail sack between the seats. From there the road looked like a strip of brown paper laid over the water. Every hundred yards a tall stick with a red top told us where the edge was. In thick weather my job was to find the next stick.

“Got it,” I would say, and my mother would change gear.

The island had eleven houses, a light, and a little room at the back of the shop where you could have a tooth out on the first Friday of the month. At each house my mother left the engine running. At the light she took out the key.

We stayed there for tea. The keeper had made a cupboard out of an old radio case. Behind the dial, where the names of distant cities still shone in gold, he kept a tin of shortbread and a pack of cards.

One morning we played a hand too many. By the time we reached the first red stick the sea had joined up across the road. A gull was sitting on the water exactly where I had seen a rabbit on our way in.

I expected my mother to be cross. Instead she backed the van up the hill, opened both doors and pulled a folded blanket out from under my sack. We lay on the grass and watched the red tips grow shorter.

For years I thought she had packed that blanket for an emergency. Then I took over the round. In the pocket of the passenger door I found a list in her careful hand, headed Things to look for if we miss it.

There were six kinds of bird, a white seal, and, last of all, in my own crooked printing, the rabbit."""
doc = dict(
    version="0.1",
    title="Soundings / The Crossing",
    width=W,
    height=H,
    bleed=9,
    colors=palette,
    styles=styles,
    parents={"inside": parent},
    pages=pages,
    stories={"essay": {"paragraphs": [dict(style="body", text=p) for p in copy.split("\n\n")]}},
)
if __name__ == "__main__":
    print(json.dumps(doc, ensure_ascii=False, indent=1))
