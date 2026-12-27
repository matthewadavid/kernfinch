"""Semantic page families and fixed-point pagination of an illustrated manuscript."""

import json
import re
from contextlib import contextmanager
from itertools import pairwise, takewhile

from ..model import LayoutError, digest, require
from ..wording import chapter_number, wording
from .boxes import BOXES
from .direction import direct, resolve
from .flow import HEADINGS, ITEMS, TAILPIECE, divide, is_label
from .plates import Plates
from .source import LINK, Block
from .type import Box, Glyph, Type, plain, title_of

# What the front pages with text of their own can show.
FRONT_TEXT = {
    "copyright": ("body", "quote", *ITEMS, "h2", "h3", "verse", "epigraph"),
    "dedication": ("body", "quote", *ITEMS, "h2", "h3", "verse", "epigraph"),
    "epigraph": ("body", "quote", "verse", "epigraph"),
}
FRONT = {"half-title", "title", "copyright", "dedication", "epigraph", "toc"}
# Full-page pictures that may float later in their chapter, and blocks they never pass.
FLOATS = {"plate", "spread", "mapspread", "turned"}
# Words that place a picture by position. Moving the picture can make them wrong.
POINTERS = re.compile(
    r"\b(?:(?:map|picture|plate|illustration|spread|chart|photograph)s?"
    r" (?:overleaf|opposite|above|below)"
    r"|overleaf|opposite page|facing (?:page|spread)"
    r"|(?:following|next|previous|preceding) (?:pages?|spreads?|plates?|maps?)"
    r"|turn the page|(?:see|shown) (?:above|below))\b",
    re.IGNORECASE,
)


def turns_page(b):
    """Whether a heading within a section starts a new page."""
    return b.kind in ("h2", "h3") and b.attr.get("page") == "new"


def stops(b):
    """Whether a picture that floats never passes this block."""
    return b.kind in ("section", "art") or turns_page(b)


@contextmanager
def blamed(block, *others):
    """Add the manuscript line to an error that does not name one. A block can be measured
    before its turn, to see what fits, so a character with no glyph is looked for."""
    try:
        yield
    except LayoutError as exc:
        found = block
        if exc.detail.get("code") == "glyph":
            missing = chr(exc.detail["unicode"])
            holders = (b for b in (block, *others) if missing in b.text or missing in dumps(b.body))
            found = next(holders, block if others else None)
        if found:
            exc.detail.setdefault("source", found.src)
        raise


