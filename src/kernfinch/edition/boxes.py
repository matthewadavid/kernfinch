"""Boxes with a title, lists and tables: sidebars, notes to the game master and text to read
aloud. A box of plain paragraphs is drawn as before."""

import re

from ..model import LayoutError, require
from .source import read_blocks
from .type import Box

BOXES = ("dm", "guide", "aside", "read-aloud", "bargain", "sidebar")
TITLED = ("sidebar", "dm", "read-aloud")
ITEM = re.compile(r"^(?:[-*•]|\d+[.)])\s+")
HEAD = re.compile(r"#{1,6}\s+")
PARTS = re.compile(r"[-*] |\d{1,9}[.)] |\||#{1,6} |Table:")
DIVIDER = re.compile(r"\|?(?:\s*:?-+:?\s*\|)*\s*:?-+:?\s*\|?")


def rich(b):
    """Whether a box holds more than plain paragraphs."""
    if b.kind not in TITLED:
        return False
    return b.kind == "sidebar" or "title" in b.attr or any(PARTS.match(v) for v in b.body)


def passages(b):
    """The pieces of a box's text that stand together on the page: its title, each paragraph
    and list item, and each cell of a table."""
    if not rich(b):
        return [ITEM.sub("", line) for line in b.body]
    out = [b.attr["title"]] if b.attr.get("title") else []
    for line in b.body:
        if line.startswith("|"):
            if not DIVIDER.fullmatch(line):
                out += [c.strip() for c in line.strip("|").split("|")]
        else:
            out.append(ITEM.sub("", HEAD.sub("", line.removeprefix("Table:").strip())))
    return [text for text in out if text]


def parts(b):
    """The text of a box as blocks. Any level of heading is a small heading here."""
    rows = [HEAD.sub("### ", line) if HEAD.match(line) else line for line in b.body]
    blocks = read_blocks("\n".join(rows), b.src)
    for part in blocks:
        require(
            part.kind in ("body", "bullet", "number", "quote", "h3", "table"),
            "box",
            "A box takes paragraphs, lists, small headings and tables",
            source=b.src,
            kind=part.kind,
        )
        require(
            "page" not in part.attr,
            "heading",
            "A heading in a box cannot start a new page",
            source=b.src,
        )
    return blocks


def content(e, b, room, color, line):
    """What is in a box, set in this width. color is that of its text and line that of its
    headings, or None on a dark ground, where they take the color of the text."""
    t = e.t
    out = Box()
    dark = line is None
    head = line or color
    size, lead = 10.3 * e.scale, 13.55 * e.scale
    if title := b.attr.get("title"):
        if "display" in t.names:
            words = t.text(e.sub(title), room, 14 * e.scale, 16 * e.scale, "display", color=head)
        else:
            words = t.small(e.sub(title), room, 8.6 * e.scale, "left", head)
        out.add(words)
        out.h += 4
    above = None
    for part in parts(b):
        if above:
            listed = part.kind == above == "bullet" or part.kind == above == "number"
            out.h += 2 if listed else 4
        if part.kind == "h3":
            out.h += 2 if above else 0
            out.add(t.small(e.sub(part.text), room, 7.8 * e.scale, "left", head))
        elif part.kind == "table":
            table(e, part, out, room, dark)
        else:
            words = e.styled(part.text, "boxes")
            inset = 0
            if part.kind in ("bullet", "number"):
                label = "•" if part.kind == "bullet" else part.attr["label"]
                mark = t.text(label, room, size, lead, "r", "left", color)
                level = part.attr["level"]
                inset = (14 if part.kind == "number" else 10) * e.scale * (level + 1)
                y = out.h
                out.add(mark, inset - (13 if part.kind == "number" else 9) * e.scale, y)
                out.h = y
            elif part.kind == "quote":
                inset = 10
            face = "i" if part.kind == "quote" else "r"
            out.add(t.text(words, room - inset, size, lead, face, "left", color), inset)
        above = part.kind
    return out


def table(e, b, out, room, dark):
    """A table in a box. On a dark ground it has a pale one of its own."""
    pad = 6 if dark else 0
    whole = e.w
    e.w = room - 2 * pad
    try:
        rows = [[e.styled(cell, "tables") for cell in row] for row in b.body]
        size, (_, boxes, _) = e.set_table(b, rows)
        caption = e.t.text(e.sub(b.text), e.w, size + 1, None, "i") if b.text else Box()
    finally:
        e.w = whole
    ends = [op[6][-1][2] for box in boxes for op in box.ops if op[0] == "line" and op[6]]
    if e.column_gutter and any(getattr(w, "forced", False) for w in ends):
        raise LayoutError("box", "A word in this table needs more width", source=b.src)
    out.h += 2
    if dark:
        depth = caption.h + sum(box.h for box in boxes) + 2 * pad
        out.rect(0, out.h, room, depth, e.d.pale)
        out.h += pad
    for box in (caption, *boxes):
        out.add(box, pad)
    out.h += pad + 2


def alert(e, b):
    """A box that must not be missed, in a heavy frame."""
    from .components import frame

    out = Box()
    side = 9 if e.column_gutter else 14
    text = content(e, b, e.w - 2 * side, e.d.ink, e.d.accent)
    h = text.h + 21
    out.rect(0, 0, e.w, h, e.d.pale)
    frame(out, 0, 0, e.w, h, e.d.rule, 1.8)
    out.add(text, side, 10)
    out.h = h
    return out
