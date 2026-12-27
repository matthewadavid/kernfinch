"""Page parts draw into the ordinary editable Kernfinch display list."""

from dataclasses import dataclass
from itertools import groupby
from typing import NamedTuple

from ..model import LayoutError, require
from .flow import HEADINGS, is_label
from .incremental import LISTS, MAPS, STATE
from .source import NOTE
from .styles import contrast
from .type import Box, Trim


def rule(b, x, y, w, color, weight=0.6):
    b.rect(x, y, w, weight, color)


def frame(b, x, y, w, h, color, weight=0.6):
    for v in (y, y + h - weight):
        rule(b, x, v, w, color, weight)
    for u in (x, x + w - weight):
        b.rect(u, y, weight, h, color)


def reversed_type(d):
    """A color for type on a block in the heading color, or None if none is easy to read."""
    for color in (d.pale, "#FFFFFF"):
        if contrast(color, d.gilt) >= 4.5:
            return color
    return None


def reach(box):
    """Where the lines in a box start and end."""
    lines = [(op[1], op[1] + op[7]) for op in box.ops if op[0] == "line"]
    return min((x for x, _ in lines), default=0), max((x for _, x in lines), default=0)


def title_size(t, text, width, size, face, base):
    """The size of a chapter title that a layout sets large: no word is cut for it, and a
    title that would take more than three lines gets smaller, down to the size of the style."""
    longest = max((t.width_of(word, 1, face) for word in text.split()), default=0)
    if longest:
        size = min(size, max(width / longest * 0.995, min(base, size)))
    while size * 0.94 > base and len(t.text(text, width, size, size * 1.14, face).ops) > 3:
        size *= 0.94
    return round(size, 3)


def solid(e, b, c, flow):
    """A chapter opening on a block of the heading color: "field" fills the head of the page
    through the bleed, "label" is as wide as the title."""
    t, d, w, a = e.t, e.d, e.w, b.attr
    on = reversed_type(d)
    fill = d.gilt if on else d.pale
    face = "display" if "display" in t.names else "b"
    base = 17.5 if flow else d.title + (3 if e.literary else 0)
    # Only a page that starts with the heading has its head free.
    full = c.opener == "field" and not flow and e.pg.kind == "chapter" and e.pg.y <= d.top + 0.01
    pad = 0 if full else 12
    room = w - 2 * pad
    size = title_size(t, b.text, room, base * (c.scale or 1), face, base) * min(1, e.scale)
    out = Box()
    kicker = Box()
    if a.get("kicker"):
        t.role = "chapter number"
        tag = (str(a["night"]) + "   " if "night" in a else "") + a["kicker"]
        kicker.add(t.small(tag, room, 8.3, c.alignment, on or d.accent if full else d.accent))
        kicker.h += 5
    t.role = "chapter title"
    title = t.text(b.text, room, size, size * 1.14, face, c.alignment, on or d.gilt)
    if full:
        y = c.space
        depth = y + kicker.h + title.h + 17
        out.rect(-e.pg.x - e.b, -e.pg.y - e.b, e.W + 2 * e.b, e.pg.y + e.b + depth, fill)
        out.rect(-e.pg.x - e.b, depth, e.W + 2 * e.b, 2.4, d.rule)
        out.add(kicker, 0, y)
        out.add(title, 0, y + kicker.h)
        out.h = depth + 20
        if a.get("head"):
            out.art(a["head"], w / 2 - 42, out.h - 4, 84, 60)
            out.h += 66
        return out
    if a.get("head"):
        out.art(a["head"], w / 2 - 42, 0, 84, 60)
        out.h = 67
    y = out.h + (0 if flow else c.space)
    out.add(kicker, {"left": 0, "center": pad, "right": 2 * pad}[c.alignment], y)
    y += kicker.h
    left, right = reach(title)
    out.rect(left, y, right - left + 2 * pad, title.h + 11, fill)
    out.add(title, pad, y + 5)
    out.h = y + title.h + 11
    if c.divider == "none":
        rule(out, 0, out.h, w, fill, 1.4)
    out.h += 17
    return out


