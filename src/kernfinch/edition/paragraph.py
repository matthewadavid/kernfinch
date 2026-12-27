"""Line breaking over a paragraph graph, measured in points.

A break is (word index, suffix position). Alternatives may end at word
boundaries or dictionary hyphens. Paths retain the previous hyphen streak
and spacing class so adjacent lines can be scored together.
"""

import re
from collections import Counter
from contextvars import ContextVar
from functools import lru_cache
from operator import itemgetter

from ..justify import (
    HYPHEN_COST,
    LINE_COST,
    ending_cost,
    fitness,
    lone_word_cost,
    spacing_cost,
    transition_cost,
)
from .type import cut as divided
from .type import spaced

OPEN = {"“": 0.53, "‘": 0.53, '"': 0.42, "(": 0.31, "[": 0.31}
CLOSE = {
    ".": 0.65,
    ",": 0.62,
    "”": 0.54,
    "’": 0.54,
    '"': 0.42,
    ")": 0.32,
    "]": 0.32,
    "-": 0.35,
    ":": 0.33,
    ";": 0.33,
    "?": 0.19,
    "!": 0.22,
    "…": 0.25,
}


def protrusion(t, word, size, left):
    key, text = word[0 if left else -1]
    char = text[0 if left else -1]
    factor = (OPEN if left else CLOSE).get(char)
    return min(size * 0.28, t.metrics(key, char)[0] * size * factor) if factor else 0.0


# Scope shared line solutions to one repair operation. Never retain manuscript text across requests.
repair_cache = ContextVar("repair_cache", default=None)


def compose(t, text, width, size, face, indent, drop, reference_drop, shorter=False):
    """Keep successful settings intact. Revisit weak paragraphs with bounded glyph scaling."""
    args = (t, text, width, size, face, indent, drop, reference_drop)
    if shorter:
        return search(*args, refine=True, shorter=True)
    base, reason = search(*args)
    if reason == "no_feasible_path" and t.d.finish_pages and t.d.rhythm and not t.d.keep_breaks:
        candidate, status = search(*args, refine=True, rhythm=True, fine=True)
        if (
            status == "optimized"
            and quality(describe(t, candidate, width, size, "", status))[0]
            < quality(describe(t, base, width, size, "", reason))[0]
        ):
            base, reason = candidate, status
    if reason != "optimized" or not t.d.expansion or not t.d.optical:
        return base, reason
    before = quality(describe(t, base, width, size, "", reason))
    if before[0] == 0:
        return base, reason
    alternative, status = search(*args, refine=True)
    if (
        status == "optimized"
        and quality(describe(t, alternative, width, size, "", status)) < before
    ):
        base, reason = alternative, status
        before = quality(describe(t, base, width, size, "", reason))
    if t.d.rhythm and before[0]:
        revised, status = search(*args, refine=True, rhythm=True)
        if (
            status == "optimized"
            and quality(describe(t, revised, width, size, "", status)) < before
        ):
            base, reason = revised, status
            before = quality(describe(t, base, width, size, "", reason))
        if before[0] and t.d.version in ("1.0", "1.1"):
            refined, status = search(*args, refine=True, rhythm=True, fine=True)
            if (
                status == "optimized"
                and quality(describe(t, refined, width, size, "", status)) < before
            ):
                base, reason = refined, status
    return base, reason


# The allowances compose tries in turn on a paragraph with flagged lines.
STAGES = (
    dict(),
    dict(refine=True),
    dict(refine=True, rhythm=True),
    dict(refine=True, rhythm=True, fine=True),
)


def attainable(t, args, count):
    """Whether compose might set a paragraph in count lines with none of them flagged.

    False is certain. It is found by following unflagged lines only, without weighing them, so
    it takes a fraction of the time of the searches it saves."""
    return any(Lines(t, *args, **allowances).unflagged(count) for allowances in STAGES)


def quality(rows):
    return (
        sum(bool(r["flags"]) for r in rows),
        sum(abs(r["space_ratio"] - 1) ** 2 for r in rows if not r["last"])
        + sum(0.1 for r in rows if r["hyphen"]),
    )


