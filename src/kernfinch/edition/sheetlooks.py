"""How the second version of the single-page layouts places a title, a picture and a credit.

A front cover has six arrangements. The imprint decides which one its books get, so that they
look like a series, and the title decides the drawing. The first version of the layouts keeps
its own arrangement in sheets.py."""

from ..model import Style
from ..typography import measure
from .brands import records
from .drawings import choose, draw, mix, seeded, tones, window
from .styles import contrast

COVERS = ("framed", "full", "band", "arch", "medallion", "label")
# Artwork over the whole cover. Its top must be calm: the command make prepares it.
POSTERS = ("poster-dark", "poster-light", "poster-split")
DARK = ("full", "medallion", "poster-dark")


def cover(sheet, brand):
    """The arrangement of a front cover."""
    if sheet.arrangement != "auto":
        return sheet.arrangement
    # The styles that come with Kernfinch name theirs.
    for row in records().values():
        if row.get("imprint") == brand.imprint and row.get("arrangement") in COVERS:
            return row["arrangement"]
    return COVERS[seeded(brand.imprint) % len(COVERS)]


def palette(ground, style):
    """Three sets of colors: on the paper, on the heading color, and on a tint of the rules."""
    st = style
    light = next(
        (c for c in (st.paper, ground, "#FFFFFF", "#000000") if contrast(c, st.headings) >= 4.5),
        st.paper,
    )
    red, green, blue = (int(st.rule[i : i + 2], 16) for i in (1, 3, 5))
    if red > 2 * max(green, blue):
        # A tint of red would be pink.
        warm = mix(st.paper, st.headings, 0.1)
    else:
        warm = mix(ground, st.rule, 0.3)
    if contrast(warm, st.headings) < 3:
        warm = ground
    return dict(
        day=tones(ground, st.headings, st.rule, st.accent, st.paper, False),
        night=tones(ground, st.headings, st.rule, st.accent, light, True),
        warm=tones(warm, st.headings, st.rule, st.accent, st.paper, False),
    )


def fitted(title, measured, w, h, most, lead):
    """The largest size of a title in a box, without a broken word, and how many lines it has."""
    words = title.split()
    # A project's own font has a path for a name, which only the measuring understands.
    em = Style(font="display", size=100, leading=120, color="ink", align="left")
    em = em.model_copy(update={"font": measured})
    wide = {text: measure(text, em).width / 100 for text in {*words, " "}}
    size, lines = most, 1
    while True:
        lines, run = 1, 0.0
        for word in words:
            need = wide[word] * size
            if run and run + wide[" "] * size + need > w * 0.985:
                lines, run = lines + 1, need
            else:
                run += need + (wide[" "] * size if run else 0)
        longest = max(wide[word] for word in words) * size
        if (longest <= w * 0.985 and lines * size * lead <= h - size * 0.1) or size <= 9:
            return size, lines
        size *= 0.97