def minor(e, b, c):
    """A section heading in the layout's own form and the space above and below it, or None
    for the plain form."""
    t, d, w = e.t, e.d, e.w
    kind = c.headings if c else None
    if kind in (None, "caps"):
        return None
    text = e.sub(b.text)
    out = Box()
    if b.kind == "h3":
        if kind in ("rule", "center"):
            align = "center" if kind == "center" else "left"
            return t.text(text, w, 11.4, 14.2, "bi", align), 5, 5
        return t.text(text, w, 11, 14.2, "b", "left", d.accent), 6, 3
    if kind == "display":
        face = "display" if "display" in t.names else "b"
        size = title_size(t, text, w, 15.5, face, 11)
        return t.text(text, w, size, size * 1.16, face, "left", d.gilt), 13, 4
    if kind == "rule":
        out.add(t.small(text, w, 9.1))
        rule(out, 0, out.h + 1.5, Trim(w), d.rule, 0.7)
        out.h += 3
        return out, 11, 6
    if kind == "bar":
        words = t.small(text, w - 12, 9.6)
        out.rect(0, 0.5, Trim(4), words.h, d.accent)
        out.add(words, 12, 0)
        return out, 11, 5
    if kind == "tab":
        words = t.small(text, w - 14, 9.1)
        out.rect(0, 0, Trim(reach(words)[1] + 14), words.h + 6, d.pale)
        out.rect(0, 0, Trim(2.4), words.h + 6, d.gilt)
        out.add(words, 8, 3)
        out.h += 3
        return out, 10, 5
    inset = 20 if w >= 240 else 0  # Room for the lines on both sides.
    words = t.small(text, w - 2 * inset, 9.4, "center")
    out.add(words, inset, 0)
    left, right = reach(out)
    side = min(46, left - 10)
    if side >= 12:
        for x in (left - 10 - side, right + 10):
            rule(out, x, words.h / 2 - 0.3, Trim(side), d.rule, 0.7)
    return out, 11, 6


# The form of a sidebar beside the form that a layout gives to text read aloud.
SIDEBARS = dict.fromkeys(("frame", "corners", "double", "band"), "solid")
SIDEBARS |= dict.fromkeys(("solid", "side"), "band")


def callout(e, b, c):
    """A read-aloud box, a note to the game master or a bargain in the layout's own form, or
    None for the plain form."""
    from .boxes import content, rich

    t, d, w = e.t, e.d, e.w
    kind = c.boxes if c else None
    if kind in (None, "tint"):
        return None
    if b.kind == "sidebar":
        kind = SIDEBARS[kind]  # Never the form of the text that is read aloud.
    aside = b.kind == "dm"  # A note never looks like the text that is read aloud.
    color = d.ink
    if kind == "solid":
        color = reversed_type(d)
        if aside or not color:
            kind, color = "band", d.ink
    line = d.accent if aside else d.gilt
    narrow = bool(e.column_gutter)
    side = {"double": 0 if aside else 10, "side": 13}.get(kind, 14)
    side = min(side, 9) if narrow else side
    left, right = side, 0 if kind == "side" else side
    top = {"side": 2, "double": 9, "band": 14, "solid": 13}.get(kind, 11)
    room = w - left - right
    text = Box()
    if b.kind == "bargain":
        text.add(
            t.small(b.attr.get("title", ""), room, 9, "center", color if kind == "solid" else None)
        )
        for row in b.body:
            label, _, words = row.lstrip("*").partition("**")
            y = text.h + 6
            tint = color if kind == "solid" else None
            text.add(t.small(label.rstrip("."), 84, 7.4, "left", tint), 0, y)
            words = e.styled(words.strip(), "boxes")
            text.add(t.text(words, room - 93, 9.9, 12.7, "r", "left", color), 93, y)
    else:
        if aside and d.dm_label:
            text.add(t.small(d.dm_label, room, 7, "left", d.accent))
            text.h += 3
        if rich(b):
            text.add(content(e, b, room, color, None if kind == "solid" else d.accent))
        for n, row in enumerate(() if rich(b) else b.body):
            text.h += 4 if n else 0
            words = e.styled(row, "boxes")
            size, lead = 10.3 * e.scale, 13.55 * e.scale
            text.add(t.text(words, room, size, lead, "r", "justify", color))
    out = Box()
    h = top + text.h + {"side": 2, "double": 10, "solid": 14}.get(kind, 11)
    if kind == "solid":
        out.rect(0, 0, w, h, d.gilt)
        out.rect(0, 0, 4, h, d.rule)
    elif kind == "band":
        if not aside:
            out.rect(0, 0, w, h, d.pale)
        out.rect(0, 0, w, 5, line)
        rule(out, 0, h - 0.6, w, line)
    elif kind == "side":
        out.rect(0, 0, 3.2, h, line)
    elif kind == "frame":
        frame(out, 0, 0, w, h, line, 0.8)
        if not aside:
            frame(out, 3, 3, w - 6, h - 6, d.rule, 0.4)
    elif kind == "double":
        for y in (0, h - 1.4):
            rule(out, 0, y, w, line, 1.4)
        for y in (3, h - 3.5):
            rule(out, 0, y, w, d.rule, 0.5)
    else:
        if not aside:
            out.rect(0, 0, w, h, d.pale)
        for x in (0, w - 16):
            for y in (0, h - 1.6):
                rule(out, x, y, 16, line, 1.6)
        for x in (0, w - 1.6):
            for y in (0, h - 16):
                out.rect(x, y, 1.6, 16, line)
    out.h = h
    out.add(text, left, top)
    return out


