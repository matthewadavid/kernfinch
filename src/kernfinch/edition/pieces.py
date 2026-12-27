"""Print pieces from a short Markdown text: a magazine, a newsletter, a flyer, a poster, a
handout, a brochure, a menu or a postcard, in any of the styles."""

import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

from ..model import digest, require
from ..output import proof
from .brands import DEFAULT, load
from .coverart import prepare
from .drawings import FORMS
from .pieceflow import Block, Column, Pages, articles, read, said
from .portable import GONE, front_matter
from .sheets import MM

LETTER = (215.9, 279.4)
# The usual size of each kind, in mm, and what it is.
KINDS = {
    "magazine": (LETTER, "A cover, contents, articles with their pictures and a back cover"),
    "newsletter": (LETTER, "A masthead, a lead story, news in columns and boxes"),
    "flyer": ((139.7, 215.9), "One side with a picture, the facts and what to do"),
    "poster": ((279.4, 431.8), "One picture, a large title, the date and the place"),
    "handout": (LETTER, "Notes, steps, tables and lines to write on"),
    "brochure": ((279.4, 215.9), "A sheet with two sides that folds into three"),
    "menu": ((177.8, 279.4), "Dishes and prices under their headings"),
    "postcard": ((152.4, 101.6), "A picture side, and a side for the message and address"),
}
STARTERS = Path(__file__).with_name("starters")
FOLD = 1.6  # Millimetres that the panel which folds in is narrower.


def starter(kind):
    """A text to fill in for a kind of piece."""
    require(kind in KINDS, "kind", "No such print piece", kind=kind, kinds=list(KINDS))
    return (STARTERS / f"{kind}.md").read_text(encoding="utf-8")


class Job:
    """What the layouts need: the pages, the fields at the top of the text and its blocks."""

    def __init__(self, pages, fields, blocks):
        self.p, self.fields = pages, fields
        self.before, self.articles = articles(blocks)
        self.unit = min(pages.width, pages.height * 0.7)
        self.folds = []

    def get(self, name, other=""):
        return self.fields.get(name) or other

    @property
    def everything(self):
        """All blocks in their order, for a piece that has no articles."""
        out = list(self.before)
        for a in self.articles:
            out.append(Block("head", a.title))
            out += [b for b in (a.picture, a.deck) if b]
            out += [Block("text", a.byline)] if a.byline else []
            out += a.blocks
        return out

    def facts(self):
        """When, where and how much."""
        names = "date", "time", "place", "address", "price"
        return [self.fields[n] for n in names if self.fields.get(n)]

    def contact(self):
        return [self.fields[n] for n in ("phone", "email", "web") if self.fields.get(n)]


def poster_picture(p, src, alt, page, tag):
    """The picture of a whole page with a shade under its words. Gives the colors for them."""
    if not src:
        # A drawing has no quiet part, so the words stand above and below it.
        high, low = p.height * 0.32, p.height * 0.12
        p.panel(0, 0, p.width, p.height, "night-back")
        p.picture("", alt, 0, high, p.width, p.height - high - low, page)
        return "night-light", "night-light", "night-glow"
    path = (p.source / src).resolve()
    size = p.width / MM, p.height / MM
    data, look, ppi = prepare(path, p.brand, size, p.bleed / MM)
    if ppi < 150:
        p.notes.append(f"{src} has {ppi} dots per inch. A printer needs about 300.")
    (p.folder / "art").mkdir(exist_ok=True)
    name = f"art/{tag}.jpg"
    (p.folder / name).write_bytes(data)
    box = dict(zip("xywh", p.edge(0, 0, p.width, p.height)))
    p.put(dict(kind="image", src=name, alt=alt or p.title, **box), page)
    dark = look == "poster-dark"
    low = "ink" if look == "poster-light" else "night-light"
    return "night-light" if dark else "heading", low, "rule" if low == "ink" else "night-glow"


def columns(page, x, y, w, h, count, gap):
    wide = (w - gap * (count - 1)) / count
    return [Column(page, x + n * (wide + gap), y, wide, h) for n in range(count)]


def fields_of(p, w):
    """The number of columns in a width, for a text that is easy to read."""
    return max(1, round(w / 168))


# Kinds with one or two sides


