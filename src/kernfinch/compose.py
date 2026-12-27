"""Pure document layout. The renderer consumes this plan without recomposing."""

from collections import defaultdict
from dataclasses import dataclass, field
from importlib.metadata import version
from itertools import combinations

from . import __version__
from .assets import load_asset, placement
from .fonts import locate
from .grid import MINIMUM, auto_alignment, optimise, row_cost, seed
from .grid import score as grid_score
from .hyphenation import hyphenator
from .justify import SPACE_MAX, SPACE_MIN
from .model import (
    BUILTIN_FONTS,
    Document,
    Frame,
    Graphic,
    Label,
    Picture,
    Table,
    digest,
    italic_of,
    require,
)
from .typography import (
    Run,
    breaks,
    check_copy,
    face,
    measure,
    missing,
    paragraph_breaks,
    slice_spans,
)


def rect(obj):
    return (obj.x, obj.y, obj.x + obj.w, obj.y + obj.h)


def intersect(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.01 and min(a[3], b[3]) - max(a[1], b[1]) > 0.01


def free_side(left, right, top, bottom, obstacles):
    """The widest part of a band across a column that is clear of the items text wraps around."""
    segments = [(left, right)]
    for ox, oy, orr, ob in obstacles:
        if oy >= bottom or ob <= top or orr <= left or ox >= right:
            continue
        segments = [
            piece
            for a, b in segments
            for piece in ((a, min(b, ox)), (max(a, orr), b))
            if piece[1] - piece[0] > 0.01
        ]
    return max(segments, key=lambda s: s[1] - s[0], default=(left, left))


@dataclass
class Line:
    style: str
    x: float
    baseline: float
    run: Run
    ink: tuple
    source: dict
    turned: bool = False  # Runs down the page from x and baseline, not across it.

    def describe(self):
        source = self.source
        marks = source.get("emphasis", ())
        if any(len(m) > 2 for m in marks):
            # Report character styles by name, apart from plain emphasis.
            source = {k: v for k, v in source.items() if k != "emphasis"}
            plain = [list(m[:2]) for m in marks if len(m) == 2]
            source.update(
                **({"emphasis": plain} if plain else {}),
                spans=[[m[0], m[1], m[4]] for m in marks if len(m) > 2],
            )
        return {
            "style": self.style,
            "text": str(self.run.text),
            "x": round(self.x, 3),
            "baseline": round(self.baseline, 3),
            "advance": round(self.run.width, 3),
            "ink": [round(n, 3) for n in self.ink],
            **({"turn": "clockwise"} if self.turned else {}),
            **source,
        }


def fraction(value, style):
    """Width of a value from its decimal point on."""
    _, dot, rest = value.strip().partition(".")
    return measure(dot + rest, style).width if dot else 0


@dataclass
class Layout:
    doc: Document
    lines: dict = field(default_factory=lambda: defaultdict(list))
    frames: dict = field(default_factory=dict)
    stories: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)
    assets: dict = field(default_factory=dict)
    pictures: dict = field(default_factory=dict)
    tables: dict = field(default_factory=dict)
    wraps: dict = field(default_factory=lambda: defaultdict(list))
    faces: dict = field(default_factory=lambda: {k: k for k in BUILTIN_FONTS})
    dependencies: dict = field(default_factory=dict)

    def issue(self, code, page, item, message, *, severity="error", **details):
        self.issues.append(
            dict(code=code, severity=severity, page=page, item=item, message=message, **details)
        )

    @property
    def ok(self):
        return not any(i["severity"] == "error" for i in self.issues)

    def report(self, page=None, detail=False):
        require(
            page is None or 1 <= page <= len(self.doc.pages),
            "page_range",
            "Page numbers start at 1",
        )
        pages = []
        for pn, p in enumerate(self.doc.pages, 1):
            if page is not None and page != pn:
                continue
            entries = []
            for item in self.doc.objects(p):
                if not detail and isinstance(item, Graphic):
                    continue
                lines = self.lines.get((pn, item.id), [])
                entry = {"id": item.id, "kind": item.kind, "box": [item.x, item.y, item.w, item.h]}
                if isinstance(item, (Frame, Label, Table)):
                    entry.update(lines=len(lines), styles=sorted({line.style for line in lines}))
                    spaces = [line.source["space"] for line in lines if "space" in line.source]
                    if spaces:
                        # Justified word spacing, 1 = natural. Line detail gives each line's.
                        entry["word_space"] = {"loosest": max(spaces), "tightest": min(spaces)}
                    if detail:
                        entry["content"] = [line.describe() for line in lines]
                if isinstance(item, Frame):
                    entry.update(self.frames[item.id])
                if isinstance(item, Table):
                    entry.update(self.tables.get(item.id, {}))
                if isinstance(item, Picture):
                    entry.update(self.pictures[item.id])
                entries.append(entry)
            pages.append({"page": pn, "id": p.id, "parent": p.parent, "items": entries})
        return {
            "ok": self.ok,
            "revision": self.doc.revision,
            "build": digest([self.doc.revision, self.dependencies]),
            "profile": "rgb-proof",
            "dependencies": self.dependencies,
            "page_count": len(self.doc.pages),
            "stories": self.stories,
            **({"book": self.doc.book.model_dump()} if self.doc.book else {}),
            "issues": self.issues,
            "pages": pages,
        }

    def add_line(self, pn, item, key, text, x, y, width, continuing=False, align=None, **source):
        style = self.doc.styles[key]
        if align and align != style.align:
            style = style.model_copy(update={"align": align})
        italics = source.get("emphasis", ())
        run = measure(text, style, emphasis=italics)
        start = x
        slack = width - run.width
        spaces = text.count(" ")
        if (
            style.composer == "paragraph"
            and style.align == "justify"
            and continuing
            and spaces
            and abs(slack) > 0.005
        ):
            # The paragraph composer set this line for even spacing between the shared limits.
            natural = measure(" ", style).width + 2 * style.tracking
            ratio = 1 + slack / (spaces * natural)
            if SPACE_MIN - 0.001 <= ratio <= SPACE_MAX:
                run = measure(text, style, slack / spaces, italics)
                slack = width - run.width
                continuing = False  # Already justified.
        if slack < -0.005:
            self.issue(
                "line_width",
                pn,
                item.id,
                "Text exceeds available width",
                excess_pt=round(-slack, 3),
            )
        if style.align == "justify" and continuing and slack > 0:
            spaces = text.count(" ")
            if spaces and slack / spaces <= style.size * 0.45:
                # A final f or y sometimes extends past its advance. Reserve the
                # real ink before deciding how much space words can absorb.
                excess = max(0, -run.ink[0]) + max(0, run.ink[2] - run.width)
                extra = (slack - excess) / spaces if self.doc.book else slack / spaces
                run = measure(text, style, max(0, extra), italics)
            else:
                self.issue(
                    "loose_line",
                    pn,
                    item.id,
                    "Kept ragged edge to avoid extreme spacing",
                    severity="warning",
                )
        if style.align == "center":
            x += slack / 2
        if style.align == "right":
            x += slack
        # A glyph may extend past its advance. Use only available side bearings
        # to keep actual ink in the column, preserving spacing and type size.
        left, top, right, bottom = run.ink
        if right - left <= width:
            x = max(start - left, min(x, start + width - right))
        baseline = y + style.leading / 2 + style.size * 0.29
        if style.align == "justify" and spaces:
            # Word space as a ratio of the natural space: 1 natural, above 1 looser.
            natural = measure(" ", style).width + 2 * style.tracking
            plain = measure(text, style, emphasis=italics).width
            source["space"] = round(1 + (run.width - plain) / (spaces * natural), 3)
        ink = (x + left, baseline + top, x + right, baseline + bottom)
        turned = isinstance(item, Label) and item.turn is not None
        if turned:
            # The line was set across a box as wide as this one is high. Turn it on the page.
            edge = item.x + item.w
            ink = (edge - ink[3], item.y + ink[0], edge - ink[1], item.y + ink[2])
            x, baseline = edge - baseline, item.y + x
        if (
            ink[0] < -0.01
            or ink[1] < -0.01
            or ink[2] > self.doc.width + 0.01
            or ink[3] > self.doc.height + 0.01
        ):
            self.issue("trim_clip", pn, item.id, "Live type extends beyond trim")
        if (
            ink[0] < item.x - 0.01
            or ink[1] < item.y - 0.01
            or ink[2] > item.x + item.w + 0.01
            or ink[3] > item.y + item.h + 0.01
        ):
            self.issue(
                "ink_overhang", pn, item.id, "Ink extends beyond its frame", severity="warning"
            )
        lines = self.lines[pn, item.id]
        if lines and intersect(ink, lines[-1].ink):
            self.issue(
                "tight_leading", pn, item.id, "Adjacent ink bounds intersect", severity="warning"
            )
        lines.append(Line(key, x, baseline, run, ink, source, turned))

    def marks(self, p):
        """A paragraph's emphasis and character styles, as measure takes them."""
        out = []
        for mark in p.marks():
            if len(mark) == 2:
                out.append(mark)
            else:
                cs = self.doc.char_styles[mark[2]]
                color = self.doc.colors[cs.color] if cs.color else None
                out.append((*mark[:2], self.faces[cs.font] if cs.font else None, color, mark[2]))
        return tuple(out)

    def flow(self, sid, thread, protect_breaks=True):
        issue_start = len(self.issues)
        paras = self.doc.stories[sid].paragraphs
        tokens = []
        glues = []
        offsets = {}
        marks = [self.marks(p) for p in paras]
        for p in paras:
            check_copy(p.text, sid)
            if marks[len(tokens)]:
                offsets[len(tokens)] = [0] + [i + 1 for i, c in enumerate(p.text) if c == " "]
            words, glue = p.text.split(" "), set()
            if self.doc.styles[p.style].hyphenate and not marks[len(tokens)]:
                # Split words at dictionary break points. Glued pieces join without a space.
                pieces = []
                for word in words:
                    parts = hyphenator(self.doc.language).pieces(word)
                    glue.update(range(len(pieces), len(pieces) + len(parts) - 1))
                    pieces += parts
                words = pieces
            tokens.append(words)
            glues.append(frozenset(glue))

        def join(pi, a, b):
            """The line's text: pieces of a word joined, a hyphen where it breaks."""
            glue = glues[pi]
            text = "".join(w + ("" if k in glue else " ") for k, w in enumerate(tokens[pi][a:b], a))
            return text.rstrip(" ") + ("-" if b - 1 in glue else "")

        def words_in(pi, a, b):
            return sum(k not in glues[pi] for k in range(a, b))

        def fit_end(pi, start, width, indent):
            """Longest line from start that fits width, as breaks would end it, or None."""
            best = None
            for end in range(start + 1, min(len(tokens[pi]), start + 150) + 1):
                if end < len(tokens[pi]) and end - 1 in glues[pi] and end - 1 == start:
                    continue
                text = join(pi, start, end)
                spans = (
                    slice_spans(marks[pi], offsets[pi][start], len(text)) if pi in offsets else ()
                )
                if (
                    measure(text, self.doc.styles[paras[pi].style], emphasis=spans).width
                    + (indent if start == 0 else 0)
                    > width + 0.001
                ):
                    if end - 1 in glues[pi]:
                        continue
                    break
                best = end
            return best

        def line_ends(pi, width):
            """Where each line of a paragraph ends, for a line that starts at any piece."""
            if (pi, width) not in choices:
                style = self.doc.styles[paras[pi].style]
                even = style.composer == "paragraph" and style.align == "justify"
                choices[pi, width] = (paragraph_breaks if even else breaks)(
                    tokens[pi], style, width, indent_of(pi), marks[pi], glues[pi]
                )
            return choices[pi, width]

        def indent_of(pi):
            key = paras[pi].style
            if self.doc.book and key == "body" and pi and paras[pi - 1].style == "body":
                return self.doc.book.indent
            return self.doc.styles[key].indent

        def height_of(pi, start, col_width):
            """The height of the lines of a paragraph from one of its pieces to its end."""
            style = self.doc.styles[paras[pi].style]
            ends = line_ends(pi, col_width - style.left - style.right)
            height = 0
            while start is not None and start < len(tokens[pi]):
                height += style.leading
                start = ends[start]
            return height

        count = sum(words_in(pi, 0, len(t)) for pi, t in enumerate(tokens))
        pi = word = placed = 0
        choices = {}
        ordered = sorted(thread)
        postponed = False
        for idx, (_, pn, frame) in enumerate(ordered):
            col_width = (frame.w - (frame.columns - 1) * frame.gutter) / frame.columns
            obstacles = self.wraps.get(pn, [])
            remaining = []
            for column in range(frame.columns):
                x = frame.x + column * (col_width + frame.gutter)
                used = 0
                lines_here = 0
                while pi < len(paras):
                    key = paras[pi].style
                    style = self.doc.styles[key]
                    if self.doc.book and not word and used:
                        used += BOOK_SPACE.get(key, 0)
                    gap = style.before if not word and used else 0
                    if used + gap + style.leading > frame.h + 0.001:
                        break
                    indent = indent_of(pi)
                    measure_width = col_width - style.left - style.right
                    end = line_ends(pi, measure_width)[word]
                    # Text wrap: narrow this line to the wider side of any item in its band.
                    shift, narrow = 0.0, None
                    if obstacles:
                        top = frame.y + used + gap
                        lo, hi = x + style.left, x + col_width - style.right
                        a, b = free_side(lo, hi, top, top + style.leading, obstacles)
                        if (a, b) != (lo, hi):
                            if b - a < WRAP_MIN * style.size:
                                # Too narrow to set a word: leave the band empty.
                                if used + gap + style.leading > frame.h + 0.001:
                                    break
                                used += style.leading
                                continue
                            shift, narrow = a - lo, b - a
                            end = fit_end(pi, word, narrow, indent)
                            if end is None:
                                used += style.leading
                                continue
                    if end is None:
                        break
                    words = tokens[pi]
                    if self.doc.book and key == "heading" and word == 0:
                        # Room for the heading, any headings right below it, and two lines, or
                        # the three of a paragraph that may not be split.
                        needed, n = height_of(pi, 0, col_width) + style.after, pi + 1
                        while n < len(paras):
                            below = self.doc.styles[paras[n].style]
                            needed += below.before + BOOK_SPACE.get(paras[n].style, 0)
                            if paras[n].style != "heading":
                                whole = height_of(n, 0, col_width) == 3 * below.leading
                                needed += (3 if whole else 2) * below.leading
                                break
                            needed += height_of(n, 0, col_width) + below.after
                            n += 1
                        if used and used + needed > frame.h + 0.001:
                            break
                    # Avoid single opening lines. Carry the penultimate line over
                    # when a lone closing line would begin an equal-width column.
                    # In fixed proofs allow plain flow. Books can add a leaf.
                    next_h = (
                        frame.h
                        if column + 1 < frame.columns
                        else ordered[idx + 1][2].h
                        if idx + 1 < len(ordered)
                        else 0
                    )
                    only_one = used + 2 * style.leading > frame.h + 0.001
                    if end == len(words):
                        alone = False
                    elif word == 0:
                        alone = only_one or (
                            # Of three lines, two here would leave the last one alone.
                            self.doc.book is not None
                            and used + 3 * style.leading > frame.h + 0.001
                            and height_of(pi, 0, col_width) == 3 * style.leading <= next_h
                        )
                    else:
                        alone = (
                            only_one
                            and (column + 1 < frame.columns or self.doc.book is not None)
                            and lines_here >= 2
                            and choices[pi, measure_width][end] == len(words)
                        )
                    if protect_breaks and used and alone and next_h >= 2 * style.leading:
                        postponed = True
                        break
                    used += gap
                    offset = style.left + shift + (indent if word == 0 else 0)
                    text = join(pi, word, end)
                    spans = (
                        slice_spans(marks[pi], offsets[pi][word], len(text))
                        if pi in offsets
                        else ()
                    )
                    self.add_line(
                        pn,
                        frame,
                        key,
                        text,
                        x + offset,
                        frame.y + used,
                        (narrow if narrow is not None else col_width - style.left - style.right)
                        - (indent if word == 0 else 0),
                        end < len(words),
                        paragraph=pi + 1,
                        words=[words_in(pi, 0, word), words_in(pi, 0, end)],
                        column=column + 1,
                        **({"emphasis": spans} if spans else {}),
                        **({"hyphen": True} if end - 1 in glues[pi] else {}),
                    )
                    lines_here += 1
                    placed += words_in(pi, word, end)
                    used += style.leading
                    word = end
                    if end == len(words):
                        lines_here = 0
                        used += style.after
                        pi += 1
                        word = 0
                remaining.append(round(max(0.0, frame.h - used), 3))
            self.frames[frame.id] = {"story": sid, "order": frame.order, "free_pt": remaining}
        if pi < len(paras) and postponed and not self.doc.book:
            del self.issues[issue_start:]
            for _, pn, fr in ordered:
                self.lines.pop((pn, fr.id), None)
            return self.flow(sid, thread, protect_breaks=False)
        # Compare the actual drawn strings with the manuscript independently
        # of totals. A repeated or skipped token with an equal count must fail.
        # A hyphenated line ends with an added hyphen and continues the word without a space.
        materialized = ""
        for _, pn, fr in ordered:
            for line in self.lines[pn, fr.id]:
                text = str(line.run.text)
                if line.source.get("hyphen"):
                    materialized += text[:-1]
                else:
                    materialized += text + " "
        materialized = materialized.rstrip(" ")
        original = " ".join(p.text for p in paras)
        require(
            materialized == original if placed == count else original.startswith(materialized),
            "story_coverage",
            "Text coverage mismatch",
            story=sid,
        )
        self.stories[sid] = {"words": count, "placed": placed, "unplaced": count - placed}
        if pi < len(paras):
            _, pn, last = max(thread, key=lambda t: t[0])
            self.issue(
                "overset",
                pn,
                last.id,
                "Expand a frame or add one to the thread",
                story=sid,
                unplaced=count - placed,
                paragraph=pi + 1,
                word=words_in(pi, 0, word),
                next_word_width_pt=round(
                    measure(tokens[pi][word], self.doc.styles[paras[pi].style]).width, 3
                ),
            )

    def wrap(self, text, style, width):
        """Break one cell's text into lines: [(text, hyphenated)], or None if a word is
        wider than the column."""
        if not text.strip():
            return []
        words, glue = text.split(" "), set()
        if style.hyphenate:
            pieces = []
            for word in words:
                parts = hyphenator(self.doc.language).pieces(word)
                glue.update(range(len(pieces), len(pieces) + len(parts) - 1))
                pieces += parts
            words = pieces
        following = breaks(words, style, width, glue=frozenset(glue))
        lines, i = [], 0
        while i < len(words):
            end = following[i]
            if end is None:
                return None
            joined = "".join(w + ("" if k in glue else " ") for k, w in enumerate(words[i:end], i))
            lines.append((joined.rstrip(" ") + ("-" if end - 1 in glue else ""), end - 1 in glue))
            i = end
        return lines

    def table(self, pn, item):
        """Fit column widths with the shared grid search, then set rows top to bottom."""
        doc = self.doc
        body = doc.styles[item.style]
        head = doc.styles[item.header_style or item.style]
        cols = list(zip(*item.rows))
        count, pad = len(cols), item.padding
        memo = {}

        def cell(r, j, width):
            key = r, j, round(width, 3)
            if key not in memo:
                memo[key] = self.wrap(item.rows[r][j], head if r == 0 else body, width - 2 * pad)
            return memo[key]

        alignment = [
            kind if kind != "auto" else auto_alignment([c.strip() for c in col[1:]])
            for kind, col in zip(item.align or ["auto"] * count, cols)
        ]
        # Values that line up on their points need the widest left part beside the widest right.
        least = [0.0] * count
        for j, kind in enumerate(alignment):
            values = [c.strip() for c in cols[j][1:] if c.strip()]
            if kind == "decimal" and values:
                after = [fraction(v, body) for v in values]
                before = [measure(v, body).width - a for v, a in zip(values, after)]
                least[j] = max(before) + max(after) + 2 * pad

        def trial_score(widths):
            if not item.widths and any(w < m - 0.004 for w, m in zip(widths, least)):
                return (1e12, 0, 0)
            occupancy, broken, short = [], 0, 0
            for r in range(len(item.rows)):
                counts = []
                for j, width in enumerate(widths):
                    lines = cell(r, j, width)
                    if lines is None:
                        return (1e12, 0, 0)
                    counts.append(len(lines))
                    broken += sum(h for _, h in lines)
                    if len(lines) > 1 and " " not in lines[-1][0]:
                        style = head if r == 0 else body
                        short += measure(lines[-1][0], style).width < 0.36 * (width - 2 * pad)
                occupancy.append(counts)
            return grid_score(row_cost(occupancy), 0, broken, short)

        if item.widths:
            widths = [item.w * k / sum(item.widths) for k in item.widths]
            best = trial_score(widths)
        else:
            # Start from each column's longest word and typical cell, as the edition does.
            minimum, typical, longest = [], [], []
            for j, col in enumerate(cols):
                sizes = [
                    [measure(w, head if r == 0 else body).width for w in text.split()]
                    for r, text in enumerate(col)
                ]
                longest.append(max(least[j], max(max(s, default=0) for s in sizes) + 2 * pad))
                minimum.append(min(80, max(32, longest[j])))
                gap = measure(" ", body).width
                typical.append(sum(sum(s) + gap * max(0, len(s) - 1) for s in sizes) / len(sizes))
            widths, _ = seed(minimum, typical, item.w)
            floor = min(MINIMUM, item.w / count / 2)
            best, widths = optimise(widths, trial_score(widths), trial_score, minimum=floor)
            spare = item.w - sum(longest) - 0.02 * count
            if best[0] >= 1e12 and spare >= 0:
                # Every column can have its longest word. The search only began too far away.
                share = [max(1, t) ** 0.55 for t in typical]
                widths = [w + 0.02 + spare * s / sum(share) for w, s in zip(longest, share)]
                best, widths = optimise(widths, trial_score(widths), trial_score, minimum=floor)
        info = {
            "widths": [round(w, 2) for w in widths],
            "alignment": alignment,
            "rows": len(item.rows),
            "placed_rows": 0,
            "row_heights": [],
        }
        self.tables[item.id] = info
        if best[0] >= 1e12:
            self.issue(
                "table_width",
                pn,
                item.id,
                "A word is wider than its column. Widen the table or give it wider widths",
            )
            return
        used = 0.0
        for r, row in enumerate(item.rows):
            style_key = (item.header_style or item.style) if r == 0 else item.style
            style = doc.styles[style_key]
            cells = [cell(r, j, w) for j, w in enumerate(widths)]
            height = max(1, max(len(c) for c in cells)) * style.leading + 2 * pad
            if used + height > item.h + 0.001:
                self.issue(
                    "table_overset",
                    pn,
                    item.id,
                    "Rows do not fit. Make the table taller or split it",
                    rows=len(item.rows),
                    placed=r,
                )
                break
            x = item.x
            for j, (lines, width) in enumerate(zip(cells, widths)):
                align = alignment[j]
                end = 0.0
                if align == "decimal":
                    # Line up decimal points: pad each value by its missing fraction width.
                    if r:
                        tails = [fraction(c, style) for c in cols[j][1:]]
                        end = max(tails) - fraction(row[j], style)
                    align = "right"
                for n, (text, hyphen) in enumerate(lines):
                    self.add_line(
                        pn,
                        item,
                        style_key,
                        text,
                        x + pad,
                        item.y + used + pad + n * style.leading,
                        width - 2 * pad - end,
                        n < len(lines) - 1,
                        align,
                        row=r + 1,
                        column=j + 1,
                        **({"hyphen": True} if hyphen else {}),
                    )
                x += width
            info["row_heights"].append(round(height, 2))
            info["placed_rows"] = r + 1
            used += height
        info["free_pt"] = round(max(0.0, item.h - used), 2)

    def check_page(self, pn, page):
        live = []
        for item in self.doc.objects(page):
            if isinstance(item, (Label, Frame, Table)):
                live.append(item)
            elif isinstance(item, Picture) or (isinstance(item, Graphic) and item.fill):
                shaped = isinstance(item, Graphic) and item.kind != "rect"
                for prev in live:
                    lines = self.lines[pn, prev.id]
                    if any(
                        covers(item, line.ink) if shaped else intersect(line.ink, rect(item))
                        for line in lines
                    ):
                        self.issue(
                            "occluded_type",
                            pn,
                            prev.id,
                            "A later filled shape overlaps type"
                            if shaped
                            else "Later image or filled rectangle overlaps type",
                            cover=item.id,
                            **({"severity": "warning"} if shaped else {}),
                        )
        for a, b in combinations(live, 2):
            if intersect(rect(a), rect(b)) and not (
                self.wraps_clear(pn, a, b) or self.wraps_clear(pn, b, a)
            ):
                self.issue("text_collision", pn, a.id, "Text frames overlap", other=b.id)

    def wraps_clear(self, pn, frame, item):
        """Whether the text of a frame wraps clear of another text item that lies on the frame.

        No line may touch the item. Longer text may not find room there either: the wraps have
        to keep lines away from all of it, except for a strip too low to hold a line."""
        if not isinstance(frame, Frame) or not self.wraps.get(pn):
            return False
        box = rect(item)
        if any(intersect(line.ink, box) for line in self.lines[pn, frame.id]):
            return False
        styles = [self.doc.styles[p.style] for p in self.doc.stories[frame.story].paragraphs]
        size, line = min(s.size for s in styles), min(s.leading for s in styles)
        near = [(x, y - line, r, b + line) for x, y, r, b in self.wraps[pn]]
        top, bottom = max(frame.y, item.y), min(frame.y + frame.h, item.y + item.h)
        edges = {y for area in near for y in (area[1], area[3]) if top < y < bottom}
        edges = sorted({top, bottom, *edges})
        width = (frame.w - (frame.columns - 1) * frame.gutter) / frame.columns
        lefts = [frame.x + n * (width + frame.gutter) for n in range(frame.columns)]
        for y, end in zip(edges, edges[1:]):
            sides = [free_side(x, x + width, y, end, near) for x in lefts]
            if all(side == (x, x + width) for x, side in zip(lefts, sides)):
                return False  # Nothing wraps here.
            if any(b - a >= WRAP_MIN * size and intersect((a, y, b, end), box) for a, b in sides):
                return False
        return True