def table_look(e, c):
    """The layout's own table: a table style, and what a table style cannot say. The imprint
    says whether rows are banded, but for the form that is made of bands."""
    kind = c.tables if c else None
    if kind in (None, "lines"):
        return None
    d = e.d
    on = reversed_type(d)
    look, head, extra = {}, {}, dict(line=d.gilt)
    if kind == "head":
        look = dict(header="caps", rule_weight=0.32, header_rule_weight=0)
        head = dict(color=on or d.gilt)
        extra |= dict(fill=d.gilt if on else d.pale, close=1.2)
    elif kind == "open":
        look = dict(rule_weight=0, header_rule_weight=0.6)
        extra |= dict(top=1.3, close=1.3)
    elif kind == "grid":
        look = dict(rule_weight=0.4, header_rule_weight=1, column_rule_weight=0.4)
        extra = dict(line=d.rule, fill=d.pale, top=0.4, sides=0.4)
    elif kind == "bands":
        look = dict(header="caps", rule_weight=0, header_rule_weight=2, banded=True)
        extra |= dict(close=0.6)
    elif kind == "ledger":
        look = dict(rule_weight=0.25, header_rule_weight=0.5, column_rule_weight=0.25)
        head = dict(color=d.accent, italic=True, weight="regular")
        extra |= dict(top=0.5, close=1.4)
    selection = getattr(e.s, "selection", None)
    if selection and "banded" in selection.brand.locks:
        look.pop("banded", None)
    return dict(look=look, head=head, **extra)


class Plate(NamedTuple):
    """The room that the layout's form of a stat block takes round its text."""

    left: float = 0
    right: float = 0
    top: float = 0  # On a page that continues the block.
    bottom: float = 0


PLATES = {
    "card": Plate(11, 11, 9, 5),
    "plate": Plate(12, 12, 11, 7),
    "ledger": Plate(0, 0, 9, 6),
    "side": Plate(13, 0, 2, 2),
}


def stat_name(e, c, name):
    """The name at the head of a stat block, across its full width, in the layout's own form."""
    t, d, w = e.t, e.d, e.w
    face = "display" if "display" in t.names else "b"
    out = Box()
    if c.stats == "card":
        on = reversed_type(d)
        words = t.small(name, w - 22, 11.5, "left", on or d.gilt)
        out.rect(0, 0, w, words.h + 10, d.gilt if on else d.pale)
        out.add(words, 11, 5)
        out.h = words.h + 17
    elif c.stats == "plate":
        size = title_size(t, name, w - 24, 17, face, 11)
        out.h = 12
        out.add(t.text(name, w - 24, size, size * 1.16, face, "left", d.gilt), 12)
        out.h += 2
    elif c.stats == "ledger":
        size = title_size(t, name, w, 18, face, 11)
        out.h = 9
        out.add(t.text(name, w, size, size * 1.16, face, "center", d.gilt))
        out.h += 3
    else:
        out.h = 2
        out.add(t.small(name, w - 13, 12, "left", d.accent), 13)
        out.h += 1
    return out


def stat_plate(e, c, box, name=None):
    """A part of a stat block on the page, with its frame. name is the head of the first part."""
    plate, d, w = PLATES[c.stats], e.d, e.w
    out = Box()
    top = name.h if name else plate.top
    h = top + box.h + plate.bottom
    if c.stats == "plate":
        out.rect(0, 0, w, h, d.pale)
        out.rect(0, 0, w, 3.5, d.gilt)
        rule(out, 0, h - 1, w, d.gilt, 1)
    elif c.stats == "card":
        frame(out, 0, 0, w, h, d.gilt, 0.9)
    elif c.stats == "ledger":
        for y in (0, h - 1.5):
            rule(out, 0, y, w, d.gilt, 1.5)
        for y in (3.2, h - 3.7):
            rule(out, 0, y, w, d.rule, 0.5)
    else:
        out.rect(0, 0, 3.5, h, d.accent)
    if name:
        out.add(name, 0, 0)
    out.add(box, plate.left, top)
    out.h = h
    return out


