"""Streaming pages, word-safe break choices, keeps and measured table continuation."""

import math
import re
from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import accumulate, groupby
from typing import NamedTuple

from reportlab.pdfbase import pdfmetrics

from ..model import require
from ..wording import wording
from .paragraph import describe
from .source import LINK, NOTE, REF, SUP, Block, auto_style
from .tables import typeset
from .type import TARGET, Box, Glyph, Origin, Runs, trace

# Space above the first footnote on a page: gap, rule and gap.
FOOT_RULE = 12
LIST_STEP = 16
ROW_LINES = 3  # lines of a broken table row that must fit on a page
RAISED = re.compile("[" + "0123456789".translate(SUP) + "]")


def raised(ops):
    """How many raised digits these drawn lines hold. A footnote's marker is found by how
    many come before it in its text, as a raised digit can also be typed, as in 10³."""
    return sum(len(RAISED.findall(word)) for op in ops if op[0] == "line" for _, _, word in op[6])


def split_row(box, room, widths, notes=(), depth=lambda notes: 0):
    """Cut a table row so its first part fits in room, between lines of text.

    Each cell's text is moved to the top of the row first, so a short cell is not left
    in the middle of the cut. notes are (footnote, column, raised digits before its marker)
    and depth gives the space footnotes take: those whose markers are in the first part
    must fit with it. Returns a (part, its notes) pair for each part, or None when fewer
    than ROW_LINES lines fit. Every part keeps the band and the last keeps the rule. There
    is one part when the text fits once the row's spare height is taken out.
    """
    pad = 3
    edges = [sum(widths[:j]) for j in range(len(widths))]
    lines = [op for op in box.ops if op[0] == "line"]
    rects = [op for op in box.ops if op[0] == "rect"]
    band = [r for r in rects if r[2] == 0 and abs(r[4] - box.h) < 0.01]
    rule = [r for r in rects if r not in band]

    def top(op):
        return op[2] - 0.8 * op[3]

    def bottom(op):
        return op[2] + 0.3 * op[3]

    def column(op):
        return max(j for j, e in enumerate(edges) if op[1] >= e - 0.01)

    lift = {}
    for op in lines:
        j = column(op)
        lift[j] = min(lift.get(j, top(op)), top(op))
    lines = [(op[0], op[1], op[2] - lift[column(op)] + pad, *op[3:]) for op in lines]
    cuts = sorted({bottom(op) for op in lines}, reverse=True)
    for cut in cuts:
        if cut + pad > room or any(
            bottom(op) > cut + 0.01 and top(op) < cut - 0.01 for op in lines
        ):
            continue
        head = [op for op in lines if bottom(op) <= cut + 0.01]
        before = [raised(op for op in head if column(op) == j) for j in range(len(widths))]
        here = [n for n in notes if n[2] < before[n[1]]]
        if cut + pad + depth(here) <= room:
            break
    else:
        return None
    rest = [op for op in lines if op not in head]
    if rest and len({op[2] for op in head}) < ROW_LINES:
        return None
    parts = [(Box(cut + pad), head, 0, here)]
    if rest:
        shift = min(top(op) for op in rest) - pad
        later = [(note, j, nth - before[j]) for note, j, nth in notes if nth >= before[j]]
        parts.append((Box(max(bottom(op) for op in rest) - shift + pad), rest, shift, later))
    for part, ops, dy, _ in parts:
        for r in band:
            part.ops.append((r[0], r[1], 0, r[3], part.h, *r[5:]))
        part.ops.extend((op[0], op[1], op[2] - dy, *op[3:]) for op in ops)
    last = parts[-1][0]
    for r in rule:
        last.ops.append((r[0], r[1], last.h - (box.h - r[2]), *r[3:]))
    return [(part, cited) for part, _, _, cited in parts]


@dataclass
class Page:
    chapter: str
    section: str
    number: int
    x: float
    kind: str
    y: float
    box: Box = field(default_factory=Box)
    anchors: list = field(default_factory=list)
    furnished: bool = False
    # Footnotes set at the foot of this page: (x, box) pairs and the depth they reserve.
    notes: list = field(default_factory=list)
    foot: float = 0
    paired: list = field(default_factory=list)  # Where the page has two columns: see Pair.


def divide(items):
    # Partition complete paragraphs, minimizing the difference between two columns.
    total = sum(x.h for x in items)
    if len(items) < 2:
        return len(items)
    prefix = 0
    cost = []
    for i, b in enumerate(items[:-1], 1):
        prefix += b.h
        cost.append((abs(total - prefix * 2), i))
    return min(cost)[1]


BOXES = ("☐ ", "☑ ")  # A box to tick stands in place of an item's bullet.
FLOW_STYLES = {"body": "Body", "bullet": "Bullet", "number": "Number", "quote": "Quote"}


# The pages whose text runs on to the next page. All of a section's pages share one column.
TEXT_PAGES = ("chapter", "continuation", "statblock")

# What must not end a page: a turn takes these along with the block below them.
HEADINGS = ("section", "h2", "h3", "scene")
# The lists that setting a title adds to.
PLACED = ("overruns", "typography", "events", "grid_fits", "fit_log")
ITEMS = ("bullet", "number")
TAILPIECE = 89  # The depth of a chapter's closing picture and the space above it.
LABEL = re.compile(r"\*\*(?:(?!\*\*).)+\*{2,3}(?: \([^()]*\))?:?")
# A line of a diagram that a page can end with: an empty one, also within a frame, or a rule
# from side to side of the frame.
CUT = re.compile(r"[\s|│┃║]*|\s*[+├┝┠┣╞╟╠][^\s\w]+[+┤┥┨┫╡╢╣]\s*")
# One line in italics, such as the kind and rarity of an item below its name.
TAGLINE = re.compile(r"\*(?!\*)[^*]+\*")


def is_label(b):
    """Whether a paragraph is all bold, such as "**Rewards:**" or "**Mara** (if alive)", so
    that it reads as a heading."""
    return b.kind in ("body", "quote") and bool(LABEL.fullmatch(b.text.strip()))


class Title(NamedTuple):
    """A heading, ornament or label that a page can still turn above, and how to set it again:
    a heading from its box, a label as a paragraph after a block of the kind prev."""

    block: Block
    place: tuple
    marks: tuple
    logs: tuple
    box: Box | None = None
    before: float = 0
    after: float = 0
    keep: float = 0
    prev: str | None = None


