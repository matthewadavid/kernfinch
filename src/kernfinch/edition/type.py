"""HarfBuzz metrics, language-aware breaks and reusable vectors in trim points."""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import uharfbuzz as hb
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import ShapeData, ShapedStr

from ..fonts import bundled as font_file
from ..fonts import register_face
from ..hyphenation import Hyphenator
from ..model import digest, require
from .source import NOBREAK, SMALL_CAPS, STAR, TARGET, TARGETS, bare, stars


class Runs(list):
    """Positions are in page coordinates. PDF horizontal scaling applies within each word."""

    link = None  # (target, width) when the whole line leads somewhere, as in the contents.

    def __init__(self, words, factor, origin=None):
        super().__init__(words)
        self.factor = factor
        self.origin = origin


class Linked(str):
    """A word that holds page references: links lists (start, end, target number)."""

    links = ()


def linked(text):
    """Text without target marks, as a Linked word when it had any."""
    if not TARGETS.search(text):
        return text
    links, out = [], ""
    for piece in re.split("([\U000f0000-\U000ffffd])", text):
        if TARGETS.fullmatch(piece):
            digits = len(out) - len(out.rstrip("0123456789"))
            if digits:
                links.append((len(out) - digits, len(out), ord(piece) - TARGET))
        else:
            out += piece
    word = Linked(out)
    word.links = tuple(links)
    return word


class Cut(str):
    """The start of a word that goes on in the next line. added is true when its last
    character is a hyphen that is not in the text. forced is true for a cut that a wider line
    should avoid: at no syllable, or in a word of more than one style."""

    added = False
    forced = False


# A word's own break: after a slash, hyphen or dash between two letters or digits.
OWN_BREAK = re.compile(r"(?<=[^\W_])[-‐–—/]+(?=[^\W_])")
WORDS = re.compile(r"[^\W\d_]{4,}")
LINK = re.compile(r"://|www\.|@|\w\.\w")


def forced(layout):
    """How many of these lines end in a cut that a wider column would avoid."""
    return sum(getattr(words[-1][-1][1], "forced", False) for words, *_ in layout)


def cut(word, at, hyphen=True):
    """The part of word before a line break at the given position."""
    part = Cut(word[:at] + ("-" if hyphen else ""))
    part.added = hyphen
    return part


@dataclass(eq=False)
class Origin:
    """The paragraph a drawn line came from, for exports that need text, not lines.

    Every line of a paragraph shares one Origin. flow marks text that runs on from page to
    page, as a paragraph style name; other text belongs to a fixed block."""

    text: str
    width: float
    size: float
    lead: float
    face: str = "r"
    align: str = "left"
    color: str = ""
    track: float = 0
    indent: float = 0
    role: str = "text"
    flow: str | None = None
    left: float = 0  # Distance from the column edge to the paragraph's left side.
    before: float = 0
    after: float = 0
    initial: bool = False  # The first letter is drawn large, as a line of its own.
    caps: tuple | None = None  # Words set as capitals after it: (count, scale, tracking).
    label: str | None = None  # A list number, drawn before the first line.
    lead_in: tuple | None = None  # A caption's label: (words, face, size, tracking, colour).
    contour: tuple | None = None  # Width available on each line beside an illustration.
    url: str | None = None
    tab: tuple | None = None  # A field at a tab stop: (kind, position, leader).

    def __post_init__(self):
        self.text = TARGETS.sub("", self.text)


class Glyph(float):
    """The size of a dot or bar that stands for a character, such as a list bullet, so an
    export that writes the character can leave the shape out."""


class Trim(float):
    """The width of a line or bar that belongs to a heading in running text, so an export need
    not stop the text for it."""


def trace(box, origin):
    """Mark every line in a box as coming from origin."""
    for op in box.ops:
        if op[0] == "line" and isinstance(op[6], Runs):
            op[6].origin = origin
    return box