def edging(e, p, c):
    """What a layout draws at the edges of its text pages. A page with a picture that reaches
    the edge has none."""
    b = Box()
    d = p.types.d
    if c.page in (None, "plain") or p.kind not in ("continuation", "chapter", "statblock"):
        return b
    for op in p.box.ops:
        if op[0] == "art":
            _, x, y, _, w, h, *_ = op
            if x < 18 or y < 18 or x + w > e.W - 18 or y + h > e.H - 18:
                return b
    if c.page == "edge":
        b.rect(e.W - 8 if p.number % 2 else -e.b, -e.b, 8 + e.b, e.H + 2 * e.b, d.gilt)
    elif c.page == "head" and p.kind != "chapter":
        b.rect(-e.b, -e.b, e.W + 2 * e.b, 9 + e.b, d.gilt)
    elif c.page == "frame":
        x, w = max(18, p.x - 20), p.story_width + 40
        w = min(w, e.W - 18 - x)
        frame(b, x, 18, w, e.H - 40, d.rule, 0.8)
        frame(b, x + 3, 21, w - 6, e.H - 46, d.rule, 0.35)
    return b


def heading(e, b, flow, c):
    if c.opener in ("field", "label"):
        return solid(e, b, c, flow)
    t, d, w = e.t, e.d, e.w
    a = b.attr
    out = Box()
    if a.get("head"):
        out.art(a["head"], w / 2 - 42, 0, 84, 60)
        out.h = 67
    start = out.h + (0 if flow else c.space)
    kind = c.opener
    pad = 16 if kind in ("frame", "banner", "spine", "rail") else 0
    line = Box()
    t.role = "chapter number"
    if a.get("kicker"):
        tag = (str(a["night"]) + "   " if "night" in a else "") + a["kicker"]
        line.add(t.small(tag, w - 2 * pad, 8.3, c.alignment, d.accent))
        line.h += 4
    t.role = "chapter title"
    size = base = 17.5 if flow else d.title + (3 if e.literary else 0)
    if c.scale:
        face = "display" if "display" in t.names else "b"
        size = title_size(t, b.text, w - 2 * pad, size * c.scale, face, base)
    size *= min(1, e.scale)
    line.add(
        t.text(
            b.text,
            w - 2 * pad,
            size,
            size * 1.14,
            "display" if "display" in t.names else "b",
            c.alignment,
            d.gilt,
        )
    )
    y = start
    if kind in ("frame", "banner"):
        if kind == "banner":
            out.rect(0, y, w, line.h + 23, d.pale)
            rule(out, 0, y, w, d.gilt, 1.8)
        else:
            frame(out, 0, y, w, line.h + 23, d.rule, 0.85)
            for x in [0, w - 22]:
                rule(out, x, y, 22, d.accent, 2)
        y += 11
    elif kind in ("spine", "rail"):
        out.rect(0, y, 3 if kind == "spine" else 0.8, line.h, d.gilt)
        if kind == "rail":
            out.rect(4, y, 1, line.h * 0.38, d.rule)
    elif kind == "arch":
        for n in [-1, 1]:
            rule(out, w / 2 + (-53 if n < 0 else 12), y, 41, d.rule)
            out.dot(w / 2 + 6 * n, y, 1.3, d.accent)
        out.dot(w / 2, y, 2.3, d.gilt)
        y += 12
    elif kind == "crest":
        if d.ornament:
            t.role = "ornament"
            out.add(t.text(d.ornament, 45, 16, 19, "i", "center", d.accent), w / 2 - 22.5, y)
            y += 23
        else:
            out.dot(w / 2, y, 3, d.rule)
            y += 13
    elif kind == "bar":
        rule(out, 0, y, w, d.rule, 0.7)
        rule(out, 0, y, 42, d.gilt, 3)
        y += 11
    elif kind == "steps":
        left = w - 55 if c.alignment == "right" else 0
        if c.alignment == "center" and c.scale:
            left = (w - 55) / 2
        for i, width in enumerate([10, 15, 26]):
            rule(
                out,
                left + [0, 12, 29][i],
                y,
                width,
                d.gilt if i < 2 else d.rule,
                3,
            )
        y += 12
    elif kind == "folio":
        rule(out, 0, y, w, d.rule)
        rule(out, 0, y + 3, w, d.rule, 0.35)
        y += 16
    out.add(line, pad, y)
    out.h += 12 if kind in ("frame", "banner") else 0
    pos = out.h + 7
    cx = {"left": 36, "center": w / 2, "right": w - 36}[c.alignment]
    if c.divider == "full":
        rule(out, 0, pos, w, d.rule)
    if c.divider == "twin":
        rule(out, 0, pos, w, d.rule)
        rule(out, 0, pos + 3, w, d.rule, 0.38)
    if c.divider == "dash":
        rule(out, cx - 36, pos, 72, d.rule, 1.25)
    if c.divider == "step":
        rule(out, 0, pos, w, d.rule, 0.5)
        rule(out, cx - 36, pos - 1, 32, d.accent, 2.5)
    if c.divider == "split":
        rule(out, cx - 36, pos, 28, d.rule)
        rule(out, cx + 8, pos, 28, d.rule)
        out.dot(cx, pos, 1.9, d.accent)
    if c.divider == "gems":
        for i in range(-2, 3):
            out.dot(cx + 8 * i, pos, 2.2 if not i else 1.1, d.accent if i else d.rule)
    out.h += 17 if c.divider != "none" else 12
    return out