WRAP_MIN = 3  # Beside a wrapped item, lines need this many times the type size.
BOOK_SPACE = {"aside": 12, "quotation": 6, "heading": 10}  # Above a paragraph, in a book.


def covers(shape, box):
    """Whether a filled ellipse or closed path reaches into a box."""
    left, top, right, bottom = box
    if not intersect(rect(shape), box):
        return False
    if shape.kind == "ellipse":
        cx, cy = shape.x + shape.w / 2, shape.y + shape.h / 2
        dx = (min(max(cx, left), right) - cx) / (shape.w / 2)
        dy = (min(max(cy, top), bottom) - cy) / (shape.h / 2)
        return dx * dx + dy * dy < 1
    points = [(shape.x + x * shape.w, shape.y + y * shape.h) for x, y in shape.points]
    # Cut the path down to the box, one side at a time. It reaches in if an area is left.
    for axis, limit, sign in ((0, left, 1), (0, right, -1), (1, top, 1), (1, bottom, -1)):
        kept = []
        for a, b in zip(points, points[1:] + points[:1]):
            da, db = sign * (a[axis] - limit), sign * (b[axis] - limit)
            if da >= 0:
                kept.append(a)
            if (da >= 0) != (db >= 0):
                t = da / (da - db)
                kept.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        points = kept
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    return abs(area) > 0.02


