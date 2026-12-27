"""Read a short Markdown text and set it in columns, for print pieces such as a newsletter.

A piece is a composed document and not a book: each kind has a layout of its own, and its text
runs through the columns that the layout gives it."""

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from ..compose import compose
from ..fonts import locate
from ..model import Document, Style, require
from ..typography import measure
from .brandfonts import resolve
from .drawings import choose, draw
from .portable import curled
from .sheetlooks import fitted, palette
from .styles import contrast

INLINE = re.compile(
    r"\*\*(?P<strong>\S(?:.*?\S)?)\*\*|\*(?P<em>\S(?:.*?\S)?)\*"
    r"|(?<!\w)_(?P<under>\S(?:.*?\S)?)_(?!\w)|\[(?P<text>[^\]]+)\]\([^)\s]+\)"
)
PICTURE = re.compile(
    r"!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)(?:\{(?P<focus>top|bottom|left|right)\})?"
)
BOX = re.compile(r":::\s*[\w-]+\s*(?:\{(?P<given>.*)\})?")
# The shapes that a picture may have in a column. Taller or wider ones are cropped.
SLIM, WIDE = 0.8, 2.4


@dataclass(eq=False)
class Block:
    """A part of the text: head, minor, text, item, quote, picture, table, box, line or dish."""

    kind: str
    text: str = ""
    emphasis: list = field(default_factory=list)
    strong: list = field(default_factory=list)
    mark: str = ""
    src: str = ""
    rows: list = field(default_factory=list)
    inside: list = field(default_factory=list)
    story: str = ""  # The story of a text that is on the pages, and in how many parts.
    parts: int = 0


@dataclass(eq=False)
class Article:
    title: str = ""
    deck: Block | None = None
    byline: str = ""
    picture: Block | None = None
    blocks: list = field(default_factory=list)


def inline(text):
    """The text without its marks, and where its italic and bold words are."""
    out, emphasis, strong, at = "", [], [], 0
    for m in INLINE.finditer(text):
        out += text[at : m.start()]
        kind = m.lastgroup
        start, words = len(out), m[kind]
        out += words
        if kind != "text":
            (strong if kind == "strong" else emphasis).append([start, len(out)])
        at = m.end()
    return re.sub(r"\\([\\*_\[\]#|-])", r"\1", out + text[at:]), emphasis, strong


def said(kind, text, **rest):
    words = " ".join(text.split())
    # An escape would move the marks behind it, and is rare enough to go without them.
    plain, emphasis, strong = inline(words)
    if "\\" in words:
        emphasis, strong = [], []
    return Block(kind, plain, emphasis, strong, **rest)