def title(e, p, c):
    t, d, w, h, x, m = e.t, e.d, e.w, e.H, p.x, e.s.meta
    b = p.box
    align = "left" if c.title in ("band", "stripe", "panel", "field") else "center"
    on = reversed_type(d) if c.title == "field" else None
    pad = 18 if c.title == "panel" else 0
    width = w - 2 * pad
    y = h * (0.18 if align == "left" else 0.235)
    if c.title == "frame":
        frame(b, x - 12, 49, w + 24, h - 98, d.rule)
        for s in (-1, 1):
            b.dot(x + w / 2 + 8 * s, 80, 1.6, d.rule)
        b.dot(x + w / 2, 80, 2.8, d.accent)
    elif c.title == "stripe":
        b.rect(x - 18, 62, 3.5, h - 124, d.gilt)
        b.rect(x - 12, 62, 0.6, 48, d.rule)
    elif c.title == "band":
        rule(b, x, 60, w, d.rule)
        rule(b, x, 60, w * 0.22, d.accent, 6)
    body = Box()
    t.role = "title"
    series = " · ".join(str(m[k]) for k in ("series", "series_position") if m.get(k))
    if series:
        body.add(t.small(series, width, 8, align, on or d.accent))
        body.h += 14
    face = "display" if "display" in t.names else "b"
    size = min(40, w * 0.104)
    body.add(t.text(m["title"], width, size, size * 1.1, face, align, on or d.gilt))
    body.h += 15
    rule(body, 0 if align == "left" else (width - 54) / 2, body.h, 54, d.rule, 1.2)
    for field in ("subtitle", "descriptor"):
        if m.get(field):
            body.h += 12
            body.add(
                t.text(
                    m[field],
                    width,
                    13 if field == "subtitle" else 10,
                    16,
                    "i",
                    align,
                    on or d.ink,
                )
            )
    author = t.text(m.get("author", ""), w, 14, 18, "r", align, d.ink)
    footer = h - 155 - author.h
    require(
        y + body.h + pad + 23 < footer and author.h <= 52,
        "overset",
        "Title or credits exceed the template area",
    )
    if c.title == "field":
        depth = y + body.h + 34
        b.rect(-e.b, -e.b, e.W + 2 * e.b, depth + e.b, d.gilt if on else d.pale)
        b.rect(-e.b, depth, e.W + 2 * e.b, 3, d.rule)
    if c.title == "panel":
        b.rect(x, y - pad, w, body.h + pad * 2, d.pale)
        rule(b, x, y - pad, w, d.gilt, 2)
    b.add(body, x + pad, y)
    b.add(author, x, footer)
    if m.get("logo"):
        b.art("logo", x + (w - 136) / 2 if align == "center" else x, h - 117, 136, 44)
    t.role = "text"