class Board:
    """The surface of one sheet. Everything lands in items, styles and stories, which the
    document engine sets."""

    def __init__(self, sheet, brand, style, width, height, bleed, faces, title_font):
        self.s, self.brand = sheet, brand
        self.width, self.height, self.bleed = width, height, bleed
        self.faces, self.title_font = faces, title_font
        self.tones = palette(brand.ground, style)
        self.colors = {}
        self.items, self.styles, self.stories = [], {}, {}
        named = getattr(sheet, "drawing", "auto")
        self.drawing = choose(sheet.title) if named == "auto" else named

    def color(self, name):
        """A name such as night-glow is a color of a drawing. Others belong to the imprint."""
        mood, _, tone = name.partition("-")
        if tone:
            self.colors[name] = self.tones[mood][tone]
        return name

    def shape(self, x, y, w, h, fill=None, stroke=None, kind="rect", weight=1.0, **rest):
        self.items.append(
            dict(
                id=f"art{len(self.items)}",
                kind=kind,
                x=x,
                y=y,
                w=w,
                h=h,
                fill=fill and self.color(fill),
                stroke=stroke and self.color(stroke),
                weight=weight,
                **rest,
            )
        )

    def outline(self, points, stroke, weight):
        xs, ys = zip(*points)
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        place = [
            [round(min(1, max(0, (u - x) / w)), 5), round(min(1, max(0, (v - y) / h)), 5)]
            for u, v in points
        ]
        self.shape(x, y, w, h, None, stroke, "path", weight, points=place, closed=True)

    def picture(self, panel, mood="night", shape="rect", fill=True, focus=None):
        """The artwork of the sheet, or a drawing for its title."""
        x, y, w, h = panel
        if self.s.art:
            left, top = max(0, x), max(0, y)
            right, bottom = min(self.width, x + w), min(self.height, y + h)
            box = dict(x=left, y=top, w=right - left, h=bottom - top)
            self.items.append(dict(id="image", kind="image", src=self.s.art, alt=self.s.alt, **box))
            return
        light = mood != "night"
        back = "back" if fill else None
        for item in draw(self.drawing, self.s.title, panel, light, shape, back, focus):
            tone = item.pop("fill")
            x, y, w, h = (item.pop(k) for k in ("x", "y", "w", "h"))
            self.shape(x, y, w, h, f"{mood}-{tone}", **item)

    def copy(self, role, text, box, size, face="roman", color="ink", align="left", lead=1.32):
        x, y, w, h = box
        self.styles[role] = dict(
            font=self.faces.get(face, face),
            color=self.color(color),
            size=size,
            leading=size * lead,
            align=align,
        )
        self.stories[role] = dict(paragraphs=[dict(style=role, text=" ".join(text.split()))])
        self.items.append(dict(id="area-" + role, kind="frame", story=role, x=x, y=y, w=w, h=h))

    def title(self, box, most, color="heading", align="center", place="middle", lead=1.13):
        """The title as large as its box allows, without a broken word."""
        font, measured = self.title_font
        x, y, w, h = box
        size, lines = fitted(self.s.title, measured, w, h, most, lead)
        # The frame closes around the lines, so that they can sit in the middle or at the foot.
        tall = min(h, (lines + 0.12) * size * lead)
        top = y + (h - tall) * dict(top=0, middle=0.5, bottom=1)[place]
        self.copy(
            "title", self.s.title, (x, top, w, tall), round(size, 3), font, color, align, lead
        )
        return top, top + tall


def rule(b, x, y, w, color, weight=1.25):
    b.shape(x, y, w, weight, color)


