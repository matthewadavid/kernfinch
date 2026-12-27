"""Recognize the page color and the parts of a layout on the pages of a PDF."""

import ctypes
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from math import log
from statistics import median
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .templates import BOOKS, library

MEASURED = ("opener", "alignment", "divider", "running", "folio", "page")
CROWDED = 1500  # Shapes on one page.


class Shape(NamedTuple):
    x: float
    y: float
    w: float
    h: float
    color: str

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h


class Row(NamedTuple):
    x: float
    y: float
    w: float
    h: float
    pt: float
    text: str

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h


def ground(path, pages):
    """The color of the paper on these pages, or None if there are none. A paper with a
    texture gives its middle color."""
    found = []
    with pdfium.PdfDocument(path) as doc:
        step = max(1, len(pages) // 24)
        for n in pages[::step][:24]:
            image = doc[n - 1].render(scale=0.35).to_pil().convert("RGB")
            total = image.width * image.height
            count, color = max(image.getcolors(total))
            if count < total * 0.3:
                pixels = [(c, k) for k, c in image.getcolors(total)]
                pixels.sort(key=lambda p: sum(p[0]))
                left = total / 2
                for color, k in pixels:
                    left -= k
                    if left <= 0:
                        break
            found.append(color)
    if not found:
        return None
    color, count = Counter(found).most_common(1)[0]
    if count < len(found) * 0.4:
        color = tuple(round(median(c[i] for c in found)) for i in range(3))
    if min(color) >= 253:
        return "#FFFFFF"
    return "#%02X%02X%02X" % color


def shapes(page, ox, oy, height):
    """The filled and stroked shapes and the pictures of a page, from the corner of its trim."""
    drawn, pictures = [], []

    def visit(count, get, parent):
        for i in range(count):
            item = get(i)
            kind = raw.FPDFPageObj_GetType(item)
            if kind == raw.FPDF_PAGEOBJ_FORM:
                m = raw.FS_MATRIX()
                raw.FPDFPageObj_GetMatrix(item, m)
                a, b, c, d, e, f = parent
                inner = (
                    m.a * a + m.b * c,
                    m.a * b + m.b * d,
                    m.c * a + m.d * c,
                    m.c * b + m.d * d,
                    m.e * a + m.f * c + e,
                    m.e * b + m.f * d + f,
                )
                size = raw.FPDFFormObj_CountObjects(item)
                visit(size, lambda j, item=item: raw.FPDFFormObj_GetObject(item, j), inner)
                continue
            if kind not in (raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_IMAGE):
                continue
            box = [ctypes.c_float() for _ in range(4)]
            if not raw.FPDFPageObj_GetBounds(item, *box):
                continue
            left, low, right, high = (v.value for v in box)
            a, b, c, d, e, f = parent
            xs = [a * x + c * y + e for x in (left, right) for y in (low, high)]
            ys = [b * x + d * y + f for x in (left, right) for y in (low, high)]
            x, y = min(xs) - ox, height - max(ys) - oy
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                pictures.append(Shape(x, y, w, h, ""))
                continue
            fill, stroke = ctypes.c_int(), ctypes.c_int()
            raw.FPDFPath_GetDrawMode(item, fill, stroke)
            if not fill.value and not stroke.value:
                continue
            read = raw.FPDFPageObj_GetFillColor if fill.value else raw.FPDFPageObj_GetStrokeColor
            rgba = [ctypes.c_uint() for _ in range(4)]
            if not read(item, *rgba) or not rgba[3].value:
                continue
            color = "#%02X%02X%02X" % tuple(v.value for v in rgba[:3])
            if fill.value or min(w, h) < 5:
                drawn.append(Shape(x, y, w, h, color))
            else:  # The outline of a box.
                t = ctypes.c_float()
                raw.FPDFPageObj_GetStrokeWidth(item, t)
                t = max(t.value, 0.25)
                drawn.extend(Shape(x, v, w, t, color) for v in (y, y + h - t))
                drawn.extend(Shape(u, y, t, h, color) for u in (x, x + w - t))

    count = raw.FPDFPage_CountObjects(page)
    if count > 40_000:  # Most are pieces of text, and some files set each letter alone.
        return None
    visit(count, lambda i: raw.FPDFPage_GetObject(page, i), (1, 0, 0, 1, 0, 0))
    if len(drawn) > CROWDED:  # A texture or a map. Bars and lines still count.
        drawn = [s for s in drawn if max(s.w, s.h) > 20]
    return drawn, pictures


class Page:
    """What stands on one page of text."""

    def __init__(self, number, w, h, rows, drawn, size):
        self.number, self.W, self.H = number, w, h
        self.rows, self.drawn = rows, drawn
        self.body = [r for r in rows if abs(r.pt - size) < 1.2 and r.w > 0.18 * w]
        self.x = min((r.x for r in self.body), default=0)
        self.right = max((r.right for r in self.body), default=0)
        self.w = self.right - self.x
        self.title = self.heading(size)

    @property
    def readable(self):
        return len(self.body) >= 3 and self.w > 0.4 * self.W

    def heading(self, size):
        """The lines of a chapter title that stands above the text of the page."""
        big = [
            r
            for r in self.rows
            if r.pt >= max(15, size * 1.5) and sum(c.isalpha() for c in r.text) > 1
        ]
        if not big or not self.body:
            return []
        largest = max(r.pt for r in big)
        lines = sorted((r for r in big if r.pt >= largest - 1), key=lambda r: r.y)
        title = lines[:1]
        for r in lines[1:]:
            if r.y - title[-1].y < r.pt * 1.8:
                title.append(r)
        # A short line above the title is a part of the opening.
        first = min((r.y for r in self.body if r.w > self.w * 0.45), default=0)
        return title if title[-1].y < first and title[0].y < self.H * 0.6 else []

    def full(self, s):
        return s.h < 4.5 and s.w > self.w * 0.9 and abs(s.x - self.x) < 14


def aligned(p):
    left = min(r.x for r in p.title) - p.x
    right = p.right - max(r.right for r in p.title)
    if abs(left - right) < 8:
        # A title as wide as the text does not show how it is aligned.
        return "center" if left > 12 else None
    return "left" if left < right else "right"


def dots(items):
    return [s for s in items if s.w < 8 and 0.8 < s.w / max(s.h, 0.01) < 1.25 and s.h > 1.2]


def opening(p):
    """The opening of a chapter and the line below its title. None for what does not show."""
    top = p.title[0].y
    bottom = p.title[-1].y + p.title[-1].h * 0.85
    middle = (p.title[0].y + p.title[-1].bottom) / 2
    kicker = [r for r in p.rows if r.pt < 14 and 0 < top - r.y < 30 and len(r.text) > 3]
    start = min((r.y for r in kicker), default=top)
    first = min((r.y for r in p.body if r.y > bottom - 4), default=p.H)
    center = p.x + p.w / 2
    blocks = [
        s for s in p.drawn if s.h > 16 and s.w > 40 and s.y < middle < s.bottom and s.h < p.H * 0.6
    ]
    if any(s.y <= 2 and s.w > p.W * 0.97 for s in blocks):
        return "field", None
    found, below = None, bottom - 3
    height, width = bottom - start, max(r.right for r in p.title) - min(r.x for r in p.title)
    # A larger block is a panel or a picture that the title happens to stand on.
    blocks = [s for s in blocks if s.h < height + 45]
    blocks = [s for s in blocks if s.w > p.w * 0.9 or s.w < width + 40]
    for s in blocks:
        ruled = any(p.full(r) and abs(r.y - s.y) < 2 for r in p.drawn)
        found = "banner" if ruled and s.w > p.w * 0.9 else "label"
        below = s.bottom + 1.5
        if found == "label":
            # The only line that a label can have lies along its foot.
            line = any(p.full(r) and abs(r.y - s.bottom) < 2 for r in p.drawn)
            return found, "none" if line else "full"
    sides = [s for s in p.drawn if s.w < 5.5 and s.h > 16 and s.y < middle < s.bottom]
    if not found:
        near = [s for s in sides if abs(s.x - p.x) < 8]
        far = [s for s in sides if abs(s.right - p.right) < 8]
        if near and far and max(s.w for s in near) < 2.5:
            found, below = "frame", max(s.bottom for s in near) + 1.5
        elif near:
            found = "spine" if max(s.w for s in near) > 1.8 else "rail"
    above = [s for s in p.drawn if s.h < 7 and -34 < s.y - start < 8 and s.y < top + 4]
    if not found:
        rules = [s for s in above if s.h < 4.5 and s.w > 7 and s.w > 2 * s.h]
        wide = [s for s in rules if p.full(s)]
        short = [s for s in rules if s.w < p.w * 0.35]
        ornament = [
            r
            for r in p.rows
            if len(r.text) <= 2 and 0 < start - r.y < 34 and abs(r.x + r.w / 2 - center) < 6
        ]
        if len(wide) > 1:
            found = "folio"
        elif wide:
            found = "bar"
        elif len(short) == 3:
            found = "steps"
        elif len(short) == 2:
            found = "arch"
        elif ornament or dots(above):
            found = "crest"
        else:
            found = "plain"
    under = [s for s in p.drawn if s.h < 7 and below < s.y < min(first + 7, below + 34)]
    rules = [s for s in under if s.h < 4.5 and s.w > 7 and s.w > 2 * s.h]
    wide = [s for s in rules if p.full(s)]
    short = [s for s in rules if s.w < p.w * 0.35]
    round_ = dots(under)
    if len(wide) > 1:
        line = "twin"
    elif wide:
        line = "step" if short else "full"
    elif len(short) == 2:
        line = "split"
    elif len(short) == 1:
        line = "dash"
    else:
        line = "gems" if len(round_) > 2 else "none"
    return found, line


def folio(p, offset):
    """How the page number is set, and its row."""
    rows = [
        r
        for r in p.rows
        if r.text == str(p.number + offset) and (r.y < p.H * 0.1 or r.y > p.H * 0.86)
    ]
    if not rows:
        return None, None
    r = rows[-1]
    if r.y < p.H * 0.1:
        return "head", r
    near = [s for s in p.drawn if s.y < r.bottom + 12 and s.bottom > r.y - 12 and s.h < 40]
    middle = r.x + r.w / 2
    if abs(middle - (p.x + p.w / 2)) < 10:
        level = [s for s in near if abs(s.y + s.h / 2 - r.y - r.h / 2) < 6]
        if len(dots(level)) == 2:
            return "lozenge", r
        return ("wings" if sum(8 < s.w < 60 and s.h < 3 for s in level) == 2 else "middle"), r
    if sum(s.w < 2.5 and s.h > 12 and abs(s.x - middle) < 30 for s in near) == 2:
        return "box", r
    if any(8 < s.w < 60 and s.h < 4 and s.y < r.y + 5 and abs(s.x - r.x) < 40 for s in near):
        return "bar", r
    return "outer", r


def running(p, number):
    """How the title at the head of the page is set."""
    outer = [
        s
        for s in p.drawn
        if 12 < s.h < 70 and s.y < p.H * 0.12 and (s.x < 1 or s.right > p.W - 1) and s.w < 40
    ]
    first = min(r.y for r in p.body)
    rows = [
        r
        for r in p.rows
        if r is not number and r.y < min(52, first - 6) and len(r.text.strip()) > 2
    ]
    if not rows:
        return "tab" if outer else "quiet"
    r = min(rows, key=lambda r: r.y)
    if outer:
        return "tab"
    if any(p.full(s) and 0 < s.y - r.y < 22 for s in p.drawn):
        return "line"
    return "center" if abs(r.x + r.w / 2 - p.x - p.w / 2) < 10 else "outer"


def edges(p):
    tall = [s for s in p.drawn if s.h > p.H * 0.97 and 4 < s.w < 40]
    if any(s.x < 1 or s.right > p.W - 1 for s in tall):
        return "edge"
    if any(s.y < 1 and s.w > p.W * 0.97 and 3 < s.bottom < 24 for s in p.drawn):
        return "head"
    lines = [s for s in p.drawn if s.w < 3 and s.h > p.H * 0.75 and 0 < s.x < p.W - 3]
    # More lines than two frames have are graph paper or the columns of a form.
    if 2 <= len(lines) <= 8 and min(s.x for s in lines) < p.x and p.right < max(s.x for s in lines):
        return "frame"
    return "plain"


def read(path, size, trim, paper):
    """The pages of text, up to the 64th, with their rows of type and their shapes."""
    run = subprocess.run(
        ["pdftohtml", "-l", "64", "-xml", "-i", "-noroundcoord", "-zoom", "1", "-stdout", path],
        capture_output=True,
        check=True,
    )
    tree = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", run.stdout))
    w, h = trim
    fonts, pages, numbers = {}, [], Counter()
    with pdfium.PdfDocument(path) as doc:
        for tag in tree.findall("page"):
            n = int(tag.get("number"))
            full = float(tag.get("height"))
            ox, oy = (float(tag.get("width")) - w) / 2, (full - h) / 2
            fonts.update({f.get("id"): float(f.get("size")) for f in tag.findall("fontspec")})
            rows = [
                Row(
                    float(t.get("left")) - ox,
                    float(t.get("top")) - oy,
                    float(t.get("width")),
                    float(t.get("height")),
                    fonts[t.get("font")],
                    "".join(t.itertext()).strip(),
                )
                for t in tag.findall("text")
            ]
            # A page cut from a spread still holds the text of the page beside it.
            rows = [r for r in rows if r.text and r.x > -6 and r.right < w + 6 and 0 < r.y < h]
            for r in rows:
                if r.text.isdecimal() and len(r.text) < 5 and not h * 0.1 < r.y < h * 0.86:
                    numbers[int(r.text) - n] += 1
            found = shapes(doc[n - 1], ox, oy, full)
            if found is None:
                continue
            drawn, pictures = found
            # A page with a picture to its edges leaves out what a layout draws there. A
            # picture as large as the page is its paper.
            pictures = [s for s in pictures if s.w < w * 0.97 or s.h < h * 0.97]
            if any(min(s.x, s.y, w - s.right, h - s.bottom) < 18 for s in pictures):
                continue
            drawn = [s for s in drawn if s.color != paper and s.right > 0 and s.x < w]
            page = Page(n, w, h, rows, drawn, size)
            if page.readable:
                pages.append(page)
    return pages, numbers.most_common(1)[0][0] if numbers else 0


def common(values):
    """The value that most pages show, or None if the pages do not agree."""
    votes = Counter(v for v in values if v is not None)
    if not votes:
        return None
    value, count = votes.most_common(1)[0]
    return value if count >= max(1, votes.total() * 0.5) else None


def observe(path, size, trim, paper="#FFFFFF"):
    """The parts of a layout that the pages show, the size of the chapter titles, and the
    number of pages behind each of the two."""
    pages, offset = read(str(path), size, trim, paper)
    chapters = [p for p in pages if p.title]
    others = [p for p in pages if not p.title]
    seen = {}
    openings = [opening(p) for p in chapters]
    seen["opener"] = common(a for a, _ in openings)
    seen["divider"] = common(b for a, b in openings if a == seen["opener"])
    seen["alignment"] = common(aligned(p) for p in chapters)
    numbers = {p.number: folio(p, offset) for p in pages}
    # A layout that numbers its pages at the head has the number of a chapter at the foot.
    seen["folio"] = common(numbers[p.number][0] for p in others or chapters)
    seen["running"] = common(running(p, numbers[p.number][1]) for p in others)
    seen["page"] = common(edges(p) for p in others or chapters)
    sizes = sorted(max(r.pt for r in p.title) for p in chapters)
    title = sizes[int(len(sizes) * 0.75)] if sizes else None
    parts = {k: v for k, v in seen.items() if v is not None}
    return parts, title, dict(chapters=len(chapters), others=len(others))


def match(parts, title, columns, illustrated=True):
    """The stock layout that has all of these parts, or None."""
    if not parts.keys() >= {"opener", "alignment", "running", "folio"}:
        return None
    fits = []
    for version in (1, 2):
        for t in library(version).values():
            if t.collection not in BOOKS or (t.collection == "illustrated" and not illustrated):
                continue
            stock = {k: getattr(t.parts, k) for k in MEASURED}
            stock["page"] = stock["page"] or "plain"
            if t.parts.columns == columns and all(stock[k] == v for k, v in parts.items()):
                usual = 25 * (t.parts.scale or 1)  # Points, for the titles of this layout.
                fits.append((abs(log((title or usual) / usual)), version, t.key))
    return "{2}@{1}".format(*min(fits)) if fits else None