def flyer(j):
    p, w, h = j.p, j.p.width, j.p.height
    p.page()
    m, s = w * 0.08, j.unit * 0.0262
    facts, call = j.facts(), j.get("call")
    # From the foot up: the call, the facts, and between them and the title the text.
    low = h
    if call or j.contact():
        deep = s * (5.4 if call and j.contact() else 3.6)
        low -= deep
        p.panel(0, low, w, deep, "night-back")
        y = low + s * 0.9
        if call:
            y = p.large(call, (m, y, w - 2 * m, s * 2.2), s * 1.75, "night-light", "center")[1]
        if j.contact():
            p.label(
                " · ".join(j.contact()),
                m,
                y + s * 0.35,
                w - 2 * m,
                s * 0.78,
                "night-glow",
                "center",
                0.4,
            )
    if facts:
        wide = (w - 2 * m) / len(facts)
        style = [p.styled("b", s * 1.1, s * 1.42, "heading", "center") for _ in facts]
        lines = max(p.lines(Block("text", f), k, wide - s) for f, k in zip(facts, style))
        deep = lines * s * 1.42 + s * 1.6
        low -= deep
        p.panel(0, low, w, deep, "paper")
        for n, f in enumerate(facts):
            p.say(
                f,
                m + n * wide + s / 2,
                low + s * 0.8,
                wide - s,
                "b",
                s * 1.1,
                1.42 / 1.1,
                "heading",
                "center",
            )
            if n:
                p.shape(m + n * wide, low + s * 0.8, 0.75, deep - s * 1.6, "rule")
    text = j.everything
    base = dict(size=s, box="paper", page=h, lead=1.42)
    count = 2 if len(text) > 3 and w > 330 else 1
    if count == 1 and {b.kind for b in text} <= {"text"}:
        base["align"] = "center"
    places, rest, foot = p.balance(text, columns(0, m, 0, w - 2 * m, h * 0.4, count, s * 1.8), base)
    require(not rest, "overset", "A flyer has room for less text. Make it shorter")
    # The title has a place of its own under the picture.
    title = j.get("title")
    room = h * 0.15
    top = low - s * 1.3 - foot - s * 1.0
    tag = j.get("tagline")
    if tag:
        look = p.styled("b", s * 1.22, s * 1.7, "accent", "center")
        top -= p.lines(Block("text", tag), look, w - 2 * m) * s * 1.7 + s * 0.4
    start = top - room
    require(start > h * 0.25, "overset", "A flyer has room for less text. Make it shorter")
    p.picture(j.get("picture"), j.get("picture-alt"), 0, 0, w, start - s * 0.6)
    p.shape(-p.bleed, start - s * 0.6, w + 2 * p.bleed, s * 0.3, "rule")
    _, y = p.large(title, (m, start, w - 2 * m, room), j.unit * 0.15, "heading", "center", "middle")
    y = top
    if tag:
        y = p.say(tag, m, y + s * 0.2, w - 2 * m, "b", s * 1.22, 1.7 / 1.22, "accent", "center")
    y += s * 1.0 if not tag else s * 0.9
    moved = [(b, Column(0, c.x, c.y + y, c.w, c.h), at + y, a, n) for b, c, at, a, n in places]
    p.set(moved, base)


