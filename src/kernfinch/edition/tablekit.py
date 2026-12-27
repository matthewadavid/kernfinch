"""Local, measured companion sheets for duplex cards and tiled game maps."""

from html import escape
from io import BytesIO
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import Field
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from ..fonts import bundled
from ..model import ID, Model, Unit, digest, require
from ..output import LOCK
from ..pictures import in_srgb, open_picture, upright, whole
from .reproof import save

MM = 72 / 25.4


class Artwork(Model):
    file: str = Field(min_length=1, max_length=245)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    crop: list[Unit] = Field(
        default_factory=lambda: [0.0, 0.0, 1.0, 1.0], min_length=4, max_length=4
    )


class Card(Model):
    id: ID
    front: str = Field(min_length=1, max_length=1800)
    back: str = Field(default="", max_length=1800)


class Deck(Model):
    width_mm: float = Field(default=63, ge=30, le=180)
    height_mm: float = Field(default=88, ge=35, le=240)
    inset_mm: float = Field(default=6, ge=3, le=30)
    columns: int = Field(default=2, ge=1, le=6)
    rows: int = Field(default=2, ge=1, le=7)
    flip: Literal["long", "short"] = "long"
    front_art: Artwork | None = None
    back_art: Artwork | None = None
    cards: list[Card] = Field(min_length=1, max_length=400)


class Board(Model):
    id: ID
    title: str = Field(min_length=1, max_length=100)
    image: Artwork
    columns: int = Field(ge=1, le=200)
    rows: int = Field(ge=1, le=200)
    square_mm: float = Field(default=25.4, ge=5, le=50)
    units: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=20, max_length=4000)
    overlay: bool = True


class Plan(Model):
    format: Literal["kernfinch.table-kit/1"]
    paper: Literal["a4", "letter"] = "a4"
    margin_mm: float = Field(default=14, ge=12, le=35)
    deck: Deck | None = None
    maps: list[Board] = Field(default_factory=list, max_length=40)


def load(folder, item):
    path = folder / item.file
    require(
        path.name == item.file
        and "\\" not in item.file
        and not path.is_symlink()
        and path.is_file(),
        "image",
        "Use a local image file",
    )
    raw = path.read_bytes()
    require(digest(raw) == item.sha256, "stale", "The sheet image changed", file=item.file)
    left, t, r, b = item.crop
    require(left < r and t < b, "crop", "Empty crop")
    whole(BytesIO(raw), name=item.file)
    with open_picture(BytesIO(raw), ("JPEG", "PNG"), item.file) as im:
        require(im.width * im.height <= 80000000, "image", "Use art up to 80 megapixels")
        shown = in_srgb(upright(im))
        size = (shown.width * (r - left), shown.height * (b - t))
        # The file itself goes into the PDF unless it has to be turned or its colours changed.
        source = BytesIO(raw) if shown is im else shown.copy()
    return ImageReader(source), size, item.crop


def draw_image(c, asset, x, y, w, h):
    image, _, (left, t, r, b) = asset
    c.saveState()
    path = c.beginPath()
    path.rect(x, y, w, h)
    c.clipPath(path, stroke=0)
    iw, ih = w / (r - left), h / (b - t)
    c.drawImage(image, x - left * iw, y - (1 - b) * ih, iw, ih, mask="auto")
    c.restoreState()


def card_font():
    """The text face for sheets and cards, ready for use."""
    pdfmetrics.registerFont(TTFont("KFSpectral", bundled("Spectral-Regular.ttf")))
    return "KFSpectral"


def measure(text, pt):
    face = pdfmetrics.getFont("KFSpectral").face
    require(
        all(face.charToGlyph.get(ord(ch)) for ch in text), "glyph", "Unsupported sheet character"
    )
    return pdfmetrics.stringWidth(text, "KFSpectral", pt)


def fit(text, w, h):
    for size in (12, 11.5, 11, 10.5, 10, 9.5, 9):
        lines = []
        for para in text.splitlines():
            line = ""
            for word in para.split():
                trial = (line + " " + word).strip()
                if line and measure(trial, size) > w:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
        if lines and len(lines) * size * 1.28 <= h and all(measure(v, size) <= w for v in lines):
            return lines, size
    require(False, "overset", "Card copy is too long for the safe area")


def targets(c, x, y, w, h):
    c.saveState()
    c.setLineWidth(0.32)
    c.setStrokeColorRGB(0.15, 0.25, 0.24)
    for u, dx in [(x, -1), (x + w, 1)]:
        for v, dy in [(y, -1), (y + h, 1)]:
            c.line(u + dx * 2, v, u + dx * 6, v)
            c.line(u, v + dy * 2, u, v + dy * 6)
    c.restoreState()


