"""Public, versioned authoring format. All coordinates are trim-relative points."""

import hashlib
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ID = Annotated[str, Field(pattern=r"^[a-zA-Z][\w-]{0,63}$")]
Coordinate = Annotated[float, Field(ge=-5000, le=5000)]
Length = Annotated[float, Field(gt=0, le=5000)]
Unit = Annotated[float, Field(ge=0, le=1)]
BUILTIN_FONTS = ("display", "displayItalic", "roman", "italic", "semibold", "mono")
Font = Annotated[
    str,
    Field(
        pattern=r"^[a-zA-Z][\w-]{0,63}$",
        description="A built-in face (display, displayItalic, roman, italic, semibold, mono) "
        "or a key of the document's fonts",
    ),
]
Copy = Annotated[str, Field(min_length=1, max_length=20000)]


class LayoutError(ValueError):
    def __init__(self, code: str, message: str, **context):
        self.detail = {"code": code, "message": message, **context}
        super().__init__(message)


def require(condition, code, message, **context):
    if not condition:
        raise LayoutError(code, message, **context)


def digest(data):
    if not isinstance(data, bytes):
        data = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def strict_load(raw: bytes, name=None):
    """Parse JSON, refusing what other readers would take in different ways. Give the file's
    name to have it in the error."""
    where = {"file": name} if name else {}

    def unique(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, "duplicate_key", f"Repeated JSON key {k!r}", **where)
            result[k] = v
        return result

    def number(value):
        n = float(value)
        require(math.isfinite(n), "number", "Numbers must be finite", **where)
        return n

    require(len(raw) <= 4_000_000, "input_limit", "JSON exceeds 4 MB", **where)
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique, parse_float=number, parse_constant=number
        )
    except json.JSONDecodeError as exc:
        place = dict(line=exc.lineno, column=exc.colno)
        raise LayoutError("json", f"Not valid JSON: {exc.msg}", **where, **place) from exc
    except UnicodeDecodeError as exc:
        raise LayoutError("json", "This JSON is not UTF-8 text. Save it as UTF-8", **where) from exc
    except RecursionError as exc:
        raise LayoutError("json", "This JSON is nested too deeply", **where) from exc


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, validate_default=True
    )


class FontFace(Model):
    """A face file for this document: a file in the project's fonts/ folder, or one of the
    bundled files listed by layout_fonts."""

    file: Annotated[str, Field(pattern=r"^[\w .-]{1,80}\.(?:ttf|TTF|otf|OTF)$")]
    italic: ID | None = Field(
        None,
        exclude_if=lambda v: v is None,
        description="Face used for inline emphasis in paragraphs set in this face",
    )


class Style(Model):
    font: Font
    size: Annotated[float, Field(ge=4, le=500)]
    leading: Annotated[float, Field(ge=4, le=650)]
    color: ID
    align: Literal["left", "center", "right", "justify"] = "left"
    tracking: Annotated[float, Field(ge=-2, le=12)] = Field(
        0, description="Points added between letters; negative tightens"
    )
    after: Annotated[float, Field(ge=0, le=500)] = 0
    before: Annotated[float, Field(ge=0, le=500)] = Field(
        0,
        exclude_if=lambda v: v == 0,
        description="Space above each paragraph, except at the top of a frame or column",
    )
    indent: Annotated[float, Field(ge=0, le=500)] = Field(
        0,
        exclude_if=lambda v: v == 0,
        description="First-line indent. Use another style for paragraphs that should not indent",
    )
    left: Annotated[float, Field(ge=0, le=1000)] = Field(
        0, exclude_if=lambda v: v == 0, description="Left indent for every line"
    )
    right: Annotated[float, Field(ge=0, le=1000)] = Field(
        0, exclude_if=lambda v: v == 0, description="Right indent for every line"
    )
    composer: Literal["line", "paragraph"] = Field(
        "line",
        exclude_if=lambda mode: mode == "line",
        description="For justified text: 'paragraph' chooses all of a paragraph's line breaks "
        "together, tightening or widening word spaces evenly; 'line' fits lines one rag at a time",
    )
    hyphenate: bool = Field(
        False,
        exclude_if=lambda on: not on,
        description="Break long words at dictionary hyphenation points (the document's language)",
    )