def poster(j):
    p, w, h = j.p, j.p.width, j.p.height
    p.page(None)
    m, u = w * 0.08, j.unit
    head, _, _ = poster_picture(p, j.get("picture"), j.get("picture-alt"), 0, "poster")
    if j.get("presents"):
        p.label(j.get("presents"), m, h * 0.035, w - 2 * m, u * 0.02, head, "center", 2)
    y = p.large(j.get("title"), (m, h * 0.062, w - 2 * m, h * 0.205), u * 0.2, head, "center")[1]
    if j.get("tagline"):
        p.say(j.get("tagline"), m, y + u * 0.012, w - 2 * m, "b", u * 0.029, 1.3, head, "center")
    facts, small = j.facts(), [*(b.text for b in j.before if b.text), *j.contact()]
    s = u * 0.034
    # The date is large and the rest stands beside it.
    half = (w - 2 * m) * (0.4 if len(facts) > 1 else 1)
    beside = [(v, "r" if n else "b", 0.76 if n else 0.95) for n, v in enumerate(facts[1:])]
    tall = [
        p.lines(Block("text", v), p.styled(k, s * z, s * z * 1.35, "night-light"), w - 2 * m - half)
        * round(s * z * 1.35, 3)
        for v, k, z in beside
    ]
    row = max(s * 2.6, sum(tall)) if facts else 0
    deep = (
        s * 1.6
        + row
        + s * 0.5 * bool(facts)
        + s * 1.2 * bool(small)
        + s * 1.9 * bool(j.get("call"))
    )
    y = h - deep
    p.panel(0, y, w, deep, "night-back")
    p.shape(-p.bleed, y, w + 2 * p.bleed, s * 0.16, "night-glow")
    y += s * 0.9
    if facts:
        align = "left" if beside else "center"
        p.large(facts[0], (m, y, half - s, row), s * 2.2, "night-glow", align, "middle")
        at = y + (row - sum(tall)) / 2
        for v, k, z in beside:
            at = p.say(v, m + half, at, w - 2 * m - half, k, s * z, 1.35, "night-light")
        y += row + s * 0.5
    if j.get("call"):
        p.large(j.get("call"), (m, y, w - 2 * m, s * 1.6), s * 1.25, "night-light", "center")
        y += s * 1.9
    if small:
        p.label(" · ".join(small), m, y, w - 2 * m, s * 0.5, "night-light", "center", 0.6)


def postcard(j):
    p, w, h = j.p, j.p.width, j.p.height
    p.page(None)
    m, s = w * 0.06, max(8.5, j.unit * 0.034)
    head, low, _ = poster_picture(p, j.get("picture"), j.get("picture-alt"), 0, "front")
    p.large(j.get("title"), (m, h * 0.06, w - 2 * m, h * 0.25), h * 0.17, head, "center")
    if j.get("tagline"):
        p.label(j.get("tagline"), m, h * 0.915, w - 2 * m, s * 0.92, low, "center")
    p.page()
    half = w * 0.52
    base = dict(size=s, box="paper", page=h)
    foot = h - m - s * 1.5
    room = [Column(1, m, m, half - 2 * m, foot - m - s)]
    base = p.largest(j.everything, room, base, s * 1.3)
    places, rest, _ = p.fill(j.everything, room, base)
    require(not rest, "overset", "A postcard has room for less text. Make it shorter")
    p.set(places, base)
    if j.contact():
        p.label(" · ".join(j.contact()), m, foot, half - 2 * m, s * 0.8, "accent", tracking=0.2)
    p.shape(half, m, 0.75, h - 2 * m, "rule")
    p.shape(w - m - 58, m, 58, 68, stroke="rule", weight=0.75)
    p.label("Stamp", w - m - 58, m + 29, 58, 6.5, "accent", "center")
    for n in range(4):
        p.shape(half + m, h * (0.55 + n * 0.105), w - half - 2 * m, 0.6, "rule")


def menu(j):
    p, w, h = j.p, j.p.width, j.p.height
    page = p.page()
    m, s = w * 0.1, max(9, j.unit * 0.0205)
    p.shape(m * 0.42, m * 0.42, w - m * 0.84, h - m * 0.84, stroke="rule", weight=1.5)
    p.shape(
        m * 0.42 + 4, m * 0.42 + 4, w - m * 0.84 - 8, h - m * 0.84 - 8, stroke="rule", weight=0.5
    )
    y = m * 0.95
    if j.get("picture"):
        deep = h * 0.2
        p.picture(j.get("picture"), j.get("picture-alt"), m, y, w - 2 * m, deep)
        y += deep + s * 1.4
    y = p.large(j.get("title"), (m, y, w - 2 * m, h * 0.1), j.unit * 0.12, "heading", "center")[1]
    if j.get("tagline"):
        y = p.say(j.get("tagline"), m, y + s * 0.3, w - 2 * m, "i", s * 1.15, 1.4, "ink", "center")
    p.shape(w * 0.44, y + s * 0.8, w * 0.12, 1.25, "rule")
    y += s * 2.2
    foot = h - m * 1.15 - s * (1.6 if j.contact() or j.get("note") else 0)
    if j.get("note"):
        p.say(j.get("note"), m, foot - s * 0.2, w - 2 * m, "i", s * 0.85, 1.3, "ink", "center")
    if j.contact():
        p.label(
            " · ".join(j.contact()),
            m,
            foot + s * 1.0,
            w - 2 * m,
            s * 0.78,
            "accent",
            "center",
            0.4,
        )
    base = dict(size=s, box="paper", page=h)
    # A small page has one column, or two when that is the way to fit, and then smaller type.
    tries = [(n, s * z) for z in (1, 0.92, 0.85) for n in ((2,) if w - 2 * m > 350 else (1, 2))]
    for count, size in tries:
        if size < 7.6:
            continue
        base["size"] = round(size, 2)
        room = columns(page, m, y, w - 2 * m, foot - y - s, count, size * 2.6)
        places, rest, _ = p.balance(j.everything, room, base)
        if not rest:
            break
    require(not rest, "overset", "The menu has more than fits on the page. Take a larger --size")
    p.set(places, base)
    if count == 2:
        p.shape(w / 2, y, 0.5, max(at for _, _, at, *_ in places) - y + s * 2, "rule")


