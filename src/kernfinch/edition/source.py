"""Read annotated Markdown into discrete, traceable blocks before composing pages."""

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from ..model import LayoutError, Model, digest, require, strict_load
from ..pictures import open_picture, turned, upright
from .identity import Grid, Hash, Hierarchy
from .shapes import named, shaped
from .styles import Style, resolve

HEX = r"^#[0-9a-fA-F]{6}$"
# A colour in a table or cell style: a hex value or one of the design's named colours.
SWATCH = r"^(#[0-9a-fA-F]{6}|ink|gilt|rule|pale|accent|none)$"


def web_host(url):
    from urllib.parse import urlsplit

    require(
        isinstance(url, str)
        and re.fullmatch(r"https://[A-Za-z0-9.-]+/[!-~]{0,2000}", url)
        and "\\" not in url,
        "reference",
        "Use an HTTPS source URL without credentials",
    )
    host = urlsplit(url).hostname
    require(
        host and "." in host and all(re.fullmatch("[a-z0-9-]+", part) for part in host.split(".")),
        "reference",
        "Invalid web source",
    )
    return host.removeprefix("www.")


class Partial(Model):
    """A style that leaves some settings to the one it is based on."""

    @model_validator(mode="before")
    @classmethod
    def left_out(cls, data):
        # A layout or an imprint copies the design of a project. A copy of a style lists every
        # setting, and those that the project left out are null there.
        if isinstance(data, dict) and data.keys() == cls.model_fields.keys():
            return {k: v for k, v in data.items() if v is not None}
        return data


class CellStyle(Partial):
    """How a group of table cells looks. Unset fields come from the style it is based on."""

    based_on: str | None = None
    fill: str | None = Field(default=None, pattern=SWATCH)
    color: str | None = Field(default=None, pattern=SWATCH)
    weight: Literal["regular", "bold"] | None = None
    italic: bool | None = None
    align: Literal["left", "right", "center", "decimal"] | None = None


class TableStyle(Partial):
    """A reusable look for tables. Unset fields come from the style it is based on."""

    based_on: str | None = None
    header: Literal["caps", "plain"] | None = None
    padding: float | None = Field(default=None, ge=1, le=8)
    banded: bool | None = None
    balance: bool | None = None
    band: str | None = Field(default=None, pattern=SWATCH)
    rule: str | None = Field(default=None, pattern=SWATCH)
    rule_weight: float | None = Field(default=None, ge=0, le=3)
    header_rule_weight: float | None = Field(default=None, ge=0, le=3)
    column_rule_weight: float | None = Field(default=None, ge=0, le=3)
    header_cells: str | None = None
    body_cells: str | None = None
    first_column: str | None = None
    last_row: str | None = None
    columns: list[str | None] | None = Field(default=None, max_length=16)


# Joins the words of a no-break match; drawn as an ordinary space.
NOBREAK = "\ue000"
# Toggles small capitals in running text, as * toggles italic.
SMALL_CAPS = "\ue001"
# An asterisk that is printed, not emphasis: one written \\*, or one without a partner.
STAR = "\ue002"
STARS = re.compile(r"\\\*|\*{3}(?!\*)|\*\*?")
# A page reference carries one of these after its number, counting up from TARGET, to name
# its target. It takes no space and is never drawn.
TARGET = 0xF0000
TARGETS = re.compile("[\U000f0000-\U000ffffd]")
AUTO_PLACES = ("text", "tables", "tabs", "boxes", "notes")


def stars(text):
    """Text in which only the asterisks that mark emphasis are left. The others become STAR.

    A mark opens before a letter and closes after one, as in Markdown, so the asterisks in
    "5 * 3" and "Damage* is halved" are printed. Emphasis inside emphasis turns it off. A mark
    with a space on its inner side still closes emphasis that nothing else closes. One left
    over at a quotation mark, in a paragraph with other emphasis, is a slip and is dropped."""
    if "*" not in text:
        return text
    marks = []  # [start, end, the kinds of emphasis it can open, can close, may be either]
    for m in STARS.finditer(text):
        a, b = m.span()
        kinds = {"*": "i", "**": "b", "***": "ib"}.get(m[0], "")
        left, right = a, b  # The ends of the whole row of asterisks.
        while left and text[left - 1] == "*" and text[left - 2 : left - 1] != "\\":
            left -= 1
        while right < len(text) and text[right] == "*":
            right += 1
        before, after = text[left - 1 : left], text[right : right + 1]
        if kinds == "i" and before.isdigit() and after.isdigit():
            kinds = ""  # 3*4
        opens, closes = bool(after.strip()), bool(before.strip())
        slip = m[0] == "*" and (before in ('"', "”", "»") if closes else after in ('"', "“", "«"))
        marks.append((a, b, kinds, opens, closes, slip and not (opens and closes)))
    used = [set() for _ in marks]
    for kind in "ib":
        pairs, begun, spare = [], [], []
        for n, (_, _, kinds, opens, closes, _) in enumerate(marks):
            if kind not in kinds:
                continue
            if closes and begun:
                pairs.append((begun.pop(), n))
            elif opens:
                begun.append(n)
            elif not closes:
                spare.append(n)
        start = None
        for n in sorted(begun + spare):
            if start is not None:
                pairs.append((start, n))
                start = None
            elif marks[n][3]:
                start = n
        for pair in pairs:
            for n in pair:
                used[n].add(kind)
    out, at = [], 0
    for (a, b, *_, slip), kept in zip(marks, used):
        size = sum({"i": 1, "b": 2}[k] for k in kept)
        literal = 1 if text[a] == "\\" else b - a - size
        if slip and not kept and any("i" in other for other in used):
            literal = 0
        out += [text[at:a], STAR * literal, "*" * size]
        at = b
    return "".join(out) + text[at:]


def bare(text):
    """Text without its emphasis marks."""
    return stars(text).replace("*", "").replace(STAR, "*")


