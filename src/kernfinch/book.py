"""Compile an ordered manuscript into a measurable, editable Kernfinch book.

The manuscript is canonical. A compiled document fixes the pages and folios of
one revision. Recompile after structural or copy changes.
"""

import re
from typing import Literal

from pydantic import Field, model_validator

from .compose import Layout, compose
from .model import ID, BookInfo, Document, Frame, LayoutError, Model, Story, Unit, digest, require
from .typography import breaks, check_copy, clean, measure

REFERENCE = re.compile(r"\{\{page:([A-Za-z][\w-]*)\}\}")


class Opener(Model):
    src: str = Field(min_length=1, max_length=250)
    alt: str = Field(min_length=1, max_length=1500)
    focus_x: Unit = 0.5
    focus_y: Unit = 0.5


class Tailpiece(Model):
    src: str = Field(min_length=1, max_length=250)
    alt: str = Field(min_length=1, max_length=1500)
    width: float = Field(default=98, ge=24, le=175)
    height: float = Field(default=66, ge=18, le=180)


class Chapter(Model):
    id: ID = Field(max_length=56)
    title: str = Field(min_length=1, max_length=180)
    kicker: str | None = Field(default=None, min_length=1, max_length=90)
    running: str | None = Field(default=None, min_length=1, max_length=80)
    opener: Opener | None = None
    tailpiece: Tailpiece | None = None
    start: Literal["next", "recto", "verso"] = "recto"
    text: str = Field(min_length=1, max_length=300000)


class Book(Model):
    version: Literal["0.2"]
    title: str = Field(min_length=1, max_length=180)
    author: str = Field(min_length=1, max_length=180)
    running: str | None = Field(default=None, min_length=1, max_length=80)
    width: float = Field(default=432, ge=300, le=900)
    height: float = Field(default=648, ge=430, le=1200)
    bleed: float = Field(default=9, ge=0, le=36)
    inside: float = Field(default=66, ge=36, le=200)
    outside: float = Field(default=54, ge=30, le=200)
    binding_safe: float = Field(default=36, ge=0, le=180)
    edge_safe: float = Field(default=24, ge=0, le=40)
    size: float = Field(default=11.5, ge=9, le=16)
    leading: float = Field(default=16, ge=11, le=26)
    accent: str = Field(default="#8A3B2E", pattern="^#[a-fA-F0-9]{6}$")
    first: int = Field(default=1, ge=1, le=10000)
    title_page: bool = True
    contents: bool = True
    pad_even: bool = True
    chapters: list[Chapter] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def constraints(self):
        ids = [c.id for c in self.chapters]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate chapter ID")
        if (
            self.inside < self.binding_safe
            or self.outside < self.edge_safe
            or self.width - self.inside - self.outside < 175
        ):
            raise ValueError("Invalid margins or type measure")
        if self.leading < self.size * 1.16:
            raise ValueError("Choose leading at least 1.16 times body size")
        if sum(len(c.text) for c in self.chapters) > 1900000:
            raise ValueError("Limit the book to 1.9 million input characters")
        for c in self.chapters:
            if c.opener and c.start != "recto":
                raise ValueError("An illustrated opening requires a right-hand chapter start")
            for name in REFERENCE.findall(c.text):
                if name not in ids:
                    raise ValueError(f"Chapter {c.id} references unknown chapter {name}")
            if "{{page:" in REFERENCE.sub("", c.text):
                raise ValueError(f"Malformed page reference in {c.id}")
        return self


def styles(spec):
    def s(font, size, leading, align="left", color="ink", after=0, tracking=0):
        return dict(
            font=font,
            size=size,
            leading=leading,
            align=align,
            color=color,
            after=after,
            tracking=tracking,
        )

    return {
        "body": s("roman", spec.size, spec.leading, "justify"),
        "heading": s("semibold", spec.size + 2, spec.leading + 6, color="accent", after=5),
        "quotation": s("italic", spec.size, spec.leading, after=6),
        "credit": s("italic", 10.5, 14, "center", "secondary", after=14),
        "aside": s("italic", spec.size, spec.leading, "center", "secondary", after=6),
        "chapter": s("display", 28, 34, "center"),
        "title": s("display", 36, 44, "center"),
        "byline": s("italic", 16, 22, "center"),
        "kicker": s("semibold", 9, 14, "center", "accent", tracking=1.2),
        "running": s("roman", 8, 13, "center", "secondary", tracking=0.85),
        "numberL": s("semibold", 10.5, 14, "left", "accent"),
        "numberR": s("semibold", 10.5, 14, "right", "accent"),
        "toc": s("roman", 11.5, 16),
        "tocPage": s("semibold", 11.5, 16, "right", "accent"),
    }