class CharStyle(Model):
    """Changes the face or colour of a run of text inside a paragraph. Size and leading stay
    the paragraph's."""

    font: Font | None = Field(None, exclude_if=lambda v: v is None)
    color: ID | None = Field(None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def changes_something(self):
        if self.font is None and self.color is None:
            raise ValueError("A character style sets a font, a color or both")
        return self


class Span(Model):
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=1)]
    style: ID = Field(description="A key of the document's char_styles")


class Paragraph(Model):
    style: ID
    text: Copy
    emphasis: list[Annotated[list[int], Field(min_length=2, max_length=2)]] = Field(
        default_factory=list, max_length=200, exclude_if=lambda spans: not spans
    )

    spans: list[Span] = Field(
        default_factory=list,
        max_length=200,
        exclude_if=lambda spans: not spans,
        description="Character styles over [start, end) character offsets",
    )

    @model_validator(mode="after")
    def emphasis_bounds(self):
        previous = 0
        for a, b in self.emphasis:
            if not previous <= a < b <= len(self.text) or self.text[a:b].strip() != self.text[a:b]:
                raise ValueError(
                    "Emphasis needs ordered, nonoverlapping character spans on visible text"
                )
            previous = b
        previous = 0
        italic = [range(a, b) for a, b in self.emphasis]
        for span in self.spans:
            a, b = span.start, span.end
            if not previous <= a < b <= len(self.text) or self.text[a:b].strip() != self.text[a:b]:
                raise ValueError(
                    "Spans need ordered, nonoverlapping character ranges on visible text"
                )
            if any(a < r.stop and r.start < b for r in italic):
                raise ValueError("A span cannot overlap emphasis; use a character style for both")
            previous = b
        return self

    def marks(self):
        """Emphasis and spans in text order: (start, end) or (start, end, style)."""
        return sorted(
            [*(tuple(e) for e in self.emphasis), *((s.start, s.end, s.style) for s in self.spans)]
        )


class Story(Model):
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=1000)


class Box(Model):
    id: ID
    x: Coordinate
    y: Coordinate
    w: Length
    h: Length


class Label(Box):
    kind: Literal["label"]
    style: ID
    text: Annotated[str, Field(min_length=1, max_length=600)]
    turn: Literal["clockwise"] | None = Field(
        None,
        exclude_if=lambda v: v is None,
        description="Turn the line a quarter, to read from top to bottom as on a book's spine. "
        "The line then runs down the height of its box",
    )


class Frame(Box):
    kind: Literal["frame"]
    story: ID
    order: Annotated[int, Field(ge=1, le=1024)] = 1
    columns: Annotated[int, Field(ge=1, le=8)] = 1
    gutter: Annotated[float, Field(ge=0, le=500)] = 12

    @model_validator(mode="after")
    def column_size(self):
        if self.w <= self.gutter * (self.columns - 1):
            raise ValueError(f"{self.id} has no usable column width")
        return self


class Graphic(Box):
    kind: Literal["rect", "ellipse", "path"]
    fill: ID | None = None
    stroke: ID | None = None
    weight: Annotated[float, Field(gt=0, le=100)] = 1
    points: list[Annotated[list[Unit], Field(min_length=2, max_length=2)]] = Field(
        default_factory=list, max_length=2048
    )
    closed: bool = False
    wrap: Annotated[float, Field(ge=0, le=200)] | None = Field(
        None,
        exclude_if=lambda v: v is None,
        description="Push text in frames on this page away from this item's box, by this gap "
        "in points. Each line takes the wider side of the item",
    )

    @model_validator(mode="after")
    def geometry(self):
        if not self.fill and not self.stroke:
            raise ValueError(f"{self.id} must have a fill or stroke")
        if self.kind == "path":
            if len(self.points) < (3 if self.fill else 2) or (self.fill and not self.closed):
                raise ValueError("Paths need points. Filled paths must be closed.")
        elif self.points or self.closed:
            raise ValueError("Only paths use points and closed")
        return self