@dataclass
class Box:
    h: float = 0
    ops: list = field(default_factory=list)

    def add(self, other, x=0, y=None):
        if y is None:
            y = self.h
        self.ops.extend((k, u + x, v + y, *data) for k, u, v, *data in other.ops)
        self.h = max(self.h, y + other.h)
        return self

    def rect(self, x, y, w, h, fill):
        self.ops.append(("rect", x, y, w, h, fill))

    def mark(self, key):
        if key:
            self.ops.append(("mark", 0, 0, key))

    def art(self, key, x, y, w, h, mode="contain", focus=(0.5, 0.5), crop=None):
        self.ops.append(("art", x, y, key, w, h, mode, focus, crop))

    def dot(self, x, y, r, color):
        self.ops.append(("dot", x, y, r, color))


def plain(text):
    return TARGETS.sub("", bare(text).replace(SMALL_CAPS, ""))


def title_of(caption):
    """The plain title of a caption: its bold beginning, or all of it without one."""
    start, mark, _ = caption.partition("** ")
    return plain(start + mark.strip()).strip(".")


def spaced(word):
    """How many letters of a word take letter spacing: all but the last of each part."""
    return sum(max(0, len(token) - 1) for _, token in word)


def tokens(text, face, both=True):
    """Words as (face, text) parts. both is false when no face is bold and italic at once:
    then the mark opened last shows, or bold when the two open together."""
    # A no-break join keeps words together and is drawn as a space.
    if face in ("display", "hand"):
        return [((face, w.replace(NOBREAK, " ")),) for w in plain(text).split()]
    bold = "b" in face
    italic = "i" in face
    caps = False
    single = face if face == "bi" else "b"
    result = []
    for word in stars(text).split():
        parts = []
        for t in re.split(rf"(\*\*\*(?!\*)|\*\*|\*|{SMALL_CAPS})", word):
            if t in ("*", "**", "***"):
                bold ^= t != "*"
                italic ^= t != "**"
                if bold and italic:
                    single = "i" if t == "*" else "b"
            elif t == SMALL_CAPS:
                caps = not caps
            elif t:
                parts.append(
                    (
                        "rsc"
                        if caps
                        else single
                        if bold and italic and not both
                        else ("b" if bold else "") + ("i" if italic else "") or "r",
                        linked(t.replace(NOBREAK, " ").replace(STAR, "*")),
                    )
                )
        if parts:
            result.append(tuple(parts))
    return result