def page(c, W, H, title):
    c.setFillColorRGB(0.085, 0.21, 0.23)
    c.setFont("KFSpectral", 9)
    require(measure(title, 9) < W - 48, "title", "Shorten the sheet title")
    c.drawCentredString(W / 2, H - 21, title)
    c.setLineWidth(0.45)
    a = W / 2 - 25 * MM
    c.line(a, 17, a + 50 * MM, 17)
    for x in (a, a + 50 * MM):
        c.line(x, 14, x, 20)
    c.drawRightString(a - 7, 14, "50 mm")
    c.drawString(a + 50 * MM + 7, 14, "100%")
    c.showPage()


def cards(folder, out, d, W, H, margin):
    w, h, pad = d.width_mm * MM, d.height_mm * MM, d.inset_mm * MM
    n = d.columns * d.rows
    step = 5 * MM
    x0 = (W - d.columns * w - (d.columns - 1) * step) / 2
    y0 = (H - d.rows * h - (d.rows - 1) * step) / 2
    require(2 * pad < min(w, h), "size", "The inset leaves no room on a card")
    require(
        min(x0, y0) >= margin - 0.01,
        "size",
        f"{d.columns} columns and {d.rows} rows of these cards need "
        f"{(W - 2 * x0) / MM:.0f} by {(H - 2 * y0) / MM:.0f} mm. The sheet has "
        f"{(W - 2 * margin) / MM:.0f} by {(H - 2 * margin) / MM:.0f} mm inside its margins",
        columns=d.columns,
        rows=d.rows,
    )
    require(len({a.id for a in d.cards}) == len(d.cards), "duplicate", "Each card needs its own ID")
    assets = [load(folder, a) if a else None for a in (d.front_art, d.back_art)]
    c = Canvas(str(out / "Cards.pdf"), pagesize=(W, H), invariant=1)
    c.setTitle("Duplex card proof")
    positions = []
    for start in range(0, len(d.cards), n):
        for side in range(2):
            label = ("Front", "Back")[side]
            for j, card in enumerate(d.cards[start : start + n]):
                require(card.front.strip(), "copy", "A card needs front text")
                row, col = divmod(j, d.columns)
                if side and d.flip == "long":
                    col = d.columns - 1 - col
                if side and d.flip == "short":
                    row = d.rows - 1 - row
                x, y = x0 + col * (w + step), H - y0 - h - row * (h + step)
                art = assets[side]
                if art:
                    draw_image(c, art, x, y, w, h)
                else:
                    c.setFillColorRGB(0.985, 0.969, 0.921)
                    c.rect(x, y, w, h, fill=1, stroke=0)
                    c.setStrokeColorRGB(0.53, 0.37, 0.14)
                    c.rect(x + 5, y + 5, w - 10, h - 10)
                txt = card.back if side else card.front
                pt = None
                if txt:
                    lines, pt = fit(txt, w - 2 * pad, h - 2 * pad)
                    c.setFont("KFSpectral", pt)
                    c.setFillColorRGB(0.055, 0.16, 0.19)
                    baseline = y + h / 2 + (len(lines) - 1) * pt * 0.64 - pt * 0.31
                    for i, line in enumerate(lines):
                        c.drawCentredString(x + w / 2, baseline - i * pt * 1.28, line)
                targets(c, x, y, w, h)
                positions.append(
                    dict(
                        id=card.id,
                        side=label,
                        page=c.getPageNumber(),
                        rect_pt=[x, y, w, h],
                        type_pt=pt,
                        ppi=round(min(art[1][0] * 72 / w, art[1][1] * 72 / h), 1) if art else None,
                    )
                )
            page(c, W, H, f"Sheet {start // n + 1}   /   {label}   /   Flip on the {d.flip} edge")
    c.save()
    return positions