def paragraph_faces(doc, p):
    """The face name each character of a paragraph is set in."""
    faces = [doc.styles[p.style].font] * len(p.text)
    for a, b in p.emphasis:
        faces[a:b] = [italic_of(doc, faces[a])] * (b - a)
    for span in p.spans:
        font = doc.char_styles[span.style].font
        if font:
            faces[span.start : span.end] = [font] * (span.end - span.start)
    return faces


def coverage(doc, plan):
    """Report characters the fonts lack by page and item, and measure them as "?" so the
    rest of the document still composes. Returns the document to measure."""
    found = {}  # (page, item, font, char)
    spots = {}
    for pn, page in enumerate(doc.pages, 1):
        for item in doc.objects(page):
            if isinstance(item, Label) and item.id not in spots:
                spots[item.id] = pn
                check_copy(item.text, item.id)
                font = doc.styles[item.style].font
                digits = "".join(sorted({d for n in range(len(doc.pages)) for d in str(n + 1)}))
                text = item.text.replace("{pages}", digits).replace("{page}", digits)
                for c in missing(text, plan.faces[font]):
                    found[pn, item.id, font, c] = ("label", item.id, None)
            if isinstance(item, Frame) and ("story", item.story) not in spots:
                spots["story", item.story] = pn
                for i, p in enumerate(doc.stories[item.story].paragraphs):
                    check_copy(p.text, item.story)
                    faces = paragraph_faces(doc, p)
                    for font in sorted(set(faces)):
                        for c in missing(p.text, plan.faces[font]):
                            if any(ch == c and faces[k] == font for k, ch in enumerate(p.text)):
                                found[pn, item.id, font, c] = ("story", item.story, i)
    if not found:
        return doc
    data = doc.model_dump()
    labels = {
        i["id"]: i
        for group in [*data["parents"].values(), *(p["items"] for p in data["pages"])]
        for i in group
    }
    for (pn, item_id, font, c), (kind, key, index) in found.items():
        plan.issue(
            "missing_glyph",
            pn,
            item_id,
            f"The {font} face has no glyph for U+{ord(c):04X}",
            font=font,
            scalar=f"U+{ord(c):04X}",
            **({"story": key, "paragraph": index} if kind == "story" else {}),
        )
        if kind == "label":
            labels[key]["text"] = labels[key]["text"].replace(c, "?")
        else:
            para = data["stories"][key]["paragraphs"][index]
            para["text"] = para["text"].replace(c, "?")
    return Document.model_validate(data)