class AutoStyle(Model):
    """Style every match of a pattern, or of listed words, without marking each one."""

    pattern: str | None = Field(default=None, max_length=500)
    words: list[str] | None = Field(default=None, max_length=500)
    case: bool = True
    bold: bool = False
    italic: bool = False
    nobreak: bool = False
    small_caps: bool = False
    places: list[Literal["text", "tables", "tabs", "boxes", "notes"]] = Field(
        default_factory=lambda: list(AUTO_PLACES)
    )

    @model_validator(mode="after")
    def check(self):
        if (self.pattern is None) == (self.words is None):
            raise ValueError("Give an automatic style either a pattern or a list of words")
        if not (self.bold or self.italic or self.nobreak or self.small_caps):
            raise ValueError("Give an automatic style bold, italic, small_caps or nobreak")
        if self.small_caps and (self.bold or self.italic):
            raise ValueError("Small capitals cannot also be bold or italic")
        try:
            self.regex()
        except re.error as error:
            raise ValueError(f"Automatic style pattern does not compile: {error}") from None
        if self.regex().search("") is not None:
            raise ValueError("An automatic style pattern must not match empty text")
        return self

    def regex(self):
        if self.words is not None:
            source = (
                r"(?<!\w)(?:"
                + "|".join(re.escape(w) for w in sorted(self.words, key=len, reverse=True))
                + r")(?!\w)"
            )
        else:
            source = self.pattern
        return re.compile(source, 0 if self.case else re.IGNORECASE)


def auto_style(text, rules, place, counts=None):
    """Add emphasis markup and no-break joins for every rule match in text.

    A match that crosses existing * or ** markup is left alone, and so is one already
    set in the style the rule adds. Earlier rules win where matches overlap.
    """
    if not rules or not text:
        return text
    text = stars(text)
    spans = []
    for index, rule in enumerate(rules):
        if place not in rule.places:
            continue
        for m in rule.regex().finditer(text):
            a, b = m.span()
            # Marks stand next to the words, not outside the spaces around them.
            a, b = a + len(m[0]) - len(m[0].lstrip()), b - len(m[0]) + len(m[0].rstrip())
            while TARGETS.match(text, b):
                b += 1  # The page number keeps the mark that links it.
            if a >= b or "*" in text[a:b] or any(a < y and x < b for x, y, _ in spans):
                continue
            state = re.sub(r"\*\*", "\x00", text[:a])
            bold, italic = text[:a].count("**") % 2, state.count("*") % 2
            if (
                (not rule.bold or bold)
                and (not rule.italic or italic)
                and not rule.nobreak
                and not rule.small_caps
            ):
                continue
            if rule.small_caps and (bold or italic or SMALL_CAPS in text[a:b]):
                continue
            spans.append((a, b, rule))
            if counts is not None:
                counts[index] = counts.get(index, 0) + 1
    for a, b, rule in sorted(spans, key=lambda s: s[0], reverse=True):
        state = re.sub(r"\*\*", "\x00", text[:a])
        mark = ("**" if rule.bold and not text[:a].count("**") % 2 else "") + (
            "*" if rule.italic and not state.count("*") % 2 else ""
        )
        inner = text[a:b]
        if rule.nobreak:
            inner = re.sub(r" +", NOBREAK, inner)
        if rule.small_caps:
            # Each word toggles on and off by itself, so a line break between words is safe.
            inner = re.sub(r"(\S+)", SMALL_CAPS + r"\1" + SMALL_CAPS, inner)
        text = text[:a] + mark + inner + mark[::-1] + text[b:]
    return text


def inherit(styles, name, kind):
    """A style's fields merged down its based_on chain, nearest first."""
    merged, seen = {}, []
    while name is not None:
        require(name in styles, kind, f"No {kind.replace('_', ' ')} named {name}", name=name)
        require(
            name not in seen,
            kind,
            f"The {kind.replace('_', ' ')}s are based on each other in a loop",
            chain=seen + [name],
        )
        seen.append(name)
        style = styles[name]
        for key in style.model_fields_set - {"based_on"}:
            merged.setdefault(key, getattr(style, key))
        name = style.based_on
    return merged


REF = re.compile(r"\{\{page:([\w-]+)\}\}")
LINK = re.compile(r"\[([^]]+)\]\(#([\w-]+)\)")
NOTE = re.compile(r"\[\^([\w-]+)\]")
NOTE_DEF = re.compile(r"^\[\^([\w-]+)\]:\s+(.+)$")
SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
CONTAINERS = {
    "aside",
    "dm",
    "guide",
    "read-aloud",
    "epigraph",
    "panels",
    "scene",
    "bargain",
    "sidebar",
    "art",
    "cards",
    "document",
    "map",
    "statblock",
    "quickref",
    "logo",
    "toc",
    "illustrations",
    "tabs",
    "verse",
}
TAB_STOP = re.compile(r"(left|right|center|decimal) (\d+(?:\.\d+)?)(%|pt)?(?: ([._]))?")


def tab_stops(spec, width):
    """Parse 'decimal 80% ., right 100%' into (kind, x, leader) stops for a measure."""
    stops = []
    for item in spec.split(","):
        m = TAB_STOP.fullmatch(item.strip())
        require(
            m,
            "tabs",
            "Write each tab stop as 'left|right|center|decimal position [leader]', "
            "such as 'decimal 80% .' or 'right 300pt'",
            stop=item.strip(),
        )
        kind, number, unit, leader = m.groups()
        x = float(number) * (width / 100 if unit == "%" else 1)
        require(x <= width + 0.01, "tabs", "A tab stop lies past the text width", stop=item.strip())
        stops.append((kind, x, leader))
    require(
        all(a[1] < b[1] for a, b in zip(stops, stops[1:])),
        "tabs",
        "List tab stops from left to right",
        stops=spec,
    )
    return stops


ARTS = {
    "inset",
    "auto",
    "frontispiece",
    "opener",
    "spread",
    "mapspread",
    "half",
    "plate",
    "cameo",
    "portrait",
    "vignette",
    "turned",
}