def furniture(e, p, c, w):
    b = edging(e, p, c)
    t, d = p.types, p.types.d
    x = p.x
    right = p.number % 2
    align = "right" if right else "left"
    if p.kind in ("continuation", "statblock"):
        head = (
            e.s.meta["chapters"][p.chapter].get("running", e.s.meta["title"])
            if right
            else e.s.meta["title"]
        )
        if c.running != "quiet":
            t.role = "running head"
            # A page number at the head stands at the outer edge, and the title across from it.
            room = 36 if c.folio == "head" else 0
            if c.running == "center":
                line = t.text(head, w - 2 * room, 9.25, 12, "i", "center", d.gilt)
            else:
                side = {"right": "left", "left": "right"}[align] if room else align
                line = t.small(head, w - room, 7.4, side, d.gilt)
            require(line.h <= e.d.top - 33, "overset", "Running title does not fit", page=p.number)
            b.add(line, x + (0 if right and c.running != "center" else room), 25)
            if c.running in ("line", "tab"):
                rule(b, x, 30 + line.h, w, d.rule)
    if p.kind in ("continuation", "chapter", "statblock", "portrait"):
        if c.running == "tab":
            b.rect(e.W - 10 if right else -e.b, 24, 10 + e.b, 30, d.gilt)
        t.role = "folio"
        center = c.folio in ("middle", "wings", "lozenge")
        y = e.H - 47
        if c.folio == "box":
            left = x + w - 28 if right else x
            frame(b, left, y - 5, 28, 21, d.gilt, 1)
            b.add(t.text(str(p.number), 28, 9.3, 12, "b", "center", d.gilt), left, y)
            return b
        if c.folio == "head" and p.kind != "chapter":
            y = 24
        b.add(
            t.text(
                str(p.number),
                w,
                9.3,
                12,
                "b" if c.folio == "bar" else "r",
                "center" if center else align,
                d.gilt,
            ),
            x,
            y,
        )
        if c.folio == "bar":
            rule(b, x + w - 25 if right else x, y - 4, 25, d.rule, 1.5)
        if c.folio in ("wings", "lozenge"):
            for side in (-1, 1):
                if c.folio == "wings":
                    rule(b, x + w / 2 + (-48 if side < 0 else 18), y + 6, 30, d.rule)
                else:
                    b.dot(x + w / 2 + side * 17, y + 6, 1.35, d.rule)
    return b


TEXT = ("body", "quote", "bullet", "number", *HEADINGS)
PANELS = ("read-aloud", "dm", "aside", "guide", "sidebar")
DEEP = 0.4  # The part of a page that a box or table in a column may take.
BELOW = 6  # Points between two columns and what is set across the page below them.
SHORT = 440  # Letters. Less text than this makes two stubs, so it is set across the page.


@dataclass(eq=False)
class Whole:
    """A box or table in a column, which is moved as one piece when columns are evened."""

    before: float = 0
    after: float = 0
    region: dict | None = None  # Where the report says that the table is.


def columns(e, items, c):
    """Set a section in paired columns, or the part of it after a picture. Text, short boxes
    and narrow tables go in the columns. Other blocks take the full width between them, with
    the heading or line that introduces them."""
    if c.columns == 1:
        return False
    groups = []
    if e.w >= 300 and e.family not in ("literary", "front"):
        groups = runs(e, items, c.gutter)
    if not any(paired for paired, _ in groups):
        e.wide_sections.add(e.section)
        return False
    for paired, group in groups:
        if paired:
            pair(e, group, c.gutter)
        else:
            e.set_items(group)
    return True


def runs(e, items, gutter):
    """The blocks in groups, in order, each with whether it is set in columns."""
    narrow = [suits(e, b, gutter) for b in items]
    for j, b in enumerate(items):
        # A small portrait stands beside the paragraphs below it.
        if b.kind == "art" and b.attr.get("layout") == "cameo":
            beside = 2 if len("".join(x.text for x in items[j + 1 : j + 2])) < 500 else 1
            for k in range(j + 1, min(len(items), j + 1 + beside)):
                narrow[k] = narrow[k] and items[k].kind != "body"
    # Text under a heading that cites a footnote at the foot of the page is set above it.
    starts = [0, *(j for j, b in enumerate(items) if j and b.kind in HEADINGS), len(items)]
    for first, end in zip(starts, starts[1:]):
        if noted(e, [b for b, fits in zip(items[first:end], narrow[first:end]) if fits]):
            narrow[first:end] = [False] * (end - first)
    if introduces(items[-1]):
        narrow[-1] = False  # The picture that comes next is across the page.
    for j in range(len(items) - 1, 0, -1):
        if not narrow[j] and introduces(items[j - 1], items[j]):
            narrow[j - 1] = False
    groups = [(k, list(g)) for k, g in groupby(range(len(items)), key=narrow.__getitem__)]
    for paired, group in groups:
        if paired and letters([items[k] for k in group]) < SHORT:
            for k in group:
                narrow[k] = False
    return [
        (paired, [items[k] for k in group])
        for paired, group in groupby(range(len(items)), key=narrow.__getitem__)
    ]


def noted(e, blocks):
    """Whether these blocks cite footnotes, which run across the foot of the page."""
    return e.d.notes == "foot" and any(
        NOTE.search(text) for b in blocks for text in (b.text, *map(str, b.body))
    )


def introduces(b, following=None):
    """Whether a block belongs with the wide one below it."""
    if b.kind in HEADINGS or is_label(b):
        return True
    if b.kind != "body" or len(b.text) > 240:
        return False
    return (following and following.kind == "table") or b.text.rstrip("*_ ").endswith(":")