# Kinds with columns


def footer(j, page, left, right, m, s=7.6):
    p = j.p
    y = p.height - m * 0.62
    p.label(left, m, y, (p.width - 2 * m) * 0.75, s, "accent", tracking=0.4, page=page)
    p.label(right, p.width - m - 60, y, 60, s, "accent", "right", 0.4, page)


def handout(j):
    p, w, h = j.p, j.p.width, j.p.height
    m, s = w * 0.082, 10.0
    page = p.page()
    deep = h * 0.145
    p.panel(0, 0, w, deep, "night-back")
    p.shape(-p.bleed, deep, w + 2 * p.bleed, 4, "rule")
    title = w - 2 * m
    if j.get("picture"):
        wide = w * 0.3
        p.picture(j.get("picture"), j.get("picture-alt"), w - wide, 0, wide, deep)
        title -= wide - m * 0.4
    if j.get("subject"):
        p.label(j.get("subject"), m, deep * 0.16, title, 8.5, "night-glow", tracking=1.2)
    tag = j.get("tagline")
    end = deep * (0.72 if tag else 0.9)
    y = p.large(j.get("title"), (m, deep * 0.27, title, end - deep * 0.27), 38, "night-light")[1]
    if tag:
        p.say(tag, m, y + 2, title, "i", 11, 1.3, "night-light")
    y = deep + s * 2.4
    if j.get("name-line", "no").lower() in ("yes", "true"):
        for x, words, wide in ((m, "Name", w * 0.44), (w * 0.62, "Date", w * 0.38 - m)):
            p.label(words, x, y, 40, 7.6)
            p.shape(x + 34, y + 9, wide - 34, 0.6, "rule")
        y += s * 2.6
    count = int(j.get("columns") or min(2, fields_of(p, w - 2 * m)))
    base = dict(size=s, box="paper", page=h - 2 * m)
    rest = j.everything
    credit = " · ".join([v for v in (j.get("credit"), *j.contact()) if v]) or j.get("title")
    while rest:
        room = columns(page, m, y, w - 2 * m, h - m * 1.05 - y, count, s * 2.2)
        places, left, _ = p.balance(rest, room, base)
        p.set(places, base)
        footer(j, page, credit, str(page + 1), m)
        rest = left
        if rest:
            page, y = p.page(), m