class Picture(Box):
    kind: Literal["image"]
    src: Annotated[str, Field(min_length=1, max_length=250)]
    alt: Annotated[str, Field(min_length=1, max_length=1500)]
    fit: Literal["cover", "contain"] = "cover"
    focus_x: Unit = 0.5
    focus_y: Unit = 0.5
    wrap: Annotated[float, Field(ge=0, le=200)] | None = Field(
        None,
        exclude_if=lambda v: v is None,
        description="Push text in frames on this page away from this item's box, by this gap "
        "in points. Each line takes the wider side of the item",
    )


Cell = Annotated[str, Field(max_length=600)]


class Table(Box):
    """A grid of text. The first row is the header. Rows that do not fit are reported as
    overset. Column widths are fitted to the content unless widths pins their proportions."""

    kind: Literal["table"]
    rows: list[Annotated[list[Cell], Field(min_length=2, max_length=10)]] = Field(
        min_length=2, max_length=200
    )
    style: ID = Field(description="Paragraph style for body cells")
    header_style: ID | None = Field(None, description="Style for the header row; default style")
    rule: ID | None = Field(None, description="Colour of the rules under the header and rows")
    band: ID | None = Field(None, description="Colour behind every other body row")
    widths: list[Annotated[float, Field(gt=0, le=1000)]] | None = Field(
        None, description="Relative column widths, e.g. [2, 1, 1]. Omit to fit to content"
    )
    align: list[Literal["auto", "left", "right", "decimal"]] | None = Field(
        None, description="Per column. auto: numbers right or on the decimal point, text left"
    )
    padding: Annotated[float, Field(ge=0, le=20)] = 3

    @model_validator(mode="after")
    def rectangular(self):
        count = len(self.rows[0])
        if any(len(row) != count for row in self.rows):
            raise ValueError(f"{self.id}: every row needs {count} cells")
        for name in ("widths", "align"):
            if getattr(self, name) is not None and len(getattr(self, name)) != count:
                raise ValueError(f"{self.id}: {name} needs one entry per column")
        return self


ParentItem = Annotated[Label | Graphic | Picture, Field(discriminator="kind")]
Item = Annotated[Label | Graphic | Frame | Picture | Table, Field(discriminator="kind")]


class Page(Model):
    id: ID
    parent: ID | None = None
    items: list[Item] = Field(max_length=1024)


class BookInfo(Model):
    author: str = Field(max_length=200)
    first: int = Field(ge=1, le=10000)
    outline: dict[ID, Annotated[str, Field(min_length=1, max_length=256)]]
    links: dict[ID, ID]
    blanks: list[ID]
    indent: float = Field(ge=0, le=48)
    binding: float = Field(ge=0, le=240)
    edge: float = Field(ge=0, le=120)
    source: str = Field(pattern="^[a-f0-9]{64}$")
    passes: int = Field(ge=1, le=12)


def italic_of(doc, font):
    """The face used for inline emphasis in text set in font, or None."""
    if font == "roman":
        return "italic"
    entry = doc.fonts.get(font)
    return entry.italic if entry else None