def paragraphs(chapter, folios):
    raw = REFERENCE.sub(lambda m: str(folios.get(m[1], 0)), chapter.text)
    roles = {"## ": "heading", "> ": "quotation", "~ ": "credit", "* ": "aside"}
    result = []
    for text in clean(raw).split("\n"):
        if not text:
            continue
        role = "body"
        for marker, kind in roles.items():
            if text.startswith(marker):
                role = kind
                text = text[len(marker) :]
                break
        require(
            text and len(text) <= 20000, "paragraph", "Bad paragraph length", chapter=chapter.id
        )
        emphasis = []
        if role == "body" and "*" in text:
            parts = text.split("*")
            require(
                len(parts) % 2 == 1, "emphasis", "Pair the emphasis markers", chapter=chapter.id
            )
            pos = 0
            for i, part in enumerate(parts):
                if i % 2:
                    emphasis.append([pos, pos + len(part)])
                pos += len(part)
            text = "".join(parts)
        check_copy(text, chapter.id)
        result.append(dict(style=role, text=text, emphasis=emphasis))
    require(
        result and len(result) <= 1000 and result[-1]["style"] != "heading",
        "paragraph",
        "Each chapter needs 1 to 1,000 paragraphs and a substantive ending",
        chapter=chapter.id,
    )
    return result


def line_count(text, style, width):
    check_copy(text, "title")
    words = text.split(" ")
    ends = breaks(words, style, width)
    i = n = 0
    while i < len(words):
        i = ends[i]
        require(i is not None, "title_width", "Title word exceeds available width")
        n += 1
    return n


def one_line(text, style, width):
    """Shorten text at a word boundary, ending with an ellipsis, so it sets on one line."""
    if measure(text, style).width <= width:
        return text
    words = text.split(" ")
    while len(words) > 1:
        words.pop()
        shorter = " ".join(words).rstrip(",;:.-\u2013\u2014") + "\u2026"
        if measure(shorter, style).width <= width:
            return shorter
    raise LayoutError("title_width", "Running head word exceeds available width", text=text)


