"""Shaping and minimum-rag paragraph breaks for the horizontal Latin pilot."""

import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import uharfbuzz as hb
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import ShapeData, ShapedStr, TTFont

from .fonts import file_face
from .model import digest, require

FACES = {
    "display": "DMSerifDisplay-Regular",
    "displayItalic": "DMSerifDisplay-Italic",
    "roman": "Spectral-Regular",
    "italic": "Spectral-Italic",
    "semibold": "Spectral-SemiBold",
    "mono": "IBMPlexMono-Medium",
}


@lru_cache
def builtin(key):
    data = (Path(__file__).parent / "fonts" / (FACES[key] + ".ttf")).read_bytes()
    name = "Kernfinch-" + key
    pdfmetrics.registerFont(TTFont(name, BytesIO(data), shapable=True))
    return hb.Font(hb.Face(data)), name, digest(data)


# A composed document names its faces by resolved keys: a built-in name, or "@" and the
# path of a face file, followed by ">" and the key of its italic face when it has one.


def face(key):
    """(HarfBuzz font, PDF font name, SHA-256) for a resolved face key."""
    key = key.split(">", 1)[0]
    if key.startswith("@"):
        return file_face(key[1:])
    return builtin(key)


def italic_key(key):
    if ">" in key:
        return key.split(">", 1)[1]
    return "italic" if key == "roman" else None


def label(key):
    """A face key as the document names it: built-in name or file name."""
    key = key.split(">", 1)[0]
    return Path(key[1:]).name if key.startswith("@") else key


@dataclass(frozen=True)
class Run:
    text: ShapedStr
    width: float
    ink: tuple[float, float, float, float]
    parts: tuple = ()


NO_BREAK = "\u00a0\u202f"