class Picture(Model):
    min_ppi: int | None = Field(None, ge=72, le=360, exclude_if=lambda value: value is None)
    offset_x: float = Field(0, ge=-24, le=24)
    overscan_mm: float | None = Field(default=None, ge=0, le=2)
    edge: Literal["auto", "hard", "soft", "bottom"] = "auto"
    feather_mm: float = Field(default=4.5, ge=0.5, le=15)
    inset: float = Field(default=0, ge=0, le=36)
    subject: list[float] | None = Field(default=None, min_length=4, max_length=4)
    focus: list[float] | None = Field(default=None, min_length=2, max_length=2)
    zoom: float = Field(default=1, ge=1, le=2)
    caption: Literal["auto", "panel", "ink", "reverse"] = "auto"
    corner: Literal["auto", "se", "sw", "ne", "nw"] = "auto"
    placement: Literal["source", "half", "plate", "spread", "auto"] = "source"

    @model_validator(mode="after")
    def check_focus(self):
        if self.subject is not None:
            x, y, w, h = self.subject
            if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
                raise ValueError("Use a normalized subject rectangle within the original image")
        if self.focus is not None and not all(0 <= v <= 1 for v in self.focus):
            raise ValueError("Specify normalized crop coordinates from zero to one")
        return self


class Balloon(Model):
    shape: Literal["auto", "rounded", "box", "cloud", "burst"] = "auto"
    position: list[float] | None = Field(None, min_length=2, max_length=2)
    width: float | None = Field(None, ge=0.15, le=0.98)
    tail: list[float] | None = Field(None, min_length=2, max_length=2)
    hide_tail: bool = False

    @model_validator(mode="after")
    def valid(self):
        if (
            any(not 0 <= x <= 1 for x in (self.position or []) + (self.tail or []))
            or self.tail
            and self.hide_tail
        ):
            raise ValueError("Check balloon position and tail")
        return self


class PanelPlan(Model):
    order: list[str] = Field(min_length=1, max_length=6)
    frames: dict[str, list[float]] = Field(default_factory=dict, max_length=6)

    @model_validator(mode="after")
    def safe(self):
        if (
            len(self.order) != len(set(self.order))
            or self.frames
            and set(self.frames) != set(self.order)
        ):
            raise ValueError("Specify one frame per panel in reading order")
        seen = []
        for rect in self.frames.values():
            if len(rect) != 4:
                raise ValueError("Use x, y, width, height for each panel")
            x, y, w, h = rect
            if not (0 <= x < x + w <= 1.000001 and 0 <= y < y + h <= 1.000001) or any(
                min(x + w, u + a) > max(x, u) + 1e-6 and min(y + h, v + b) > max(y, v) + 1e-6
                for u, v, a, b in seen
            ):
                raise ValueError("Panel frames must fit the page and cannot overlap")
            seen.append(rect)
        return self


class HandoutType(Model):
    """Writing area inside the handout's safe frame, measured in points."""

    face: Literal["r", "i", "b", "bi", "hand"] = "i"
    size: float = Field(12, ge=8, le=28)
    leading: float = Field(17, ge=9, le=42)
    title: float = Field(20, ge=12, le=34)
    title_leading: float = Field(29, ge=14, le=54)
    indent: float = Field(0, ge=0, le=40)
    before: float = Field(12, ge=0, le=54)
    after: float = Field(7, ge=0, le=28)
    offset: float = Field(0, ge=-20, le=20)
    align: Literal["left", "justify", "center", "right"] = "justify"

    @model_validator(mode="after")
    def spacing(self):
        if self.leading < self.size * 1.1:
            raise ValueError("Increase handout leading")
        return self