def substantial_word(text, length, size, measure):
    """A complete word can carry a line. Never accept a broken suffix."""
    return (
        length >= max(6 * size, 0.18 * measure)
        and re.fullmatch(r"[^\W\d_]{3,}(?:[-‐‑][^\W\d_]{3,})*[.,!:;?’”)]*", text) is not None
    )


class Lines:
    """The lines a paragraph can be broken into, at one size and with one set of allowances.

    legacy holds the greedy breaks, and reason says why there is nothing better to look for,
    if there is not. candidates(i, cut, shift) lists the lines that can start at word i, less
    its first cut letters, best first.
    """

    def __init__(
        self,
        t,
        text,
        width,
        size,
        face,
        indent,
        drop,
        reference_drop,
        refine=False,
        shorter=False,
        rhythm=False,
        fine=False,
        exact_lines=None,
        polish=False,
        whole_words=False,
        additional_fit=False,
    ):
        self.legacy = t.wrap(
            text, width, size, face, indent, reference_drop, "justify", 0, t.d.hyphenate
        )
        self.reason = None
        mode = t.d.composer
        if not self.legacy or mode == "legacy":
            self.reason = "legacy"
            return
        self.words, self.total, self.letters = t.measured(text, size, face)
        # The bounded search protects a long-running agent from a malformed
        # chapter supplied as one paragraph. Keep the complete greedy result.
        if len(self.words) > 900:
            self.reason = "paragraph_limit"
            return
        self.t, self.width, self.size = t, width, size
        self.indent, self.drop = indent, drop
        self.target = len(self.legacy) - int(shorter)
        if shorter or exact_lines:
            mode = "preserve"
            self.target = exact_lines or self.target
        self.preserve = mode == "preserve"
        self.limit = self.target + (2 if mode == "quality" else 0)
        self.space = t.metrics(face, " ")[0] * size
        self.refine, self.rhythm, self.fine = refine, rhythm, fine
        self.exact_lines, self.polish = exact_lines, polish
        self.whole_words, self.additional_fit = whole_words, additional_fit
        self.adjust = (
            max(t.d.letter_space, t.d.rescue_tracking)
            if rhythm and t.d.letter_space
            else t.d.letter_space
        )
        self.expansion = max(t.d.expansion, t.d.rescue_expansion) if rhythm else t.d.expansion
        if polish and self.adjust and self.expansion:
            self.adjust = max(self.adjust, t.d.copyfit_spacing)
            self.expansion = max(self.expansion, t.d.copyfit_spacing)
            if additional_fit:
                self.adjust = max(self.adjust, 0.022)
                self.expansion = max(self.expansion, 0.023)
        self.turns = {}
        self.hang = {}
        self.candidates = lru_cache(None)(self._candidates)

    def unflagged(self, count):
        """Whether lines that describe would not flag can be joined into a paragraph of count."""
        if self.reason or count > self.limit or (self.preserve and count != self.target):
            return False
        n = len(self.words)
        sound = lru_cache(None)(self._sound)
        reached = {(0, 0, False)}
        for line in range(count):
            shift, ahead = self.shift(line), set()
            for i, cut, hyphen in reached:
                for end, suffix, turned in sound(i, cut, shift):
                    if hyphen and turned:
                        continue
                    if end < n:
                        ahead.add((end, suffix, turned))
                    elif line == count - 1:
                        return True
            reached = ahead
        return False

    def _sound(self, i, cut, shift):
        """The candidates describe would pass, as (next word, suffix, ends in a hyphen). In
        doubt, as where a sum may round either way, a line is kept."""
        t, size, width = self.t, self.size, self.width
        space = t.metrics("r", " ")[0] * size
        result = []
        for end, suffix, _, _, _, gap, layout in self.candidates(i, cut, shift):
            prefix, gaps, word, x, _, tracking, factor = layout
            ratio, last = gap / space, end == len(self.words)
            if ratio < 0.82 or (not last and ratio > 1.6):
                continue
            words = [*prefix[:gaps], word]
            length = factor * sum(t.width(part, size, tracking) for part in words) + gap * gaps
            if not last and x + length < width - size * 0.4 - 0.001:
                continue
            text = "".join(token for _, token in word)
            if last and i and not gaps and not substantial_word(text, length + 0.001, size, width):
                continue
            result.append((end, suffix, text.endswith("-")))
        return result

    def shift(self, line):
        """How far a line is set in from the left."""
        return self.drop if self.drop and line < 3 else (self.indent if not line else 0)

    def overhang(self, word):
        """How far a word may hang over the right margin."""
        if not self.t.d.optical:
            return 0.0
        right = protrusion(self.t, word, self.size, False)
        if self.fine and right:
            right = min(self.size * 0.36, right * 1.20)
        return right

    def divided(self, j, current, cut):
        """Where word j can turn: (the part before, its width, its letters, its overhang,
        the suffix position) for each. A negative position is a turn with no added hyphen."""
        t = self.t
        polish, additional_fit = self.polish, self.additional_fit
        k, raw = current[0]
        cuts = []
        core = raw.rstrip(".,!?;:’”)]") if self.refine else raw
        # Prefer existing separators in a long URL, file name or DOI.
        # A negative suffix is a lossless break with no invented hyphen.
        if t.d.finish_pages and not t.d.keep_breaks and len(raw) > 12:
            token = self.words[j][0][1]
            if re.search(r"://|(?:doi:|www\.)|[\w-]+\.[a-z]{2,8}\b", token, re.I):
                for m in re.finditer(r"(?<=\w)[/._?&=-]+(?=\w)", raw):
                    stop = m.end()
                    if stop >= 4 and len(raw) - stop >= 3:
                        cuts.append((divided(raw, stop, False), -(stop + cut)))
        # On a failed exact fit, an existing hyphen between letters
        # is a lossless break. Never split numbers, links or identifiers.
        rescue = (
            additional_fit
            and polish
            and t.d.finish_pages
            and not t.d.keep_breaks
            and re.fullmatch(r"[^\W\d_]+(?:[-‐][^\W\d_]+)+", core)
        )
        if self.fine and (t.d.break_compounds or rescue) and not cut:
            for match in re.finditer("[-‐–—]" if polish else "[-‐–]", raw):
                stop = match.end()
                if stop >= 3 and len(core) - stop >= 2:
                    cuts.append((divided(raw, stop, False), -stop))
        if additional_fit and polish and not cut and not re.match(r"\(?https?://", raw):
            # Sentence punctuation touching a capital and closing quotes before
            # a dash can carry a lossless break, even inside one source token.
            if t.d.finish_pages and not t.d.keep_breaks:
                for m in re.finditer(
                    r"(?<=[^\W\d_][”’])[–—](?=[^\W\d_])|(?<=\))[.!?](?=[A-Z][a-z])", core
                ):
                    stop = m.end()
                    if 3 <= stop <= len(core) - 2:
                        cuts.append((divided(raw, stop, False), -stop))
            # Slash-delimited alternatives can turn after the slash. Keep dates and fractions intact.
            for m in re.finditer(r"(?<=[^\W\d_])/(?=[^\W\d_])", core):
                if m.end() >= 3 and len(core) - m.end() >= 2:
                    cuts.append((divided(raw, m.end(), False), -m.end()))
        if polish and not core.isalpha() and not cut:
            # Preserve existing punctuation around words and within compounds.
            if re.match(r"\(?https?://", raw):
                for stop in [
                    m.end()
                    for m in re.finditer(r"/+|[.?&]", raw)
                    if m.end() >= 7 and len(raw) - m.end() >= 4
                ]:
                    cuts.append((divided(raw, stop, False), -stop))
            elif re.fullmatch(
                r"""[^\W\d_](?:[^\W\d_]|['’–—‐-])*[^\W\d_]|[“‘"(\[]+[^\W\d_]+""", core
            ):
                for match in re.finditer(r"[^\W\d_]{5,}", core):
                    for pos in t.divisions(match[0], True):
                        stop = match.start() + pos
                        cuts.append((divided(raw, stop), stop))
        if core.isalpha() and not cut:
            for pos in t.divisions(core, self.fine):
                cuts.append((divided(raw, pos), pos))
        parts = [(((k, part),), suffix) for part, suffix in cuts]
        return [
            (part, t.width(part, self.size), spaced(part), self.overhang(part), suffix)
            for part, suffix in parts
        ]

    def _candidates(self, i, cut, shift):
        t, words, total, size, space = self.t, self.words, self.total, self.size, self.space
        n = len(words)
        refine, rhythm, fine = self.refine, self.rhythm, self.fine
        exact_lines, polish = self.exact_lines, self.polish
        adjust, expansion = self.adjust, self.expansion
        space_min, space_max = t.d.space_min, t.d.space_max
        parts = words[i]
        cut = abs(cut)
        if cut:
            k, v = parts[0]
            parts = ((k, v[cut:]),)
        left = protrusion(t, parts, size, True) if t.d.optical and not shift else 0
        measure = self.width - shift + left
        # First, every place this line could end.
        ends = []
        prefix = []
        ink = 0.0
        count = 0
        near = measure - size * (4 if exact_lines else 1.5)
        slim = 1 + (expansion if refine else 0)
        for j in range(i, n):
            first = j == i and cut
            current = parts if j == i else words[j]
            span = t.width(current, size) if first else total[j]
            gaps = j - i
            if (
                ink + span + gaps * space >= near
                and t.d.hyphenate
                and len(current) == 1
                and not getattr(current[0][1], "links", ())
            ):
                if first:
                    turns = self.divided(j, current, cut)
                elif (turns := self.turns.get(j)) is None:
                    turns = self.turns[j] = self.divided(j, current, 0)
                for part, advance, extra, right, suffix in turns:
                    ends.append((part, advance, count + extra, right, j, suffix, gaps, ink))
            extra = spaced(current) if first else self.letters[j]
            if first:
                right = self.overhang(current)
            elif (right := self.hang.get(j)) is None:
                right = self.hang[j] = self.overhang(current)
            ends.append((current, span, count + extra, right, j + 1, 0, gaps, ink))
            count += extra
            ink += span
            prefix.append(current)
            if ink + gaps * space * space_min > measure * slim + size * 0.3 + count * size * (
                adjust
            ) * (1 if fine else 0.5):
                break
        # Then, how well each would sit.
        options = []
        for word, advance, count, right, nextword, suffix, gaps, ink in ends:
            end = nextword == n
            slack = measure + right - ink - advance
            tracking = 0
            factor = 1.0
            if count and gaps:
                # Distribute modest changes between word spaces and
                # letter spacing. Preserve natural spacing at paragraph end.
                adjustment = slack - gaps * space
                if not end or adjustment < 0:
                    tracking = min(
                        size * adjust,
                        max(
                            -size * adjust * (1 if fine else 0.5),
                            adjustment * (0.60 if rhythm else 0.33) / count,
                        ),
                    )
                    slack -= count * tracking
                    if refine and (polish or not (self.drop and not i)):
                        ink_width = ink + advance + count * tracking
                        residual = slack - gaps * space
                        # Expand only as far as needed to restore moderate spaces.
                        # Shrinking is bounded independently of tracking.
                        wanted = residual - min(
                            0.14 * gaps * space, max(-0.08 * gaps * space, residual * 0.25)
                        )
                        change = max(-expansion, min(expansion, wanted / max(ink_width, 1)))
                        factor = round(1 + change, 6)
                        slack -= (factor - 1) * ink_width
            if exact_lines and count and gaps and not end and slack > gaps * space * 1.59:
                # Spend the remaining spacing budget before leaving an over-wide gap.
                ideal = max(0.9, min(1.48, (measure + right - ink - advance) / (gaps * space)))
                extra = measure + right - ink - advance - gaps * space * ideal
                tracking = max(-size * adjust, min(size * adjust, extra * 0.55 / count))
                set_width = ink + advance + tracking * count
                factor = round(
                    1
                    + max(
                        -expansion,
                        min(expansion, (extra - tracking * count) / max(set_width, 1)),
                    ),
                    6,
                )
                slack = measure + right - set_width * factor
                if slack > gaps * space * 1.58:
                    tracking = min(
                        size * adjust,
                        tracking + (slack - gaps * space * 1.54) / (count * factor),
                    )
                    slack = measure + right - (ink + advance + tracking * count) * factor
            if polish and gaps and count and slack < gaps * space * space_min:
                # Use the remaining compression only if it makes this break legal.
                wanted = measure + right - gaps * space * space_min
                tracking = max(
                    -size * adjust,
                    min(tracking, (wanted / (1 - expansion) - ink - advance) / count),
                )
                set_width = ink + advance + tracking * count
                factor = round(max(1 - expansion, min(factor, wanted / set_width)), 6)
                slack = measure + right - set_width * factor
            if slack < gaps * space * space_min - 0.001:
                continue
            gap = space if not gaps or (end and slack >= gaps * space) else slack / gaps
            ratio = gap / space
            final_width = (ink + advance + tracking * count) * factor + gap * gaps
            fill = final_width / measure
            if end:
                # Short last lines are costly only after the first line.
                badness = 0 if i == 0 and cut == 0 else ending_cost(fill, gaps)
                # A suffix followed by one last word is still a weak ending.
                if exact_lines and (i or cut) and fill < 0.25:
                    badness += (0.25 - fill) * 240
                if cut and gaps <= 2:
                    badness += 740 if gaps == 1 else 65
            elif not gaps:
                if fill < 0.72:
                    continue
                badness = lone_word_cost(fill)
            else:
                badness = spacing_cost(ratio)
                if ratio > space_max:
                    # Keep explicitly ragged lines visible to the reviewer.
                    gap = space
                    badness += 1200 if fine else 190
                    tracking = 0
                    factor = 1.0
            if refine:
                badness += 3.5 * ((factor - 1) / 0.018) ** 2
                if not end and ratio > 1.6:
                    badness += 1000 if fine else 360 if rhythm else 65
            if polish:
                # Only pursue paths that actually meet the proof tolerances.
                if (not end and (ratio > 1.5999 or fill < 1 - size * 0.4 / measure)) or (
                    end
                    and not gaps
                    and i
                    and not (
                        self.whole_words
                        and not cut
                        and substantial_word(
                            "".join(token for _, token in word), final_width, size, self.width
                        )
                    )
                ):
                    continue
            hyphen = (
                suffix > 0 if t.d.finish_pages and not t.d.keep_breaks else bool(suffix)
            ) or word[-1][1].endswith("-")
            if hyphen:
                badness += HYPHEN_COST
            badness += 5 * (tracking / (size * 0.014)) ** 2
            fit = fitness(ratio, end)
            options.append(
                (
                    nextword,
                    suffix,
                    hyphen * 3 + fit + 1,
                    fit,
                    LINE_COST + badness,
                    gap,
                    (prefix, gaps, word, shift - left, gap, tracking, factor),
                )
            )
        # Retain normal options plus the least bad very loose line as a
        # fallback. This avoids paths made of tiny fragments in narrow text.
        return sorted(options, key=itemgetter(4))[: 12 if rhythm else 7]