def suits(e, b, gutter):
    """Whether a block can go in a column: text can, and so can a box or a table that is not
    too deep there. No word of a table may be cut for it."""
    if b.kind in TEXT:
        return True
    upright = in_column(b)
    if b.kind not in (*PANELS, "table") and not upright:
        return False
    room = (0.99 if upright else DEEP) * (e.limit - e.d.top)
    whole = e.w, e.column_gutter, e.t.role
    e.t.role = b.kind
    try:
        if b.kind == "table":
            across = e.typeset_table(b)[1]
        e.w, e.column_gutter = (e.w - gutter) / 2, gutter
        if b.kind != "table":
            with e.gathering():
                if upright:
                    return e.special_sheet(b, e.narrow_stat).h <= room
                return e.panel_box(b)[0].h <= room
        rows = e.typeset_table(b)[1]
    except LayoutError:
        return False  # The table or a word in it needs more width.
    finally:
        e.w, e.column_gutter, e.t.role = whole
    ends = [op[6][-1][2] for box in rows for op in box.ops if op[0] == "line" and op[6]]
    if sum(box.h for box in rows) > room or any(getattr(w, "forced", False) for w in ends):
        return False
    # Up to three columns of words may take more lines in a column. Figures may not.
    deepest = 4 * 1.16 * e.d.table + 8 if len(b.body[0]) <= 3 else 0
    return all(box.h <= max(wide.h + 0.5, deepest) for box, wide in zip(rows, across))


def pair(e, items, gutter):
    """Set blocks in paired columns below what is on the page, and even the columns. Blocks
    that would stand in a left column with nothing beside them go across the page."""
    if letters(items) < SHORT:
        e.set_items(items)
        return
    need = 5 * e.metrics()[1]
    if e.left < need:
        e.turn(need)
    start = Start(e)
    e.column_gutter = gutter
    start_column(e)
    for b in items:
        e.process(b)
    e.set_held()
    balance_last(e)
    finish_columns(e)
    e.column_gutter = 0
    if e.left > BELOW:
        e.pg.y += BELOW
    if alone := lone_blocks(e, items, e.pages[start.pages - 1 :]):
        first, end = alone
        start.back(e)
        pair(e, items[:first], gutter)
        e.set_items(items[first:end])
        pair(e, items[end:], gutter)


def lone_blocks(e, items, pages):
    """The first blocks on one of these pages whose right column is empty, as the numbers of
    the first of them and of the one after the last. The end of a paragraph from the page
    before, or the start of one that goes on, stays as it is."""
    for p in pages:
        if any(x != p.columns[0] for _, x, *_ in p.column_rows):
            continue
        on = [e.sources.get(b.src, ()) for b in items]
        here = [n for n, numbers in enumerate(on) if p.number in numbers]
        if here and all(set(on[n]) == {p.number} for n in here):
            return here[0], here[-1] + 1
    return None


def in_column(b):
    """Whether a block is a stat block to set in a column where it fits."""
    return b.kind == "statblock" and b.attr.get("page") == "column"


def letters(items):
    text = sum(len(b.text) for b in items if b.kind in TEXT)
    return text + sum(len(line) for b in items if in_column(b) for line in b.body)


class Start:
    """What it takes to undo the blocks set from here on."""

    def __init__(self, e):
        p = e.pg
        self.pages = len(e.pages)
        self.page = p.y, p.foot, p.box.h
        self.drawn = [(rows, len(rows)) for rows in (p.box.ops, p.anchors, p.notes, p.paired)]
        self.lists = {name: len(getattr(e, name)) for name in LISTS}
        self.maps = {name: set(getattr(e, name)) for name in MAPS}
        self.state = {name: getattr(e, name) for name in (*STATE, "above", "noted")}
        self.role, self.refs = e.t.role, e.refs.copy()

    def back(self, e):
        del e.pages[self.pages :]
        p = e.pg = e.pages[-1]
        p.y, p.foot, p.box.h = self.page
        logs = [(getattr(e, name), count) for name, count in self.lists.items()]
        for rows, count in (*self.drawn, *logs):
            del rows[count:]
        for name, keys in self.maps.items():
            data = getattr(e, name)
            for key in data.keys() - keys:
                del data[key]
        for name, value in self.state.items():
            setattr(e, name, value)
        e.t.role, e.refs = self.role, self.refs


class Pair(NamedTuple):
    """Where a page has two columns. Above and below them it can be set across its width."""

    top: float
    bottom: float
    middle: float
    right: float
    section: str


def start_column(e):
    p = e.pg
    p.columns = (p.x, e.w, p.y)
    p.right_column = p.x + (e.w + e.column_gutter) / 2
    p.column_end = None
    p.column_rows = []
    p.column_snaps = {}  # How far each row, by number, moved down to the baseline grid.
    e.w = (e.w - e.column_gutter) / 2