class Design(Model):
    finish_pages: bool = Field(
        False,
        description="Refine spacing and redistribute short continuations on unlocked, single-column pages.",
    )
    writing: dict[str, HandoutType] = Field(default_factory=dict, max_length=256)
    hand_font: str | None = Field(None, pattern=r"^[\w .-]+\.[Tt][Tt][Ff]$")
    baseline_step: float = Field(0, ge=0, le=26)
    baseline_tolerance: float = Field(0.6, ge=0, le=1.25)
    refine_endings: bool = True
    whole_word_endings: bool = Field(
        False,
        description="In quality mode allow an intact last word spanning at least 6 em and 18% of the measure. These endings remain separately visible in the report.",
    )
    copyfit_spacing: float = Field(
        0,
        ge=0,
        le=0.025,
        description="Optional extended tracking (em) and glyph scaling budget for final copyfitting only. Zero retains existing rescue budgets.",
    )
    copyfit_limit: float = Field(
        0.025,
        ge=0,
        le=0.06,
        description="Maximum fractional size adjustment on remaining flagged quality paragraphs. Zero disables the final pass.",
    )
    panel_plans: dict[str, PanelPlan] = Field(default_factory=dict, max_length=1024)
    balloons: dict[str, Balloon] = Field(default_factory=dict, max_length=4096)
    version: Literal["0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1.0", "1.1"] = "1.1"
    style: Style | None = Field(
        None,
        description='A whole house style: a library key such as "press" (see '
        "layout_edition_styles) or a style object. Sets fonts, layout and colours together",
    )
    hierarchy: Hierarchy | None = None
    locks: dict[str, Hash] = Field(default_factory=dict, max_length=512)
    breaks: dict[str, int] = Field(default_factory=dict, max_length=128)
    break_compounds: bool = False
    hyphen_language: str = Field("en_US", pattern=r"^[a-zA-Z]{2,3}(_[A-Za-z]{2,5})?$")
    hyphen_exceptions: dict[str, str] = Field(default_factory=dict, max_length=1000)
    # Spelling report: "auto" follows hyphen_language, "off" skips it, or a language code.
    spelling_language: str = Field("auto", pattern=r"^(auto|off|[a-zA-Z]{2,3}(_[A-Za-z]{2,5})?)$")
    spelling_words: list[str] = Field(default_factory=list, max_length=5000)
    paragraph_fit: dict[str, float] = Field(default_factory=dict, max_length=512)

    @model_validator(mode="after")
    def editorial_settings(self):
        if self.baseline_step and self.baseline_step < 4:
            raise ValueError("Use a baseline grid of at least four points")
        if not self.hand_font and any(item.face == "hand" for item in self.writing.values()):
            raise ValueError("Supply hand_font in the project")
        for word, form in self.hyphen_exceptions.items():
            if (
                not word.isalpha()
                or word.lower() != form.replace("-", "").lower()
                or any(len(piece) < 2 for piece in form.split("-"))
            ):
                raise ValueError(
                    "Preserve letters and at least two characters in each hyphenation segment"
                )
        if any(not 0.97 <= v <= 1.03 for v in self.paragraph_fit.values()):
            raise ValueError("Paragraph leading may vary by up to three percent")
        return self

    rhythm: bool = True
    rescue_tracking: float = Field(0.021, ge=0, le=0.025)
    rescue_expansion: float = Field(0.022, ge=0, le=0.025)
    lettering: bool = False
    voices: dict[str, list[Literal["bal", "cap", "card", "off", "sfx", "shout"]]] = Field(
        default_factory=dict, max_length=4096
    )
    speakers: dict[str, list[float]] = Field(default_factory=dict, max_length=4096)

    @model_validator(mode="after")
    def safe_breaks(self):
        if not all(
            len(pair) == 2 and all(0 <= x <= 1 for x in pair) for pair in self.speakers.values()
        ):
            raise ValueError("Speakers use a normalized x,y coordinate")
        if any(not -1 <= v <= 150 for v in self.breaks.values()):
            raise ValueError("Breaks use a line count or zero for a full paragraph")
        if any(not re.fullmatch("[1-9][0-9]{0,3}", k) or int(k) < 2 for k in self.locks):
            raise ValueError("Start each locked pair at physical page two or later")
        return self

    facing: bool = True
    fold_mm: float = Field(default=4, ge=0, le=18)
    proof_art: bool = True
    direction: Literal["heritage", "nordic", "ember", "legacy"] = "heritage"
    page_balance: bool = True
    spread_overscan_mm: float | None = Field(default=None, ge=0, le=2)
    subject_focus: bool = True
    contour_wrap: bool = True
    wrap_gap: float = Field(default=8, ge=4, le=24)
    caption_style: Literal["classic", "small_caps", "rubric"] = "small_caps"
    caption_tracking: float = Field(default=0.68, ge=0, le=2)
    features: dict[
        Literal["kern", "onum", "lnum", "tnum", "pnum", "zero", "ss01", "ss02", "ss03", "ss04"],
        bool,
    ] = Field(default_factory=dict)
    expansion: float = Field(default=0.018, ge=0, le=0.025)
    repair: bool = True
    soft_edges: bool = True
    mirror_binding: bool = True
    handout_binding: bool = False
    map_overscan_mm: float = Field(default=0.12, ge=0, le=2)
    repair_limit: int = Field(default=24, ge=0, le=80)
    keep_breaks: list[str] = Field(default_factory=list)
    overscan_mm: float = Field(default=0.4, ge=0, le=2)
    art_direction: Literal["source", "adaptive"] = "adaptive"
    table_mode: Literal["legacy", "preserve", "flow"] = "preserve"
    pictures: dict[str, Picture] = Field(default_factory=dict)
    grids: dict[str, Grid] = Field(default_factory=dict)
    # Named table and cell styles; a table picks one with {style="name"} on its Table: line.
    table_styles: dict[str, TableStyle] = Field(default_factory=dict, max_length=64)
    cell_styles: dict[str, CellStyle] = Field(default_factory=dict, max_length=128)
    table_style: str | None = None
    # Named tab stop sets for :::tabs blocks, such as {"prices": "decimal 92% ."}.
    tab_sets: dict[str, str] = Field(default_factory=dict, max_length=64)
    # Styles applied to every match of a pattern or word list, in order.
    auto_styles: list[AutoStyle] = Field(default_factory=list, max_length=64)
    composer: Literal["legacy", "preserve", "quality"] = "preserve"
    optical: bool = True
    hyphen_limit: int = Field(default=1, ge=1, le=3)
    space_min: float = Field(default=0.84, ge=0.72, le=1)
    letter_space: float = Field(default=0.014, ge=0, le=0.025)
    space_max: float = Field(default=2.35, ge=1.2, le=2.8)

    @model_validator(mode="before")
    @classmethod
    def legacy_design(cls, data):
        if isinstance(data, dict) and data.get("version", "1.1") not in ("0.9", "1.0", "1.1"):
            data = {"rhythm": False, **data}
        if isinstance(data, dict) and data.get("version") in ("0.3", "0.4", "0.5", "0.6", "0.7"):
            data = {"facing": False, "proof_art": False, **data}
        if isinstance(data, dict) and data.get("version") in ("0.3", "0.4", "0.5", "0.6"):
            data = {
                "direction": "legacy",
                "page_balance": False,
                "subject_focus": False,
                "contour_wrap": False,
                "caption_style": "classic",
                **data,
            }
        if isinstance(data, dict) and data.get("version") in ("0.3", "0.4", "0.5"):
            data = {
                "expansion": 0,
                "repair": False,
                "soft_edges": False,
                "mirror_binding": False,
                **data,
            }
        if isinstance(data, dict) and data.get("version") in ("0.3", "0.4"):
            data = {"art_direction": "source", "table_mode": "legacy", **data}
        if isinstance(data, dict) and data.get("version") == "0.3":
            return {"composer": "legacy", "optical": False, **data}
        return data

    name: str = "Folio"
    # Millimetres for physical production. All composition distances are points.
    trim_mm: list[float] = Field(default=[178, 254], min_length=2, max_length=2)
    bleed_mm: float = Field(default=3, ge=0, le=8)
    binding_mm: float = Field(default=17, ge=0, le=35)
    edge_mm: float = Field(default=5, ge=0, le=18)
    inner: float = Field(default=70, ge=20, le=130)
    literary_inner: float = Field(default=76, ge=20, le=130)
    literary_outer: float = Field(default=91, ge=20, le=130)
    outer: float = Field(default=63, ge=20, le=130)
    top: float = Field(default=68, ge=48, le=128)
    bottom: float = Field(default=68, ge=52, le=128)
    body: float = Field(default=10.5, ge=9, le=14)
    leading: float = Field(default=14.1, ge=11, le=22)
    literary: float = Field(default=11, ge=9, le=15)
    literary_leading: float = Field(default=15.2, ge=11, le=24)
    table: float = Field(default=9.2, ge=8, le=12)
    title: float = Field(default=21, ge=16, le=30)
    indent: float = Field(default=13, ge=0, le=28)
    balance: bool = True
    # Footnotes at the foot of the page where they are referenced, or endnotes per chapter.
    notes: Literal["foot", "end"] = "foot"
    # Let a full-page picture move past a few following paragraphs to fill a sparse page.
    float_art: bool = True
    hyphenate: bool = True
    drop_caps: bool = True
    opening_caps: int = Field(default=0, ge=0, le=8)
    outer_folios: bool = False
    band_rows: bool = False
    dm_label: str = Field(default="", max_length=50)
    # Map the paper tint of selected art to output white. Leave all other art unchanged.
    paper_white: dict[str, str] = Field(default_factory=dict)
    tab_start: float = Field(default=64, ge=0, le=150)
    tab_pitch: float = Field(default=91, ge=30, le=150)
    tab_width: float = Field(default=15, ge=1, le=24)
    ink: str = Field(default="#231f1b", pattern=HEX, description="Body text colour")
    gilt: str = Field(
        default="#836727",
        pattern=HEX,
        description="Heading colour: chapter and section titles, contents, title page, page "
        "numbers, ornaments",
    )
    rule: str = Field(default="#b59a5c", pattern=HEX, description="Colour of thin rules and lines")
    pale: str = Field(
        default="#f9f5eb", pattern=HEX, description="Tint behind panels, bands and captions on art"
    )
    accent: str = Field(
        default="#8A3B2E",
        pattern=HEX,
        description="Accent colour: note labels and rules, map numbers, small ornaments",
    )
    ornament: str = Field(
        default="&",
        max_length=3,
        description="Ornament on the title page and under fiction chapter titles; empty for none",
    )
    # Files in the project's fonts folder. The body text takes all of r, b, i and bi.
    # Headings take display, which can stand alone.
    fonts: dict[str, str] = Field(default_factory=dict)
    # Semantic keys describe sections and families, never physical page numbers.
    scale: dict[str, float] = Field(default_factory=dict)
    tab_colors: list[str] = Field(
        default=["#9D7B30", "#395865", "#8A3B2E", "#262422", "#395865", "#9D7B30"], min_length=1
    )

    @model_validator(mode="after")
    def valid(self):
        for a, b in (("pnum", "tnum"), ("lnum", "onum")):
            if self.features.get(a) and self.features.get(b):
                raise ValueError(f"Choose one of {a} and {b}")
        w, h = [v * 72 / 25.4 for v in self.trim_mm]
        if not (
            w - self.inner - self.outer >= 255
            and h - self.top - self.bottom >= 360
            and w <= 1000
            and h <= 1300
        ):
            raise ValueError("Type area outside supported range")
        if (
            w - self.literary_inner - self.literary_outer < 210
            or self.literary_inner < self.binding_mm * 72 / 25.4
        ):
            raise ValueError("Check story margins")
        if (
            self.inner < self.binding_mm * 72 / 25.4
            or min(self.outer, 32) < self.edge_mm * 72 / 25.4
        ):
            raise ValueError("Marginal type violates the live area")
        if min(self.leading / self.body, self.literary_leading / self.literary) < 1.12:
            raise ValueError("Increase leading")
        if set(self.fonts) - {"display"} not in (set(), {"r", "b", "i", "bi"}):
            raise ValueError("Provide all four faces r, b, i and bi, or only display for headings")
        if not all(0.89 <= v <= 1.09 for v in self.scale.values()):
            raise ValueError("Section scale must be within 0.89 to 1.09")
        for key, value in self.paper_white.items():
            if not re.fullmatch(HEX, value) or min(bytes.fromhex(value[1:])) < 200:
                raise ValueError("Choose a light paper tone for " + key)
        if not all(re.fullmatch(HEX, c) for c in self.tab_colors):
            raise ValueError("Expected hex tab colors")
        # Every name a table style uses must resolve, without loops.
        for name in self.cell_styles:
            inherit(self.cell_styles, name, "cell_style")
        for name in self.table_styles:
            style = inherit(self.table_styles, name, "table_style")
            for key in ("header_cells", "body_cells", "first_column", "last_row"):
                if style.get(key):
                    inherit(self.cell_styles, style[key], "cell_style")
            for cell in style.get("columns") or []:
                if cell:
                    inherit(self.cell_styles, cell, "cell_style")
        if self.table_style:
            inherit(self.table_styles, self.table_style, "table_style")
        return self