@lru_cache(8)
def steps(limit):
    """The hyphen streak and cost of a next line, by the streak and spacing class so far and
    by whether the next line ends in a hyphen and its spacing class. None: too many hyphens."""

    def step(streak, previous, hyphen, fit):
        run = streak + 1 if hyphen else 0
        return None if run > limit else (run, transition_cost(run, fit, previous), hyphen)

    return [
        [[step(s, p, h, f) for h in (False, True) for f in (-1, 0, 1)] for p in (-1, 0, 1)]
        for s in range(limit + 1)
    ]


def search(t, *args, **allowances):
    lines = Lines(t, *args, **allowances)
    if lines.reason:
        return lines.legacy, lines.reason
    n, target, space = len(lines.words), lines.target, lines.space
    rhythm, preserve = lines.rhythm, lines.preserve
    table = steps(t.d.hyphen_limit)
    # Each state keeps its score and its path: the last line, its suffix and the path before.
    states = {(0, 0, 0, 0): (0.0, None)}
    best = None
    for line in range(lines.limit):
        new = {}
        shift = lines.shift(line)
        for (start, cut, streak, previous), (score, path) in states.items():
            row = table[streak][previous + 1]
            before = path[0][4] if path else 0
            for end, suffix, kind, fit, cost, gap, layout in lines.candidates(start, cut, shift):
                step = row[kind]
                if step is None:
                    continue
                run, penalty, hyphen = step
                if rhythm and path and end != n:
                    # Penalize dramatic changes in whitespace on adjacent justified lines.
                    penalty += 24 * ((gap - before) / space) ** 2
                    if hyphen and previous:
                        penalty += 2
                value = score + cost + penalty
                if end == n:
                    if preserve and line + 1 != target:
                        continue
                    value += abs(line + 1 - target) * 18
                    if best is None or value < best[0]:
                        best = (value, (layout, suffix, path))
                    continue
                if best and value >= best[0]:
                    continue
                k = (end, suffix, run, fit)
                old = new.get(k)
                if old is None or value < old[0]:
                    new[k] = (value, (layout, suffix, path))
        if not new:
            break
        states = dict(sorted(new.items(), key=lambda pair: pair[1][0])[:48])
    if best is None:
        return lines.legacy, "no_feasible_path"
    result = []
    path = best[1]
    while path:
        (prefix, gaps, word, *setting), suffix, path = path
        result.append((([*prefix[:gaps], word], *setting), suffix))
    result.reverse()
    # Reassembling discretionary breaks must recover the original characters.
    original = "".join(part for word in lines.words for _, part in word)
    recovered = []
    for (row, *_), suffix in result:
        chunk = "".join(part for word in row for _, part in word)
        recovered.append(chunk[:-1] if suffix > 0 else chunk)
    if original != "".join(recovered):
        return lines.legacy, "source_mismatch"
    return [layout for layout, _ in result], "optimized"