def newsletter(j):
    p, w, h = j.p, j.p.width, j.p.height
    m, s, gap = w * 0.066, 9.3, 16.0
    base = dict(size=s, box="paper", page=h - 2 * m)
    require(j.articles, "markdown", "A newsletter needs a story. Start one with # and its title")
    page = p.page()
    # The masthead
    deep = h * 0.128
    p.panel(0, 0, w, deep, "night-back")
    issue = " · ".join(v for v in (j.get("issue"), j.get("date")) if v)
    p.large(
        j.get("title"), (m, deep * 0.2, w - 2 * m, deep * 0.72), 66, "night-light", place="middle"
    )
    p.panel(0, deep, w, 20, "paper")
    under = p.strong("paper", "heading", "ink")
    p.label(j.get("tagline"), m, deep + 5, (w - 2 * m) * 0.6, 8, under) if j.get(
        "tagline"
    ) else None
    if issue:
        p.label(issue, w * 0.65, deep + 5, w * 0.35 - m, 8, under, "right")
    y = deep + 20 + 18
    foot = h - m * 1.05
    # On the first page the lead story has two columns, and the rail beside it the rest.
    lead, others = j.articles[0], j.articles[1:]
    rail = list(j.before)
    if others and j.get("contents", "yes").lower() not in ("no", "false"):
        inside = Block("box", "In this issue")
        inside.inside = [Block("item", a.title, mark="•") for a in others]
        rail.insert(0, inside)
    three = columns(page, m, y, w - 2 * m, foot - y, 3, gap)
    wide = w - 2 * m if not rail else 2 * three[0].w + gap
    if rail:
        places, left, _ = p.fill(rail, [three[2]], base)
        require(not left, "overset", "The text before the first story is longer than its column")
        p.set(places, base)
    top = heading_of(j, lead, page, m, y, wide, 34, h * 0.24)
    parts = columns(page, m, top, wide, foot - top, 2 if rail else 3, gap)
    places, left, _ = p.balance(lead.blocks, parts, base)
    p.set(places, base)
    footer(j, page, j.get("title"), str(page + 1), m)
    page, y = None, foot
    for a in [None, *others] if left else others:
        blocks = left if a is None else a.blocks
        # A story starts where its title, its picture and some lines have room.
        need = 40 if a is None else 90 + (h * 0.21 if a.picture else 0)
        if page is None or y + need > foot:
            page = p.page()
            footer(j, page, j.get("title"), str(page + 1), m)
            y = m
        elif a:
            p.shape(m, y, w - 2 * m, 1, "rule", page=page)
            y += 14
        if a:
            y = heading_of(j, a, page, m, y, w - 2 * m, 25, h * 0.21)
        while blocks:
            room = columns(page, m, y, w - 2 * m, foot - y, 3, gap)
            places, blocks, end = p.balance(blocks, room, base)
            require(places or y > m + 1, "overset", "This part is higher than a page")
            p.set(places, base)
            y = end + 18
            if blocks:
                page, y = p.page(), m
                footer(j, page, j.get("title"), str(page + 1), m)
    if len(p.pages) % 2:
        p.notes.append(f"The newsletter has {len(p.pages)} pages, so one side stays empty.")


def heading_of(j, a, page, x, y, w, size, tall):
    """The picture, title, lead-in and writer of a story. Gives where its text starts."""
    p = j.p
    if a.picture:
        p.picture(a.picture.src, a.picture.text, x, y, w, tall, page, focus=a.picture.mark)
        y += tall + 10
    y = p.large(a.title, (x, y, w, size * 2.4), size, "heading", page=page)[1] + 3
    if a.deck:
        y = p.say(a.deck.text, x, y, w, "i", 11.5, 1.32, "ink", page=page) + 3
    if a.byline:
        y = p.label(a.byline, x, y + 1, w, 7.6, "accent", page=page) + 2
    return y + 7