@dataclass
class Block:
    kind: str
    text: str = ""
    attr: dict = field(default_factory=dict)
    body: list = field(default_factory=list)
    src: str = ""

    @property
    def key(self):
        return self.attr.get("id", "")


# Braces at the end of a line. A value in quotation marks may hold braces of its own.
ATTRS = re.compile(r'\s*(?<!\{)\{((?:[^{}"]|"(?:[^"\\]|\\.)*")*|[^{}]*)\}$')
ATTRIBUTE = re.compile(r"#[\w-]+|\.[\w-]+|[\w-]+=.*", re.S)
# Every name a heading, caption or block can carry.
FLAGS = {"nobookmark", "flow", "compact", "diagram", "vignette"}
NAMES = FLAGS | {
    *("id", "family", "kicker", "side", "head", "lead", "map_title", "map_kicker", "bg"),
    *("inset", "doc_title", "doc_kicker", "layout", "rules", "sheet", "lede", "portraits"),
    *("label", "cols", "purpose", "fit", "night", "slot", "name", "wrap", "focus", "alt"),
    *("cartouche", "compass", "note", "resolution", "float", "kit", "heading", "title"),
    *("frame", "crop", "card_w", "page", "style", "stops", "speaker", "tip", "shape"),
    *("caption", "anchor", "regions", "paper", "art", "vertical_center", "key", "number"),
    *("index", "contrast", "tone"),
}


def braces(line):
    """The braces with attributes at the end of a heading or caption, or None: any other
    words in braces, as in "The Key {of Night}", belong to the text."""
    match = ATTRS.search(line)
    if not match:
        return None
    try:
        tokens = shlex.split(match[1])
    except ValueError:
        tokens = match[1].split()
    if any(ATTRIBUTE.fullmatch(t) for t in tokens) or tokens and set(tokens) <= FLAGS:
        return match
    return None