def clean(text):
    """Normalize manuscript whitespace: any line ending, tabs, repeated and edge spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    return "\n".join(" ".join(filter(None, line.split(" "))) for line in text.split("\n"))


def missing(text, key):
    """Characters in text that the face has no glyph for."""
    font = face(key)[0]
    return sorted({c for c in text if not font.get_nominal_glyph(ord(c))})


def check_copy(text, target):
    require(
        text == text.strip() and "  " not in text,
        "spacing",
        "Use single interior spaces and separate paragraphs",
        target=target,
    )
    for char in set(text):
        code = ord(char)
        require(
            32 <= code < 127 or 160 <= code <= 591 or 0x2000 <= code <= 0x206F or code == 0x20AC,
            "unsupported_script",
            "Only printable Latin text and supported punctuation in this profile",
            target=target,
            scalar=f"U+{code:04X}",
        )
        require(
            char == " "
            or char in NO_BREAK
            or (not char.isspace() and unicodedata.category(char)[0] not in "CM"),
            "unsupported_character",
            "Use visible characters, single spaces and precomposed accents",
            target=target,
            scalar=f"U+{code:04X}",
        )


def shape(text, key, size, tracking, extra_space=0.0, trailing=False):
    """Shape one run. With trailing, the last glyph is followed by more text in another
    face, so it takes the same tracking and justification space as any other glyph."""
    # A font file can be replaced while a server runs. Its name here changes with it.
    version = face(key)[1] if key.startswith("@") else None
    return _shape(text, key, version, size, tracking, extra_space, trailing)


@lru_cache(maxsize=4096)
def _shape(text, key, version, size, tracking, extra_space, trailing):
    font, name, _ = face(key)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.direction, buf.script, buf.language = "ltr", "Latn", "en"
    # Keep a 1:1 Unicode map for extraction. Use GPOS kerning without ligature substitution.
    # rvrn draws the dollar sign of some bold faces with another glyph, which has no character.
    plain = dict.fromkeys(("liga", "dlig", "clig", "calt", "rvrn"), False)
    hb.shape(font, buf, {"kern": True, **plain})
    for char in text:
        require(
            font.get_nominal_glyph(ord(char)),
            "missing_glyph",
            f"The {label(key)} face has no glyph for U+{ord(char):04X}",
            font=label(key),
            scalar=f"U+{ord(char):04X}",
            text=text[:60],
        )
    require(
        len(text) == len(buf.glyph_infos),
        "unsupported_cluster",
        "Use a single glyph per character in this proof profile",
    )
    factor = 1000 / font.face.upem
    widths = pdfmetrics.getFont(name).face.charWidths
    cursor, metrics = 0, []
    bounds = []
    for i, (info, pos) in enumerate(zip(buf.glyph_infos, buf.glyph_positions)):
        char = text[i]
        glyph = info.codepoint
        require(
            glyph and glyph == font.get_nominal_glyph(ord(char)) and info.cluster == i,
            "missing_glyph",
            f"{label(key)} cannot represent U+{ord(char):04X} in this profile",
            font=label(key),
        )
        advance = pos.x_advance * factor
        if i < len(text) - 1 or trailing:
            advance += (tracking + (extra_space if char == " " else 0)) * 1000 / size
        offx, offy = pos.x_offset * factor, pos.y_offset * factor
        metrics.append(ShapeData(i, advance, 0, offx, offy, widths[ord(char)]))
        ext = font.get_glyph_extents(glyph)
        if ext and ext.width:
            x = cursor + offx + ext.x_bearing * factor
            y = -offy - ext.y_bearing * factor
            bounds.append((x, y, x + ext.width * factor, y - ext.height * factor))
        cursor += advance
    ink = (
        tuple(op(v[i] for v in bounds) * size / 1000 for i, op in enumerate((min, min, max, max)))
        if bounds
        else (0, 0, 0, 0)
    )
    return Run(ShapedStr(text, shapeData=metrics), cursor * size / 1000, ink)


def slice_spans(spans, start, length):
    return [
        (max(0, span[0] - start), min(length, span[1] - start), *span[2:])
        for span in spans
        if span[1] > start and span[0] < start + length
    ]


def measure(text, style, extra=0, emphasis=()):
    if not emphasis:
        return shape(text, style.font, style.size, style.tracking, extra)
    # Spans are (start, end) for italic emphasis, or (start, end, face, color, name) for a
    # character style. Parts record each piece's face, and its colour when it has one.
    pieces = []
    start = 0
    for span in emphasis:
        a, b = span[:2]
        if a > start:
            pieces.append((style.font, text[start:a], None))
        if len(span) > 2:
            pieces.append((span[2] or style.font, text[a:b], span[3]))
        else:
            pieces.append((italic_key(style.font), text[a:b], None))
        start = b
    if start < len(text):
        pieces.append((style.font, text[start:], None))
    parts = []
    bounds = []
    x = 0
    for n, (key, piece, color) in enumerate(pieces):
        run = shape(piece, key, style.size, style.tracking, extra, n < len(pieces) - 1)
        parts.append((key, run.text) + ((color,) if color else ()))
        lft, top, rgt, bot = run.ink
        bounds.append((x + lft, top, x + rgt, bot))
        x += run.width
    ink = tuple(op(box[i] for box in bounds) for i, op in enumerate((min, min, max, max)))
    return Run(text, x, ink, tuple(parts))


def breaks(words, style, width, indent=0, emphasis=(), glue=frozenset()):
    """Suffix DP minimizes squared rag, discouraging one-word paragraph endings.
    Glued pieces are parts of one hyphenated word: they join without a space, and a
    line ending inside a word is one hyphen wider and slightly penalized."""
    n = len(words)
    widths = []
    offset = 0
    for word in words:
        ranges = slice_spans(emphasis, offset, len(word)) if emphasis else ()
        widths.append(measure(word, style, emphasis=ranges).width)
        offset += len(word) + 1
    gap = measure(" ", style).width + 2 * style.tracking
    hyphen = measure("-", style).width + style.tracking if glue else 0
    cost = [float("inf")] * n + [0.0]
    following = [None] * n
    for i in range(n - 1, -1, -1):
        used = -gap + (indent if i == 0 else 0)
        for j in range(i, min(n, i + 150)):
            used += (style.tracking if j - 1 in glue and j > i else gap) + widths[j]
            if used + (hyphen if j in glue else 0) > width + 0.001:
                if j in glue:
                    continue  # A shorter piece of this word may still fit with its hyphen.
                break
            slack = (width - used) / width
            if j in glue:
                # Ending inside a word: hyphen width and a small cost. A piece alone on its
                # line only when there is no other way to set the word.
                penalty = ((width - used - hyphen) / width) ** 2 + (100 if j == i else 0.08)
            elif j == n - 1:
                penalty = 0.3 if j == i and i else 0
            else:
                penalty = slack**2
                if style.align == "justify" and width - used > max(1, j - i) * style.size * 0.4:
                    penalty += 0.15
            score = penalty + cost[j + 1]
            if score < cost[i]:
                cost[i], following[i] = score, j + 1
        if following[i] is None:
            # Stop this column at an unbreakable token. A wider next frame may take it.
            cost[i] = 1000 + cost[i + 1]
    return following


def paragraph_breaks(words, style, width, indent=0, emphasis=(), glue=frozenset()):
    """Choose all of a justified paragraph's breaks together, scored with the edition's
    line-quality rules: word spaces may tighten to SPACE_MIN or widen, adjacent lines
    keep similar spacing, hyphens are limited and a lone last word is avoided.

    Returns the same shape as breaks(): following[i] is the end of the line starting at
    piece i. Starting at 0 it follows the best path; other starts assume a fresh column.
    Falls back to breaks() if no path keeps every line within the limits."""
    from .justify import (
        HYPHEN_COST,
        HYPHEN_LIMIT,
        LINE_COST,
        SPACE_MAX,
        SPACE_MIN,
        ending_cost,
        fitness,
        lone_word_cost,
        spacing_cost,
        transition_cost,
    )

    n = len(words)
    widths = []
    offset = 0
    for word in words:
        ranges = slice_spans(emphasis, offset, len(word)) if emphasis else ()
        widths.append(measure(word, style, emphasis=ranges).width)
        offset += len(word) + (0 if len(widths) - 1 in glue else 1)
    space = measure(" ", style).width + 2 * style.tracking
    hyphen = measure("-", style).width + style.tracking if glue else 0
    inf = float("inf")

    def lines_from(i):
        """Feasible lines starting at piece i: (end, cost, fit, hyphenated)."""
        out = []
        ink, gaps = 0.0, 0
        measure_ = width - (indent if i == 0 else 0)
        for j in range(i, min(n, i + 150)):
            if j > i and j - 1 not in glue:
                gaps += 1
            elif j > i:
                ink += style.tracking
            ink += widths[j]
            if ink + gaps * space * SPACE_MIN > measure_ + 0.001:
                break
            broken = j in glue
            if broken and j == i:
                continue
            end = j == n - 1
            used = ink + (hyphen if broken else 0)
            slack = measure_ - used
            # The last line keeps its natural spaces.
            if slack < gaps * space * (1 if end else SPACE_MIN) - 0.001:
                continue
            fill = (used + gaps * space) / measure_
            if end:
                ratio = 1.0
                cost = 0 if i == 0 else ending_cost(fill, gaps)
            elif not gaps:
                if fill < 0.72:
                    continue
                ratio, cost = 1.0, lone_word_cost(fill)
            else:
                ratio = slack / (gaps * space)
                cost = spacing_cost(ratio) + (190 if ratio > SPACE_MAX else 0)
            cost += LINE_COST + (HYPHEN_COST if broken else 0)
            out.append((j + 1, cost, fitness(ratio, end), broken))
        return out

    # best[i][state] = cost from piece i to the end, given the line before i.
    states = [(run, fit) for run in range(HYPHEN_LIMIT + 1) for fit in (-1, 0, 1)]
    best = [dict.fromkeys(states, inf) for _ in range(n)] + [dict.fromkeys(states, 0.0)]
    choice = [dict.fromkeys(states) for _ in range(n)]
    for i in range(n - 1, -1, -1):
        options = lines_from(i)
        for run, previous in states:
            for end, cost, fit, broken in options:
                streak = run + 1 if broken else 0
                if streak > HYPHEN_LIMIT:
                    continue
                total = cost + transition_cost(streak, fit, previous) + best[end][(streak, fit)]
                if total < best[i][(run, previous)]:
                    best[i][(run, previous)] = total
                    choice[i][(run, previous)] = (end, (streak, fit))
    fallback = breaks(words, style, width, indent, emphasis, glue)
    if best[0][(0, 0)] == inf:
        return fallback
    following = [choice[i][(0, 0)][0] if choice[i][(0, 0)] else fallback[i] for i in range(n)]
    i, state = 0, (0, 0)
    while i < n and choice[i][state]:
        end, state = choice[i][state]
        following[i] = end
        i = end
    return following