def magazine(j):
    p, w, h = j.p, j.p.width, j.p.height
    m, s, gap = w * 0.078, 9.5, 17.0
    base = dict(size=s, box="paper", page=h - 2 * m, justify=True, lead=1.42)
    require(j.articles, "markdown", "A magazine needs an article. Start one with # and its title")
    # The cover: the name, the issue and what is inside
    p.page(None)
    lead = j.articles[0]
    head, low, glow = poster_picture(p, j.get("picture"), j.get("picture-alt"), 0, "cover")
    issue = " · ".join(v for v in (j.get("issue"), j.get("date"), j.get("price")) if v)
    if issue:
        p.label(issue, m, h * 0.026, w - 2 * m, 9, head, "center", 1.4)
    p.large(j.get("title"), (m * 0.7, h * 0.045, w - 1.4 * m, h * 0.18), w * 0.3, head, "center")
    band = h * 0.2
    p.panel(0, h - band, w, band, "night-back")
    p.shape(-p.bleed, h - band, w + 2 * p.bleed, 4, "night-glow")
    half = (w - 2 * m - gap) * 0.55
    y = h - band + 20
    y = p.large(lead.title, (m, y, half, band * 0.5), 32, "night-light")[1] + 4
    if lead.deck:
        p.say(lead.deck.text, m, y, half, "r", 11, 1.32, "night-light")
    y = h - band + 22
    for a in j.articles[1:5]:
        p.shape(m + half + gap, y + 3, 3, 13, "night-glow")
        y = p.say(
            a.title,
            m + half + gap + 11,
            y,
            w - 2 * m - half - gap - 11,
            "b",
            12,
            1.3,
            "night-light",
        )
        y += 7
    # The contents come after the articles are set, when their pages are known.
    contents = p.page()
    starts = []
    for n, a in enumerate(j.articles):
        across, down = p.file(a.picture.src)[1] if a.picture else (1, 0)
        tall = down > across
        if tall:
            # A picture that is higher than wide fills a page, with the title on it.
            page = p.page(None)
            top, *_ = poster_picture(p, a.picture.src, a.picture.text, page, f"opener-{n + 1}")
            y = p.large(a.title, (m, h * 0.065, w - 2 * m, h * 0.17), 62, top, "center", page=page)[
                1
            ]
            if a.deck:
                p.say(a.deck.text, w * 0.17, y + 8, w * 0.66, "i", 13.5, 1.35, top, "center")
            starts.append(page)
            page, y = p.page(), m
            if a.byline:
                y = p.label(a.byline, m, y, w - 2 * m, 8.5) + 12
        else:
            page = p.page()
            starts.append(page)
            y = m
            if a.picture:
                p.picture(
                    a.picture.src, a.picture.text, 0, 0, w, h * 0.36, page, focus=a.picture.mark
                )
                y = h * 0.36 + 22
            y = p.large(a.title, (m, y, w - 2 * m, 104), 46, "heading")[1] + 5
            if a.deck:
                y = p.say(a.deck.text, m, y, (w - 2 * m) * 0.8, "i", 13, 1.35, "ink") + 5
            if a.byline:
                y = p.label(a.byline, m, y + 2, w - 2 * m, 8) + 2
            y += 12
        first = next((b for b in a.blocks if b.kind == "text"), None)
        within = base | dict(initial=first if a.blocks and a.blocks[0] is first else None)
        rest, count = a.blocks, 3 if tall or n % 2 else 2
        while rest:
            room = columns(page, m, y, w - 2 * m, h - m * 1.15 - y, count, gap)
            places, rest, _ = p.balance(rest, room, within)
            p.set(places, within)
            footer(j, page, f"{j.get('title')} · {a.title}", str(page + 1), m)
            if rest:
                page, y = p.page(), m
    contents_page(j, contents, starts, base, m)
    # The back cover
    page = p.page("night-back")
    if j.get("back-picture"):
        p.picture(j.get("back-picture"), j.get("back-alt"), 0, 0, w, h * 0.55, page)
    y = h * (0.66 if j.get("back-picture") else 0.36)
    y = p.large(
        j.get("back", j.get("title")), (m, y, w - 2 * m, h * 0.16), 44, "night-light", "center"
    )[1]
    p.shape(w * 0.44, y + 14, w * 0.12, 1.5, "night-glow")
    y += 30
    if j.get("call"):
        y = p.say(j.get("call"), m, y, w - 2 * m, "r", 13, 1.35, "night-light", "center") + 8
    if j.contact():
        p.label(" · ".join(j.contact()), m, y, w - 2 * m, 9, "night-glow", "center")
    if len(p.pages) % 4:
        p.notes.append(
            f"The magazine has {len(p.pages)} pages. One that is stapled in the fold has 4, 8, 12 "
            "and so on. Add or take out a page of text or a picture."
        )