class Type:
    def __init__(self, source):
        self.d = source.design
        self.faces = {}
        self.files = {}
        self.role = "text"  # What is being set, for Origin.role.
        self.names = {}
        self.selection = {}
        self.opentype = {}
        fallback = {
            "r": "Spectral-Regular.ttf",
            "b": "Spectral-SemiBold.ttf",
            "i": "Spectral-Italic.ttf",
            "bi": "Spectral-Italic.ttf",
        }
        self.face_info = {}
        style = self.d.style
        linked = {k: source.path("fonts/" + name) for k, name in self.d.fonts.items()}
        if style and style.body_font != "project":
            linked = {k: f for k, f in linked.items() if k == "display"}
        if style and style.display_font != "match":
            linked.pop("display", None)
        if imprint := getattr(source, "imprint_fonts", None):
            own = imprint.files(style)
            linked.update({k: imprint.path(source, name) for k, name in own.items()})
        if "display" in linked:
            fallback["display"] = None
        elif style and style.display() != "body":
            fallback["display"] = {
                "plex": "IBMPlexMono-Medium.ttf",
                "dm-serif": "DMSerifDisplay-Regular.ttf",
                "dm-italic": "DMSerifDisplay-Italic.ttf",
            }[style.display()]
        if any(
            b.kind == "verse" and b.attr.get("diagram")
            for _, _, seq in getattr(source, "chapters", ())
            for b in seq
        ):
            fallback["diagram"] = "IBMPlexMono-Medium.ttf"
            fallback["signs"] = "Spectral-Regular.ttf"  # For the signs that Plex Mono lacks.
        if self.d.hand_font:
            fallback["hand"] = self.d.hand_font
        for k, default in fallback.items():
            if k in linked:
                f = linked[k]
            else:
                f = source.path("fonts/" + default) if k == "hand" else font_file(default)
            with open(f, "rb") as stream:
                data = stream.read()

            self.face_info[k] = dict(name=Path(f).stem, sha256=digest(data))
            roles = [(k, self.d.features)]
            if k == "b" and self.d.caption_style == "small_caps":
                roles.append(("sc", {**self.d.features, "smcp": True}))
            if k == "r" and any(rule.small_caps for rule in self.d.auto_styles):
                # All small capitals: lowercase and capitals alike, as acronyms want.
                roles.append(("rsc", {**self.d.features, "smcp": True, "c2sc": True}))
            for role, features in roles:
                font, name, active, missing = register_face(f, data, features)
                require(
                    role != "rsc" or "smcp" in active,
                    "auto_style",
                    "The body font has no small capitals for an automatic style",
                    font=Path(f).name,
                )
                self.faces[role] = font
                self.files[role] = str(f)
                self.names[role] = name
                self.selection[role] = {
                    "kern": features.get("kern", True),
                    "liga": False,
                    "clig": False,
                    "calt": False,
                    "rvrn": False,
                    **active,
                }
                self.opentype[role] = dict(
                    enabled=sorted(active), kerning=features.get("kern", True), unavailable=missing
                )
        self.hyphens = Hyphenator(self.d.hyphen_language, self.d.hyphen_exceptions)
        self.metrics = lru_cache(36000)(self._metrics)
        self.wrap = lru_cache(12000)(self._wrap)
        # A paragraph is tried at many sizes, and at each size with several allowances.
        self.both = self.files["bi"] != self.files["i"]  # Bundled Spectral has no bold italic.
        self.tokens = lru_cache(256)(lambda text, face: tuple(tokens(text, face, self.both)))
        self.measured = lru_cache(16)(self._measured)
        from .paragraph import compose, repair_cache

        self.fit_cache = {}
        self.table_cache = {}
        # A long book can evict every paragraph before the second pagination pass.
        # Keep one bounded working set per local edition, never across client calls.
        capacity = min(
            20000, max(4096, sum(len(seq) for _, _, seq in getattr(source, "chapters", ())) + 256)
        )
        cache = repair_cache.get()
        if cache is None:
            self.paragraph = lru_cache(capacity)(lambda *args: compose(self, *args))
        else:
            # Each recipe may alter the measure. Width, type size and indents
            # are already part of args. Page turns do not change line metrics.
            signature = digest(
                [
                    self.face_info,
                    self.d.model_dump(exclude={"breaks", "locks", "pictures", "paragraph_fit"}),
                ]
            )

            # A repair session spans many complete compositions. Share solutions only
            # for identical type settings. Page position and leading stay in the
            # individual keys when relevant. Do not retain a Type or an Edition.
            self.fit_cache = cache.setdefault(("fit", signature), {})
            self.table_cache = cache.setdefault(("tables", signature), {})

            def solve(*args):
                key = (signature, args)
                if key in cache:
                    return cache[key]
                result = compose(self, *args)
                if len(cache) < 12000:
                    cache[key] = result
                return result

            self.paragraph = lru_cache(capacity)(solve)

    def _metrics(self, key, text):
        font = self.faces[key]
        b = hb.Buffer()
        b.add_str(str(text))
        b.guess_segment_properties()
        hb.shape(font, b, self.selection[key])
        require(
            len(text) == len(b.glyph_infos), "font", "Unsupported glyph substitution", text=text
        )
        unit = 1000 / font.face.upem
        widths = pdfmetrics.getFont(self.names[key]).face.charWidths
        positions = []
        x = 0
        for i, (info, pos) in enumerate(zip(b.glyph_infos, b.glyph_positions)):
            code = ord(text[i])
            require(
                info.codepoint
                and info.codepoint
                == pdfmetrics.getFont(self.names[key]).face.charToGlyph.get(code),
                "glyph",
                "Missing font glyph",
                face=key,
                font=Path(self.files[key]).name,
                character=text[i],
                unicode=code,
            )
            advance = pos.x_advance * unit
            positions.append(
                ShapeData(i, advance, 0, pos.x_offset * unit, pos.y_offset * unit, widths[code])
            )
            x += advance
        return x / 1000, ShapedStr(text, shapeData=positions)

    def _measured(self, text, size, face):
        """A text's words, their widths, and how many letters of each take letter spacing."""
        words = self.tokens(text, face)
        return words, [self.width(p, size) for p in words], [spaced(p) for p in words]

    def width(self, parts, size, track=0):
        return sum(self.metrics(f, t)[0] * size + max(0, len(t) - 1) * track for f, t in parts)

    def width_of(self, text, size, face="r", track=0):
        words = tokens(text, face, self.both)
        return sum(self.width(t, size, track) for t in words) + max(0, len(words) - 1) * (
            self.metrics(face, " ")[0] * size + 2 * track
        )

    def seams(self, word, hyphen):
        """Where to end a line in a word that is too long for one, best last: any place, then
        a syllable, then the word's own slash, hyphen or dash. Each is (place, whether to add
        a hyphen, whether the word is cut where a reader does not expect it)."""
        own = [m.end() for m in OWN_BREAK.finditer(word) if 2 <= m.end() <= len(word) - 2]
        parts = WORDS.finditer(word) if hyphen and not LINK.search(word) else ()
        inside = sorted({m.start() + at for m in parts for at in self.divisions(m[0])} - {*own})
        first = min([*inside, *own], default=len(word) - 1)
        return [
            # A hyphen in a number would read as another number.
            *(
                (at, "/" not in word and not re.search(r"\d", word[at - 1 : at + 1]), True)
                for at in range(2, first)
            ),
            *((at, True, False) for at in inside),
            *((at, False, False) for at in own),
        ]

    def divide(self, parts, room, size, track, hyphen):
        """A word set in more than one style, such as half bold, cut to fit a line it is too
        long for: (what fits, the rest), or None."""
        word = "".join(t for _, t in parts)
        for at, added, forced in reversed(self.seams(word, hyphen)):
            head, rest = [], []
            for key, t in parts:
                if at >= len(t):
                    head.append((key, t))
                else:
                    if at > 0:
                        head.append((key, t[:at]))
                    rest.append((key, t[max(at, 0) :]))
                at -= len(t)
            key, t = head[-1]
            head[-1] = key, cut(t, len(t), added)
            head[-1][1].forced = forced or added
            if self.width(head, size, track) <= room:
                return tuple(head), tuple(rest)
        return None

    def _wrap(self, text, width, size, face, indent, drop, align, track, hyphen, exclusions=()):
        words = list(self.tokens(text, face))
        space = self.metrics(face, " ")[0] * size + track * 2
        totals = [self.width(parts, size, track) for parts in words]
        lines = []
        n = len(words)
        start = 0
        while start < n:
            shift = drop if drop and len(lines) < 3 else (indent if not lines else 0)
            left, right = exclusions[len(lines)] if len(lines) < len(exclusions) else (0, 0)
            shift += left
            extent = width - shift - right
            current = []
            used = 0
            while start < n:
                w = totals[start]
                if used + w + (space if current else 0) > extent + 0.001:
                    break
                if current:
                    used += space
                current.append(words[start])
                used += w
                start += 1
            if start < n:
                slack = extent - used - (space if current else 0)
                if len(words[start]) == 1 and (not current or (hyphen and slack > size * 1.35)):
                    key, word = words[start][0]
                    if not current:
                        breaks = self.seams(word, hyphen)
                    else:
                        breaks = self.divisions(word) if word.isalpha() else []
                        breaks = [(pos, True, False) for pos in breaks]
                    for pos, added, forced in reversed(breaks):
                        tail = word[pos:]
                        head = cut(word, pos, added)
                        head.forced = forced
                        adv = self.metrics(key, head)[0] * size + (len(head) - 1) * track
                        if adv <= slack and (not current or pos >= 3):
                            used += adv + (space if current else 0)
                            current.append(((key, head),))
                            words[start] = ((key, tail),)
                            totals[start] = self.width(words[start], size, track)
                            break
                if not current and len(words[start]) > 1:
                    found = self.divide(words[start], slack, size, track, hyphen)
                    if found:
                        head, words[start] = found
                        current.append(head)
                        used = self.width(head, size, track)
                        totals[start] = self.width(words[start], size, track)
                if not current:
                    require(
                        False,
                        "measure",
                        "Unbreakable word in narrow measure",
                        word=words[start],
                        width=extent,
                    )
            # Return a short word to the last line when that avoids a lone last word.
            if (
                start == n - 1
                and len(current) > 3
                and current[-1] == words[start - 1]
                and totals[start] + totals[start - 1] + space < width
                and totals[start - 1] < size * 3
            ):
                start -= 1
                current.pop()
                used -= totals[start] + space
            slack = max(0, extent - used)
            offset = shift + ({"center": slack / 2, "right": slack}.get(align, 0))
            gap = space
            if (
                align == "justify"
                and start < n
                and len(current) > 1
                and slack / (len(current) - 1) < 0.45 * size
            ):
                gap += slack / (len(current) - 1)
            lines.append((current, offset, gap))
        return lines

    def lines(
        self,
        text,
        w,
        size,
        lead=None,
        face="r",
        align="left",
        color=None,
        indent=0,
        drop=0,
        track=0,
        hyphen=None,
    ):
        lead = lead or size * 1.26
        if hyphen is None:
            hyphen = self.d.hyphenate and align in ("justify", "left") and size <= 13
        layout = self.wrap(text, round(w, 4), size, face, indent, drop, align, track, hyphen)
        rows = self.rows(layout, size, lead, track, color)
        color = color or self.d.ink
        origin = Origin(text, w, size, lead, face, align, color, track, indent, self.role)
        for row in rows:
            trace(row, origin)
        return rows

    def divisions(self, word, fine=False):
        return self.hyphens.divisions(word, fine)

    def rows(self, layout, size, lead, track=0, color=None):
        result = []
        default_track = track
        for words, x, gap, *extra in layout:
            track = extra[0] if extra else default_track
            factor = extra[1] if len(extra) > 1 else 1.0
            box = Box(lead)
            runs = []
            for parts in words:
                for key, t in parts:
                    runs.append((x, key, t))
                    x += factor * self.width(((key, t),), size, track)
                x += gap
            baseline = lead * 0.5 + size * 0.291
            box.ops.append(
                (
                    "line",
                    runs[0][0],
                    baseline,
                    size,
                    track,
                    color or self.d.ink,
                    Runs([(round(pos - runs[0][0], 4), k, t) for pos, k, t in runs], factor),
                    round(x - gap - runs[0][0], 4),
                )
            )
            result.append(box)
        return result

    def opening(self, row, count):
        """Set reduced capitals after an initial while preserving the line end."""
        _, x, y, size, body_track, color, runs, width = row.ops[0]
        count = min(len(runs), count)
        legacy = self.d.composer == "legacy"
        # Styled fragments can share a word. Leave those first lines untouched.
        if not count or any(face != "r" for _, face, _ in runs):
            return
        if any(
            not (word if legacy else word.rstrip(",.:")).isalpha() for _, _, word in runs[:count]
        ):
            return
        space = self.metrics("r", " ")[0] * size
        variants = (
            [(0.76, 0.38)] if legacy else [(0.76, 0.38), (0.74, 0.23), (0.72, 0.12), (0.70, 0.05)]
        )
        lo, hi = (
            (0.18 * size, 0.6 * size)
            if legacy
            else (self.d.space_min * space, self.d.space_max * space)
        )
        for fraction, letter_space in variants:
            words = []
            for i, (_, face, word) in enumerate(runs):
                pt, tracking = (size * fraction, letter_space) if i < count else (size, body_track)
                if i < count:
                    word = word.upper()
                span = self.metrics(face, word)[0] * pt + (len(word) - 1) * tracking
                words.append((pt, tracking, face, word, span))
            gap = (width - sum(w[-1] for w in words)) / max(1, len(words) - 1)
            if lo <= gap <= hi:
                row.ops.clear()
                for pt, track, face, word, span in words:
                    parts = Runs([(0, face, word)], 1.0, getattr(runs, "origin", None))
                    row.ops.append(("line", x, y, pt, track, color, parts, span))
                    x += span + gap
                return dict(
                    count=count,
                    scale=fraction,
                    tracking=letter_space,
                    space_ratio=round(gap / space, 3),
                )

    def text(self, text, w, size, lead=None, face="r", align="left", color=None, **kwargs):
        box = Box()
        for item in self.lines(text, w, size, lead, face, align, color, **kwargs):
            box.add(item)
        return box

    def caption(self, text, w, size, lead, align="center", color=None):
        """Fit a tracked lead-in and italic prose to shared baselines."""
        m = re.fullmatch(r"\*\*(.+?)\*\*\s*(.*)", text, re.S)
        if self.d.caption_style == "classic" or not m:
            return self.text(text, w, size, lead, "i", align, color)
        native = "smcp" in self.selection.get("sc", {})
        label, body = m.groups()
        if not native:
            label = label.upper()
        key = "sc" if native else "b"
        point = size * (0.97 if native else 0.83)
        track = self.d.caption_tracking
        accent = color or (self.d.accent if self.d.caption_style == "rubric" else self.d.gilt)
        words = [
            (tuple((key, part) for _, part in word), point, track, accent)
            for word in self.tokens(label, "r")
        ]
        lead_in = len(words)
        words.extend((parts, size, 0, color or self.d.ink) for parts in self.tokens(body, "i"))
        rows = [[]]
        widths = [0.0]
        gap = size * 0.31
        for parts, pt, tracking, ink in words:
            length = self.width(parts, pt, tracking)
            if length > w:
                return self.text(text, w, size, lead, "i", align, color)
            if widths[-1] + gap + length > w and rows[-1]:
                rows.append([])
                widths.append(0.0)
            if rows[-1]:
                widths[-1] += gap
            rows[-1].append((parts, pt, tracking, ink, widths[-1]))
            widths[-1] += length
        box = Box(len(rows) * lead)
        origin = Origin(
            f"{label} {body}", w, size, lead, "i", align, color or self.d.ink, role=self.role
        )
        origin.lead_in = (lead_in, key, point, track, accent)
        for i, (row, span) in enumerate(zip(rows, widths)):
            start = {"center": (w - span) / 2, "right": w - span}.get(align, 0)
            for parts, pt, tracking, ink, x in row:
                line = self.rows([([parts], 0, 0)], pt, lead, tracking, ink)[0]
                box.add(trace(line, origin), start + x, i * lead + (size - pt) * 0.291)
        box.h = len(rows) * lead
        return box

    def small(self, text, w, size=8, align="left", color=None):
        return self.text(
            text.upper(),
            w,
            size,
            size * 1.38,
            "b",
            align,
            color or self.d.gilt,
            track=size * 0.127,
            hyphen=False,
        )