def resolve_faces(doc, root):
    """Each face name the document can use, as the key typography measures it by."""
    faces = {k: k for k in BUILTIN_FONTS}
    for name, entry in doc.fonts.items():
        faces[name] = "@" + str(locate(entry.file, root))
    for name, entry in doc.fonts.items():
        if entry.italic:
            faces[name] += ">" + faces[entry.italic].split(">", 1)[0]
    return faces


def compose(doc: Document, root=None):
    original = doc
    plan = Layout(doc)
    plan.faces = resolve_faces(doc, root)
    doc = coverage(doc, plan)
    if doc.fonts:
        # Measure with resolved faces. The plan hands back the document as given.
        styles = {
            k: s.model_copy(update={"font": plan.faces[s.font]}) for k, s in doc.styles.items()
        }
        doc = doc.model_copy(update={"styles": styles})
    plan.doc = doc
    threads = defaultdict(list)
    for pn, page in enumerate(doc.pages, 1):
        for item in doc.objects(page):
            x, y, r, b = rect(item)
            if isinstance(item, (Frame, Label, Table)):
                if doc.book:
                    binding_distance = x if (doc.book.first + pn - 1) % 2 else doc.width - r
                    outer = doc.width - r if (doc.book.first + pn - 1) % 2 else x
                    if (
                        binding_distance < doc.book.binding - 0.01
                        or min(outer, y, doc.height - b) < doc.book.edge - 0.01
                    ):
                        plan.issue(
                            "unsafe_type",
                            pn,
                            item.id,
                            "Frame crosses the book's binding or edge clearance",
                        )
                if min(x, y) < 0 or r > doc.width + 0.001 or b > doc.height + 0.001:
                    plan.issue("outside_trim", pn, item.id, "Text frame is outside trim")
            elif (
                min(x, y) < -doc.bleed - 0.001
                or r > doc.width + doc.bleed + 0.001
                or b > doc.height + doc.bleed + 0.001
            ):
                plan.issue(
                    "beyond_bleed",
                    pn,
                    item.id,
                    "Art extends past the media box",
                    severity="warning",
                )
            if isinstance(item, Label):
                text = item.text.replace("{page}", str(pn)).replace("{pages}", str(len(doc.pages)))
                check_copy(text, item.id)
                length, depth = (item.h, item.w) if item.turn else (item.w, item.h)
                if doc.styles[item.style].leading > depth + 0.001:
                    plan.issue("label_height", pn, item.id, "Label leading exceeds its frame")
                start = (0, 0) if item.turn else (x, y)
                plan.add_line(pn, item, item.style, text, *start, length)
            elif isinstance(item, Frame):
                threads[item.story].append((item.order, pn, item))
            elif isinstance(item, Table):
                for text in (t for row in item.rows for t in row if t.strip()):
                    check_copy(text, item.id)
                plan.table(pn, item)
            elif isinstance(item, Picture):
                asset = load_asset(root, item.src, plan.assets)
                *_, ppi = placement(item, asset)
                plan.pictures[item.id] = {"effective_ppi": round(ppi, 1), "src": item.src}
                if ppi < 300:
                    plan.issue(
                        "low_resolution",
                        pn,
                        item.id,
                        "Below 300 effective ppi",
                        severity="warning",
                        ppi=round(ppi, 1),
                    )
    for pn, page in enumerate(doc.pages, 1):
        for item in doc.objects(page):
            if isinstance(item, (Picture, Graphic)) and item.wrap is not None:
                x, y, r, b = rect(item)
                plan.wraps[pn].append((x - item.wrap, y - item.wrap, r + item.wrap, b + item.wrap))
    for sid, thread in threads.items():
        plan.flow(sid, thread)
    for pn, page in enumerate(doc.pages, 1):
        plan.check_page(pn, page)
    fonts = {s.font for s in original.styles.values()}
    for story in original.stories.values():
        for p in story.paragraphs:
            if p.emphasis or p.spans:
                fonts.update(paragraph_faces(original, p))
    plan.dependencies = {
        "engine": __version__,
        "packages": {
            p: version(p) for p in ("reportlab", "uharfbuzz", "pillow", "pypdf", "pypdfium2")
        },
        "fonts": {s: face(plan.faces[s])[2] for s in sorted(fonts)},
        "images": {k: a.sha256 for k, a in plan.assets.items()},
    }
    plan.doc = original
    return plan