class Document(Model):
    version: Literal["0.1", "0.2"]
    book: BookInfo | None = None
    title: Annotated[str, Field(min_length=1, max_length=256)]
    width: Annotated[float, Field(ge=36, le=1800)]
    height: Annotated[float, Field(ge=36, le=1800)]
    bleed: Annotated[float, Field(ge=0, le=72)] = 0
    language: str = Field(
        "en_US",
        pattern=r"^[a-zA-Z]{2,3}(_[A-Za-z]{2,5})?$",
        exclude_if=lambda lang: lang == "en_US",
        description="Hyphenation dictionary for styles with hyphenate set",
    )
    colors: dict[ID, Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$")]] = Field(
        min_length=1, max_length=256
    )
    fonts: dict[ID, FontFace] = Field(
        default_factory=dict,
        max_length=32,
        exclude_if=lambda fonts: not fonts,
        description="Faces beyond the built-in ones, by the key styles use as font",
    )
    styles: dict[ID, Style] = Field(min_length=1, max_length=256)
    char_styles: dict[ID, CharStyle] = Field(
        default_factory=dict,
        max_length=128,
        exclude_if=lambda styles: not styles,
        description="Named changes of face or colour, applied to paragraph spans",
    )
    stories: dict[ID, Story] = Field(default_factory=dict, max_length=512)
    parents: dict[ID, list[ParentItem]] = Field(default_factory=dict, max_length=64)
    pages: list[Page] = Field(min_length=1, max_length=1024)

    @property
    def revision(self):
        return digest(self.model_dump(exclude={"book"} if self.book is None else set()))

    @model_validator(mode="after")
    def references(self):
        def check(key, catalog):
            if key is not None and key not in catalog:
                raise ValueError(f"Unresolved reference {key!r}")

        if len({p.id for p in self.pages}) != len(self.pages):
            raise ValueError("Page IDs must be unique")
        threads = {k: [] for k in self.stories}
        seen = set()
        for name, entry in self.fonts.items():
            if name in BUILTIN_FONTS:
                raise ValueError(f"Font {name} is built in; give the document's face another key")
            check(entry.italic, {*BUILTIN_FONTS, *self.fonts})
        for style in [*self.styles.values(), *self.char_styles.values()]:
            check(style.color, self.colors)
            check(style.font, {*BUILTIN_FONTS, *self.fonts})
        for story in self.stories.values():
            for paragraph in story.paragraphs:
                check(paragraph.style, self.styles)
                style = self.styles[paragraph.style]
                for span in paragraph.spans:
                    check(span.style, self.char_styles)
                if paragraph.spans and style.tracking:
                    raise ValueError("Character styles need paragraph styles with no tracking")
                if paragraph.emphasis and (italic_of(self, style.font) is None or style.tracking):
                    raise ValueError(
                        "Inline italics need roman, or a font with an italic face, "
                        "and no extra tracking"
                    )
        for page in self.pages:
            check(page.parent, self.parents)
        for items in [*self.parents.values(), *(p.items for p in self.pages)]:
            for item in items:
                if item.id in seen:
                    raise ValueError(f"Duplicate item ID {item.id}")
                seen.add(item.id)
                if isinstance(item, Frame):
                    check(item.story, self.stories)
                    threads[item.story].append(item.order)
                if isinstance(item, Label):
                    check(item.style, self.styles)
                if isinstance(item, Graphic):
                    check(item.fill, self.colors)
                    check(item.stroke, self.colors)
                if isinstance(item, Table):
                    for style in (item.style, item.header_style):
                        check(style, self.styles)
                    for color in (item.rule, item.band):
                        check(color, self.colors)
        for story, positions in threads.items():
            if not positions or sorted(positions) != list(range(1, len(positions) + 1)):
                raise ValueError(f"Story {story} needs frame order 1..N exactly once")
        count = sum(len(p.items) + len(self.parents.get(p.parent, [])) for p in self.pages)
        chars = sum(len(p.text) for s in self.stories.values() for p in s.paragraphs)
        if (self.version == "0.2") != (self.book is not None):
            raise ValueError("A 0.2 book requires book metadata. Use 0.1 for a freeform document")
        if self.book:
            ids = {p.id for p in self.pages}
            if (
                set(self.book.outline) | set(self.book.links.values()) | set(self.book.blanks)
            ) - ids or set(self.book.links) - seen:
                raise ValueError("Unknown book page or link ID")
            if set(self.book.links.values()) - set(self.book.outline):
                raise ValueError("Each book link needs a named outline target")
            if len(set(self.book.blanks)) != len(self.book.blanks) or set(self.book.blanks) & set(
                self.book.outline
            ):
                raise ValueError("Intentional blanks must be unique and unlisted")
            if any(p.id in self.book.blanks and (p.items or p.parent) for p in self.pages):
                raise ValueError("An intentional blank cannot contain items")
            if count > 30000 or chars > 2000000:
                raise ValueError("Book limit is 30,000 placed items and 2 million story characters")
        elif len(self.pages) > 64:
            raise ValueError(
                f"A proof document has at most 64 pages, not {len(self.pages)}. "
                "Compile longer books with layout_book or the book command"
            )
        elif count > 6000 or chars > 160000:
            raise ValueError("Proof limit is 6,000 placed items and 160,000 story characters")
        return self

    def objects(self, page):
        return [*self.parents.get(page.parent, []), *page.items]