def read(text, name="text"):
    """The blocks of a Markdown text."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines = curled(text, name, []).split("\n")
    out, i = [], 0
    special = re.compile(
        r"#{1,4}\s|:::|!\[|>|[-*+]\s|\d+[.)]\s|\||_{3,}\s*$|(?:\*\s*){3,}$|-{3,}\s*$"
    )
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            continue
        if m := re.fullmatch(r"(#{1,4})\s+(.+?)\s*#*", line):
            out.append(said(("title", "head", "minor", "minor")[len(m[1]) - 1], m[2]))
        elif line.startswith(":::"):
            m = BOX.fullmatch(line)
            require(m, "markdown", "A box starts with a line such as :::box", file=name, line=i)
            end = next((n for n in range(i, len(lines)) if lines[n].strip() == ":::"), None)
            require(end, "markdown", "This box has no ::: line at its end", file=name, line=i)
            title = re.search(r'title=["“”]([^"“”]*)["“”]', m["given"] or "")
            box = Block("box", title[1] if title else "")
            box.inside = read("\n".join(lines[i:end]), name)
            inner = {b.kind for b in box.inside} - {"text", "item", "minor", "head", "line", "dish"}
            require(
                not inner, "markdown", "A box holds text and lists", file=name, line=i, found=inner
            )
            out.append(box)
            i = end + 1
        elif m := PICTURE.fullmatch(line):
            out.append(
                Block("picture", m["alt"].strip(), src=m["src"].strip(), mark=m["focus"] or "")
            )
        elif re.fullmatch(r"_{3,}", line):
            out.append(Block("line"))
        elif re.fullmatch(r"(?:\*\s*){3,}|-{3,}", line):
            continue
        elif line.startswith("|"):
            rows = [line]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            cells = [[inline(c.strip())[0] for c in r.strip("|").split("|")] for r in rows]
            cells = [r for r in cells if not all(re.fullmatch(r":?-+:?", c) for c in r)]
            wide = max(map(len, cells))
            out.append(Block("table", rows=[r + [""] * (wide - len(r)) for r in cells]))
        else:
            quote = line.startswith(">")
            m = re.match(r"(?:([-*+])|(\d+)[.)])\s+", line)
            body = [line[1:].strip() if quote else line[m.end() :] if m else line]
            while i < len(lines) and lines[i].strip():
                more = lines[i].strip()
                if quote and more.startswith(">"):
                    more = more[1:].strip()
                elif special.match(more):
                    break
                body.append(more)
                i += 1
            text = " ".join(body)
            if quote:
                out.append(said("quote", text))
            elif m and not m[2] and text.count(" | ") in (1, 2):
                # A dish, or anything else with a price at the end of its line.
                name_, *about, price = (v.strip() for v in text.split(" | "))
                out.append(
                    Block("dish", inline(name_)[0], mark=price, src=inline(" ".join(about))[0])
                )
            elif m:
                out.append(said("item", text, mark=m[2] + "." if m[2] else "•"))
            else:
                out.append(said("text", text))
    return out


def articles(blocks):
    """What stands before the first title, and the articles. The picture, the line in italics
    and the line that starts with By that follow a title belong to it."""
    before, found = [], []
    for b in blocks:
        if b.kind == "title":
            found.append(Article(b.text))
        elif not found:
            before.append(b)
        else:
            a = found[-1]
            if b.kind == "picture" and not a.picture and not a.blocks:
                a.picture = b
            elif b.kind == "text" and not a.blocks and not a.deck and whole(b):
                a.deck = b
                b.emphasis = []
            elif (
                b.kind == "text"
                and not a.blocks
                and not a.byline
                and re.fullmatch(r"By .{2,70}[^.]", b.text)
            ):
                a.byline = b.text
            else:
                a.blocks.append(b)
    return before, found


def whole(b):
    return b.emphasis == [[0, len(b.text)]]


@dataclass
class Column:
    page: int
    x: float
    y: float
    w: float
    h: float


class Pages:
    """The pages of a piece in a style. Layouts put shapes, pictures and text on them."""

    def __init__(self, brand, title, width, height, bleed, folder, source, drawing="auto"):
        self.brand, self.title = brand, title
        self.width, self.height, self.bleed = width, height, bleed
        self.folder, self.source = Path(folder), Path(source)
        self.style = brand.hierarchy().layers()[-1]
        self.tones = palette(brand.ground, self.style)
        self.drawing = choose(title) if drawing == "auto" else drawing
        imprint = resolve(brand, None)
        own = imprint.files(self.style)
        self.fonts = {f"imprint-{k}": dict(file=v) for k, v in own.items() if k != "bi"}
        if "i" in own:
            for k in "rb":
                if k in own:
                    self.fonts[f"imprint-{k}"]["italic"] = "imprint-i"
        self.face = {
            k: f"imprint-{k}" if k in own else plain
            for k, plain in dict(r="roman", i="italic", b="semibold").items()
        }
        kept = dict(dm="display", plex="mono", body="semibold")
        kept = {"dm-serif": "display", "dm-italic": "displayItalic", **kept}
        self.display, self.measured = (kept.get(self.style.display(), "display"),) * 2
        if "display" in own or ("b" in own and self.style.display() == "body"):
            key = "display" if "display" in own else "b"
            self.display, self.measured = f"imprint-{key}", "@" + str(locate(own[key]))
        st = self.style
        self.colors = dict(
            ink=st.ink,
            heading=st.headings,
            rule=st.rule,
            accent=st.accent,
            ground=brand.ground,
            paper=st.paper,
        )
        self.styles, self.stories, self.pages = {}, {}, []
        self.notes, self.known, self.sizes = [], {}, {}

    # Colors and shapes

    def color(self, name):
        mood, _, tone = name.partition("-")
        if tone:
            self.colors[name] = self.tones[mood][tone]
        return name

    def shade(self, name):
        self.color(name)
        return self.colors[name]

    def strong(self, back, *names, least=4.5):
        """The first of some colors that can be read on another, or the darkest of them."""
        fit = [n for n in names if contrast(self.shade(n), self.shade(back)) >= least]
        return (
            fit[0] if fit else max(names, key=lambda n: contrast(self.shade(n), self.shade(back)))
        )

    def page(self, back="ground"):
        self.pages.append([])
        if back:
            b = self.bleed
            self.shape(-b, -b, self.width + 2 * b, self.height + 2 * b, back)
        return len(self.pages) - 1

    def put(self, item, page=-1):
        page %= len(self.pages)
        item["id"] = f"p{page + 1}-{len(self.pages[page]) + 1}"
        self.pages[page].append(item)
        return item

    def shape(self, x, y, w, h, fill=None, stroke=None, kind="rect", weight=1.0, page=-1, **rest):
        fill, stroke = fill and self.color(fill), stroke and self.color(stroke)
        item = dict(kind=kind, x=x, y=y, w=w, h=h, fill=fill, stroke=stroke, weight=weight)
        return self.put(item | rest, page)

    def edge(self, x, y, w, h):
        """A panel that touches the edge of the page runs on into the bleed."""
        b = self.bleed
        left, top = b * (x <= 0.5), b * (y <= 0.5)
        right, foot = b * (x + w >= self.width - 0.5), b * (y + h >= self.height - 0.5)
        return x - left, y - top, w + left + right, h + top + foot

    def panel(self, x, y, w, h, fill, page=-1):
        return self.shape(*self.edge(x, y, w, h), fill, page=page)

    # Pictures

    def file(self, src):
        """Copy a picture into the piece. Gives its name there and its size."""
        if src not in self.sizes:
            path = (self.source / src).resolve()
            require(path.is_file(), "input", "No such picture", path=str(src))
            try:
                with Image.open(path) as im:
                    size, kind = ImageOps.exif_transpose(im).size, im.format
            except (UnidentifiedImageError, OSError) as exc:
                require(False, "input", f"The picture cannot be read: {exc}", path=str(src))
            require(kind in ("JPEG", "PNG"), "input", "Use a JPEG or PNG picture", path=str(src))
            name = f"art/{len(self.sizes) + 1}-{re.sub(r'[^A-Za-z0-9.-]+', '-', path.name)}"
            (self.folder / "art").mkdir(exist_ok=True)
            (self.folder / name).write_bytes(path.read_bytes())
            self.sizes[src] = name, size
        return self.sizes[src]

    def picture(self, src, alt, x, y, w, h, page=-1, mood="night", focus=""):
        """A picture that fills a panel, or a drawing where there is none."""
        box = self.edge(x, y, w, h)
        if src:
            name, _ = self.file(src)
            box = dict(zip("xywh", box))
            if focus:
                box["focus_y" if focus in ("top", "bottom") else "focus_x"] = float(
                    focus in ("bottom", "right")
                )
            return self.put(dict(kind="image", src=name, alt=alt or self.title, **box), page)
        light = mood != "night"
        focus = (x + w * 0.06, y + h * 0.06, w * 0.88, h * 0.88)
        for item in draw(self.drawing, self.title, box, light, "rect", "back", focus):
            tone = item.pop("fill")
            x, y, w, h = (item.pop(k) for k in ("x", "y", "w", "h"))
            self.shape(x, y, w, h, f"{mood}-{tone}", page=page, **item)

    # Text

    def styled(self, face, size, lead, color, align="left", **more):
        """The name of a paragraph style, which is made when it is new."""
        font = self.display if face == "d" else self.face[face]
        size, lead = round(size, 3), round(max(4, lead), 3)
        look = dict(font=font, size=size, leading=lead, color=self.color(color), align=align)
        look |= more
        for name, known in self.styles.items():
            if known == look:
                return name
        name = f"style-{len(self.styles) + 1}"
        self.styles[name] = look
        return name

    def words(self, b, style):
        spans = [dict(start=u, end=v, style="strong") for u, v in b.strong]
        font = self.styles[style]["font"]
        leans = font == "roman" or "italic" in self.fonts.get(font, {})
        return dict(style=style, text=b.text) | (
            (dict(emphasis=b.emphasis) if b.emphasis and leans else {})
            | (dict(spans=spans) if spans else {})
        )

    def story(self, paragraph):
        name = f"story-{len(self.stories) + 1}"
        self.stories[name] = dict(paragraphs=[paragraph])
        return name

    def frame(self, story, x, y, w, h, order=1, page=-1):
        return self.put(dict(kind="frame", story=story, order=order, x=x, y=y, w=w, h=h), page)

    def lines(self, b, style, w, cap=None):
        """How many lines a text has in a width, as the document engine sets it."""
        key = b.text, str(b.emphasis), str(b.strong), style, round(w, 3), cap
        if key not in self.known:
            lead = self.styles[style]["leading"]
            items = [dict(id="a", kind="frame", story="a", x=0, y=0, w=w, h=min(4990, lead * 300))]
            if cap:
                items.append(dict(id="b", kind="rect", x=0, y=0, w=cap[0], h=cap[1], wrap=0))
                items[-1]["fill"] = "ink"
            doc = self.document(
                [dict(id="a", items=items)],
                dict(a=dict(paragraphs=[self.words(b, style)])),
                height=1800,
                width=max(36, w),
            )
            self.known[key] = len(compose(doc).lines[1, "a"])
        return self.known[key]

    def say(self, text, x, y, w, face="r", size=10, lead=1.3, color="ink", align="left", page=-1):
        """One text at a place. Gives where it ends."""
        b = text if isinstance(text, Block) else said("text", text)
        if not b.text:
            return y
        style = self.styled(face, size, size * lead, color, align)
        high = self.lines(b, style, w) * self.styles[style]["leading"]
        self.frame(self.story(self.words(b, style)), x, y, w, high, page=page)
        return y + high

    def large(self, text, box, most, color="heading", align="left", place="top", lead=1.08, **more):
        """A title as large as its box allows. Gives where it starts and ends."""
        x, y, w, h = box
        size, _ = fitted(text, self.measured, w, h, most, lead)
        b = Block("text", " ".join(text.split()))
        while True:
            style = self.styled("d", size, size * lead, color, align)
            high = self.lines(b, style, w) * self.styles[style]["leading"]
            if high <= h + 0.01 or size < 9:
                break
            size *= 0.96
        top = y + (h - high) * dict(top=0, middle=0.5, bottom=1)[place]
        self.frame(self.story(self.words(b, style)), x, top, w, high, **more)
        return top, top + high

    def label(self, text, x, y, w, size=8, color="accent", align="left", tracking=0.8, page=-1):
        """A short line of small capitals, a size smaller where it is too long."""
        text = text.upper()
        while size > 4.5:
            name = self.styled("b", size, size * 1.4, color, align, tracking=tracking)
            if self.lines(Block("text", text), name, w) == 1:
                break
            size *= 0.94
        self.put(dict(kind="label", style=name, text=text, x=x, y=y, w=w, h=size * 1.4), page)
        return y + size * 1.4

    # Text in columns

    def look(self, b, base, inside=None):
        """The paragraph style of a block. inside is the color that a box has."""
        ink = self.strong(inside, "ink", "night-light") if inside else "ink"
        head = self.strong(inside, "heading", "night-light") if inside else "heading"
        size = base["size"]
        lead = size * base.get("lead", 1.36)
        flow = dict(hyphenate=True) if not b.emphasis and not b.strong else {}
        if base.get("justify") and not inside and b.kind == "text":
            flow |= dict(composer="paragraph")
        if b.kind == "head":
            return self.styled("d", size * 1.55, size * 1.8, head)
        if b.kind == "minor":
            return self.styled("b", size * 1.08, lead, head)
        if b.kind == "item":
            return self.styled("r", size, lead, ink, **flow)
        if b.kind == "quote":
            return self.styled("d", size * 1.75, size * 2.15, "accent")
        return self.styled(
            "r",
            size,
            lead,
            ink,
            "justify" if "composer" in flow else base.get("align", "left"),
            **flow,
        )

    def above(self, b, before, base):
        """The space between two blocks."""
        if before is None:
            return 0
        s = base["size"]
        if before.kind in ("head", "minor"):
            return s * 0.35
        if b.kind == "head":
            return s * 1.5
        if b.kind == "line":
            return s * (2.3 if before.kind == "line" else 1.6)
        if "box" in (b.kind, before.kind) or {"picture", "table", "quote"} & {b.kind, before.kind}:
            return s * 1.2
        if b.kind == "minor":
            return s
        if b.kind == before.kind == "item":
            return s * 0.25
        return s * (0.8 if b.kind == "dish" else 0.55)

    def tall(self, b, w, base):
        """How high a block is in a width, where it is not split."""
        s = base["size"]
        if b.kind == "picture":
            _, (across, down) = self.file(b.src)
            high = w / min(WIDE, max(SLIM, across / down))
            style = self.styled("i", s * 0.86, s * 1.15, "ink")
            says = self.lines(said("text", b.text), style, w) * s * 1.15 + s * 0.4 if b.text else 0
            return high + says
        if b.kind == "table":
            return sum(self.table(b, w, base)[1]) + 0.5
        if b.kind == "line":
            return 0.6
        if b.kind == "quote":
            style = self.look(b, base)
            return self.lines(b, style, w) * self.styles[style]["leading"] + s * 1.3
        if b.kind == "dish":
            _, high, more = self.dish(b, w, base)
            return high + more
        if b.kind == "box":
            pad = base.get("pad", s * 1.1)
            high, before = 2 * pad, None
            if b.text:
                before = self.boxed(b, base)
                high += self.tall(before, w - 2 * pad, base | dict(inside=base["box"]))
            for part in b.inside:
                high += self.above(part, before, base)
                high += self.tall(part, w - 2 * pad, base | dict(inside=base["box"]))
                before = part
            return high
        style = self.look(b, base, base.get("inside"))
        return self.lines(b, style, w - self.hung(b, base)) * self.styles[style]["leading"]

    def boxed(self, b, base):
        return Block("head" if base.get("large_boxes", True) else "minor", b.text)

    def dish(self, b, w, base):
        """The styles and the height of a dish and of what is said about it."""
        s = base["size"]
        inside = base.get("inside")
        ink = self.strong(inside, "ink", "night-light") if inside else "ink"
        price = measure(b.mark, Style(font="roman", size=s * 1.12, leading=20, color="ink")).width
        room = w - price * 1.35 - s
        name = self.styled("b", s * 1.12, s * 1.5, ink)
        high = self.lines(b, name, room) * s * 1.5
        about = self.styled("i", s, s * 1.32, ink)
        more = self.lines(Block("text", b.src), about, room) * s * 1.32 if b.src else 0
        return (name, about, room, ink), round(high, 3), round(more, 3)

    def table(self, b, w, base):
        """A table and the heights of its rows."""
        s = base["size"]
        item = dict(
            kind="table",
            rows=b.rows,
            style=self.styled("r", s * 0.94, s * 1.24, "ink"),
            header_style=self.styled("b", s * 0.9, s * 1.24, "heading"),
            rule=self.color("rule"),
            band=self.color("paper"),
            padding=round(s * 0.36, 2),
        )
        key = str(b.rows), round(w, 2), s
        if key not in self.known:
            shown = dict(id="t", x=0, y=0, w=w, h=1700, **item)
            plan = compose(self.document([dict(id="a", items=[shown])], {}, 1800, w))
            self.known[key] = plan.tables["t"]["row_heights"]
        return item, self.known[key]

    def fill(self, blocks, columns, base):
        """Where each block goes, without a change to the pages. Gives the places, what is left
        and how far down the columns go. A text may continue in the next column: what is left
        names the line where it goes on."""
        places, rest = [], [b if isinstance(b, tuple) else (b, 0) for b in blocks]
        foot = columns[0].y if columns else 0
        for c in columns:
            y, before = c.y, None
            while rest:
                b, start = rest[0]
                gap = 0 if start else self.above(b, before, base)
                room = c.y + c.h - y - gap + 0.01
                if b.kind in ("text", "item"):
                    style = self.look(b, base, base.get("inside"))
                    lead = self.styles[style]["leading"]
                    count = (
                        self.lines(
                            self.shown(b, base),
                            style,
                            c.w - self.hung(b, base),
                            self.initial(b, base),
                        )
                        - start
                    )
                    n = min(count, int(room / lead))
                    # No single line of a longer text at the end or the top of a column.
                    if n < count and count - n == 1:
                        n -= 1
                    if n < min(count, 3 if self.initial(b, base) and not start else 2):
                        break
                    places.append((b, c, y + gap, start, n))
                    y += gap + n * lead
                    if n < count:
                        rest[0] = b, start + n
                        before = b
                        break
                else:
                    high = need = self.tall(b, c.w, base)
                    if b.kind in ("head", "minor") and len(rest) > 1:
                        # A heading has two lines of its text below it.
                        n = next(
                            (i for i, r in enumerate(rest) if r[0].kind not in ("head", "minor")),
                            0,
                        )
                        after = rest[n][0]
                        if after.kind in ("text", "item"):
                            style = self.look(after, base, base.get("inside"))
                            count = self.lines(after, style, c.w - self.hung(after, base))
                            # Three lines cannot be split.
                            need += self.styles[style]["leading"] * min(count, 3)
                        else:
                            need += self.tall(after, c.w, base)
                        need += base["size"] * 0.4
                    if need > room:
                        require(
                            high <= base.get("page", 1e9) or before is not None or y > c.y,
                            "overset",
                            "This part is higher than a column. Make it shorter",
                            kind=b.kind,
                            text=b.text[:60],
                        )
                        break
                    places.append((b, c, y + gap, 0, 0))
                    y += gap + high
                before = b
                rest.pop(0)
            foot = max(foot, y)
        return places, rest, foot

    def largest(self, blocks, columns, base, most):
        """The largest size of a text, up to most, that its columns have room for."""
        size = most
        while size > base["size"]:
            if not self.fill(blocks, columns, base | dict(size=round(size, 2)))[1]:
                return base | dict(size=round(size, 2))
            size -= 0.2
        return base

    def balance(self, blocks, columns, base):
        """Columns that end at about the same height, where all of the text fits in them."""
        places, rest, foot = self.fill(blocks, columns, base)
        if rest or len(columns) < 2:
            return places, rest, foot
        most = max(c.h for c in columns)
        high = max(base["size"] * 4, most * 0.08)
        while high < most:
            low = [Column(c.page, c.x, c.y, c.w, min(c.h, high)) for c in columns]
            found = self.fill(blocks, low, base)
            if not found[1]:
                return found
            high += base["size"] * 0.45
        return places, rest, foot

    def initial(self, b, base):
        """The width and height of the large first letter of a text."""
        if base.get("initial") is not b or b.emphasis or b.strong or not b.text[:1].isalpha():
            return None
        em = Style(font="roman", size=base["size"] * 4.7, leading=60, color="ink")
        em = em.model_copy(update=dict(font=self.measured))
        wide = measure(b.text[0], em).width + base["size"] * 0.5
        return round(wide, 2), round(base["size"] * base.get("lead", 1.36) * 3 - 0.5, 2)

    def hung(self, b, base):
        """How far the text of a list stands to the right of its marks."""
        wide = 1.7 if len(b.mark) > 1 else 1.15
        return round(base["size"] * wide, 2) if b.kind == "item" else 0

    def shown(self, b, base):
        """A text without the letter that is set large before it."""
        return Block(b.kind, b.text[1:].lstrip()) if self.initial(b, base) else b

    def set(self, places, base):
        """Put what fill has placed on the pages."""
        s = base["size"]
        inside = base.get("inside")
        for b, c, y, start, n in places:
            page = c.page
            if b.kind in ("text", "item", "head", "minor"):
                style = self.look(b, base, inside)
                lead = self.styles[style]["leading"]
                n = n or self.lines(b, style, c.w - self.hung(b, base))
                cap = self.initial(b, base)
                if cap and not start:
                    self.shape(c.x, y, *cap, "ground", page=page, wrap=0)
                    down = s * 0.3
                    look = self.styled("d", s * 4.7, cap[1] - down, "accent")
                    first = dict(kind="label", style=look, text=b.text[0], x=c.x, y=y + down)
                    self.put(first | dict(w=cap[0], h=cap[1] - down), page)
                if not b.story:
                    b.story = self.story(self.words(self.shown(b, base), style))
                b.parts += 1
                hung = self.hung(b, base)
                if b.kind == "item" and not start:
                    color = (
                        self.strong(inside, "accent", "night-glow", "night-light", least=3)
                        if inside
                        else "accent"
                    )
                    mark = self.styled("b", s, lead, color)
                    self.put(
                        dict(kind="label", style=mark, text=b.mark, x=c.x, y=y, w=hung, h=lead),
                        page,
                    )
                self.frame(b.story, c.x + hung, y, c.w - hung, n * lead, b.parts, page)
            elif b.kind == "picture":
                style = self.styled("i", s * 0.86, s * 1.15, "ink")
                says = said("text", b.text)
                deep = self.lines(says, style, c.w) * s * 1.15 if b.text else 0
                high = self.tall(b, c.w, base) - (deep + s * 0.4 if deep else 0)
                self.picture(b.src, b.text, c.x, y, c.w, high, page, focus=b.mark)
                if deep:
                    words = self.story(self.words(says, style))
                    self.frame(words, c.x, y + high + s * 0.4, c.w, deep, page=page)
            elif b.kind == "table":
                item, rows = self.table(b, c.w, base)
                self.put(item | dict(x=c.x, y=y, w=c.w, h=sum(rows) + 0.5), page)
            elif b.kind == "line":
                self.shape(c.x, y, c.w, 0.6, "rule", page=page)
            elif b.kind == "quote":
                style = self.look(b, base)
                high = self.tall(b, c.w, base)
                self.shape(c.x, y, c.w, 1.5, "rule", page=page)
                words = self.story(self.words(b, style))
                self.frame(words, c.x, y + s * 0.65, c.w, high - s * 1.3, page=page)
                self.shape(c.x, y + high - 0.75, c.w, 0.75, "rule", page=page)
            elif b.kind == "dish":
                (name, about, room, ink), high, more = self.dish(b, c.w, base)
                words = self.story(self.words(Block("text", b.text), name))
                self.frame(words, c.x, y, room, high, page=page)
                price = self.styled(
                    "b", s * 1.12, s * 1.5, "accent" if not inside else ink, "right"
                )
                at = dict(x=c.x + room, y=y, w=c.w - room, h=s * 1.5)
                self.put(dict(kind="label", style=price, text=b.mark, **at), page)
                if more:
                    words = self.story(self.words(Block("text", b.src), about))
                    self.frame(words, c.x, y + high, room, more, page=page)
            elif b.kind == "box":
                pad = base.get("pad", s * 1.1)
                self.shape(c.x, y, c.w, self.tall(b, c.w, base), base["box"], page=page)
                self.shape(c.x, y, c.w, 2.5, "rule", page=page)
                parts = ([self.boxed(b, base)] if b.text else []) + b.inside
                hold = Column(page, c.x + pad, y + pad, c.w - 2 * pad, 1700)
                within = base | dict(inside=base["box"], initial=None)
                self.set(self.fill(parts, [hold], within)[0], within)

    # The finished piece

    def document(self, pages, stories, height=None, width=None):
        strong = dict(strong=dict(font=self.face["b"]))
        return Document.model_validate(
            dict(
                version="0.1",
                title=self.title[:250],
                width=round(width or self.width, 4),
                height=round(height or self.height, 4),
                bleed=0 if height else round(self.bleed, 4),
                colors=self.colors,
                fonts=self.fonts,
                styles=self.styles or dict(none=dict(font="roman", size=9, leading=9, color="ink")),
                char_styles=strong,
                stories=stories,
                pages=pages,
            )
        )

    @cached_property
    def plan(self):
        pages = [dict(id=f"page-{n}", items=items) for n, items in enumerate(self.pages, 1)]
        plan = compose(self.document(pages, self.stories), self.folder)
        require(
            plan.ok,
            "overset",
            "Some of the text does not fit. Make it shorter or the page larger",
            issues=[i for i in plan.issues if i["severity"] == "error"][:8],
        )
        for issue in plan.issues:
            if issue.get("ppi", 999) < 150:
                self.notes.append(
                    f"A picture on page {issue['page']} has {issue['ppi']:.0f} dots per inch. "
                    "A printer needs about 300."
                )
        return plan