def front(b, kind, x, w, h, left, right):
    """A front cover from x, w wide. left and right are the edges that its color runs to."""
    top, foot = -b.bleed, h + b.bleed
    unit = min(w, h * 0.66)
    credit = max(11.0, unit * 0.031)
    if kind in POSTERS:
        dark = kind == "poster-dark"
        # Under a light sky the foot of a picture may be dark.
        light, bold = ("ink", "rule") if kind == "poster-light" else ("night-light", "night-glow")
        b.picture((left, top, right - left, foot - top))
        b.title(
            (x + w * 0.085, h * 0.07, w * 0.83, h * 0.245),
            unit * 0.15,
            "night-light" if dark else "heading",
        )
        rule(b, x + w * 0.44, h * 0.9, w * 0.12, bold)
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.1, h * 0.915, w * 0.8, h * 0.055),
            credit * 1.1,
            "semibold",
            light,
            "center",
        )
    elif kind == "framed":
        m = unit * 0.056
        b.shape(x + m, m, w - 2 * m, h - 2 * m, stroke="rule", weight=1.5)
        b.shape(x + m + 5, m + 5, w - 2 * m - 10, h - 2 * m - 10, stroke="rule", weight=0.5)
        b.title((x + w * 0.12, h * 0.1, w * 0.76, h * 0.27), unit * 0.12)
        panel = (x + w * 0.15, h * 0.405, w * 0.7, h * 0.4)
        b.picture(panel)
        b.shape(*grown(panel, 5), stroke="rule", weight=0.75)
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.12, h * 0.85, w * 0.76, h * 0.07),
            credit,
            "semibold",
            "ink",
            "center",
        )
    elif kind == "full":
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.1, h * 0.065, w * 0.8, h * 0.05),
            credit,
            "semibold",
            "night-light",
            "center",
        )
        rule(b, x + w * 0.44, h * 0.122, w * 0.12, "night-glow")
        b.title((x + w * 0.08, h * 0.14, w * 0.84, h * 0.27), unit * 0.145, "night-light")
        focus = (x, h * 0.44, w, h * 0.56)
        # Artwork has a panel of its own. A drawing shares the color of the whole cover.
        panel = focus if b.s.art else (left, top, right - left, foot - top)
        b.picture(panel, fill=False, focus=focus)
    elif kind == "band":
        deep = h * 0.565
        b.picture((left, top, right - left, deep - top), focus=(x, h * 0.03, w, deep - h * 0.03))
        b.shape(left, deep, right - left, h * 0.009, "rule")
        b.title(
            (x + w * 0.095, h * 0.615, w * 0.81, h * 0.235), unit * 0.135, align="left", place="top"
        )
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.095, h * 0.885, w * 0.81, h * 0.06),
            credit,
            "semibold",
            "ink",
        )
        rule(b, x + w * 0.095, h * 0.868, w * 0.14, "rule")
    elif kind == "arch":
        panel = (x + w * 0.17, h * 0.085, w * 0.66, h * 0.525)
        shape = "rect" if b.s.art else "arch"
        b.picture(panel, shape=shape)
        b.outline(window(shape, *grown(panel, 6)), "rule", 1.5)
        b.outline(window(shape, *grown(panel, 10)), "rule", 0.5)
        b.title((x + w * 0.1, h * 0.645, w * 0.8, h * 0.215), unit * 0.125)
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.1, h * 0.89, w * 0.8, h * 0.055),
            credit,
            "semibold",
            "ink",
            "center",
        )
    elif kind == "medallion":
        b.title((x + w * 0.1, h * 0.085, w * 0.8, h * 0.27), unit * 0.13, "night-light")
        r = min(w * 0.36, h * 0.245)
        panel = (x + w / 2 - r, h * 0.62 - r, 2 * r, 2 * r)
        shape = "rect" if b.s.art else "round"
        b.picture(panel, "day", shape)
        kinds = "rect" if b.s.art else "ellipse"
        b.shape(*grown(panel, 7), stroke="night-glow", kind=kinds, weight=2)
        b.shape(*grown(panel, 12), stroke="night-glow", kind=kinds, weight=0.5)
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.1, h * 0.9, w * 0.8, h * 0.055),
            credit,
            "semibold",
            "night-light",
            "center",
        )
    else:
        # The picture fills the cover and a label carries the words. Artwork stands under it.
        label = (x + w * 0.11, h * 0.075, w * 0.78, h * 0.32)
        focus = (x, h * 0.42, w, h * 0.58)
        if b.s.art:
            b.shape(left, top, right - left, foot - top, "warm-back")
            b.picture(focus)
        else:
            b.picture((left, top, right - left, foot - top), "warm", focus=focus)
        b.shape(*label, "ground")
        b.shape(*grown(label, -5), stroke="heading", weight=1.5)
        b.shape(*grown(label, -9), stroke="rule", weight=0.5)
        x, y, w, h = label
        b.title((x + w * 0.09, y + h * 0.1, w * 0.82, h * 0.6), unit * 0.115)
        rule(b, x + w * 0.42, y + h * 0.735, w * 0.16, "rule")
        b.copy(
            "credit",
            b.s.credit,
            (x + w * 0.08, y + h * 0.785, w * 0.84, h * 0.16),
            credit,
            "semibold",
            "ink",
            "center",
        )


def grown(panel, by):
    x, y, w, h = panel
    return x - by, y - by, w + 2 * by, h + 2 * by