def contents_page(j, page, starts, base, m):
    p, w, h = j.p, j.p.width, j.p.height
    y = p.large("Contents", (m, m, w - 2 * m, 70), 52, "heading", page=page)[1] + 6
    p.shape(m, y, w - 2 * m, 2, "rule", page=page)
    y += 18
    letter = []
    for b in j.before:
        # The column is a box itself.
        letter += (
            [*([Block("head", b.text)] if b.text else []), *b.inside] if b.kind == "box" else [b]
        )
    wide = (w - 2 * m) * (0.56 if letter else 1)
    top = y
    for a, start in zip(j.articles, starts):
        number = Block("text", str(start + 1))
        p.large(number.text, (m, y, 52, 40), 32, "accent", page=page)
        end = p.large(a.title, (m + 58, y + 2, wide - 58, 48), 19, "heading", page=page)[1] + 2
        if a.deck:
            end = p.say(a.deck.text, m + 58, end, wide - 58, "r", 10, 1.36, "ink", page=page)
        y = max(end, y + 38) + 13
        p.shape(m, y - 7, wide, 0.5, "rule", page=page)
    if letter:
        x = m + wide + 22
        room = Column(page, x + 14, top + 14, w - m - x - 28, h - m * 1.6 - top - 28)
        within = base | dict(inside="paper", justify=False)
        places, rest, foot = p.fill(letter, [room], within)
        require(not rest, "overset", "The text before the first article is longer than its column")
        p.shape(x, top, w - m - x, foot - top + 14, "paper", page=page)
        p.shape(x, top, w - m - x, 2.5, "rule", page=page)
        p.set(places, within)
        y = max(y, foot + 14)
    # A picture closes the page where there is room for one.
    shown = [(a.picture.src, a.picture.text) for a in j.articles if a.picture]
    if j.get("contents-picture"):
        shown = [(j.get("contents-picture"), j.get("contents-alt"))]
    if shown and h - m * 1.15 - y > 110:
        p.picture(*shown[-1], m, y + 12, w - 2 * m, h - m * 1.15 - y - 12, page)
    footer(j, page, j.get("title"), str(page + 1), m)


def brochure(j):
    p, w, h = j.p, j.p.width, j.p.height
    fold = FOLD * MM
    wide = (w + fold) / 3
    flap = wide - fold
    m, s = wide * 0.115, 9.4
    base = dict(size=s, box="paper", page=h - 2 * m)
    # The outside: the flap that folds in, the back and the front
    p.page()
    front = flap + wide
    deep = h * 0.6
    p.panel(front, 0, wide, h, "night-back")
    p.picture(j.get("picture"), j.get("picture-alt"), front, 0, wide, deep)
    p.shape(front, deep, wide + p.bleed, 4, "night-glow")
    y = p.large(j.get("title"), (front + m, deep + 24, wide - 2 * m, h * 0.2), 36, "night-light")[1]
    if j.get("tagline"):
        p.say(j.get("tagline"), front + m, y + 6, wide - 2 * m, "r", 11.5, 1.35, "night-light")
    x = flap + m
    y = h * 0.4
    y = p.large(j.get("title"), (x, y, wide - 2 * m, 46), 21, "heading", "center")[1] + 8
    p.shape(x + (wide - 2 * m) * 0.4, y, (wide - 2 * m) * 0.2, 1.25, "rule")
    y += 12
    if j.get("call"):
        y = p.say(j.get("call"), x, y, wide - 2 * m, "b", 10.5, 1.4, "ink", "center") + 7
    for f in [*j.facts(), *j.contact()]:
        y = p.say(f, x, y, wide - 2 * m, "r", 9.5, 1.45, "ink", "center")
    p.panel(0, 0, flap, h, "paper")
    blocks = []
    for a in j.articles:
        blocks += [Block("head", a.title), *(b for b in (a.picture, a.deck) if b), *a.blocks]
    panels = [(0, wide), (wide, wide), (2 * wide, flap)]
    room = [Column(1, x + m, m * 1.3, v - 2 * m, h - 2.6 * m) for x, v in panels]
    # One size for both sides, as large as the text allows.
    hold = Column(0, m, m * 1.3, flap - 2 * m, h - 2.6 * m)
    base = p.largest(blocks, room, base, 11.6)
    base = p.largest(j.before, [hold], base | dict(size=s), base["size"])
    inner = base | dict(inside="paper", box="night-back")
    places, rest, _ = p.fill(j.before, [hold], inner)
    require(not rest, "overset", "The text before the first # is longer than the folded panel")
    p.set(places, inner)
    # The inside: three panels in reading order, the last one as narrow as the flap
    p.page()
    places, rest, _ = p.balance(blocks, room, base)
    require(not rest, "overset", "The brochure has more text than its three inside panels hold")
    p.set(places, base)
    p.panel(0, h - m * 0.6, w, m * 0.6, "night-back")
    j.folds = [
        dict(page=1, at_mm=[round(flap / MM, 2), round(front / MM, 2)]),
        dict(page=2, at_mm=[round(wide / MM, 2), round(2 * wide / MM, 2)]),
    ]