def attrs(line, src=None, names=NAMES):
    """(the text before the attributes, the attributes) of a heading, caption or block."""
    match = braces(line)
    if not match:
        return line, {}
    try:
        tokens = shlex.split(match[1])
    except ValueError:
        raise LayoutError(
            "attribute",
            'Write each attribute as name="value", with a quotation mark at both ends',
            source=src,
            attributes=match[1],
        ) from None
    out = {}
    for token in tokens:
        k, sep, v = token.partition("=")
        if token.startswith("#"):
            k, v, sep = "id", token[1:], True
        require(k not in out, "attribute", "Repeated attribute", key=k, source=src)
        require(
            k in names or token.startswith("."),
            "attribute",
            "Unknown attribute",
            key=k,
            source=src,
            attributes=sorted(names),
        )
        out[k] = v if sep else True
    return line[: match.start()].strip(), out


ITEM = re.compile(r"(?:([-*])|(\d{1,9})[.)]) (.+)")
NEW_LIST = re.compile(r"\s*<!--\s*new list\s*-->\s*", re.I)
# A backslash before text that would open another kind of block: the text is a paragraph.
LITERAL = re.compile(r"\\(?=\\?(?:#|[-*>] |\d{1,9}[.)] |:::|\||Table:|\[\^[^\]]+\]:))")


# An ID at the end of a paragraph or list item, for page references: "Text. {#some-id}".
ANCHOR = re.compile(r"\s+\{#([\w-]+)\}(?=\\?$)")
TEXT_KINDS = ("body", "bullet", "number", "quote")


def anchored(line, key):
    """A manuscript line with an ID: in the braces of a heading or a block, or after a
    paragraph."""
    if line.startswith(("#", ":::")) and (match := braces(line)):
        return f"{line[: match.start()]} {{#{key} {match[1].strip()}}}"
    end = "\\" if line.endswith("\\") else ""
    return f"{line.removesuffix(end)} {{#{key}}}{end}"


# A lone ">" is the empty line between two paragraphs of a quotation.
EMPTY = ("", ">")


def read_blocks(text, name):
    # A numbered item below this comment starts a new list with its own number.
    fresh = {n for n, v in enumerate(text.splitlines(), 1) if NEW_LIST.fullmatch(v)}
    lines = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.S).splitlines()
    lines = [v.replace("<\\!--", "<!--") for v in lines]
    out = []
    n = last = 0
    while n < len(lines):
        line = lines[n].strip()
        n += 1
        if line in EMPTY:
            continue
        src = f"{name}:{n}"
        if line.startswith(":::"):
            kind, a = attrs(line[3:].strip(), src)
            if kind not in CONTAINERS:
                known, _, words = kind.partition(" ")
                tip = f"No box is called {kind!r}"
                if known in CONTAINERS and words:
                    tip = (
                        f'Write what follows the name in braces, as in :::{known} {{name="value"}}'
                    )
                    if known in ("sidebar", "dm", "read-aloud"):
                        tip = f'Give a box its title as :::{known} {{title="{words}"}}'
                raise LayoutError(
                    "directive", tip, source=src, directive=kind, accepted=sorted(CONTAINERS)
                )
            require(
                a.get("tone", "alert") == "alert" and ("tone" not in a or kind == "sidebar"),
                "directive",
                'The tone of a sidebar can be "alert". No other box has one',
                source=src,
            )
            start = n
            while n < len(lines) and lines[n].strip() != ":::":
                n += 1
            require(n < len(lines), "directive", "Unclosed directive", source=src)
            body = [v.strip() for v in lines[start:n] if v.strip() not in EMPTY]
            if kind == "tabs":
                # Keep a leading tab: it leaves the first field empty.
                body = [v.rstrip() for v in lines[start:n] if v.strip()]
                require("stops" in a, "tabs", "Give the tab stops: {stops=...}", source=src)
                require(
                    all("\t" in v for v in body),
                    "tabs",
                    "Separate the fields of every line in a tabs block with tab characters",
                    source=src,
                )
            if kind == "verse":
                # A blank line parts two stanzas.
                body = re.sub(r"\n{3,}", "\n\n", "\n".join(v.strip() for v in lines[start:n]))
                body = body.strip("\n").split("\n")
                if a.get("diagram"):
                    body = [v.rstrip() for v in lines[start:n]]
                require(any(body), "verse", "Write the lines of the verse", source=src)
            n += 1
            if kind in ("scene", "logo", "illustrations", "toc"):
                what = "scene separator" if kind == "scene" else kind + " block"
                require(not body, kind, f"Move text outside the {what}", source=src)
            if kind == "art":
                require(
                    a.setdefault("layout", "auto") in ARTS and "slot" in a,
                    "art",
                    "Unknown art treatment",
                    source=src,
                )
            out.append(Block(kind, "\n".join(body), a, body, src))
        elif re.match(r"#(?!\d)", line):
            head, _, title = line.partition(" ")
            title, a = attrs(title, src)
            require(
                1 <= len(head) <= 3
                and not head.strip("#")
                and title
                and (len(head) > 1 or "id" in a),
                "heading",
                "Use '# Title {#id}' for a chapter or section heading (the ID is required), "
                "or '## Title' and '### Title' below it",
                source=src,
            )
            if "page" in a:
                require(
                    len(head) > 1 and a["page"] == "new",
                    "heading",
                    "To start '## Title' or '### Title' on a new page, add {page=\"new\"}. "
                    "'# Title' starts one already",
                    source=src,
                )
            out.append(Block(["section", "h2", "h3"][len(head) - 1], title, a, src=src))
        elif line.startswith(("Table:", "|")):
            caption, a = "", {}
            if line.startswith("Table:"):
                caption, a = attrs(line[6:].strip(), src, {"id", "compact", "style"})
            if line.startswith("|"):
                n -= 1
            rows = []
            while n < len(lines) and lines[n].lstrip().startswith("|"):
                rows.append(
                    [
                        c.strip()
                        for c in lines[n].strip().removeprefix("|").removesuffix("|").split("|")
                    ]
                )
                n += 1
            require(
                len(rows) > 2
                and len(set(map(len, rows))) == 1
                and 1 <= len(rows[0]) <= 16
                and all(re.fullmatch(":?-+:?", v) for v in rows[1]),
                "table",
                "Malformed table",
                source=src,
            )
            a["_align"] = [
                "center"
                if v.startswith(":") and v.endswith(":")
                else "right"
                if v.endswith(":")
                else "left"
                if v.startswith(":")
                else "auto"
                for v in rows[1]
            ]
            out.append(Block("table", caption, a, [rows[0], *rows[2:]], src))
        elif NOTE_DEF.match(line):
            key, note = NOTE_DEF.match(line).groups()
            out.append(Block("footnote", note, {"note": key}, src=src))
        else:
            kind = "body"
            a = {"break": line.endswith("\\")}
            if found := ANCHOR.search(line):
                a["id"] = found[1]
                line = line[: found.start()] + line[found.end() :]
            item = ITEM.fullmatch(line)
            if item:
                kind = "number" if item[2] else "bullet"
                line = item[3]
                wide = lines[n - 1].expandtabs(4)
                a["indent"] = len(wide) - len(wide.lstrip())
                if item[2]:
                    a["start"] = int(item[2])
                    if any(last < k < n for k in fresh):
                        a["restart"] = True
            elif line.startswith("> "):
                kind = "quote"
                line = line[2:]
            elif LITERAL.match(line):
                line = line[1:]
            last = n
            out.append(Block(kind, line.removesuffix("\\"), a, src=src))
    return number_lists(out)