def announcement(b, key, w, h):
    """The three pictures for a campaign. Their sizes are in pixels."""
    inset = w * 0.075
    small, call = w * 0.024, w * 0.034
    if key == "kickstarter":
        b.shape(0, 0, w, h, "night-back")
        b.picture(
            (w * 0.5, 0, w * 0.5, h), fill=False, focus=(w * 0.55, h * 0.06, w * 0.45, h * 0.88)
        )
        b.shape(w * 0.5, 0, 6, h, "night-glow")
        rule(b, inset, h * 0.09, w * 0.06, "night-glow", 4)
        b.copy(
            "credit",
            b.s.credit,
            (inset, h * 0.13, w * 0.4, h * 0.1),
            small,
            "semibold",
            "night-light",
        )
        b.title(
            (inset, h * 0.25, w * 0.4, h * 0.48), w * 0.068, "night-light", "left", "middle", 1.1
        )
        b.copy(
            "callout",
            b.s.callout,
            (inset, h * 0.8, w * 0.4, h * 0.13),
            call * 0.8,
            "semibold",
            "night-glow"
            if contrast(b.tones["night"]["glow"], b.tones["night"]["back"]) >= 3
            else "night-light",
        )
    elif key == "launch":
        b.shape(0, 0, w, h, "ground")
        b.picture((0, 0, w, h * 0.56), focus=(w * 0.1, h * 0.03, w * 0.8, h * 0.5))
        b.shape(0, h * 0.56, w, 8, "rule")
        b.title((inset, h * 0.595, w - 2 * inset, h * 0.2), w * 0.085, lead=1.1)
        b.copy(
            "credit",
            b.s.credit,
            (inset, h * 0.81, w - 2 * inset, h * 0.05),
            small,
            "semibold",
            "ink",
            "center",
        )
        b.copy(
            "callout",
            b.s.callout,
            (inset, h * 0.875, w - 2 * inset, h * 0.09),
            call,
            "semibold",
            "heading",
            "center",
        )
    else:
        b.shape(0, 0, w, h, "warm-back")
        b.copy(
            "credit",
            b.s.credit,
            (inset, h * 0.055, w - 2 * inset, h * 0.045),
            small,
            "semibold",
            "ink",
            "center",
        )
        b.title((inset, h * 0.105, w - 2 * inset, h * 0.2), w * 0.09, lead=1.1)
        r = w * 0.31
        panel = (w / 2 - r, h * 0.56 - r, 2 * r, 2 * r)
        shape = "rect" if b.s.art else "round"
        b.picture(panel, "night", shape)
        b.shape(
            *grown(panel, 14), stroke="warm-glow", kind="rect" if b.s.art else "ellipse", weight=4
        )
        b.shape(0, h * 0.84, w, h * 0.16, "night-back")
        b.copy(
            "callout",
            b.s.callout,
            (inset, h * 0.885, w - 2 * inset, h * 0.09),
            call,
            "semibold",
            "night-light",
            "center",
        )


def handout(b, key, w, h):
    x = w * 0.092
    across = w - 2 * x
    if key == "player":
        b.shape(x * 0.5, x * 0.5, w - x, h - x, stroke="rule")
        b.shape(x * 0.5 + 4, x * 0.5 + 4, w - x - 8, h - x - 8, stroke="rule", weight=0.4)
        b.title((x, h * 0.085, across, h * 0.14), 25, place="middle")
        rule(b, x + across * 0.4, h * 0.24, across * 0.2, "rule")
        b.copy("body", b.s.body, (x, h * 0.275, across, h * 0.345), 12)
        side = min(w * 0.24, h * 0.13)
        panel = (w / 2 - side / 2, h * 0.7 - side / 2, side, side)
        b.picture(panel, shape="rect" if b.s.art else "round")
        lines = h * 0.79
    elif key == "record":
        b.shape(x, h * 0.075, across, h * 0.165, "heading")
        b.title((x + 14, h * 0.085, across - 28, h * 0.145), 24, "night-light", "left")
        b.copy("body", b.s.body, (x, h * 0.275, across * 0.56, h * 0.305), 10.5)
        panel = (x + across * 0.62, h * 0.275, across * 0.38, h * 0.265)
        b.picture(panel, "warm")
        b.shape(*grown(panel, 4), stroke="rule", weight=0.75)
        lines = h * 0.61
    else:
        b.shape(x, h * 0.07, across, 4, "heading")
        b.title((x, h * 0.09, across, h * 0.14), 25, "heading", "left", "top")
        b.copy("body", b.s.body, (x, h * 0.26, across * 0.58, h * 0.51), 11)
        panel = (x + across * 0.65, h * 0.265, across * 0.35, h * 0.24)
        b.picture(panel)
        for i in range(4):
            b.shape(x + across * 0.65, h * (0.56 + 0.06 * i), across * 0.35, 0.6, "rule")
        lines = h * 0.8
    while lines < h * 0.88:
        b.shape(x, lines, across, 0.55, "rule")
        lines += 21
    b.copy("credit", b.s.credit, (x, h * 0.91, across, h * 0.045), 9, "semibold", "heading")