class Flow:
    def __init__(self, source, typesetter):
        self.s = source
        self.t = typesetter
        self.d = d = source.design
        self.W, self.H = [x * 72 / 25.4 for x in d.trim_mm]
        self.b = d.bleed_mm * 72 / 25.4
        self.w = self.W - d.inner - d.outer
        self.limit = self.H - d.bottom
        self.changes = {}
        self.spreads = {}
        self.turn_before = set()
        self.line_turns = {}
        self.recover_space = set()
        self.table_turns = {}
        self.worksheets = {
            b.key
            for _, b in getattr(source, "headings", ())
            if b.attr.get("purpose") == "worksheet"
        }
        self.paragraph_args = {}
        self.line_cache = {}
        self.tighten = {}
        self.reset({})

    def reset(self, prior):
        self.prior = prior
        self.pages = []
        self.pg = None
        self.chapter = self.section = self.family = ""
        self.anchors = {}
        self.tables = {}
        self.events = []
        self.typography = []
        self.outline = {}
        self.used_scale = {}
        self.sources = {}
        self.noted = None
        self.overruns = []
        self.refs = set()
        self.writing = {}
        self.grid_fits = []
        self.lettering = []
        self.fit_log = []
        self.meta_art = []
        self.wraps = []
        self.adjustments = []
        self.openings = []
        self.wide_sections = set()
        self.column_gutter = 0
        self.held = []  # Headings waiting for the paragraph below: see set_held.
        self.above = (), None  # Titles with nothing below them yet: see turn.
        self.edges = {}
        self.deferred = []
        self.footnotes = []
        self.collect = None
        self.compact = False
        self.scale = 1
        self.prev = None
        self.drop = False

    def folio(self, key):
        """The target's page number, marked so that it becomes a link."""
        self.refs.add(key)
        number = self.s.targets.setdefault(key, len(self.s.targets))
        return str(self.prior.get(key, 88)) + chr(TARGET + number)

    def cite(self, m):
        number, note, src = self.s.notes[self.chapter][m[1]]
        if self.d.notes == "foot":
            require(
                self.collect is not None,
                "footnote",
                "Footnotes in this position need endnotes: set notes to 'end'",
                key=m[1],
                chapter=self.chapter,
            )
            # The raised digits before the marker, in this text as it will be drawn.
            earlier = NOTE.sub(
                lambda q: str(self.s.notes[self.chapter][q[1]][0]).translate(SUP),
                m.string[: m.start()],
            )
            self.collect.append((m[1], number, note, len(RAISED.findall(earlier))))
        return str(number).translate(SUP)

    @contextmanager
    def gathering(self):
        """Collect the footnotes cited while a block is typeset, for placing with it."""
        prior, self.collect = self.collect, []
        try:
            yield self.collect
        finally:
            self.collect = prior

    def note_box(self, key, number, note):
        size = max(7, self.metrics()[0] * self.scale * 0.8)
        role, self.t.role = self.t.role, "footnote"
        box = self.t.text(
            str(number).translate(SUP) + " " + self.styled(note, "notes"), self.w, size, size * 1.3
        )
        self.t.role = role
        box.h += 2
        require(
            box.h + FOOT_RULE < (self.limit - self.d.top) / 2,
            "footnote",
            "Footnote is longer than half a page",
            key=key,
        )
        return key, box.h, box

    def note_boxes(self, cited):
        return [self.note_box(*c[:3]) for c in cited]

    def notes_height(self, notes, ruled=None):
        """Space a set of footnotes takes on the current page, with the rule if it is first."""
        if not notes:
            return 0
        ruled = bool(self.pg.notes) if ruled is None else ruled
        return sum(h for _, h, _ in notes) + (0 if ruled else FOOT_RULE)

    def attach(self, notes):
        for key, h, box in notes:
            if not self.pg.notes:
                self.pg.foot += FOOT_RULE
            self.pg.notes.append((self.pg.x, box))
            self.pg.foot += h
            self.footnotes.append(
                dict(chapter=self.chapter, id=key, page=self.pg.number, mode="foot")
            )

    def styled(self, text, place):
        """Substitute references, then apply the design's automatic styles for place."""
        return auto_style(self.sub(text), self.d.auto_styles, place)

    def sub(self, text):
        text = NOTE.sub(self.cite, text)
        return LINK.sub(
            lambda m: m[1] + " " + self.folio(m[2]), REF.sub(lambda m: self.folio(m[1]), text)
        )

    def new(self, kind="continuation"):
        if self.column_gutter:
            from .components import next_column

            if next_column(self):
                return self.pg
        n = len(self.pages) + 1
        frame, inner, outer = self.column(kind)
        self.limit = self.H - self.d.bottom
        require(n <= 1024, "page_limit", "Exceeded 1,024 pages")
        self.w = self.W - inner - outer
        x = inner if n % 2 else outer
        self.pg = Page(
            self.chapter, self.section, n, x + (frame.shift if frame else 0), kind, self.d.top
        )
        self.pg.types = self.t
        self.pg.story_x = inner
        self.pg.story_top = self.d.top
        self.pg.story_width = self.w
        self.pg.story_height = self.limit - self.d.top
        self.pg.story_leading = frame.leading if frame else None
        self.pages.append(self.pg)
        if self.column_gutter:
            from .components import start_column

            start_column(self)
        return self.pg

    def column(self, kind="continuation"):
        """The story frame, if any, and the margins of this section's next page."""
        edits = getattr(getattr(self.s, "recipe", None), "edits", None)
        self.d = self.t.d
        frame = edits.stories.get(self.section) if edits and kind in TEXT_PAGES else None
        if frame:
            self.d = frame.settings(self)
        return frame, *self.margins(kind)

    def runs_on(self):
        """Whether the open page has the same column as this section's next page, so that
        text measured for one fits the other."""
        now = self.d
        _, inner, outer = self.column()
        self.d = now
        return abs(self.pg.story_width - (self.W - inner - outer)) < 0.01

    def text_column(self):
        """Give the rest of a picture's page the column of the section that starts on it."""
        frame, inner, outer = self.column()
        self.limit = self.H - self.d.bottom
        self.w = self.W - inner - outer
        self.pg.x = (inner if self.pg.number % 2 else outer) + (frame.shift if frame else 0)
        self.pg.story_x, self.pg.story_width = inner, self.w

    def margins(self, kind="continuation"):
        lit = self.literary and kind in TEXT_PAGES
        return (
            (self.d.literary_inner, self.d.literary_outer) if lit else (self.d.inner, self.d.outer)
        )

    def mark(self, key):
        if not key:
            return
        if key in self.anchors:
            self.repeated(key)
        self.anchors[key] = self.pg.number
        self.pg.anchors.append(key)

    def repeated(self, key):
        """Stop at a second thing with one ID. A picture's ID is the name of its file."""
        uses = [b.src for b in self.s.art if key == b.attr.get("anchor", "art-" + b.attr["slot"])]
        require(
            len(uses) < 2,
            "anchor",
            f'The picture "{key[4:]}" is used {len(uses)} times: {", ".join(uses)}. A picture can '
            "appear once in a book. To show it again, copy its file in art/ under another name",
            key=key,
            source=uses[1] if len(uses) > 1 else None,
            uses=uses,
        )
        require(False, "anchor", f'Two places have the ID "{key}". Change one of them', key=key)

    def note(self, b):
        self.sources.setdefault(b.src, []).append(self.pg.number)
        self.noted = b.src

    def side(self, side, lead=None):
        if side and (len(self.pages) % 2 == 0) != (side == "right"):
            p = self.new("vignette" if lead else "blank")
            if lead:
                p.box.art(lead, (self.W - 118) / 2, (self.H - 118) / 2, 118, 118)
            self.events.append(dict(kind=p.kind, page=p.number, reason="parity"))

    @property
    def left(self):
        return self.limit - self.pg.y - self.pg.foot

    @property
    def literary(self):
        return self.family in ("literary", "front")

    def metrics(self):
        return (
            (self.d.literary, self.d.literary_leading)
            if self.literary
            else (self.d.body, self.d.leading)
        )

    def place(self, box, b=None, before=0, after=0, keep=0, offset=0, notes=()):
        if keep and self.column_gutter:
            self.held.append((box, b, before, after, keep))
            return
        if self.held:
            self.set_held(before + box.h)  # A box or table below them. A paragraph sees to it.
        self.put(box, b, before, after, keep, offset, notes)

    def rooms(self, lines):
        """What must fit below each held heading, its space after it included, for a paragraph
        that starts with this depth of lines, and the depth of them all with those lines."""
        result = []
        for box, _, before, after, keep in reversed(self.held):
            result.insert(0, max(keep, after + lines))
            lines = before + box.h + result[0]
        return result, lines

    def set_held(self, lines=0):
        """Set the headings and ornaments held above a paragraph in two columns, in a column
        that also has room for the first lines of the paragraph, given as their depth."""
        rooms, _ = self.rooms(lines)
        held, self.held = self.held, []
        for (box, b, before, after, _), room in zip(held, rooms):
            self.put(box, b, before, after, room)

    def put(self, box, b=None, before=0, after=0, keep=0, offset=0, notes=()):
        if self.pg is None:
            self.new()
        heading = keep and b and b.kind in HEADINGS
        if heading and any(title.box is None for title in self.leading()):
            self.above = (), None  # A label above a heading does not introduce it.
        gap = self.gap(before)
        require(
            box.h + self.notes_height(notes, False) <= self.limit - self.d.top + 0.01,
            "overset",
            "Block taller than the page",
            block=b.src if b else self.section,
            height=box.h,
        )
        # A right column that starts low on the page can be too short as well.
        while (
            box.h + gap + keep + self.notes_height(notes) > self.left + 0.01
            and self.pg.y > self.d.top
        ):
            self.turn(before + box.h + keep + self.notes_height(notes, False))
            gap = self.gap(before)
        above = self.leading()
        title = self.title(b, box=box, before=before, after=after, keep=keep) if heading else None
        if b:
            # A verse, tab block or diagram can take several boxes. Its ID marks the first.
            if b.key not in self.anchors or b.src not in self.sources:
                self.mark(b.key)
            self.note(b)
        if self.column_gutter:
            from .components import TEXT, Whole

            # The label of a numbered item is a line of its own, before the item's text.
            origins = [getattr(op[6], "origin", None) for op in box.ops if op[0] == "line"]
            origin = next((o for o in origins if o != "label"), None)
            if b and b.kind not in TEXT:
                origin = Whole(before, after)
            self.pg.column_rows.append(
                (
                    len(self.pg.box.ops),
                    self.pg.x,
                    self.pg.y + gap,
                    box.h,
                    origin,
                    keep,
                    self.typography[-1] if b is None and self.typography else None,
                )
            )
        over = max(
            # Punctuation may hang a little way into the margin.
            (op[1] + offset + op[7] - self.w - 0.6 * op[3] for op in box.ops if op[0] == "line"),
            default=0,
        )
        if over > 0:
            self.overruns.append(
                dict(page=self.pg.number, source=self.noted, points=round(over, 1))
            )
        self.pg.box.add(box, self.pg.x + offset, self.pg.y + gap)
        self.pg.y += box.h + gap + after
        self.attach(notes)
        if title:
            self.add_title(above, title)

    def gap(self, before):
        """The space over a block: none where it starts a page or a column."""
        top = self.pg.columns[2] if self.column_gutter else self.d.top
        return before if self.pg.y > top else 0

    def place_now(self):
        """Where the open page or column ends, to tell whether anything follows it."""
        p = self.pg
        return p.number, len(p.box.ops), p.y

    def title(self, block, **how):
        """The heading or label about to be set, with what it takes to undo that."""
        p = self.pg
        marks = len(p.anchors), len(getattr(p, "column_rows", ()))
        return Title(block, self.place_now(), marks, self.log_lengths(), **how)

    def log_lengths(self):
        return tuple(len(getattr(self, name)) for name in PLACED)

    def leading(self):
        """The headings, ornaments and labels that end the open page or column, with nothing
        below them yet."""
        titles, end = self.above
        return titles if titles and end[0] == self.place_now() else ()

    def add_title(self, above, title):
        self.above = (*above, title), (self.place_now(), self.log_lengths())

    def room_below(self, need=0):
        """The depth below the titles directly above a block, on a page or in a column that
        starts with them, and whether they can go there. A title that opens its page stays,
        as the page is about it."""
        p, start = self.pg, self.d.top
        titles = self.leading()
        depth = p.y - titles[0].place[2] - titles[0].before if titles else 0
        if not self.passes_right(depth + need):
            start = p.columns[2]  # The right column starts level with the left.
        room = self.limit - start
        if not titles:
            return room, True
        first = titles[0]
        if first.place[2] <= start or (first.block.kind == "section" and not first.before):
            return self.left, False
        return room - depth, True

    def passes_right(self, need):
        """Whether a block this deep goes on the next page, not in a right column that starts
        too low for it, or whether the right column is the open one."""
        p = self.pg
        if not self.column_gutter or p.column_end is not None:
            return True
        return p.columns[2] > self.d.top and need > self.limit - p.foot - p.columns[2] + 0.01

    def carries(self, need):
        """Whether a block whose first part is this deep can start the next page without
        leaving a title behind: there is none above it, or it fits there below them."""
        room, free = self.room_below(need)
        return free and (need <= room + 0.01 or not self.leading())

    def turn(self, need, kind="continuation"):
        """Start the next page or column for a block whose first part is this deep. The
        titles directly above the block go with it when they all fit there."""
        titles = self.leading()
        carried = titles and self.carries(need)
        depth = self.pg.y - titles[0].place[2] - titles[0].before if carried else 0
        passes = self.column_gutter and self.pg.column_end is None
        passes = passes and self.passes_right(depth + need)
        if not carried:
            self.new(kind)
            if passes:
                self.new(kind)
            return
        page, first = self.pg, titles[0]
        _, ops, page.y = first.place
        marks, rows = first.marks
        keys = page.anchors[marks:]
        openings = [row for row in self.openings if row[0] == page.number and row[1] >= ops]
        self.openings = [row for row in self.openings if row not in openings]
        del page.box.ops[ops:], page.anchors[marks:]
        if self.column_gutter:
            del page.column_rows[rows:]
            page.column_snaps = {n: v for n, v in page.column_snaps.items() if n < rows}
        for name, end, *starts in zip(PLACED, self.above[1][1], *(t.logs for t in titles)):
            del getattr(self, name)[min(starts) : end]
        for key in keys:
            del self.anchors[key]
        for title in titles:
            self.sources[title.block.src].pop()
        self.new(kind)
        if passes:
            self.new(kind)
        for title in titles:
            self.set_again(title, openings)
        for key in keys:
            if key not in self.anchors:
                self.mark(key)
        self.events.append(
            dict(
                kind="keep_heading", page=page.number, source=first.block.src, headings=len(titles)
            )
        )

    def leads_in(self, b, rows):
        """Whether a paragraph of one line belongs with what follows: it ends with a colon,
        or is the line in italics below a heading."""
        if b.kind not in ("body", "quote") or self.literary or len(rows) != 1:
            return False
        text = b.text.strip()
        titles = [title.block for title in self.leading()] + [held[1] for held in self.held]
        return text.rstrip("*_").endswith(":") or bool(
            titles and titles[-1].kind in HEADINGS and TAGLINE.fullmatch(text)
        )

    def set_again(self, title, openings):
        b, start = title.block, len(self.pg.box.ops)
        if title.box is None:
            now = self.prev, self.drop, self.t.role
            self.prev, self.drop, self.t.role = title.prev, False, b.kind
            self.para(b)
            self.prev, self.drop, self.t.role = now
            return
        self.put(title.box, b, title.before, title.after, title.keep)
        if b.kind == "section" and openings:
            end = len(self.pg.box.ops)
            self.openings.append((self.pg.number, start, end, self.pg.y, *openings.pop(0)[4:]))

    def refit(self, args, layout, lead):
        from .paragraph import attainable, quality

        _, width, size, *_ = args

        def score(lines, pt):
            return quality(describe(self.t, lines, width, pt, "", "optimized"))

        original = score(layout, size)
        if not original[0]:
            return None
        best = (original[0], 0, original[1])
        chosen = None
        for amount in (0.004, 0.008, 0.012, 0.016, 0.02):
            for sign in (1, -1):
                pt = round(size * (1 + amount * sign), 4)
                if lead < pt * 1.12 or pt < 8:
                    continue
                if not attainable(self.t, (*args[:2], pt, *args[3:]), len(layout)):
                    continue
                lines, reason = self.t.paragraph(*args[:2], pt, *args[3:], False)
                if len(lines) != len(layout) or reason != "optimized":
                    continue
                flags, spaces = score(lines, pt)
                if flags == 0 and (flags, amount, spaces) < best:
                    chosen, best = pt, (flags, amount, spaces)
            if not best[0]:
                break
        return chosen

    def note_rows(self, rows, notes):
        """Typeset each cited note and attach it to the line that carries its marker."""
        need = [[] for _ in rows]
        if not notes:
            return need
        reached = list(accumulate(raised(row.ops) for row in rows))
        for key, number, note, nth in notes:
            i = bisect_right(reached, nth)
            require(i < len(rows), "footnote", "Footnote marker was not set", key=key)
            need[i].append(self.note_box(key, number, note))
        return need

    def endnotes(self, name):
        notes = sorted(self.s.notes.get(name, {}).items(), key=lambda kv: kv[1][0])
        if self.d.notes != "end" or not notes:
            return
        self.minor(Block("h2", wording(self.d.hyphen_language).notes, src=notes[0][1][2]))
        for key, (number, note, src) in notes:
            self.para(
                Block("number", note, {"label": f"{number}.", "level": 0, "note": key}, src=src)
            )
            self.footnotes.append(dict(chapter=name, id=key, page=self.pg.number, mode="end"))
        self.prev = "number"

    def keep_sequence(self, items, j):
        """Budget a heading, a cue and the opening or final pair of entries."""
        from .quality import read_cue

        if self.pg.y <= self.d.top or self.prev in {"h2", "h3"} or self.section in self.worksheets:
            return
        k = j
        heading = items[k].kind in ("h2", "h3")
        if heading:
            k += 1
        if k + 1 >= len(items):
            return
        first = items[k]
        following = items[k + 1]
        if read_cue(first) and following.kind in ("body", "quote"):
            stop = k + 2
            partial = True
        else:
            lead = first.kind == "body" and first.text.rstrip("* ").endswith(":")
            if lead:
                k += 1
            kind = items[k].kind
            if kind not in ("bullet", "number"):
                return
            end = k
            while end < len(items) and end <= k + 3 and items[end].kind == kind:
                end += 1
            run = end - k
            start = k == 0 or items[k - 1].kind != kind
            if not start and run != 2:
                return
            if start and run < 3 and not lead and not heading:
                return
            stop = k + min(3 if run == 3 else 2, run)
            partial = False
        group = items[j:stop]
        if any(
            v.src in self.turn_before
            or v.src in self.line_turns
            or v.src in self.changes
            or "{{" in v.text
            or "[^" in v.text
            for v in group
        ):
            return
        edits = getattr(getattr(self.s, "recipe", None), "edits", None)
        if edits and any(
            v.src in edits.paragraph_leading or v.src in edits.heading_turns for v in group
        ):
            return
        size, step = self.metrics()
        size *= self.scale
        step = self.pg.story_leading or step * self.scale
        space = 0
        for v in group:
            if v.kind in ("h2", "h3"):
                space += step * 2.2
                continue
            face = "i" if v.kind == "quote" else "r"
            width = self.w - (
                0
                if v.kind == "body"
                else (20 if v.kind == "number" else 16) + LIST_STEP * v.attr.get("level", 0)
            )
            if width < 60:
                return
            lines = len(self.t.lines(v.text, width, size, step, face))
            if partial and v is following:
                lines = min(2, lines)
            space += lines * step + (5 if v.kind == "body" else 3)
        if self.left + 3 < space <= self.pg.story_height * 0.44 and self.carries(space):
            self.events.append(
                dict(
                    kind="sequence_keep",
                    page=self.pg.number,
                    source=items[j].src,
                    through=group[-1].src,
                )
            )
            self.turn(space)

    def para(self, b):
        if b.src in self.turn_before and self.pg.y > self.d.top:
            self.new()
        if self.held and self.rooms(0)[1] > self.left:
            self.set_held()  # On to the next column first: line spacing can differ by page.
        logs = self.log_lengths()
        size, lead = self.metrics()
        size *= self.scale
        nominal = size
        edits = getattr(getattr(self.s, "recipe", None), "edits", None)
        lead = self.pg.story_leading or lead * self.scale
        # Long paragraphs in wide single-column manuals need greater baseline separation.
        recipe = getattr(self.s, "recipe", None)
        if (
            recipe
            and recipe.sections.get(self.section, recipe.template).collection == "reference"
            and self.d.finish_pages
            and not (self.d.keep_breaks or self.pg.story_leading or self.d.breaks)
            and b.kind in ("body", "bullet", "number")
            and len(b.text.split()) >= 55
            and self.w >= size * 29
            and b.src not in self.d.paragraph_fit
            and not (edits and b.src in edits.paragraph_leading)
        ):
            target = max(lead, min(lead * 1.17, 1.58 * size))
            if target > lead:
                self.events.append(dict(kind="reading_leading", source=b.src, old=lead, new=target))
                lead = target
        if edits and b.src in edits.paragraph_leading:
            lead = edits.paragraph_leading[b.src]
            require(
                lead >= size * 1.12 and b.src not in self.d.keep_breaks,
                "leading",
                "Check line spacing and paragraph locks",
            )
        lead = max(size * 1.12, lead * self.d.paragraph_fit.get(b.src, 1))
        if self.pg and self.pg.number in self.tighten and not self.drop:
            lead = max(1.12 * size, lead * self.tighten[self.pg.number])
        with self.gathering() as notes:
            text = self.styled(b.text, "notes" if "note" in b.attr else "text")
        source_text = text
        literary = self.literary
        gap = 0 if literary else (2 if self.compact else 5)
        indent = self.d.indent if literary and self.prev == "body" else 0
        x = 0
        w = self.w
        f = "r"
        level = b.attr.get("level", 0)
        if b.kind in ("bullet", "number", "quote"):
            # Items hang: wrapped lines align with the text, not the marker. Each level
            # steps in by LIST_STEP; numbers get a wider column than bullets.
            x = (18 if b.kind == "number" else 14) + LIST_STEP * level
            w -= x + 2
            gap = 1 if self.compact else 3
            indent = 0
        if self.pg.number in self.recover_space and not self.drop:
            # Coordinate text spacing with table clearance in a guarded trial.
            # Respect explicit leading and never stack two tightening decisions.
            if (
                self.pg.number not in self.tighten
                and b.src not in self.d.paragraph_fit
                and not (edits and b.src in edits.paragraph_leading)
            ):
                lead = max(1.12 * size, lead * 0.965)
            gap = max(0, gap - 1)
        if b.kind == "quote":
            f = "i"
        if (
            b.kind == "body"
            and self.prev in ("bullet", "number", "quote")
            and not literary
            and self.pg is not None
            and self.pg.y > self.d.top
        ):
            # A list or quotation ends with as much space as it starts with: the paragraph
            # gap, not the tighter gap between its own items.
            titles = self.leading()
            self.pg.y += gap - (1 if self.compact else 3)
            if titles:  # A label in the quotation still stands directly above.
                self.above = titles, (self.place_now(), self.above[1][1])
        drop = (
            self.drop
            and b.kind == "body"
            and self.d.drop_caps
            and len(text) > 1
            and text[0].isalpha()
        )
        self.drop = False
        shift = 0
        if drop and self.t.width_of(text, size) <= w:
            drop = False  # One line has no room for a large initial.
        if drop:
            cap = lead * 3.64
            letter = text[0]  # The text can open with a link, so not always b.text[0].
            shift = self.t.width_of(letter, cap) + 2
            initial = self.t.text(letter, shift, cap, cap, "r", "left", self.d.gilt)
            text = text[1:]
            indent = 0
        reference_drop = shift
        if drop and self.d.optical and self.d.composer != "legacy":
            font = self.t.faces["r"]
            bounds = font.get_glyph_extents(font.get_nominal_glyph(ord(letter)))
            if bounds and bounds.width > 0 and bounds.height < 0:
                depth = min(
                    3,
                    len(
                        self.t.wrap(
                            text,
                            round(w, 4),
                            size,
                            f,
                            indent,
                            shift,
                            "justify",
                            0,
                            self.d.hyphenate,
                        )
                    ),
                )
                height = font.get_glyph_extents(font.get_nominal_glyph(ord("H"))).y_bearing
                expected = (
                    ((depth - 1) * lead + size * height / font.face.upem)
                    * bounds.width
                    / -bounds.height
                )
                shift = min(shift, expected + 2.3)
        args = (text, round(w, 4), size, f, indent, shift, reference_drop)
        shorter = self.changes.get(b.src) == "shorten"
        layout, reason = self.t.paragraph(*args, shorter)
        if (
            self.d.version in ("1.0", "1.1")
            and self.d.rhythm
            and self.d.expansion
            and self.d.optical
            and not (drop or shorter)
            and reason == "optimized"
            and b.src not in self.d.keep_breaks
        ):
            # Keep the line grid stable. Search a small range of optical sizes only on flagged paragraphs.
            fits = self.t.fit_cache
            key = ("refit", args, lead)
            if key not in fits:
                fits[key] = self.refit(args, layout, lead)
            chosen = fits[key]
            if chosen:
                self.fit_log.append(
                    dict(source=b.src, original_pt=size, chosen_pt=chosen, leading_pt=lead)
                )
                size = chosen
                args = (*args[:2], size, *args[3:])
                layout, reason = self.t.paragraph(*args, False)
            if self.d.version == "1.1" and self.d.refine_endings:
                from .paragraph import settle

                key = ("settle", args)
                if key not in fits:
                    fits[key] = settle(self.t, args, layout, reason)
                layout, reason = fits[key]
        if (
            self.d.version == "1.1"
            and self.d.composer == "quality"
            and self.d.refine_endings
            and self.d.copyfit_limit
            and self.d.rhythm
            and self.d.expansion
            and self.d.optical
            and not shorter
            and reason == "optimized"
            and b.src not in self.d.keep_breaks
        ):
            from .paragraph import copyfit

            polish = bool(self.d.finish_pages or (edits and b.src in edits.polish))
            fits = self.t.fit_cache
            key = ("copyfit", args, lead, polish)
            if key not in fits:
                result = copyfit(self.t, args, layout, lead)
                if not result and polish:
                    result = copyfit(self.t, args, layout, lead, additional_fit=True)
                fits[key] = result
            if fitted := fits[key]:
                pt, trial = fitted
                self.fit_log.append(
                    dict(
                        source=b.src,
                        original_pt=size,
                        chosen_pt=pt,
                        leading_pt=lead,
                        method="copyfit",
                        before_lines=len(layout),
                        after_lines=len(trial),
                    )
                )
                layout, size = trial, pt
                args = (*args[:2], size, *args[3:])
        self.paragraph_args[b.src] = args
        if (
            self.changes.get(b.src) == "keep"
            and len(layout) * lead > self.left
            and self.pg.y > self.d.top
        ):
            self.turn(len(layout) * lead)
        if reason not in ("optimized", "legacy"):
            shift = reference_drop
        rows = self.t.rows(layout, size, lead)
        if self.d.version == "1.1" and size != nominal:
            # Size changes must not move a line off its original baseline.
            for row in rows:
                row.ops = [
                    (k, u, v + (nominal - size) * 0.291, *rest) for k, u, v, *rest in row.ops
                ]
        else:
            nominal = size
        origin = Origin(source_text, w, size, lead, f, "justify", self.d.ink, indent=indent)
        origin.flow, origin.left, origin.after = FLOW_STYLES[b.kind], x, gap
        if b.src in self.s.web_sources:
            origin.url = self.s.web_sources[b.src]["url"]
        if b.kind in ("bullet", "number"):
            origin.flow += f" {level + 1}" if level else ""
        elif b.kind == "body" and literary and not indent:
            origin.flow = "Body first"
        origin.initial = drop
        for row in rows:
            trace(row, origin)
        # The opening cap mutates its measurements. Only reuse unmodified rows.
        key = (b.src, id(layout), w, size, reason)
        if drop or key not in self.line_cache:
            measurements = describe(self.t, layout, w, size, b.src, reason)
            if not drop and len(self.line_cache) < 16000:
                # Retain the layout while its identity is used as the key.
                self.line_cache[key] = (layout, measurements)
        else:
            measurements = self.line_cache[key][1]
        require(rows, "copy", "Empty paragraph", source=b.src)
        if drop:
            opening = self.t.opening(rows[0], self.d.opening_caps)
            if opening:
                origin.caps = (opening["count"], opening["scale"], opening["tracking"])
                first = measurements[0]
                first["opening_caps"] = opening
                ratio = first["space_ratio"] = opening["space_ratio"]
                first["flags"] = [k for k in first["flags"] if k not in ("loose", "tight")]
                if ratio > 1.6 and not first["last"]:
                    first["flags"].append("loose")
                if ratio < 0.82:
                    first["flags"].append("tight")
            depth = min(len(rows), 3)
            if depth < 3:
                cap = lead * (depth - 0.43) / 0.704
                # A narrow letter such as I can be wider than the room its ink needs.
                initial = self.t.text(letter, shift + cap, cap, cap, "r", "left", self.d.gilt)
            if self.d.optical:
                # Align the painted top and bottom using the actual cap bounds.
                font = self.t.faces["r"]
                bounds = font.get_glyph_extents(font.get_nominal_glyph(ord(letter)))
                height = font.get_glyph_extents(font.get_nominal_glyph(ord("H"))).y_bearing
                upem = font.face.upem
                if bounds and bounds.width > 0 and bounds.height < 0:
                    cap = min(
                        ((depth - 1) * lead * upem + size * height) / -bounds.height,
                        (shift - 1.6) * upem / bounds.width,
                    )
                    offset = -bounds.x_bearing * cap / upem
                    # A tail, as on Q, ends on the last line's baseline instead of below it.
                    baseline = (
                        (depth - 0.5) * lead
                        + 0.291 * size
                        + (bounds.y_bearing + bounds.height) * cap / upem
                    )
                    initial = self.t.text(letter, shift + cap, cap, cap, "r", "left", self.d.gilt)
                    measurements[0]["initial"] = dict(
                        size=round(cap, 3),
                        depth=depth,
                        offset=round(offset, 3),
                        ink_gap=round(shift - bounds.width * cap / upem, 3),
                    )
                    initial.ops = [
                        (k, u + offset, v + baseline - (depth - 0.5) * lead - 0.291 * size, *args)
                        for k, u, v, *args in initial.ops
                    ]
            # Align the initial to baseline three while leaving the body line grid intact.
            trace(initial, "initial")
            rows[0].ops[:0] = [
                (k, u, v + (depth - 0.5) * lead + 0.291 * size - 0.791 * cap, *args)
                for k, u, v, *args in initial.ops
            ]
        if b.kind == "bullet" and not b.text.startswith(BOXES):
            mid = lead * 0.51
            if level == 1:
                rows[0].rect(-10, mid - 0.35, Glyph(5), 0.7, self.d.gilt)
            else:
                rows[0].dot(-8, mid, Glyph(1.6 if level == 0 else 1.1), self.d.gilt)
        if b.kind == "number":
            # The label shares the first line's baseline and ends just before the text.
            at = next(i for i, op in enumerate(rows[0].ops) if op[0] == "line")
            _, lx, ly, pt, track, color, *_ = rows[0].ops[at]
            label = origin.label = b.attr["label"]
            width = self.t.width_of(label, pt, f, track)
            # Before the line, so the label reads first in the PDF text.
            rows[0].ops.insert(
                at,
                (
                    "line",
                    -5 - width,  # Level with the other labels when a quotation mark hangs out.
                    ly,
                    pt,
                    track,
                    color,
                    Runs([(0, f, label)], 1.0, "label"),
                    width,
                ),
            )
        requested = self.line_turns.get(b.src)
        need = self.note_rows(rows, notes)

        writing = (
            18
            if self.section in self.worksheets
            and b.kind in ("bullet", "number")
            and self.limit - self.d.top >= 3 * lead + 18
            else 0
        )

        def fits(count):
            extra = sum(h for row in need[:count] for _, h, _ in row)
            if extra and not self.pg.notes:
                extra += FOOT_RULE
            reserve = writing if count == len(rows) else 0
            return count * lead + extra + reserve <= self.left + 0.001

        # In two columns a paragraph of three lines moves whole, as any cut leaves one alone.
        # The repair step tries to make room for one that is short of a single line.
        first = 3 if len(rows) == 3 else min(len(rows), 2)
        label = len(rows) <= 2 and not notes and (is_label(b) or self.leads_in(b, rows))
        if self.column_gutter:
            if first == 3 and self.rooms(2 * lead)[1] <= self.left < self.rooms(3 * lead)[1]:
                self.events.append(dict(kind="paragraph_moved", source=b.src, page=self.pg.number))
            self.set_held(first * lead + (writing if first == len(rows) else 0))
        while rows:
            above = self.leading()
            title = self.title(b, prev=self.prev)._replace(logs=logs)
            count = min(len(rows), int((self.left + 0.001) / lead))
            while count > 0 and not fits(count):
                count -= 1
            if requested:
                require(
                    (3 if drop else 2) <= requested <= min(count, len(rows) - 2),
                    "break",
                    "Break would leave a single line or overflow",
                    source=b.src,
                )
                count = requested
                requested = None
            if count < (least := min(len(rows), 3 if drop else 2)):
                cited = [note for row in need[:least] for note in row]
                self.turn(least * lead + self.notes_height(cited, False))
                continue
            if len(rows) - count == 1:
                if count >= 3:
                    count -= 1
                elif self.column_gutter:
                    self.turn(len(rows) * lead)
                    continue
            self.note(b)
            if self.d.baseline_step and not drop:
                origin = self.d.top + 0.5 * lead + 0.291 * nominal
                baseline = self.pg.y + lead * 0.5 + nominal * 0.291
                delta = (origin - baseline) % self.d.baseline_step
                if (
                    0.001 < delta <= self.d.baseline_tolerance
                    and min(count, len(rows)) * lead + delta <= self.left
                ):
                    self.grid_fits.append(
                        dict(page=self.pg.number, source=b.src, offset=round(delta, 4))
                    )
                    self.pg.y += delta
                    if self.column_gutter:
                        self.pg.column_snaps[len(self.pg.column_rows)] = delta
            for row, detail in zip(rows[:count], measurements[:count], strict=True):
                self.typography.append(
                    {
                        **detail,
                        "section": self.section,
                        "page": self.pg.number,
                        "baseline": round(self.pg.y + lead * 0.5 + nominal * 0.291, 3),
                    }
                )
                self.place(row, offset=x)
            for row in need[:count]:
                self.attach(row)
            need = need[count:]
            measurements = measurements[count:]
            rows = rows[count:]
            if rows:
                self.events.append(dict(kind="paragraph_split", source=b.src, page=self.pg.number))
                self.new()
                drop = False
        if writing:
            self.pg.box.rect(self.pg.x + x, self.pg.y + writing - 4, w, 0.45, self.d.rule)
            self.events.append(
                dict(kind="writing_space", source=b.src, page=self.pg.number, points=writing)
            )
            self.pg.y += writing
        self.pg.y += gap
        # Three bold lines in a row are a list, not labels.
        if label and sum(t.box is None for t in above) < 2:
            self.add_title(above, title)
            if self.column_gutter:
                # The last page's columns are not evened by a turn below a label.
                *row, _, detail = self.pg.column_rows[-1]
                self.pg.column_rows[-1] = (*row, 1, detail)

    def table(self, b, closing=None):
        # Each row carries the footnotes cited in it; the caption's and header's go
        # with the first part of the table.
        rows, cited_in = [], []
        for row in b.body:
            cells, places = [], []
            for j, cell in enumerate(row):
                with self.gathering() as cited:
                    cells.append(self.styled(cell, "tables"))
                places += [(self.note_box(*c[:3]), j, c[3]) for c in cited]
            rows.append(cells)
            cited_in.append(places)
        size, (widths, boxes, extra) = self.set_table(b, rows)
        # Tall rows may be cut in two below; work on copies. row_of maps each box back to
        # its manuscript row, so a cut row is still one row in the report.
        boxes, row_of = list(boxes), list(range(len(boxes)))
        room = self.limit - self.d.top

        def notes_in(j):
            return [note for note, _, _ in cited_in[j]]

        def broken(j, space, ruled):
            """Row j made to fit in space, whole or cut, with the footnotes it cites there."""
            return split_row(
                boxes[j],
                space,
                widths,
                cited_in[j],
                lambda here: self.notes_height([note for note, _, _ in here], ruled),
            )

        stats = self.tables[b.src] = dict(
            widths=[round(v, 2) for v in widths],
            rows=len(rows) - 1,
            headers=[],
            placements=[],
            size=size,
            **{**extra, "regions": []},
        )
        with self.gathering() as cited:
            caption = (
                self.t.text(self.sub(b.text), self.w, size + 1, None, "i") if b.text else Box()
            )
        caption_notes = self.note_boxes(cited)
        if self.column_gutter:
            # Only a table that fits is set in a column. It is not divided there.
            whole = 5 + caption.h + sum(q.h for q in boxes)
            self.set_held(whole)
            while whole > self.left and self.pg.y > self.d.top:
                self.turn(whole)
            opening_row = len(self.pg.column_rows)
        # Keep a short final paragraph with its table when it would otherwise
        # be stranded at the top of a continuation.
        if closing and self.d.balance:
            point, lead = self.metrics()
            with self.gathering():
                note = self.t.text(
                    self.sub(closing.text), self.w, point * self.scale, lead * self.scale
                )
            table_height = caption.h + sum(q.h for q in boxes) + 12 + (2 if caption.h else 0)
            if (
                table_height <= self.left < table_height + note.h <= self.limit - self.d.top
                and note.h <= 143
                and self.carries(table_height + note.h)
            ):
                self.events.append(dict(kind="keep_table", source=b.src, page=self.pg.number))
                self.turn(table_height + note.h)
        index = 1
        header = boxes[0]
        while index < len(boxes):
            pre = (
                caption
                if index == 1
                else self.t.small(wording(self.d.hyphen_language).continued, self.w, 7)
            )
            start = pre.h + header.h + 5
            require(
                boxes[index].h > room / 2 or start + boxes[index].h <= room,
                "row_overset",
                "A row cannot fit with its header",
                source=b.src,
                row=row_of[index],
            )
            # The table starts here when its first two rows fit. A tall row, which can
            # break, only needs room for its first few lines.
            count = min(2, len(boxes) - index)
            first = 0
            tall = None
            for j, q in enumerate(boxes[index : index + count], index):
                if q.h > room / 2:
                    tall = j
                    break
                first += q.h
            short_start = (
                len(b.body[0]) >= 4
                and not b.attr.get("compact")
                and self.left < (self.limit - self.d.top) * 0.29
                and start + sum(q.h for q in boxes[index:]) > self.left
            )
            lead_notes = caption_notes + notes_in(0) if index == 1 else []
            for j in range(index, index + count if tall is None else tall):
                lead_notes = lead_notes + notes_in(j)
            opening = self.notes_height(lead_notes)
            if tall is not None:
                # Its notes only count if their markers are in the lines that fit here.
                space = self.left - start - first - opening
                ruled = bool(self.pg.notes or lead_notes)
                whole = boxes[tall].h + self.notes_height(notes_in(tall), ruled) <= space
                if notes_in(tall) and not whole and not broken(tall, space, ruled):
                    first = self.left
                first += (ROW_LINES + 1) * size * 1.16 + 12
            if (self.left < start + first + opening or short_start) and self.pg.y > self.d.top:
                self.turn(3 + start + first + self.notes_height(lead_notes, False))
            if index == 1:
                self.mark(b.key)
            self.note(b)
            self.pg.y += 3
            if pre.h:
                self.place(pre, after=2, notes=caption_notes if index == 1 else ())
            y_start = self.pg.y
            self.place(header, notes=notes_in(0) if index == 1 else ())
            stats["headers"].append(self.pg.number)
            end = index
            space = self.left
            ruled = bool(self.pg.notes)
            cut = False
            while end < len(boxes):
                notes = self.notes_height(notes_in(end), ruled)
                need = boxes[end].h + notes
                if space < need - 0.001:
                    # A row taller than half a page breaks between lines of text; the
                    # rest goes on the next page under the repeated header.
                    parts = None
                    if boxes[end].h > room / 2 and row_of[end] and not cut:
                        parts = broken(end, space, ruled)
                    if not parts:
                        break
                    boxes[end : end + 1] = [box for box, _ in parts]
                    cited_in[end : end + 1] = [places for _, places in parts]
                    row_of[end : end + 1] = [row_of[end]] * len(parts)
                    if len(parts) > 1:
                        stats.setdefault("split_rows", []).append(
                            dict(row=row_of[end], page=self.pg.number)
                        )
                        cut = True
                    continue
                space -= need
                ruled = ruled or bool(notes_in(end))
                end += 1
            if len(boxes) - end == 1 and end - index >= 3 and not cut:
                end -= 1
            if end < len(boxes) and stats.get("balance") and not cut:
                capacity = self.limit - self.d.top - header.h - 5 - 7 * 1.38
                # Split only if the entire remainder fits one following page.
                options = [
                    j
                    for j in range(index + 2, end + 1)
                    if len(boxes) - j >= 2 and sum(b.h for b in boxes[j:]) <= capacity
                ]
                if options:
                    end = min(options, key=lambda j: (abs((j - index) - (len(boxes) - j)), j))
            turn = self.table_turns.get((b.src, self.pg.number))
            if turn is not None:
                require(
                    not cut and index + 2 <= turn <= end and len(boxes) - turn >= 2,
                    "row",
                    "Cannot balance a table across this break",
                )
                end = turn
            require(end > index, "row", "Table flow made no progress", source=b.src)
            for j in range(index, end):
                self.place(boxes[j], notes=notes_in(j))
                if not j or row_of[j] != row_of[j - 1]:
                    stats["placements"].append(self.pg.number)
            stats["regions"].append(
                dict(
                    page=self.pg.number,
                    x=self.pg.x,
                    y=y_start,
                    w=self.w,
                    h=self.pg.y - y_start,
                    first=row_of[index],
                    last=row_of[end - 1],
                    rows=[0, *row_of[index:end]],
                    heights=[box.h for box in [header, *boxes[index:end]]],
                )
            )
            index = end
            if index < len(boxes):
                self.new()
        if self.column_gutter:
            from .components import Whole

            rows = self.pg.column_rows
            op, x, y = rows[opening_row][:3]
            block = Whole(3, 9, stats["regions"][0])
            rows[opening_row:] = [(op, x, y, self.pg.y - y, block, 0, None)]
        self.pg.y += 5 if self.pg.number in self.recover_space else 9

    def panel(self, b):
        # A box is placed whole, so its footnotes go on the page that holds it.
        with self.gathering() as cited:
            box, spacing = self.panel_box(b)
        self.place(box, b, notes=self.note_boxes(cited), **spacing)

    def panel_box(self, b):
        """A box at the measure in use, and how it is spaced."""
        from .boxes import alert

        if b.kind == "guide":
            inset = 18 if self.literary else 0
            box = self.t.text(
                self.styled(b.text, "boxes"),
                self.w - 2 * inset,
                10,
                14,
                "i",
                "center" if self.literary else "left",
                "#5C5241",
            )
            return box, dict(after=12, keep=32, offset=inset)
        if b.kind == "aside":
            box = Box()
            if self.d.ornament:
                mark = self.d.ornament
                box.add(self.t.text(mark, self.w, 18, 26, "i", "center", self.d.gilt))
            words = self.styled(b.text, "boxes")
            inset = 8 if self.column_gutter else 25
            box.add(self.t.text(words, self.w - 2 * inset, 10.6, 14, "i", "center"), inset)
            return box, dict(before=10, after=9)
        if b.attr.get("tone") == "alert":
            return alert(self, b), dict(before=4, after=10)
        return self.callout(b), dict(before=4, after=10)

    def callout(self, b):
        from .boxes import content, rich
        from .components import callout

        own = callout(self, b, self.look)
        if own:
            return own
        if b.kind == "bargain":
            panel = Box()
            panel.add(self.t.small(b.attr.get("title", ""), self.w - 24, 9, "center"), 12, 8)
            for row in b.body:
                label, _, words = row.lstrip("*").partition("**")
                y = panel.h + 6
                panel.add(self.t.small(label.rstrip("."), 84, 7.4), 11, y)
                panel.add(
                    self.t.text(self.styled(words.strip(), "boxes"), self.w - 116, 9.9, 12.7),
                    104,
                    y,
                )
            panel.h += 10
        else:
            inset = 0 if b.kind == "dm" else 9 if self.column_gutter else 16
            panel = Box(8)
            if b.kind == "dm" and self.d.dm_label:
                panel.add(self.t.small(self.d.dm_label, self.w, 7, "left", self.d.accent))
                panel.h += 3
            if rich(b):
                accent = self.d.accent
                panel.add(content(self, b, self.w - 2 * inset, self.d.ink, accent), inset)
                panel.h += 4
            for row in () if rich(b) else b.body:
                panel.add(
                    self.t.text(
                        self.styled(row, "boxes"),
                        self.w - 2 * inset,
                        10.3 * self.scale,
                        13.55 * self.scale,
                        "r",
                        "justify",
                    ),
                    inset,
                )
                panel.h += 4
            panel.h += 4
        bg = Box()
        if b.kind != "dm":
            bg.rect(0, 0, self.w, panel.h, self.d.pale)
        for y in (0, panel.h):
            bg.rect(0, y, self.w, 0.55, self.d.accent if b.kind == "dm" else self.d.rule)
        return bg.add(panel)

    def typeset_table(self, b):
        """The column widths of table b at the measure in use, its rows and other details."""
        with self.gathering():
            rows = [[self.styled(cell, "tables") for cell in row] for row in b.body]
        return self.set_table(b, rows)[1]

    def set_table(self, b, rows):
        """The size of the text in table b, and its columns, rows and details."""
        size = max(8.0, self.d.table * self.scale - (0.5 if b.attr.get("compact") else 0))
        style = b.attr.get("style")
        own = self.look and self.look.tables
        key = (b.src, str(rows), size, self.w, style, tuple(b.attr["_align"]), own)
        if key not in self.t.table_cache:
            from .components import table_look

            self.t.table_cache[key] = typeset(
                self.t,
                rows,
                self.w,
                size,
                b.src,
                b.attr["_align"],
                style,
                table_look(self, self.look),
            )
        return size, self.t.table_cache[key]

    def table_fits(self, b, left):
        """Whether table b could start in left points: the rule table() applies."""
        size = max(8.0, self.d.table * self.scale - (0.5 if b.attr.get("compact") else 0))
        boxes = self.typeset_table(b)[1]
        with self.gathering():
            caption = (
                self.t.text(self.sub(b.text), self.w, size + 1, None, "i") if b.text else Box()
            )
        room = self.limit - self.d.top
        start = caption.h + boxes[0].h + 5 + 3
        first = 0
        for q in boxes[1:3]:
            if q.h > room / 2:
                first += (ROW_LINES + 1) * size * 1.16 + 12
                break
            first += q.h
        wide = (
            len(b.body[0]) >= 4
            and not b.attr.get("compact")
            and left < room * 0.29
            and start + sum(q.h for q in boxes[1:]) > left
        )
        return left >= start + first and not wide, start + first

    def keep_with_table(self, lead, table):
        """Move a heading or a lead-in ('Items for sale:') to the next page with its table
        when the table cannot start below it."""
        if self.pg is None or self.pg.y <= self.d.top:
            return
        size, leading = self.metrics()
        height = 0.0
        own = self.look and self.look.headings
        with self.gathering():
            for b in lead:
                if b.kind in ("h2", "h3"):
                    title, before, after = self.minor_box(b)
                    height += title.h + (before + after if own else 15 if b.kind == "h2" else 10)
                else:
                    height += (
                        self.t.text(
                            self.styled(b.text, "text"),
                            self.w,
                            size * self.scale,
                            leading * self.scale,
                            align="justify",
                        ).h
                        + 5
                    )
        fits, need = self.table_fits(table, self.left - height)
        whole = height + need
        if (
            not fits
            and height <= self.left
            and whole <= self.limit - self.d.top
            and self.carries(whole)
        ):
            self.events.append(
                dict(kind="keep_table_lead", page=self.pg.number, source=lead[0].src)
            )
            self.turn(whole)

    def keep_with_note(self, body, note):
        if not self.d.balance or self.literary:
            return
        size, lead = self.metrics()
        with self.gathering():
            height = self.t.text(
                self.styled(body.text, "text"),
                self.w,
                size * self.scale,
                lead * self.scale,
                align="justify",
            ).h
            together = height + 9 + self.callout(note).h
        if (
            height <= self.left < together <= self.limit - self.d.top
            and height <= 150
            and self.carries(together)
        ):
            self.events.append(dict(kind="keep_note", page=self.pg.number, source=body.src))
            self.turn(together)

    def tabs(self, b):
        """Set lines whose fields sit at tab stops, with optional dot or rule leaders."""
        from .source import tab_stops
        from .type import plain

        size, lead = self.metrics()
        size *= self.scale
        lead *= self.scale
        spec = self.d.tab_sets.get(b.attr["stops"], b.attr["stops"])
        stops = tab_stops(spec, self.w)
        space = self.t.width_of("n", size)
        pitch = size * 0.5
        rows = []
        for n, line in enumerate(b.body):
            fields = [self.styled(f.strip(), "tabs") for f in line.split("\t")]
            require(
                len(fields) - 1 <= len(stops),
                "tabs",
                "A line has more tabs than there are tab stops",
                source=b.src,
                line=n + 1,
            )
            box = Box(lead)
            end = 0.0
            for j, cell in enumerate(fields):
                kind, stop, leader = stops[j - 1] if j else ("left", 0.0, None)
                width = self.t.width_of(cell, size) if cell else 0.0
                if kind == "decimal":
                    # Align on the last full stop or comma that has a digit after it.
                    mark = list(re.finditer(r"[.,](?=\d)", plain(cell)))
                    head = plain(cell)[: mark[-1].start()] if mark else plain(cell)
                    x = stop - self.t.width_of(head, size)
                else:
                    x = {"left": stop, "right": stop - width, "center": stop - width / 2}[kind]
                require(
                    (j == 0 or not cell or x >= end + space * 0.5) and x + width <= self.w + 0.5,
                    "tabs",
                    "Text runs into the next tab stop; move the stops or shorten the line",
                    source=b.src,
                    line=n + 1,
                    field=j + 1,
                )
                if not cell:
                    continue
                row = self.t.lines(cell, self.w, size, lead, hyphen=False)
                for op in row[0].ops:
                    op[6].origin.tab = (kind, stop, leader)
                require(len(row) == 1, "tabs", "A tab field must fit on one line", source=b.src)
                baseline = row[0].ops[0][2]
                if leader and j:
                    start, stopx = end + space, x - space
                    if leader == "_":
                        box.rect(start, baseline + 1, max(0, stopx - start), 0.4, self.d.rule)
                    else:
                        # Dots sit on a shared grid so they line up from line to line.
                        dot = math.ceil(start / pitch) * pitch
                        while dot <= stopx:
                            box.dot(dot, baseline - size * 0.06, Glyph(size * 0.055), self.d.ink)
                            dot += pitch
                box.add(row[0], x, 0)
                end = x + width
            rows.append(box)
        for n, box in enumerate(rows):
            last = n == len(rows) - 1
            self.place(
                box,
                b,
                before=(4 if self.compact else 7) if not n else 0,
                after=(4 if self.compact else 7) if last else 0,
                keep=lead if n == 0 and not last else 0,
            )

    def diagram(self, b):
        """Place a fenced text diagram as selectable, fixed-pitch lines."""
        self.drop = False
        # Every sign takes one place, whichever face it comes from.
        place = self.t.metrics("diagram", "0")[0]
        width = place * max(map(len, b.body))
        pt = min(9.8, (self.w - 1) / max(width, 1))
        require(pt >= 6, "diagram", "Diagram needs a wider text area", source=b.src)
        capacity = int((self.limit - self.d.top) / (pt * 1.23))
        require(capacity >= 3, "diagram", "No room for diagram")
        remaining = list(b.body)
        # A page that also holds the headings above the diagram has room for fewer lines.
        room = self.room_below()[0] - 5 if self.leading() else 0
        if 0 < room < len(remaining) * pt * 1.23 and len(remaining) * pt * 1.23 > self.left - 5:
            smaller = room / len(remaining) / 1.23
            if smaller >= max(6, pt * 0.85):
                pt = smaller
            elif len(remaining) > capacity:
                capacity = max(3, int(room / (pt * 1.23)))
        leading = pt * 1.23
        # A diagram of more than a page starts on the open page if a third of it is free.
        here = int((self.left - 10) / leading) if self.pg else 0
        if capacity < len(remaining) and self.left > (self.limit - self.d.top) / 3 and here >= 8:
            capacity = min(capacity, here)
        while remaining:
            take = min(len(remaining), capacity)
            if take < len(remaining):
                # Best cut at an empty line, or at an empty row or the end of a part of a frame.
                take = next(
                    (i for i in range(take, take // 2, -1) if CUT.fullmatch(remaining[i - 1])), take
                )
            box = Box()
            same, above = 0, None
            for line in remaining[:take]:
                same, above = (same + 1) % 6 if line == above else 0, line
                if not line:
                    box.h += leading
                    continue
                origin = Origin(line, self.w, pt, leading, "diagram", "left", self.d.ink)
                box.add(trace(self.diagram_row(line, place * pt, pt, leading, same), origin))
            self.place(box, b, before=5, after=5)
            self.events.append(
                dict(
                    kind="diagram",
                    source=b.src,
                    page=self.pg.number,
                    lines=take,
                    pt=round(pt, 2),
                    continued=take < len(remaining),
                )
            )
            del remaining[:take]
            capacity = int((self.limit - self.d.top) / leading)

    def diagram_row(self, line, place, pt, leading, cut=0):
        """A line of a diagram. A sign that its face lacks is drawn from the text face, in
        the middle of its own place, so that the columns stay in line. PDF readers such as
        PDFium skip a line that repeats the one it touches, as if it were drawn twice to look
        bold, so the text of a repeated line is cut at a place of its own."""
        known = pdfmetrics.getFont(self.t.names["diagram"]).face.charToGlyph
        runs, start = [], 0
        for found, group in groupby(line, lambda c: ord(c) in known):
            part = "".join(group)
            if found:
                first, rest = (part[:cut], part[cut:]) if not start and cut else (part, "")
                runs.append((round(start * place, 4), "diagram", first))
                if rest:
                    runs.append((round((start + cut) * place, 4), "diagram", rest))
            else:
                for n, sign in enumerate(part, start):
                    x = (n + 0.5) * place - self.t.metrics("signs", sign)[0] * pt / 2
                    runs.append((round(x, 4), "signs", sign))
            start += len(part)
        row = Box(leading)
        width = round(len(line) * place, 4)
        baseline = leading * 0.5 + pt * 0.291
        row.ops.append(("line", 0, baseline, pt, 0, self.d.ink, Runs(runs, 1.0), width))
        return row

    def verse(self, b):
        """Set lines as written, unjustified and indented. A line too long for the measure
        turns over with a deeper indent; a stanza stays on one page when it can."""
        size, lead = self.metrics()
        size *= self.scale
        lead *= self.scale
        self.drop = False
        indent, turn = (24, 14) if self.literary else (18, 12)
        gap = lead * 0.5
        stanzas = [[]]
        for line in b.body:
            if not line:
                stanzas.append([])
                continue
            with self.gathering() as notes:
                text = self.styled(line, "text")
                rows = self.t.lines(text, self.w - indent, size, lead, hyphen=False)
                if len(rows) > 1:
                    rows = self.t.lines(text, self.w - indent - turn, size, lead, hyphen=False)
            origin = Origin(text, self.w - indent, size, lead, "r", "left", self.d.ink)
            origin.flow, origin.left, origin.indent = "Verse", indent + turn, -turn
            origin.before = gap if not stanzas[-1] else 0
            box = Box()
            for k, row in enumerate(rows):
                box.add(trace(row, origin), turn if k else 0)
            stanzas[-1].append((box, self.note_boxes(notes)))
        for s, stanza in enumerate(stanzas):
            if sum(box.h for box, _ in stanza) <= 12 * lead + 0.01:
                whole = Box()
                for box, _ in stanza:
                    whole.add(box)
                stanza = [(whole, [note for _, notes in stanza for note in notes])]
            for k, (box, notes) in enumerate(stanza):
                end = k == len(stanza) - 1
                self.place(
                    box,
                    b,
                    before=gap if not k else 0,
                    after=gap if end and s == len(stanzas) - 1 else 0,
                    keep=lead if not k and not end else 0,
                    offset=indent,
                    notes=notes,
                )

    @property
    def look(self):
        """The layout that the open section has from its template, if it has one."""
        if not hasattr(self.s, "recipe"):
            return None
        from .templates import components

        return components(self.s, self.section)

    def minor_box(self, b):
        """A heading within a section, and the space above and below it."""
        from .components import minor

        own = minor(self, b, self.look)
        if own:
            title, before, after = own
        elif b.kind == "h2":
            title, before, after = self.t.small(self.sub(b.text), self.w, 9.1), 10, 5
        else:
            title, before, after = self.t.text(self.sub(b.text), self.w, 11.4, 14.2, "bi"), 5, 5
        return (title, 4, 2) if self.compact else (title, before, after)

    def minor(self, b):
        edits = getattr(getattr(self.s, "recipe", None), "edits", None)
        if (
            (b.src in self.turn_before or (edits and b.src in edits.heading_turns))
            and self.pg
            and self.pg.y > self.d.top
        ):
            self.new()
        title, before, after = self.minor_box(b)
        for op in [op for op in title.ops if op[0] == "line"][:1]:
            heading = op[6].origin
            heading.flow = "Heading 2" if b.kind == "h2" else "Heading 3"
            heading.before, heading.after = before, after
        self.place(
            title,
            b,
            before,
            after,
            keep=65 if self.literary else 40,
        )

    def heading(self, b, flow=False):
        if hasattr(self.s, "recipe"):
            from .components import heading
            from .templates import components

            title = heading(self, b, flow, components(self.s, b.key))
            self.place(title, b, 18 if flow else 0, keep=72)
            self.outline[b.key] = b.text
            self.t.role = "text"
            self.drop = self.family == "literary" and not flow
            self.prev = None
            return
        a = b.attr
        title = Box()
        self.t.role = "chapter number"
        if a.get("head"):
            title.art(a["head"], self.w / 2 - 42, 0, 84, 60)
            title.h = 75
        lit = self.literary and not flow
        if lit:
            title.h += 61 if not a.get("head") else 48
        nordic = self.d.direction == "nordic"
        ember = self.d.direction == "ember"
        align = "center" if lit or (ember and not a.get("night")) else "left"
        if a.get("kicker"):
            start = 0
            if "night" in a:
                title.dot(6, title.h + 5, 6, self.d.accent)
                title.add(
                    self.t.text(str(a["night"]), 12, 7.6, 10, "b", "center", "#FFFFFF"), 0, title.h
                )
                start = 17
                title.h -= 10
            title.add(self.t.small(a["kicker"], self.w - start, 8.4, align), start)
            title.h += 3
        self.t.role = "chapter title"
        title_size = (27 if lit else 17.5 if flow else self.d.title) * min(1, self.scale)
        title.add(
            self.t.text(
                b.text,
                self.w,
                title_size,
                title_size * 1.14,
                "display"
                if "display" in self.t.names
                else "b"
                if nordic
                else "i"
                if ember or (flow and self.d.direction == "legacy")
                else "r",
                align,
                self.d.accent
                if ember
                or (self.pg and self.pg.kind == "portrait" and self.d.direction != "legacy")
                else self.d.gilt
                if lit
                else self.d.ink,
            )
        )
        if lit:
            title.h += 18
            for x in (self.w / 2 - 80, self.w / 2 + 17):
                title.rect(x, title.h, 63, 0.55, self.d.gilt)
            if self.d.ornament:
                self.t.role = "ornament"
                title.add(
                    self.t.text(self.d.ornament, 26, 14, 17, "i", "center", self.d.gilt),
                    self.w / 2 - 13,
                    title.h - 9,
                )
            else:
                title.rect(self.w / 2 - 17, title.h, 34, 0.55, self.d.gilt)
            title.h += 18
        else:
            if nordic:
                title.rect(0, title.h + 6, self.w, 0.55, self.d.rule)
                title.rect(0, title.h + 5, 28, 2.4, self.d.accent)
            elif ember:
                cx = self.w / 2 if align == "center" else 44
                for x in (cx - 44, cx + 8):
                    title.rect(x, title.h + 7, 36, 0.7, self.d.rule)
                title.dot(cx, title.h + 7, 2, self.d.accent)
            else:
                title.rect(0, title.h + 7, 41, 0.95, self.d.gilt)
            title.h += 19
        self.place(title, b, 18 if flow else 0, keep=72)
        self.openings.append(
            (
                self.pg.number,
                len(self.pg.box.ops) - len(title.ops),
                len(self.pg.box.ops),
                self.pg.y,
                lit,
                flow,
            )
        )
        self.outline[b.key] = b.text
        self.t.role = "text"
        self.drop = lit and self.family == "literary"
        self.prev = None

    def chapter_end(self, name, options):
        self.endnotes(name)
        key = options.get("tailpiece")
        if (
            key
            and self.pg
            and self.pg.kind in ("chapter", "continuation")
            and not (
                self.d.page_balance and any(row["page"] == self.pg.number for row in self.wraps)
            )
            and self.left > (196 if self.prev == "table" else 120)
            and not (self.prev == "aside" and self.pg.kind == "chapter")
        ):
            self.pg.box.art(key, self.pg.x + self.w / 2 - 54, self.pg.y + 16, 108, 73)
            self.pg.y += TAILPIECE
            self.mark(self.tail(name))

    def tail(self, name):
        """The ID of a chapter's closing picture: the first two signs of the chapter's file
        name, or all of it when another chapter starts with the same two."""
        same = sum(chapter[:2] == name[:2] for chapter, _, _ in self.s.chapters)
        return "tail-" + (name[:2] if same == 1 else name)