def describe(t, layout, w, size, source, reason):
    """Report actual word spacing, visible end marks and review conditions."""
    space = t.metrics("r", " ")[0] * size
    out = []
    streak = 0
    for i, (words, x, gap, *extra) in enumerate(layout):
        track = extra[0] if extra else 0
        factor = extra[1] if len(extra) > 1 else 1
        length = factor * sum(t.width(word, size, track) for word in words) + gap * (len(words) - 1)
        text = " ".join("".join(token for _, token in word) for word in words)
        hyphen = text.endswith("-")
        streak = streak + 1 if hyphen else 0
        last = i == len(layout) - 1
        ratio = gap / space
        flags = []
        if not last and ratio > 1.6:
            flags.append("loose")
        if not last and x + length < w - size * 0.4:
            flags.append("ragged")
        if ratio < 0.82:
            flags.append("tight")
        intact = False
        if last and i and len(words) == 1:
            intact = (
                reason == "optimized"
                and t.d.version == "1.1"
                and t.d.composer == "quality"
                and t.d.whole_word_endings
                and not out[-1]["hyphen"]
                and substantial_word(text, length, size, w)
            )
            if not intact:
                flags.append("single_word_end")
        if streak > 1:
            flags.append("adjacent_hyphens")
        if not i and reason not in ("legacy", "optimized"):
            flags.append(reason)
        out.append(
            dict(
                source=source,
                line=i + 1,
                text=text,
                method=reason,
                words=len(words),
                tracking=round(track, 4),
                glyph_scale=factor,
                last=last,
                space_ratio=round(ratio, 3),
                hyphen=hyphen,
                hang_left=round(max(0, -x), 3),
                hang_right=round(max(0, x + length - w), 3),
                flags=flags,
                **({"ending": "intact_word"} if intact else {}),
            )
        )
    return out