def roman(n):
    out = ""
    for value, letters in (
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ):
        while n >= value:
            out, n = out + letters, n - value
    return out


def list_label(n, level):
    """1. at the first level, a. at the second, i. at the third."""
    if level == 1:
        letters = ""
        while n > 0:
            n, r = divmod(n - 1, 26)
            letters = chr(97 + r) + letters
        return letters + "."
    return (roman(n) if level == 2 else str(n)) + "."


def number_lists(blocks):
    """Give list items their level and numbered items their label.

    A list is a run of items; any other block ends it. Indenting an item further than the
    one before starts a level below it, up to three levels. A numbered list starts at its
    first item's number and counts on from there, whatever later items say, so a list
    written as 1. 1. 1. reads 1, 2, 3; to carry on after a paragraph, start at 4. The
    comment <!-- new list --> above an item starts a new list with that item's number.
    Where the written numbers skip, repeat or start again without it, the item keeps its
    own as "typed", for the review to report.
    """
    stack = []  # [indent, count, written less printed, the number written on every item]
    for b in blocks:
        if b.kind == "footnote":
            continue
        if b.kind not in ("bullet", "number"):
            stack = []
            continue
        indent = b.attr.pop("indent", 0)
        start = b.attr.pop("start", 1)
        restart = b.attr.pop("restart", False)
        while len(stack) > 1 and indent < stack[-1][0]:
            stack.pop()
        if not stack or indent > stack[-1][0]:
            require(len(stack) < 3, "list", "Lists nest three levels deep at most", source=b.src)
            stack.append([indent, None, 0, None])
        level = len(stack) - 1
        del stack[level + 1 :]
        top = stack[level]
        b.attr["level"] = level
        if b.kind == "number":
            if top[1] is None or restart:
                top[1:] = start, 0, start
            else:
                top[1] += 1
                top[3] = top[3] if start == top[3] else None
                if top[3] is None and start - top[1] != top[2]:
                    b.attr["typed"] = start
                    top[2] = start - top[1]
            b.attr["label"] = list_label(top[1], level)
        else:
            top[1] = None
    return blocks