class Compiler:
    def __init__(self, spec, previous, iteration, style=None):
        self.spec = spec
        self.prior = previous
        self.width = spec.width - spec.inside - spec.outside
        self.folios = {}
        self.pages = []
        self.stories = {}
        self.nav = BookInfo(
            author=spec.author,
            first=spec.first,
            outline={},
            links={},
            blanks=[],
            indent=round(spec.size * 1.2, 3),
            binding=spec.binding_safe,
            edge=spec.edge_safe,
            source=digest(spec.model_dump()),
            passes=iteration,
        )
        self.common = dict(
            version="0.2",
            title=spec.title,
            width=spec.width,
            height=spec.height,
            bleed=spec.bleed,
            colors=dict(ink="#1F1D1A", accent=spec.accent, secondary="#554B3F", rule="#B49A5A"),
            styles=styles(spec),
        )
        if style:
            from .edition.styles import decorate

            decorate(self.common["colors"], self.common["styles"], style, scale=False)
            self.nav.source = digest([spec.model_dump(), style.model_dump()])
        # The same document model and composition functions are used for measuring and export.
        self.metrics = Document.model_validate(
            {**self.common, "book": self.nav, "pages": [dict(id="probe", items=[])]}
        )

    def page(self, key, blank=False):
        require(len(self.pages) < 1024, "page_limit", "Book exceeds 1,024 pages")
        self.folio = self.spec.first + len(self.pages)
        self.right = bool(self.folio % 2)
        self.x = self.spec.inside if self.right else self.spec.outside
        self.items = []
        self.pages.append(dict(id=key, items=self.items))
        if blank:
            self.nav.blanks.append(key)

    def mark(self, key, x, y, w, h, color="rule"):
        self.items.append(dict(kind="rect", id=key, x=x, y=y, w=w, h=h, fill=color))

    def label(self, key, x, y, w, text, style):
        height = self.metrics.styles[style].leading
        self.items.append(
            dict(kind="label", id=key, x=x, y=y, w=w, h=height, style=style, text=text)
        )

    def heading(self, key, y, text, style="chapter"):
        st = self.metrics.styles[style]
        h = st.leading * line_count(text, st, self.width)
        self.stories[key] = dict(paragraphs=[dict(style=style, text=text)])
        self.items.append(dict(kind="frame", id=key, x=self.x, y=y, w=self.width, h=h, story=key))
        return y + h

    def ornament(self, key, y):
        middle = self.x + self.width / 2
        for sign in [-1, 1]:
            self.mark(
                key + ("L" if sign < 0 else "R"), middle + (-58 if sign < 0 else 10), y, 48, 0.7
            )
        self.items.append(
            dict(
                kind="path",
                id=key,
                x=middle - 4,
                y=y - 4,
                w=8,
                h=8,
                closed=True,
                fill="accent",
                points=[[0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]],
            )
        )

    def front(self):
        s = self.spec
        if s.title_page:
            self.page("title")
            self.nav.outline["title"] = s.title
            end = self.heading("book-title", s.height * 0.28, s.title, "title")
            self.ornament("seal", end + 23)
            self.heading("book-author", end + 54, s.author, "byline")
            require(
                end + 90 < s.height - 55, "title_fit", "Shorten the display title or increase trim"
            )
        if not s.contents:
            return
        y = s.height
        part = 0
        toc = self.metrics.styles["toc"]
        for n, ch in enumerate(s.chapters):
            # Long titles wrap within the entry column; the folio sits on the last line.
            height = toc.leading * line_count(ch.title, toc, self.width - 44)
            if y + height + 8 > s.height - 60:
                part += 1
                self.page(f"contents-{part}")
                if part == 1:
                    self.nav.outline["contents-1"] = "Contents"
                self.label(f"toc-title-{part}", self.x, 61, self.width, "Contents", "chapter")
                self.ornament(f"toc-rule-{part}", 112)
                y = 140
            key = f"entry-{n}"
            if height > toc.leading:
                self.stories[key] = dict(paragraphs=[dict(style="toc", text=ch.title)])
                self.items.append(
                    dict(
                        kind="frame", id=key, x=self.x, y=y, w=self.width - 44, h=height, story=key
                    )
                )
            else:
                self.label(key, self.x, y, self.width - 44, ch.title, "toc")
            last = y + height - toc.leading
            self.label(
                key + "-page",
                self.x + self.width - 41,
                last,
                41,
                str(self.prior.get(ch.id, 0)),
                "tocPage",
            )
            self.mark(key + "-line", self.x, last + 20, self.width, 0.35)
            for target in (key, key + "-page"):
                self.nav.links[target] = f"chapter-{ch.id}"
            y = last + 25

    def chapter(self, ch, index):
        s = self.spec
        next_folio = s.first + len(self.pages) + int(ch.opener is not None)
        if ch.start != "next" and (next_folio % 2 == 1) != (ch.start == "recto"):
            self.page(f"blank-{index}", True)
        if ch.opener:
            self.page(f"plate-{ch.id}")
            self.items.append(
                dict(
                    kind="image",
                    id=f"plate-art-{index}",
                    x=-s.bleed,
                    y=-s.bleed,
                    w=s.width + 2 * s.bleed,
                    h=s.height + 2 * s.bleed,
                    fit="cover",
                    **ch.opener.model_dump(),
                )
            )
        first_page = f"chapter-{ch.id}"
        self.page(first_page)
        self.nav.outline[first_page] = ch.title
        self.folios[ch.id] = self.folio
        self.label(
            f"kicker-{index}",
            self.x,
            77,
            self.width,
            (ch.kicker or f"Chapter {index}").upper(),
            "kicker",
        )
        end = self.heading(f"heading-{index}", 102, ch.title)
        self.ornament(f"ornament-{index}", end + 18)
        y = end + 40
        limit = s.height - 70
        require(
            y + 3 * s.leading < limit,
            "title_fit",
            "Chapter opening leaves no room for prose",
            chapter=ch.id,
        )
        story = f"story-{index}"
        paras = paragraphs(ch, self.prior)
        self.stories[story] = dict(paragraphs=paras)
        # Probe the whole chapter with exponentially growing frame capacity.
        # One isolated subdocument keeps work linear in the number of chapters.
        trial = self.metrics.model_copy(deep=False)

        trial.stories = {story: Story.model_validate(self.stories[story])}
        frames = []
        for order in range(1, 1025 - len(self.pages) + 1):
            top = y if order == 1 else 70
            frame = Frame(
                id=f"c{index}-f{order}",
                kind="frame",
                story=story,
                order=order,
                x=0,
                y=top,
                w=self.width,
                h=limit - top,
            )
            frames.append((order, order, frame))
            if order & (order - 1) and order < 1025 - len(self.pages):
                continue
            layout = Layout(trial)
            layout.flow(story, frames)
            if not layout.stories[story]["unplaced"]:
                break
            if order > 1 and not layout.lines[order, frame.id]:
                break
        require(
            not layout.stories[story]["unplaced"],
            "book_overset",
            "Unplaceable text or page limit",
            chapter=ch.id,
            issues=layout.issues[:3],
        )
        used = max(p for (p, _), v in layout.lines.items() if v)
        for order, _, frame in frames[:used]:
            if order > 1:
                self.page(f"leaf-{index}-{order}")
                head = (ch.running or ch.title) if self.right else (s.running or s.title)
                head = one_line(head.upper(), self.metrics.styles["running"], self.width)
                self.label(f"head-{index}-{order}", self.x, 40, self.width, head, "running")
            self.items.append({**frame.model_dump(), "x": self.x})
            self.label(
                f"folio-{index}-{order}",
                self.x,
                s.height - 54,
                self.width,
                str(self.folio),
                "numberR" if self.right else "numberL",
            )
            pos = self.x + self.width - 51 if self.right else self.x + 29
            self.mark(f"hair-{index}-{order}", pos, s.height - 47, 22, 0.7)

        if ch.tailpiece:
            art = ch.tailpiece
            free = layout.frames[frame.id]["free_pt"][0]
            require(
                art.height + 16 <= free,
                "tailpiece_fit",
                "No room for the closing art after the text",
                chapter=ch.id,
                available_pt=free,
                required_pt=art.height + 16,
            )
            self.items.append(
                dict(
                    kind="image",
                    id=f"tail-{index}",
                    x=self.x + (self.width - art.width) / 2,
                    y=limit - free + 16,
                    w=art.width,
                    h=art.height,
                    src=art.src,
                    alt=art.alt,
                    fit="contain",
                )
            )

    def build(self):
        self.front()
        for num, ch in enumerate(self.spec.chapters, 1):
            self.chapter(ch, num)
        if self.spec.pad_even and len(self.pages) % 2:
            self.page("endpaper", True)
        return Document.model_validate(
            {**self.common, "pages": self.pages, "stories": self.stories, "book": self.nav}
        )


def compile_book(spec, root=None, style=None):
    if style:
        spec = Book.model_validate(
            {
                **spec.model_dump(),
                "inside": spec.inside + style.measure,
                "outside": spec.outside + style.measure,
                "size": round(spec.size * style.scale, 3),
                "leading": round(spec.leading * style.scale * style.leading, 3),
                "accent": style.accent,
            }
        )
    seen = set()
    prior = {}
    for iteration in range(1, 13):
        compiler = Compiler(spec, prior, iteration, style)
        doc = compiler.build()
        if compiler.folios == prior:
            plan = compose(doc, root)
            require(
                plan.ok,
                "book_preflight",
                "Resolve book errors before export",
                issues=plan.issues[:12],
            )
            return doc
        fingerprint = digest(compiler.folios)
        require(fingerprint not in seen, "unstable_pagination", "Page references are cycling")
        seen.add(fingerprint)
        prior = compiler.folios
    require(False, "unstable_pagination", "Page references did not converge in twelve passes")