def stats(rows):
    counts = Counter(flag for row in rows for flag in row["flags"])
    spaces = [abs(r["space_ratio"] - 1) for r in rows if not r["last"] and r["words"] > 1]
    return dict(
        lines=len(rows),
        paragraphs=sum(r["line"] == 1 for r in rows),
        optimized=sum(r["line"] == 1 and r["method"] == "optimized" for r in rows),
        hyphens=sum(r["hyphen"] for r in rows),
        adjusted_lines=sum(r.get("glyph_scale", 1) != 1 for r in rows),
        optical_lines=sum(bool(r["hang_left"] or r["hang_right"]) for r in rows),
        mean_space_deviation=round(sum(spaces) / len(spaces), 4) if spaces else 0,
        flagged_lines=sum(bool(row["flags"]) for row in rows),
        flags=dict(counts),
        intact_word_ends=sum(r.get("ending") == "intact_word" for r in rows),
    )


NOTES = {
    "loose": "Word spaces exceed 1.6 times the nominal space.",
    "tight": "Word spaces fall below 0.82 times the nominal space.",
    "ragged": "The line ends early to avoid excessive stretching.",
    "single_word_end": "One word or a broken suffix occupies the last line.",
    "adjacent_hyphens": "Successive lines end in hyphens.",
    "paragraph_limit": "The paragraph exceeded the search budget. Split it or inspect the greedy breaks.",
    "no_feasible_path": "The permitted spacing and line count left no path. The original breaks are retained.",
    "source_mismatch": "The source comparison failed. The original breaks are retained.",
}