LAYOUTS = dict(
    magazine=magazine,
    newsletter=newsletter,
    flyer=flyer,
    poster=poster,
    handout=handout,
    brochure=brochure,
    menu=menu,
    postcard=postcard,
)


def trimmed(pdf):
    """The pages without their bleed, to read on a screen."""
    book = PdfWriter(clone_from=BytesIO(pdf))
    for page in book.pages:
        box = RectangleObject(page.trimbox)
        for name in ("mediabox", "cropbox", "bleedbox", "artbox"):
            setattr(page, name, box)
    out = BytesIO()
    book.write(out)
    return out.getvalue()


def kind_of(path):
    """The kind that a Markdown file names at its top, if it is a print piece."""
    path = Path(path)
    if path.suffix.lower() not in (".md", ".markdown") or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    kind = front_matter(text, path.name, [])[1].get("kind", "").lower()
    require(not kind or kind in KINDS, "kind", "No such print piece", kind=kind, kinds=list(KINDS))
    return kind or None


def make(path, out, kind=None, style=None, title=None, size=None, picture=None, drawing=None):
    """Build a print piece in a new folder: the pages to read, the pages with bleed for a
    printer, and the layout, which InDesign can have with the command export-idml."""
    path, out = Path(path), Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new folder for --out")
    require(path.is_file(), "input", "No such text", path=str(path))
    require(
        path.suffix.lower() in (".md", ".markdown"), "input", "A print piece is a Markdown file"
    )
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    body, fields = front_matter(text, path.name, [])
    kind = (kind or fields.get("kind", "")).lower()
    require(kind in KINDS, "kind", "No such print piece", kind=kind, kinds=list(KINDS))
    fields = {k: said("text", v).text for k, v in fields.items() if v}
    blocks = read(body.replace(GONE, ""), path.name)
    if title:
        fields["title"] = title
    if not fields.get("title"):
        fields["title"] = path.stem.replace("-", " ").capitalize()
    if picture:
        fields["picture"] = str(Path(picture).resolve())
    if not size and fields.get("size"):
        found = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)(?: ?mm)?", fields["size"])
        require(found, "size", "Give the size as width x height in mm, such as 215.9x279.4")
        size = [float(v) for v in found.groups()]
    size = tuple(size or KINDS[kind][0])
    require(
        all(90 <= v <= 620 for v in size), "size", "A side is from 90 to 620 mm", size=list(size)
    )
    if kind in ("brochure", "postcard"):
        require(size[0] > size[1], "size", f"A {kind} is wider than it is high", size=list(size))
    else:
        require(size[0] <= size[1], "size", f"A {kind} is higher than it is wide", size=list(size))
    drawing = drawing or fields.get("drawing") or "auto"
    require(drawing in ("auto", *FORMS), "drawing", "No such drawing", drawings=list(FORMS))
    brand = load(style or fields.get("style") or DEFAULT)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "piece"
        dest.mkdir()
        wide, high = (v * MM for v in size)
        p = Pages(brand, fields["title"], wide, high, 3 * MM, dest, path.parent, drawing)
        j = Job(p, fields, blocks)
        LAYOUTS[kind](j)
        plan = p.plan
        pdf = proof(plan)[0]
        (dest / "print.pdf").write_bytes(pdf)
        (dest / f"{kind}.pdf").write_bytes(trimmed(pdf))
        (dest / "layout.json").write_text(
            plan.doc.model_dump_json(indent=1), encoding="utf-8", newline="\n"
        )
        pages = len(PdfReader(BytesIO(pdf)).pages)
        dest.rename(out)
    return dict(
        ok=True,
        kind=kind,
        title=fields["title"],
        style=style or fields.get("style") or DEFAULT,
        pages=pages,
        trim_mm=list(size),
        piece=str(out / f"{kind}.pdf"),
        print=str(out / "print.pdf"),
        layout=str(out / "layout.json"),
        **(dict(folds=j.folds) if j.folds else {}),
        sha256=digest(pdf),
        notes=p.notes,
    )