class Source:
    def __init__(self, root):
        from .transaction import recover

        self.root = Path(root).resolve()
        recover(self.root)
        self.hashes = {}
        data = self.read("system.json")
        style = data.pop("style", None)
        self.written = set(data)  # The settings that system.json gives, for the style report.
        with named("system.json"):
            self.unstyled = self.design = Design.model_validate(data)
        if self.design.hierarchy is not None:
            require(style is None, "style", "Use a hierarchy or a single style")
            self.design = self.styled(self.design.hierarchy.layers()[-1], self.design.hierarchy)
        elif style is not None:
            with named("system.json"):
                self.design = self.styled(style)
        self.meta = self.read("manuscript/book.json")
        self.pins = self.read("pins.json")["markers"] if (self.root / "pins.json").exists() else {}
        self.chapters = []
        self.headings = []
        self.art = []
        self.refs = []
        self.ids = set()
        # Anchors the layout creates itself, such as a statblock's "<section>-stats".
        # Links may target them, but they are not declared in the manuscript.
        self.generated = set()
        self.placements = {}
        self.part = {}
        self.table_rows = {}
        # Per chapter: note ID -> (number, text, definition source), numbered by first use.
        self.notes = {}
        self.placed = {}  # The IDs of paragraphs: like locators, they mark a first page.
        part = -1
        for name, options in self.meta["chapters"].items():
            require(re.fullmatch(r"[\w-]+", name), "name", "Invalid chapter ID")
            if any(p["starts"] == name for p in self.meta.get("parts", [])):
                part += 1
            self.part[name] = part
            raw = self.text("manuscript/" + name + ".md")
            blocks = read_blocks(raw, name)
            self.notes[name] = self.footnotes(name, blocks)
            blocks = [b for b in blocks if b.kind != "footnote"]
            first = next((b for b in blocks if b.kind != "art"), None)
            require(
                first is None or first.kind == "section",
                "heading",
                "Start each chapter with a heading such as '# Title {#id}'",
                chapter=name,
                source=first.src if first else None,
            )
            for b in blocks:
                require(
                    b.kind != "section" or not NOTE.search(b.text),
                    "footnote",
                    "A chapter or section heading cannot carry a footnote: cite it in the text",
                    source=b.src,
                )
            self.chapters.append((name, options, blocks))
            section, stats = "", 0
            for b in blocks:
                if b.kind == "section":
                    self.headings.append((name, b))
                    section, stats = b.key, 0
                if b.kind == "statblock" and section:
                    stats += 1
                    key = section + "-stats" + (f"-{stats}" if stats > 1 else "")
                    self.generated |= {key, key + "-end"}
                if b.kind == "table":
                    self.table_rows[b.src] = len(b.body) - 1
                if b.kind == "art":
                    self.art.append(b)
                if b.key and b.kind in TEXT_KINDS:
                    require(b.key not in self.placed, "duplicate", "Duplicate anchor", key=b.key)
                    self.placed[b.key] = b.src
                elif b.key and b.kind != "map":
                    require(b.key not in self.ids, "duplicate", "Duplicate anchor", key=b.key)
                    self.ids.add(b.key)
            cleaned = re.sub("<!--.*?-->", "", raw, flags=re.S)
            self.refs.extend(REF.findall(cleaned) + [m[1] for m in LINK.findall(cleaned)])
            require(
                "{{" not in REF.sub("", cleaned), "reference", "Malformed reference", chapter=name
            )
        self.locators = self.meta.get("locators", {})
        self.targets = {}  # Numbers for the targets of page references, as they are met.
        require(
            isinstance(self.locators, dict) and len(self.locators) <= 4096,
            "locator",
            "Use a map of source labels to block IDs",
        )
        blocks = {b.src for _, _, src in self.chapters for b in src}
        self.web_sources = self.meta.get("web_sources", {})
        require(isinstance(self.web_sources, dict), "reference", "Expected a source link map")
        if self.web_sources:
            bullets = {
                b.src: b.text for _, _, seq in self.chapters for b in seq if b.kind == "bullet"
            }
            for src, item in self.web_sources.items():
                require(
                    isinstance(item, dict)
                    and src in bullets
                    and bullets[src] == item.get("label")
                    and bullets[src].endswith(" · " + web_host(item.get("url"))),
                    "reference",
                    "Web source label or line changed",
                    source=src,
                )
        for name in self.placed:
            require(name not in self.ids, "duplicate", "Duplicate anchor", key=name)
            self.ids.add(name)
        for name, block in self.locators.items():
            require(
                re.fullmatch(r"[\w-]+", name)
                and name not in self.ids
                and isinstance(block, str)
                and block in blocks,
                "locator",
                "Use a unique label and an existing source ID",
                key=name,
            )
            self.ids.add(name)
        self.locators = self.locators | self.placed
        require(
            self.headings and len(self.headings) < 1000, "chapters", "Expected chapter headings"
        )
        clash = self.generated & self.ids
        require(not clash, "duplicate", "Duplicate anchor", key=sorted(clash)[0] if clash else "")
        targets = self.ids | self.generated
        require(
            not set(self.refs) - targets,
            "reference",
            "Unknown cross-reference",
            ids=sorted(set(self.refs) - targets),
        )

    @staticmethod
    def footnotes(name, blocks):
        defs = {}
        for b in blocks:
            if b.kind == "footnote":
                key = b.attr["note"]
                require(key not in defs, "footnote", "Duplicate footnote", key=key, source=b.src)
                require(
                    not NOTE.search(b.text),
                    "footnote",
                    "A footnote cannot cite a footnote",
                    key=key,
                )
                defs[key] = b
        used = []
        for b in blocks:
            if b.kind == "footnote":
                continue
            cells = [c for row in b.body if isinstance(row, list) for c in row]
            for text in [b.text, *cells]:
                used.extend(NOTE.findall(text))
        require(
            len(used) == len(set(used)),
            "footnote",
            "Cite each footnote once",
            chapter=name,
            keys=sorted({k for k in used if used.count(k) > 1}),
        )
        require(
            not set(used) - defs.keys(),
            "footnote",
            "Footnote has no definition",
            chapter=name,
            keys=sorted(set(used) - defs.keys()),
        )
        require(
            not defs.keys() - set(used),
            "footnote",
            "Footnote is never cited",
            chapter=name,
            keys=sorted(defs.keys() - set(used)),
        )
        return {k: (i + 1, defs[k].text, defs[k].src) for i, k in enumerate(used)}

    def styled(self, settings, hierarchy=None):
        style = resolve(settings)
        return Design.model_validate(
            {
                **self.unstyled.model_dump(),
                "hierarchy": hierarchy.model_dump() if hierarchy else None,
                **style.settings(self.unstyled),
                **(
                    {"grids": {**self.unstyled.grids, **hierarchy.tables}}
                    if hierarchy and hierarchy.tables
                    else {}
                ),
                "style": style.model_dump(),
            }
        )

    def path(self, rel):
        p = (self.root / rel).resolve()
        require(
            p.is_relative_to(self.root) and p.is_file(),
            "asset",
            "Missing or external edition input",
            file=str(rel),
        )
        if str(rel) not in self.hashes:
            self.hashes[str(rel)] = digest(p.read_bytes())
        return p

    def read(self, rel):
        return shaped(strict_load(self.path(rel).read_bytes(), rel), rel)

    def text(self, rel):
        try:
            # Some editors put a byte order mark first.
            return self.path(rel).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise LayoutError(
                "encoding", "This file is not UTF-8 text. Save it as UTF-8", file=rel
            ) from exc

    def asset(self, key):
        key = getattr(self, "relinked", {}).get(key, key)
        if key == "logo" and hasattr(self, "brand_logo"):
            return self.brand_logo
        require(re.fullmatch("[a-zA-Z0-9_-]+", key), "asset", "Use an asset ID", key=key)
        for ext in (".png", ".jpg", ".jpeg"):
            rel = "art/" + key + ext
            if (self.root / rel).is_file():
                return self.plain_copy(self.path(rel))
        return self.plain_copy(self.path("art/" + key + ".png"))

    def plain_copy(self, path):
        """Give every reader an upright 8-bit copy of art that a camera saved on its side or
        that has 16-bit greys. Imaging code would otherwise print the one sideways, and fail
        on the other or clip its greys to white."""
        converted = self.__dict__.setdefault("converted", {})
        if path not in converted:
            from tempfile import TemporaryDirectory

            with open_picture(path, formats=["PNG", "JPEG"]) as im:
                deep = im.mode in ("I;16", "I;16B", "I;16L", "I")
                sideways = turned(im)
                if deep or sideways:
                    if "scratch" not in self.__dict__:
                        self.scratch = TemporaryDirectory(prefix="kernfinch-art-")
                    copy = Path(self.scratch.name) / f"{len(converted)}-{path.stem}.png"
                    plain = upright(im)
                    if deep:
                        plain = plain.convert("I").point(lambda v: v * (1 / 257)).convert("L")
                    if plain.mode not in ("1", "L", "LA", "P", "RGB", "RGBA"):
                        plain = plain.convert("RGB")  # PNG has no ink colours.
                        plain.info.pop("icc_profile", None)
                    plain.save(copy, compress_level=1)
            converted[path] = copy if deep or sideways else path
        return converted[path]