def review(e, report, page=None):
    """Summarize a book, or explain only the lines on one page."""
    from ..model import require

    if page is not None:
        require(1 <= page <= len(e.pages), "page", "Physical page out of range")
    indexes = {}
    for row in e.typography:
        indexes.setdefault(row["page"], []).append(row)
    pages = []
    for pg in e.pages:
        if page is not None and page != pg.number:
            continue
        rows = indexes.get(pg.number, [])
        art = [
            dict(key=i["key"], ppi=i["ppi"])
            for i in report["below_300_ppi"]
            if i["page"] == pg.number
        ]
        issues = [i for i in report["issues"] if i.get("page") == pg.number]
        summary = stats(rows)
        if art or summary["flagged_lines"] or issues or page:
            pages.append(
                dict(number=pg.number, section=pg.section, metrics=summary, art=art, issues=issues)
            )
    result = dict(
        ok=not report["issues"],
        revision=report["revision"],
        page_count=len(e.pages),
        mode=e.d.composer,
        metrics=stats(e.typography),
        review_pages=pages,
        reasons=NOTES,
        issues=report["issues"],
    )
    if page:
        result["lines"] = indexes.get(page, [])
    return result


def settle(t, args, layout, reason):
    """Try a second break path at the same size and line count. Keep sound endings."""
    size = args[2]
    if reason != "optimized" or len(layout) < 2:
        return layout, reason

    def cost(lines):
        rows = describe(t, lines, args[1], size, "", reason)
        last = rows[-1]
        ending = len(last["text"].replace(" ", ""))
        weak = ending < 11 or last["words"] < 2
        flags, variance = quality(rows)
        return flags, int(weak), variance

    old = cost(layout)
    if not (old[0] or old[1]):
        return layout, reason
    trial, status = search(t, *args, refine=True, rhythm=True, fine=True, exact_lines=len(layout))
    if status == "optimized":
        new = cost(trial)
        if new[:2] < old[:2] and (new[0] < old[0] or new[2] <= old[2] + 0.15):
            return trial, status
    return layout, reason