def board(folder, c, m, W, H, margin):
    art = load(folder, m.image)
    px, py = art[1]
    require(
        abs(px * m.rows / (py * m.columns) - 1) < 0.001,
        "grid",
        "Grid aspect ratio conflicts with the cropped image",
        map=m.id,
    )
    cell = m.square_mm * MM
    nx, ny = int((W - 2 * margin) / cell), int((H - 2 * margin) / cell)
    require(
        nx and ny and ceil(m.columns / nx) * ceil(m.rows / ny) <= 100,
        "grid",
        "Reduce sheet count or cell size",
    )
    if ceil(m.columns / ny) * ceil(m.rows / nx) < ceil(m.columns / nx) * ceil(m.rows / ny):
        W, H, nx, ny = H, W, ny, nx
    c.setPageSize((W, H))
    nx = ceil(m.columns / ceil(m.columns / nx))
    ny = ceil(m.rows / ceil(m.rows / ny))
    tiles = []
    for top in range(0, m.rows, ny):
        for left in range(0, m.columns, nx):
            right, bottom = min(m.columns, left + nx), min(m.rows, top + ny)
            x, y = margin, H - margin - (bottom - top) * cell
            w, h = (right - left) * cell, (bottom - top) * cell
            c.saveState()
            clip = c.beginPath()
            clip.rect(x, y, w, h)
            c.clipPath(clip, stroke=0)
            draw_image(
                c,
                art,
                x - left * cell,
                y - (m.rows - bottom) * cell,
                cell * m.columns,
                cell * m.rows,
            )
            if m.overlay:
                c.setStrokeColorRGB(0.09, 0.17, 0.22, alpha=0.5)
                c.setLineWidth(0.5)
                for i in range(right - left + 1):
                    c.line(x + i * cell, y, x + i * cell, y + h)
                for i in range(bottom - top + 1):
                    c.line(x, y + i * cell, x + w, y + i * cell)
            c.restoreState()
            targets(c, x, y, w, h)
            tiles.append(
                dict(page=c.getPageNumber(), cells=[left, top, right, bottom], rect_pt=[x, y, w, h])
            )
            page(
                c,
                W,
                H,
                f"{m.title}   /   Columns {left + 1}–{right}   /   Rows {top + 1}–{bottom}   /   {m.units} per square",
            )
    return dict(
        id=m.id,
        tiles=tiles,
        grid=[m.columns, m.rows],
        paper_pt=[W, H],
        square_mm=m.square_mm,
        ppi=round(min(px / m.columns, py / m.rows) * 25.4 / m.square_mm, 1),
        description=m.description,
    )


def impose(plan, assets, out):
    data = Plan.model_validate(plan)
    require(data.deck or data.maps, "empty", "Supply cards or a map")
    require(len({m.id for m in data.maps}) == len(data.maps), "duplicate", "Choose unique map IDs")
    W, H = (210 * MM, 297 * MM) if data.paper == "a4" else (612, 792)
    margin = data.margin_mm * MM
    folder = Path(assets).resolve()
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new sheet directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "proof"
        dest.mkdir()
        card_font()
        record = dict(
            paper_pt=[W, H],
            cards=[],
            maps=[],
            files={},
            physical="Awaiting measurement and duplex alignment check",
        )
        html = [
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Table kit</title><style>body{max-width:40em;margin:auto;padding:4%;color:#143831;background:#fffdf6;font:19px/1.6 Georgia}article{border-top:1px solid #a5633e}a{color:#00615c}</style><main><h1>Table kit</h1>'
        ]
        if data.deck:
            d = data.deck
            record["cards"] = cards(folder, dest, d, W, H, margin)
            html.append(
                f'<h2>Cards</h2><a href="Cards.pdf">Print double sided at 100%, flip on the {d.flip} edge</a>'
            )
            for item in d.cards:
                html.append(f"<article><h3>{escape(item.id)}</h3><p>{escape(item.front)}</p>")
                if item.back:
                    html.append(f"<p>Back · {escape(item.back)}</p>")
                html.append("</article>")
        if data.maps:
            c = Canvas(str(dest / "Maps.pdf"), pagesize=(W, H), invariant=1)
            c.setTitle("Tiled maps")
            html.append('<h2>Maps</h2><a href="Maps.pdf">Print single sided at 100%</a>')
            for m in data.maps:
                require(
                    m.title.strip() and m.units.strip() and len(m.description.strip()) >= 20,
                    "description",
                    "Describe this map and its scale",
                )
                info = board(folder, c, m, W, H, margin)
                record["maps"].append(info)
                html.append(
                    f"<article><h3>{escape(m.title)}</h3><p>{m.columns} columns by {m.rows} rows. Each square represents {escape(m.units)} and measures {m.square_mm:g} mm on paper.</p><p>{escape(m.description)}</p><ol>"
                )
                for t in info["tiles"]:
                    a, b, u, v = t["cells"]
                    html.append(
                        f'<li><a href="Maps.pdf#page={t["page"]}">Columns {a + 1} through {u}, rows {b + 1} through {v}</a></li>'
                    )
                html.append("</ol></article>")
            c.save()
        for file in sorted(dest.glob("*.pdf")):
            pages = PdfReader(file).pages
            sizes = (
                [(W, H)] * (2 * ceil(len(data.deck.cards) / (data.deck.columns * data.deck.rows)))
                if file.name == "Cards.pdf"
                else [m["paper_pt"] for m in record["maps"] for t in m["tiles"]]
            )
            require(
                len(pages) == len(sizes)
                and all(
                    abs(float(p.mediabox.width) - w) < 0.01
                    and abs(float(p.mediabox.height) - h) < 0.01
                    for p, (w, h) in zip(pages, sizes, strict=True)
                ),
                "geometry",
                "Check sheet size",
            )
            record["files"][file.name] = dict(sha256=digest(file.read_bytes()), pages=len(pages))
        (dest / "Read.html").write_text(
            "".join(html) + "</main></html>", encoding="utf-8", newline="\n"
        )
        save(dest / "plan.json", data.model_dump())
        save(dest / "sheets.json", record)
        dest.rename(out)
        return record