def dumps(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def labelled(part):
    """Whether a statblock row is a section label such as "Actions"."""
    return getattr(part, "label", False)


class Edition(Plates):
    def __init__(self, source):
        super().__init__(source, Type(source))
        from .identity import prepare

        prepare(self)
        self.primary = self.t
        resolve(self)
        self.history = []
        self.fitted = {}
        self.trials = []
        # Full-page pictures moved later in their chapter: art source -> blocks moved ahead.
        self.floats = {}
        self.floated = []
        # Settings as asked for, where this build had to compose with others.
        self.asked = {}

    def entry(self, text, key, w, size=10):
        page = plain(self.folio(key))
        content = self.t.text(text, w - 28, size, size * 1.20)
        last = content.ops[-1]
        for op in content.ops:
            # The last line leads somewhere all the way to its page number.
            op[6].link = (key, w - op[1] if op is last else op[-1])
        start = last[-1] + 4
        y = content.h - 3
        if start < w - 24:
            content.rect(start, y, w - 24 - start, 0.42, self.d.rule)
        content.add(
            self.t.text(page, 21, size, size * 1.2, "r", "right", self.d.gilt),
            w - 21,
            content.h - size * 1.2,
        )
        return content

    def contents(self):
        d = self.d
        self.t.role = "contents"
        rows = []
        part = -1
        # Chapter numbers, such as "Chapter One" over a novel's titles, get a column.
        edits = getattr(getattr(self.s, "recipe", None), "edits", None)
        number_pt = edits.toc_pt if edits and edits.toc_pt else 6.8
        numbers = {
            b.key: self.t.small(b.attr["kicker"], self.w, number_pt)
            for _, b in self.s.headings
            if b.attr.get("family") == "literary"
            and (found := chapter_number(b.attr.get("kicker", "")))
            and not found[1]
        }
        column = max((op[1] + op[-1] for n in numbers.values() for op in n.ops), default=0)
        column += 12 if column else 0
        for name, b in self.s.headings:
            a = b.attr
            if (
                a.get("family") in FRONT
                or a.get("family") in ("map", "handout")
                or a.get("flow")
                or a.get("nobookmark")
            ):
                continue

            new = self.s.part[name]
            group = Box()
            if new != part:
                group.h = 9
                group.add(self.t.small(self.s.meta["parts"][new]["title"], self.w, 8.4))
                group.h += 4
                part = new
            y = group.h
            group.add(self.entry(b.text, b.key, self.w - column, 11), column)
            if b.key in numbers:
                # The number shares the first line's baseline.
                number = numbers[b.key]
                title = next(op for op in group.ops if op[0] == "line" and op[2] > y)
                group.add(number, 0, title[2] - number.ops[0][2])
            group.h += 1.85
            rows.append(group)
        self.place(
            self.t.text(
                wording(d.hyphen_language).contents,
                self.w,
                25,
                34,
                "display" if self.look and "display" in self.t.names else "r",
                "center",
                d.gilt,
            ),
            after=16,
        )
        for item in rows:
            if self.left < item.h:
                self.new("toc")
            self.place(item)

    def front(self, h, items):
        f = self.family
        for b in items:
            require(
                b.kind in FRONT_TEXT.get(f, ()) or (f == b.kind == "toc" and not b.body),
                "front",
                "This page does not show what is under its heading. Move it to a section of "
                "its own: the title and half-title pages are set from book.json, contents from "
                "the headings, and the others take plain text",
                family=f,
                kind=b.kind,
                source=b.src,
            )
        require(items or f != "epigraph", "front", "Write the epigraph", source=h.src)
        if f == "epigraph":
            self.side("right")
        p = self.new(f)
        self.mark(h.key)
        self.note(h)
        for b in items:
            self.note(b)
        m = self.s.meta

        def center(text, y, size, face="r", color=None, track=0):
            line = self.t.text(text, self.w, size, size * 1.25, face, "center", color, track=track)
            p.box.add(line, p.x, y)
            return line.h

        ornament = self.d.ornament

        if f == "half-title":
            center(m["title"], self.H * 0.325, 20, "r", self.d.gilt, 1.0)
            if ornament:
                center(ornament, self.H * 0.325 + 26, 15, "i", self.d.gilt)
        elif f == "title" and hasattr(self.s, "recipe"):
            from .components import title as title_page
            from .templates import components

            title_page(self, p, components(self.s, h.key))
        elif f == "title":
            series = " · ".join(str(m[k]) for k in ("series", "series_position") if m.get(k))
            if series:
                center(series.upper(), 122, 7, "b", self.d.gilt, 1.6)
            title = self.t.text(
                m["title"],
                self.w,
                41,
                42,
                "display" if "display" in self.t.names else "r",
                "center",
            )
            p.box.add(title, p.x, 155)
            if ornament:
                center(ornament, 159 + title.h, 25, "i", self.d.gilt)
            center(m.get("subtitle", ""), 192 + title.h, 14, "i")
            center(m.get("descriptor", "").upper(), 226 + title.h, 7, "r", self.d.ink, 1.45)
            center(m.get("author", ""), self.H - 190, 15, "r", None, 0.8)
            if m.get("logo"):
                p.box.art("logo", p.x + (self.w - 136) / 2, self.H - 135, 136, 44)
        elif f == "toc":
            self.outline[h.key] = h.text
            self.contents()
        elif f in ("copyright", "dedication"):
            copy = Box()
            for item in items:
                label = item.attr.get("label", "•") + " " if item.kind in ITEMS else ""
                # The lines of a poem or an epigraph are its own.
                for row in item.body if item.kind in ("verse", "epigraph") else [item.text]:
                    if not row:
                        copy.h += 9
                        continue
                    copy.add(
                        self.t.text(
                            label + self.sub(row),
                            self.w,
                            9.2 if f == "copyright" else 11,
                            12 if f == "copyright" else 17,
                            "r",
                            "left" if f == "copyright" else "center",
                        )
                    )
                if not item.attr.get("break"):
                    copy.h += 9
            require(copy.h < self.limit - self.d.top, "front", "Front matter overflows", key=f)
            p.box.add(copy, p.x, self.limit - copy.h if f == "copyright" else self.H * 0.32)
        else:
            y = self.H * 0.42
            lines = [line for b in items for line in (b.body or [b.text])]
            for j, line in enumerate(lines):
                # A long quotation pushes its attribution down.
                y += max(40, 6 + center(line, y, 13 if not j else 9.4, "i" if not j else "r"))
            require(y <= self.limit + 34, "front", "Front matter overflows", key=f)
        self.seal()

    def quick(self, h, items):
        self.new("chapter")
        self.heading(h)
        w = (self.w - 22) / 2
        for b in items:
            require(
                b.kind in ("h2", "quickref"),
                "index",
                "A section with two columns holds level 2 headings and quickref blocks only",
                source=b.src,
            )
            for line in b.body:
                require(
                    LINK.fullmatch(line.strip()),
                    "link",
                    "Write each line of a quickref block as [Name](#id)",
                    source=b.src,
                    line=line,
                )
        for size in [9.75, 9.5, 9.25, 9, 8.75, 8.5]:
            panels = []
            for b in items:
                if b.kind == "h2":
                    block = Box(7)
                    block.add(self.t.small(b.text, w, 8.3))
                    block.h += 6
                    panels.append(block)
                else:
                    for line in b.body:
                        match = LINK.fullmatch(line.strip())
                        panels.append(self.entry(match[1], match[2], w, size))
                        panels[-1].h += 3
            mid = divide(panels)
            if mid and any(op[0] == "line" and op[4] != 0 for op in panels[mid - 1].ops):
                mid -= 1
            if max(sum(x.h for x in chunk) for chunk in (panels[:mid], panels[mid:])) <= self.left:
                break
        for i, chunk in enumerate((panels[:mid], panels[mid:])):
            col = Box()
            for row in chunk:
                col.add(row)
            require(col.h <= self.left, "index", "Index column overflows")
            self.pg.box.add(col, self.pg.x + (w + 22) * i, self.pg.y)
        for b in items:
            self.note(b)
        self.seal()

    def illustrations(self, b):
        # A sealed art page has no room left, so start the index on a fresh page.
        if self.pg is None or self.pg.y >= self.limit:
            self.new()
        self.note(b)
        w = (self.w - 19) / 2
        rows = []
        # A heading can serve as the title of its preceding full-width portrait.
        # Do not borrow titles from a later chapter or from decorative artwork.
        names = {}
        if self.d.version in ("0.9", "1.0", "1.1"):
            for _, _, blocks in self.s.chapters:
                for image, heading in zip(blocks, blocks[1:]):
                    if (
                        image.kind == "art"
                        and image.attr["layout"] == "portrait"
                        and heading.kind == "section"
                    ):
                        names[image.src] = plain(heading.text)
        for art in self.s.art:
            a = art.attr
            if a["layout"] == "cameo" or (
                self.d.version in ("0.9", "1.0", "1.1") and a.get("index") == "omit"
            ):
                continue
            name = title_of(art.body[0]) if art.text else names.get(art.src)
            if not name:
                continue
            key = a.get("anchor", "art-" + a["slot"])
            row = self.entry(name, key, w, 9.7 if self.d.version in ("0.9", "1.0", "1.1") else 9.3)
            row.h += 4
            rows.append(row)
        mid = divide(rows)
        for j, items in enumerate((rows[:mid], rows[mid:])):
            col = Box()
            for row in items:
                col.add(row)
            require(col.h <= self.left, "index", "Illustration index overflow")
            self.pg.box.add(col, self.pg.x + (w + 19) * j, self.pg.y)
        self.seal()

    def stats_key(self):
        """The first statblock in a section is "<section>-stats"; later ones are numbered."""
        key = self.section + "-stats"
        n = 2
        while key in self.anchors:
            key, n = f"{self.section}-stats-{n}", n + 1
        return key

    def narrow_stat(self, b):
        """A stat block one column wide, as a box."""
        return self.stat(b, narrow=True)

    def stat(self, b, narrow=False):
        flow = b.attr.get("page", "new")
        require(
            flow in ("new", "flow", "column"),
            "directive",
            'A statblock\'s page is "new", "flow" or "column"',
            source=b.src,
            page=flow,
        )
        if flow == "column":
            if self.column_gutter and not narrow:
                key = self.stats_key()
                self.mark(key)
                self.mark(key + "-end")
                self.place(self.narrow_stat(b), b, before=5, after=8)
                return
            flow = "flow"
        if flow == "new":
            # Measured for its own page, which starts once its depth is known.
            _, inner, outer = self.column("statblock")
            self.w = self.W - inner - outer
        from .components import PLATES, Plate, stat_name, stat_plate

        words = wording(self.d.hyphen_language)
        own = self.look if self.look and self.look.stats in PLATES else None
        plate = PLATES[own.stats] if own else Plate()
        full, self.w = self.w, self.w - plate.left - plate.right
        head = None  # The name on the first part of the block, in the layout's own form.
        scored = any(line.startswith("abilities: ") for line in b.body)
        box = Box()
        rows = []
        prose = False
        saves = None
        name = ""
        half = self.w if narrow else (self.w - 16) / 2
        for line in b.body:
            k, sep, v = self.sub(line).partition(": ")
            if k == "saves" and sep:
                saves = v.split()
                require(len(saves) == 6, "stats", "Expected six saving throws", line=v)
        for line in b.body:
            line = self.sub(line)
            k, sep, v = line.partition(": ")
            if k == "saves" and not prose and scored:
                continue  # Set below the ability scores.
            if line.startswith(("*", "#", "- ")) or not sep:
                prose = True
            if prose:
                if line.startswith("###"):
                    part = self.t.small(line[4:], half, 8.3)
                    part.h += 3
                    part.label = True
                elif line.startswith("- "):
                    part = Box().add(self.t.text(line[2:], half - 9, 9.3, 11.7), 9)
                    part.dot(2.5, 6, 1.3, self.d.gilt)
                    part.h += 3
                else:
                    part = self.t.text(line, half, 9.3, 11.7)
                    part.h += 5
                rows.append(part)
            elif k == "name":
                name = v
                if own:
                    self.w, width = full, self.w
                    head = stat_name(self, own, v)
                    self.w = width
                else:
                    box.add(self.t.small(v, self.w, 11.5, "left", self.d.accent))
            elif k == "type":
                align = "center" if own and own.stats == "ledger" else "left"
                box.add(self.t.text(v, self.w, 10, 13, "i", align))
                box.h += 4
                box.rect(0, box.h, self.w, 0.65, self.d.rule)
                box.h += 5
            elif k == "abilities":
                data = re.findall(r"\d+ \([^)]+\)", v)
                require(len(data) == 6, "stats", "Expected six abilities", line=v)
                box.h += 6
                top = box.h
                # With saving throws (the 2024 layout), each ability has a line for its save.
                across = 3 if narrow else 6
                wide, deep = self.w / across, 44 if saves else 32
                box.rect(0, top, self.w, deep * 6 / across, self.d.pale)
                for j, (lab, num) in enumerate(zip(words.abilities, data)):
                    x, y = wide * (j % across), top + deep * (j // across)
                    box.add(self.t.small(lab, wide, 8, "center"), x, y + 3)
                    box.add(self.t.text(num, wide, 9.2, 13, "r", "center"), x, y + 15)
                    if saves:
                        save = f"{words.save} {saves[j]}"
                        box.add(self.t.text(save, wide, 8, 10, "i", "center"), x, y + 29)
                box.h += 11 if saves else 10
            else:
                box.add(self.t.text("**" + k + "** " + v, self.w, 9.9, 12))
        box.h += 5
        box.rect(0, box.h, self.w, 0.7, self.d.rule)
        box.h += 9
        self.w = full

        def part(*parts):
            """A part of the block in two columns, in the frame that the layout gives it."""
            width, self.w = self.w, self.w - plate.left - plate.right
            whole = Box()
            if narrow:
                for piece in (parts[0], *parts[1]):
                    whole.add(piece)
            else:
                whole = self.stat_columns(*parts)
            self.w = width
            return stat_plate(self, own, whole, head) if own else whole

        def frame():
            """What the frame adds to the height of a part."""
            return (head.h if head else plate.top) + plate.bottom

        # A frame needs some air below the text above it. A heading has its own.
        over = 7 if own and not (self.pg and self.leading()) else 0

        def left():
            return self.left - self.gap(over)

        if narrow:
            return part(box, rows)

        key = self.stats_key()
        whole = part(box, rows)
        fits = whole.h <= self.limit - self.d.top + 0.01
        if (
            flow == "flow"
            and len(rows) > 3
            and self.pg
            and self.leading()
            and whole.h > max(self.left, self.room_below()[0]) + 0.01
        ):
            fits = False  # It fills a page alone, but its heading has to go with it.
        # A label such as "Actions" starts a column with the first of what it introduces.
        opening = 2 if len(rows) > 1 and labelled(rows[0]) else 1
        first = frame() + sum(row.h for row in rows[:opening])
        if self.pg is None:
            self.new("statblock" if flow == "new" else "continuation")
        elif flow == "new":
            need = whole.h if fits else box.h + first
            above = self.leading()
            # A page that so far holds only the heading of the statblock is new already.
            if not (above and above[0].place[2] <= self.d.top and need <= self.left):
                self.turn(need, "statblock")
        # A flowing statblock that fits on a page stays whole on the next one, unless that
        # leaves more than a third of this page empty and there is room here for a good start.
        parted = (
            flow == "flow"
            and fits
            and left() > (self.limit - self.d.top) / 3
            and whole.h > left() + 0.01
            and len(rows) > 3
            # One in each column.
            and box.h + frame() + max(row.h for row in rows[:2]) <= left()
            and box.h + first <= left()
        )
        if fits and not parted:
            if flow == "flow" and whole.h > left() + 0.01:
                self.turn(whole.h)
            self.mark(key)
            self.note(b)
            self.place(whole, before=over, after=8)
            self.mark(key + "-end")
            return
        # Fill both columns, then carry on overleaf.
        if box.h + first > left() + 0.01 and self.pg.y > self.d.top:
            self.turn(box.h + first)
        self.mark(key)
        while True:
            self.note(b)
            room = left() - box.h - frame()
            last = part(box, rows)
            if last.h <= left() + 0.01:
                self.place(last, before=over, after=8)
                break
            taken, cols = 0, []
            for _ in range(2):
                col, h = [], 0
                while taken < len(rows) and h + rows[taken].h <= room + 0.01:
                    h += rows[taken].h
                    col.append(rows[taken])
                    taken += 1
                if col and labelled(col[-1]) and (len(col) > 1 or any(cols)):
                    col.pop()
                    taken -= 1
                cols.append(col)
            require(taken, "overset", "Block taller than the page", block=b.src, height=rows[0].h)
            edits = getattr(getattr(self.s, "recipe", None), "edits", None)
            if edits and self.pg.number in edits.balance_stats:
                # Find a safe balanced partition without orphaning a label.
                for end in range(taken, max(1, taken - 3), -1):
                    if labelled(rows[end - 1]):
                        continue
                    best = part(box, rows[:end])
                    if best.h <= left() + 0.01:
                        taken = end
                        self.place(best, before=over)
                        break
                else:
                    self.place(part(box, cols[0], cols[1]), before=over)
            else:
                self.place(part(box, cols[0], cols[1]), before=over)
            rows = rows[taken:]
            head = None
            self.new()
            measure = self.w - plate.left - plate.right
            box = self.t.small(f"{name} · {words.continued}".strip(" ·"), measure, 7)
            box.h += 5
        self.mark(key + "-end")

    def stat_columns(self, head, rows, right=None):
        """A statblock part: its heading box, then rows in two columns, balanced unless
        right gives the second column."""
        box = Box().add(head)
        if right is None:
            mid = divide(rows)
            # A section label such as "Actions" never ends the first column.
            while 1 < mid < len(rows) and labelled(rows[mid - 1]):
                mid -= 1
            while mid < len(rows) and labelled(rows[mid - 1]):
                mid += 1
            rows, right = rows[:mid], rows[mid:]
        y = box.h
        for j, chunk in enumerate((rows, right)):
            col = Box()
            for row in chunk:
                col.add(row)
            box.add(col, j * (self.w + 16) / 2, y)
        return box

    def special_sheet(self, block, paint, *args):
        appearance = self.sheet_types.get(block.src)
        if appearance is None:
            return paint(block, *args)
        previous = self.t, self.d
        self.t, self.d = appearance, appearance.d
        try:
            return paint(block, *args)
        finally:
            self.t, self.d = previous

    def process(self, b):
        with blamed(b):
            self.set_block(b)

    def set_block(self, b):
        kind = b.kind
        self.t.role = kind
        if kind == "panels":
            from .panels import panels

            panels(self, b)
        elif kind == "scene":
            ornament = Box(28)
            for i in (-1, 0, 1):
                ornament.dot(self.w / 2 + i * 12, 14, Glyph(1.5), self.d.accent)
            self.place(ornament, b, keep=40)
        elif kind == "art":
            self.plate(b)
        elif kind in ("body", "number", "bullet", "quote"):
            self.para(b)
        elif kind in ("h2", "h3"):
            self.minor(b)
        elif kind == "table":
            self.table(b)
        elif kind == "read-aloud" and self.literary:
            self.drop = False
            for row in b.body:
                self.para(Block("body", row, src=b.src))
                self.prev = "body"

        elif kind in BOXES:
            self.panel(b)
        elif kind == "statblock":
            self.special_sheet(b, self.stat)
        elif kind == "logo":
            logo = Box(74)
            logo.art("logo", self.w / 2 - 81, 20, 162, 48)
            self.place(logo, b)
        elif kind == "illustrations":
            self.illustrations(b)
        elif kind == "tabs":
            self.tabs(b)
        elif kind == "verse":
            if b.attr.get("diagram"):
                self.diagram(b)
            else:
                self.verse(b)
        else:
            require(False, "directive", "Unsupported directive in context", source=b.src, kind=kind)
        self.prev = kind
        self.t.role = "text"

    def section_blocks(self, h, items):
        a = h.attr
        layout = a.get("layout")
        f = a.get("family", "reference")
        self.section = h.key
        self.family = f
        self.scale = self.d.scale.get(
            h.key, self.d.scale.get(self.chapter, 1 + int(a.get("fit", 0)) * 0.019)
        )
        self.scale = self.fitted.get(h.key, self.scale)
        self.used_scale[h.key] = self.scale
        self.compact = layout == "warroom"
        if self.compact:
            self.scale = 0.91
        if f in FRONT or f in ("handout", "map") or a.get("cols") == "2":
            for b in items:
                require(
                    not turns_page(b),
                    "heading",
                    "A heading cannot start a new page here. Start another section with '# Title'",
                    source=b.src,
                )
        if f in FRONT:
            return self.front(h, items)
        if f == "handout":
            return self.special_sheet(h, self.handout, items)
        if f == "map":
            return self.atlas(h, items[0])
        if a.get("cols") == "2":
            return self.quick(h, items)
        if layout == "cast":
            self.cast(h, *items[:2])
            items = items[2:]
        elif layout == "clock":
            self.clock(h, *items[:2])
            items = items[2:]
        else:
            if layout == "deed":
                self.handout(h, items[:1], notes=[x for x in items if x.kind == "number"])
                items = items[1:]
                self.new("chapter")
                self.heading(Block("section", h.text, {**a, "id": h.key + "-notes"}, src=h.src))
            elif layout == "warroom":
                self.atlas(h, items[0])
                items = items[1:]
                self.new("chapter")
                self.heading(Block("section", h.text, {**a, "id": h.key + "-notes"}, src=h.src))
            else:
                portrait = self.pg and self.pg.kind == "portrait" and not self.pg.anchors[1:]
                flow = a.get("flow") and self.pg and self.left > 104 and self.runs_on()
                if flow:
                    self.w = self.pg.story_width
                elif portrait:
                    self.text_column()
                if not portrait and not flow:
                    self.side(a.get("side"), a.get("lead"))
                    self.new("chapter")
                self.heading(h, bool(flow))
                if a.get("head"):
                    self.mark("head-" + h.key)
        self.set_text(h, items)
        if layout == "deed" and a.get("vignette") and self.left >= 88:
            self.pg.box.art(a["vignette"], self.pg.x + self.w / 2 - 52, self.pg.y + 12, 104, 70)

    def set_text(self, h, items):
        """Set the blocks of a section, or those after a picture with a place of its own, in
        the columns that the layout gives it. A heading can ask for a new page."""
        starts = set()
        for j, b in enumerate(items):
            if turns_page(b):
                # The headings directly above it go along.
                while j and items[j - 1].kind in ("h2", "h3"):
                    j -= 1
                starts.add(j)
        for first, end in pairwise(sorted({0, *starts, len(items)})):
            if first in starts:
                self.fresh_page()
            self.set_run(h, items[first:end])

    def fresh_page(self):
        """Start a page, unless nothing but titles is on the open one."""
        if self.pg is None or self.pg.y <= self.d.top:
            return
        titles = self.leading()
        if titles:
            first = titles[0]
            opens = first.block and first.block.kind == "section" and not first.before
            if opens or first.place[2] <= self.d.top:
                return
        self.turn(0)

    def set_run(self, h, items):
        """Set blocks that follow each other in the columns that the layout gives them."""
        if items and h and hasattr(self.s, "recipe") and not h.attr.get("layout"):
            from .components import columns
            from .templates import components

            if columns(self, items, components(self.s, h.key)):
                return
        self.set_items(items)

    def set_items(self, items):
        """Set blocks one below another across the text area, with regard to what follows each."""
        wrapped_until = -1
        for j, b in enumerate(items):
            if j <= wrapped_until:
                continue
            if (
                self.d.contour_wrap
                and b.kind == "h3"
                and j + 1 < len(items)
                and items[j + 1].attr.get("layout") == "cameo"
                and b.text == items[j + 1].attr.get("name")
            ):
                continue
            if b.kind == "art" and b.attr.get("layout") == "cameo":
                require(
                    j + 1 < len(items) and items[j + 1].kind == "body",
                    "wrap",
                    "A cameo needs a following paragraph",
                    source=b.src,
                )
                heading = (
                    items[j - 1]
                    if j and items[j - 1].kind == "h3" and items[j - 1].text == b.attr.get("name")
                    else None
                )
                second = (
                    items[j + 2] if j + 2 < len(items) and items[j + 2].kind == "body" else None
                )
                with blamed(b, items[j + 1], *([second] if second else [])):
                    if self.cameo_reading(b, items[j + 1], heading, second):
                        wrapped_until = j + 2
            elif j and items[j - 1].attr.get("layout") == "cameo":
                continue
            elif b.kind == "table" and j == len(items) - 2 and items[-1].kind == "body":
                with blamed(b, items[-1]):
                    self.table(b, items[-1])
                self.prev = b.kind
            else:
                if b.kind == "body" and j == len(items) - 2 and items[-1].kind == "dm":
                    self.keep_with_note(b, items[-1])
                lead = self.table_lead(items, j)
                if lead:
                    self.keep_with_table(*lead)
                if (
                    self.d.finish_pages
                    and not (self.d.keep_breaks or self.d.breaks)
                    and self.pg
                    and self.left < self.pg.story_height * 0.44
                ):
                    self.keep_sequence(items, j)
                self.process(b)

    @staticmethod
    def table_lead(items, j):
        """The heading and lead-in starting at j that introduce a table, and the table.

        A lead-in is a short body paragraph directly before the table, whether it ends
        in a colon or a full stop. Returns None when items[j] does not start such a run.
        """
        run = []
        k = j
        if items[k].kind in ("h2", "h3"):
            run.append(items[k])
            k += 1
        if k < len(items) and items[k].kind == "body" and len(items[k].text) <= 240:
            run.append(items[k])
            k += 1
        if run and k < len(items) and items[k].kind == "table":
            return run, items[k]
        return None

    def run_end(self, blocks, i):
        """Where the blocks from i on that are set one below another end: at the next section,
        or at a picture with a place of its own."""
        while i < len(blocks) and blocks[i].kind != "section":
            b = blocks[i]
            if b.kind == "art" and self.layouts.get(b.src, b.attr["layout"]) not in (
                "cameo",
                "half",
            ):
                break
            i += 1
        return i

    def pass_once(self, prior):
        self.reset(prior)
        for name, options, blocks in self.s.chapters:
            self.t = self.appearances.get(name, self.primary)
            self.d = self.t.d
            self.chapter = name
            self.section = ""
            self.prev = None
            self.drop = False
            self.family = ""
            self.w = self.W - self.d.inner - self.d.outer
            notes = self.s.notes[name].values()
            written = [*blocks, *(Block("footnote", text, src=src) for _, text, src in notes)]
            blocks = self.arrange(blocks)
            head = None
            i = 0
            while i < len(blocks):
                b = blocks[i]
                i += 1
                head = b if b.kind == "section" else head
                if b.kind == "section" and i < len(blocks) and "heading" in blocks[i].attr:
                    if blocks[i].kind == "art":
                        # The picture's page stands for the heading, which is not set.
                        self.section = b.key
                        self.family = "reference"
                        self.turned(blocks[i], b)
                        i += 1
                        continue
                if b.kind == "section":
                    j = self.run_end(blocks, i)
                    with blamed(b, *blocks[i:j], *written):
                        if getattr(self, "session", None):
                            self.session.section(self, b, blocks[i:j])
                        else:
                            self.section_blocks(b, blocks[i:j])
                    i = j
                elif (j := self.run_end(blocks, i - 1)) >= i:
                    with blamed(*blocks[i - 1 : j], *written):
                        self.set_text(head, blocks[i - 1 : j])
                    i = j
                else:
                    with blamed(b, *written):
                        self.process(b)
            self.chapter_end(name, options)
        self.t = self.primary
        self.d = self.t.d
        self.limit = self.H - self.d.bottom
        if len(self.pages) % 2:
            self.new("blank")
        # A parity leaf can carry an unused closing illustration. Remove duplicate
        # decoration if the next opener already supplies a separate vignette.
        opts = self.s.meta["chapters"]
        for prev, cur, nxt in zip(self.pages, self.pages[1:], self.pages[2:]):
            if cur.kind not in ("vignette", "blank") or not nxt.anchors or cur.y >= self.limit:
                continue
            art = opts[prev.chapter].get("tailpiece")
            anchor = self.tail(prev.chapter)
            if cur.kind == "blank" and art and prev.chapter != cur.chapter:
                if anchor in prev.anchors:
                    prev.box.ops = [q for q in prev.box.ops if not (q[0] == "art" and q[3] == art)]
                    prev.anchors.remove(anchor)
                    prev.y -= TAILPIECE
                    del self.anchors[anchor]
                    anchor = "tailpage-" + nxt.anchors[0]
                cur.box.art(art, self.W / 2 - 55, self.H / 2 - 60, 110, 120)
                cur.kind = "vignette"
                self.anchors[anchor] = cur.number
                cur.anchors.append(anchor)
            elif cur.kind == "vignette":
                k = "tailpage-" + nxt.anchors[0]
                self.anchors[k] = cur.number
                cur.anchors.append(k)
        # A block's own ID marks its first page, unless it was marked where it was placed.
        keyed = {
            b.key: b.src
            for _, _, bs in self.s.chapters
            for b in bs
            if b.key in self.s.ids and b.kind != "section" and b.src in self.sources
        }
        for label, src in {**keyed, **self.s.locators}.items():
            if label in self.anchors and label in keyed:
                continue
            require(
                label not in self.anchors and self.sources.get(src),
                "locator",
                "Missing or duplicate destination",
                key=label,
            )
            n = self.sources[src][0]
            self.anchors[label] = n
            self.pages[n - 1].anchors.append(label)
        missing = {b.src for _, _, bs in self.s.chapters for b in bs} - self.sources.keys()
        require(not missing, "coverage", "Unplaced manuscript blocks", sources=sorted(missing))
        require(
            not self.refs - self.anchors.keys(),
            "reference",
            "Missing targets",
            ids=sorted(self.refs - self.anchors.keys()),
        )
        require(
            not self.s.ids - self.anchors.keys(),
            "reference",
            "Unplaced anchor",
            ids=sorted(self.s.ids - self.anchors.keys()),
        )
        require(
            {k: len(v["placements"]) for k, v in self.tables.items()} == self.s.table_rows,
            "coverage",
            "Table data coverage failed",
        )

    def floatable(self, b):
        return (
            b.kind == "art"
            and self.layouts.get(b.src, b.attr["layout"]) in FLOATS
            and b.attr.get("float") != "no"
            and "heading" not in b.attr
        )

    def arrange(self, blocks):
        """Apply chosen floats: each moved picture follows the next k plain blocks."""
        if not self.floats:
            return blocks
        blocks = list(blocks)
        for i in range(len(blocks) - 1, -1, -1):
            b = blocks[i]
            k = self.floats.get(b.src, 0)
            if not k:
                continue
            j = i + 1
            while j < len(blocks) and j - i <= k and not stops(blocks[j]):
                j += 1
            blocks.insert(j - 1, blocks.pop(i))
        return blocks

    def places(self, src):
        """How many plain blocks a picture can move past before the next section or picture.
        A place directly below a heading or label would part it from its text."""
        for _, _, blocks in self.s.chapters:
            for i, b in enumerate(blocks):
                if b.src == src:
                    run = takewhile(lambda c: not stops(c), blocks[i + 1 :])
                    return [
                        k
                        for k, c in enumerate(run, 1)
                        if c.kind not in HEADINGS and not is_label(c)
                    ]
        return []

    def pointers(self, src, k):
        """Positional phrases in the block before a moved picture and the k it moved past.

        "The map overleaf" was written for the manuscript order; after the move it can
        point at the wrong page, so each one is listed for a person to check.
        """
        for _, _, blocks in self.s.chapters:
            for i, b in enumerate(blocks):
                if b.src != src:
                    continue
                near = blocks[max(0, i - 1) : i] + blocks[i + 1 : i + 1 + k]
                return [
                    dict(source=c.src, phrase=m.group(0))
                    for c in near
                    if not stops(c)
                    for m in POINTERS.finditer(c.text)
                ]
        return []

    def float_art(self, prior):
        """Fill pages left sparse by a following full-page picture.

        For each sparse page, try moving the picture that forced the break past one to
        eight of the blocks after it. Keep the move that most reduces the empty space on
        sparse pages without adding pages; otherwise leave the picture where it was.
        """
        from .sparse import THRESHOLD, sparse_pages

        def cost():
            rows = sparse_pages(self)
            return len(self.pages), sum(THRESHOLD - r["fill_pct"] / 100 for r in rows), rows

        art = {
            b.src: b
            for _, _, blocks in self.s.chapters
            for b in blocks
            if self.floatable(b) and b.src not in self.floats
        }
        tried = set()
        for _ in range(8):
            pages, gap, rows = cost()
            target = None
            for row in rows:
                for src, b in art.items():
                    first = self.sources.get(src, [0])[0]
                    if src not in tried and row["page"] < first <= row["page"] + 2:
                        target = (row, src)
                        break
                if target:
                    break
            if not target:
                return
            row, src = target
            tried.add(src)
            best = (pages, gap, 0)
            for k in (k for k in self.places(src) if k <= 8):
                self.floats[src] = k
                self.pass_once(prior)
                n, value, _ = cost()
                if n <= pages and value < best[1] - 0.01:
                    best = (n, value, k)
            if best[2]:
                self.floats[src] = best[2]
                self.floated.append(
                    dict(
                        source=src,
                        art=art[src].attr["slot"],
                        page=row["page"],
                        fill_before=row["fill_pct"],
                        blocks_moved=best[2],
                        check=self.pointers(src, best[2]),
                    )
                )
            else:
                self.floats.pop(src, None)
            self.pass_once(prior)

    def balance(self, prior):
        # Search the smallest section-level adjustment that improves a
        # short continuation. Every candidate reflows the complete source.
        def penalty():
            return sum(
                (self.d.top + 143 - p.y) ** 2
                for p in self.pages
                if p.kind == "continuation" and p.y < self.d.top + 143
            )

        keys = list(
            dict.fromkeys(
                p.section
                for p in self.pages
                if p.kind == "continuation"
                and p.y < self.d.top + 143
                and p.section not in self.d.scale
            )
        )
        for key in keys:
            size = self.used_scale.get(key, 1)
            before = penalty()
            best = before
            selected = 0
            n = len(self.pages)
            for amount in (0.01, 0.02, 0.03, 0.04):
                scale = round(size * (1 - amount), 4)
                if scale < 0.89:
                    break
                self.fitted[key] = scale
                self.pass_once(prior)
                value = penalty()
                self.trials.append(
                    dict(
                        section=key,
                        scale=scale,
                        pages=len(self.pages),
                        short_page_cost=round(value),
                    )
                )
                if value < best and len(self.pages) <= n:
                    selected = scale
                    best = value
                    if before - best > 900:
                        break
            if selected:
                self.fitted[key] = selected
            else:
                self.fitted.pop(key, None)
            self.pass_once(prior)

    def build(self):
        """Compose the book as if no spread were approved, so that locking a spread cannot
        change it. identity.locks compares the approved spreads with the result."""
        types = [self.primary, *self.appearances.values(), *self.sheet_types.values()]
        designs = [self.s.design, *(t.d for t in types)]
        locks = self.s.design.locks
        try:
            for d in designs:
                d.locks = {}
            return self.settle()
        finally:
            for d in designs:
                d.locks = locks

    def settle(self):
        prior = {}
        seen = set()
        for i in range(12):
            self.pass_once(prior)
            if i == 1 and self.d.balance:
                self.balance(prior)
            if i == 1 and self.d.float_art:
                self.float_art(prior)
            self.history.append(
                dict(
                    pages=len(self.pages),
                    moved=sum(prior.get(k) != v for k, v in self.anchors.items()),
                )
            )
            if self.anchors == prior:
                from .repair import repair

                require(
                    set(self.d.paragraph_fit) <= set(self.paragraph_args),
                    "paragraph",
                    "Unknown paragraph leading exception",
                )
                repair(self)
                from .spreads import optimize

                if self.d.breaks:
                    require(
                        set(self.d.breaks) <= set(self.paragraph_args),
                        "break",
                        "Unknown paragraph in break choice",
                    )
                    self.turn_before.update(s for s, n in self.d.breaks.items() if not n)
                    self.line_turns = {s: n for s, n in self.d.breaks.items() if n > 0}
                    self.pass_once(prior)
                    require(prior == self.anchors, "break", "A forced break changed a destination")
                optimize(self)
                from .finishing import finish

                finish(self)
                direct(self)
                return self
            identity = digest(self.anchors)
            require(identity not in seen, "convergence", "Reference cycle", history=self.history)
            seen.add(identity)
            prior = self.anchors
        require(False, "convergence", "Could not stabilize page references", history=self.history)