def copyfit(t, args, layout, lead, additional_fit=False):
    """Rebreak a flagged paragraph. Never change a sound paragraph or a locked line.
    Prefer the same line count. Shortening one line is a last resort.
    """
    _, width, size, _, _, drop, _ = args
    if (
        len(layout) < 2
        or (t.d.finish_pages and len(layout) > 30)
        or not quality(describe(t, layout, width, size, "", "optimized"))[0]
    ):
        return None
    limit = t.d.copyfit_limit
    # Try both line counts at modest sizes before using a larger opt-in reduction.
    for count, lower, upper in [
        (len(layout), 0, min(limit, 0.025)),
        (len(layout) - 1, 0, min(limit, 0.025)),
        (len(layout) - 1, 0.025, limit),
    ]:
        if (drop and count != len(layout)) or upper <= lower:
            continue
        steps = [i / 1000 for i in range(4, 61, 4) if lower < i / 1000 < upper] + [upper]
        deltas = [0, *[s * x for x in steps for s in (-1, 1)]] if not lower else [-x for x in steps]
        for delta in deltas:
            if drop and abs(delta) > 0.008:
                continue
            pt = round(size * (1 + delta), 4)
            if pt < 8 or pt * 1.12 > lead + 0.0001:
                continue
            trial, status = search(
                t,
                *args[:2],
                pt,
                *args[3:],
                refine=True,
                rhythm=True,
                fine=True,
                exact_lines=count,
                polish=True,
                whole_words=t.d.whole_word_endings and count == len(layout),
                additional_fit=additional_fit,
            )
            if status == "optimized" and len(trial) == count:
                rows = describe(t, trial, width, pt, "", status)
                if not quality(rows)[0] and all(
                    r["hang_right"] <= size * 0.36 + 0.01 for r in rows
                ):
                    return pt, trial
    return None