def next_column(e):
    p = e.pg
    if p.column_end is not None:
        # The next block needs more room than is left. Share out what the left column holds.
        if e.left > (e.limit - p.foot - p.columns[2]) / 3:
            balance_last(e)
        finish_columns(e)
        return False
    p.column_end = p.y
    p.x += e.w + e.column_gutter
    p.y = p.columns[2]
    return True


def finish_columns(e):
    p = e.pg
    p.x, e.w, y = p.columns
    if p.column_end is not None:
        p.y = max(p.y, p.column_end)
        if p.y > y:
            p.box.rect(p.x + e.w / 2, y, 0.38, min(e.limit, p.y) - y, p.types.d.rule)
    if p.y > y:
        part = Pair(y, min(e.limit, p.y), p.x + e.w / 2, p.right_column, e.section)
        p.paired.append(part)


def strip(e, first=0):
    """Where the page's column rows fall when set one under another from the top of a column,
    starting with row number first. On a baseline grid a paragraph, or the part of one that
    starts a column, moves down to the next line of the grid, as it does when first set.
    Returns the depths below the top of the column and those moves, by row number."""
    p = e.pg
    rows = p.column_rows
    offsets, snaps = [], {}
    for i, b in enumerate(rows[first:], first):
        a = rows[i - 1] if i > first else None
        depth = 0.0
        if a:
            gap = (
                b[2] - a[2] - a[3] - p.column_snaps.get(i, 0)
                if b[1] == a[1]
                else (0 if a[4] is b[4] else getattr(a[4], "after", 0) + getattr(b[4], "before", 0))
            )
            depth = offsets[-1] + a[3] + gap
        if e.d.baseline_step and b[6] is not None and not (a and a[4] is b[4]):
            delta = (e.d.top - p.columns[2] - depth) % e.d.baseline_step
            if 0.001 < delta <= e.d.baseline_tolerance:
                snaps[i] = delta
                depth += delta
        offsets.append(depth)
    return offsets, snaps


def balance_last(e):
    """Repartition the final pair at a legal row boundary. Preserve measured lines and order."""
    p = e.pg
    rows = p.column_rows
    if len(rows) < 4 and not any(isinstance(row[4], Whole) for row in rows):
        return
    left, _, top = p.columns
    height = e.limit - p.foot - top
    # Build a continuous strip of already shaped rows, including inter-paragraph space.
    offsets, snaps = strip(e)
    total = offsets[-1] + rows[-1][3]
    grid = e.d.baseline_step
    choices = []
    for n in range(1, len(rows)):
        a, b = rows[n - 1 : n + 1]
        # A box can have a column to itself. A line of text cannot.
        alone = [row for row in (rows[:n], rows[n:]) if len(row) == 1]
        if a[5] or not all(isinstance(row[0][4], Whole) for row in alone):
            continue
        split = a[4] is b[4]
        if split and (rows[n - 2][4] is not a[4] or rows[n + 1][4] is not b[4]):
            continue
        end = offsets[n - 1] + a[3]
        rest = strip(e, n)[0][-1] + rows[-1][3] if grid else total - offsets[n]
        if max(end, rest) <= height:
            choices.append((abs(end - rest) + (14 if split else 0), n, end, rest))
    if not choices:
        return
    _, n, end, rest = min(choices)
    tops = [top + depth for depth in offsets]
    if grid:
        depths, moved = strip(e, n)
        moved.update((i, delta) for i, delta in snaps.items() if i < n)
        tops[n:] = [top + depth for depth in depths]
        e.grid_fits[:] = [fit for fit in e.grid_fits if fit["page"] != p.number] + [
            dict(page=p.number, source=rows[i][6]["source"], offset=round(moved[i], 4))
            for i in sorted(moved)
        ]
    else:
        tops[n:] = [depth - offsets[n] for depth in tops[n:]]
    for i, (index, x, y, *how) in enumerate(rows):
        origin, detail = how[1], how[3]
        dx = (left if i < n else p.right_column) - x
        dy = tops[i] - y
        rows[i] = (index, x + dx, tops[i], *how)
        if region := getattr(origin, "region", None):
            region["x"] += dx
            region["y"] += dy
        if detail is not None:
            detail["baseline"] = round(detail["baseline"] + dy, 3)
        for j in range(index, rows[i + 1][0] if i + 1 < len(rows) else len(p.box.ops)):
            kind, u, v, *args = p.box.ops[j]
            p.box.ops[j] = (kind, u + dx, v + dy, *args)
    p.column_end = top + end
    p.y = top + rest
    p.box.h = top + max(end, rest)
