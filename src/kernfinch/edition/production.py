"""Bind four proof formats to the same typeset book. All factory dimensions are in mm."""

from io import BytesIO
from math import cos, sin
from typing import Literal

from PIL import Image
from pydantic import Field
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from ..model import Model, digest, require
from ..pictures import in_srgb, open_picture
from .brandbook import write
from .brands import decode_logo
from .color import with_clear_areas
from .drawings import FORMS, choose, draw
from .reading import join
from .sheetlooks import palette
from .spreadedit import Slot

# The drawing for the title, or one by name. The planet of the drawings is much like the rings.
MOTIFS = ("plate", "orbit", "type", "drawing", *(name for name in FORMS if name != "orbit"))


class Binding(Model):
    treatment: Literal["classic", "arch", "atlas", "panorama", "poster", "celestial", "rosette"] = (
        "classic"
    )
    title_scale: float = Field(1, ge=0.55, le=1.5)
    uppercase: bool = False
    kicker: str = Field("", max_length=72, pattern=r"^[^\x00-\x1f]*$")
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)
    petals: int = Field(14, ge=6, le=36)
    profiles: list[Literal["bookvault", "kdp", "ingram"]] = Field(
        default_factory=list, max_length=3
    )
    artwork: Slot | None = None
    motif: Literal[MOTIFS] = "plate"
    spine_mm: float | None = Field(None, gt=0, le=100)
    case_spine_mm: float | None = Field(None, gt=0, le=110)
    caliper_mm: float = Field(0.1, ge=0.04, le=0.3)
    hinge_mm: float = Field(7, ge=0, le=22)
    overhang_mm: float = Field(3, ge=0, le=10)
    turn_in_mm: float = Field(17, ge=8, le=40)
    flap_mm: float = Field(80, ge=35, le=125)
    bleed_mm: float = Field(3, ge=0, le=10)
    blurb: str = Field("", max_length=600, pattern=r"^[^\x00-\x1f]*$")

    def dimensions(self, kind, trim, count):
        require(
            kind in ("digital", "paperback", "hardcover", "collector"),
            "binding",
            "Choose an edition",
        )
        digital = kind == "digital"
        case = kind in ("hardcover", "collector")
        board = self.overhang_mm if case else 0
        w, h = trim[0] + board, trim[1] + board * 2
        flap = self.flap_mm if kind == "collector" else 0
        require(flap < w - 10, "flap", "Reduce the jacket flap width")
        hinge = self.hinge_mm if case else 0
        entered = self.case_spine_mm if case else self.spine_mm
        spine = (
            0 if digital else entered or round(count * self.caliper_mm / 2 + (4 if case else 0), 3)
        )
        edge = 0 if digital else self.turn_in_mm if kind == "hardcover" else self.bleed_mm
        x = 0 if digital else edge + flap + w + 2 * hinge + spine
        return dict(
            width=x + w + edge + flap,
            height=h + 2 * edge,
            front_x=x,
            panel_w=w,
            panel_h=h,
            edge=edge,
            spine=spine,
            hinge=hinge,
            flap=flap,
            estimated=not digital and entered is None,
        )


def text(c, copy, face, width, height, maxsize, center, cy, color):
    if not copy:
        return
    for size in range(int(maxsize), 6, -1):
        lines = []
        for word in copy.split():
            if lines and c.stringWidth(lines[-1] + " " + word, face, size) <= width:
                lines[-1] += " " + word
            else:
                lines.append(word)
        if len(lines) > 1 and len(lines[-1].split()) == 1 and len(lines[-2].split()) > 1:
            rest, last = lines[-2].rsplit(" ", 1)
            if c.stringWidth(last + " " + lines[-1], face, size) <= width:
                lines[-2:] = [rest, last + " " + lines[-1]]
        if len(lines) * size * 1.15 <= height and all(
            c.stringWidth(x, face, size) <= width for x in lines
        ):
            c.setFont(face, size)
            c.setFillColor(HexColor(color))
            for j, line in enumerate(lines):
                c.drawCentredString(
                    center, cy + ((len(lines) - 1) / 2 - j) * 1.15 * size - size * 0.32, line
                )
            return
    require(False, "cover", "Shorten the cover copy to fit the panel")


def orbits(c, x, y, radius, color):
    c.saveState()
    c.setStrokeColor(HexColor(color))
    c.setFillColor(HexColor(color))
    c.translate(x, y)
    c.setLineWidth(0.7)
    for n in range(1, 8):
        r = radius * n / 7
        c.circle(0, 0, r)
        a = n * 2.4
        c.circle(cos(a) * r, sin(a) * r, 2 + n % 4, fill=1)
    c.circle(0, 0, radius * 0.07, fill=1)
    c.restoreState()


def emblem(c, e, motif, x, y, radius, mood):
    """A drawing in a round window, on the paper by day or on the heading color by night."""
    brand, title = e.s.recipe.brand, e.s.meta["title"]
    shades = palette(brand.ground, brand.style)[mood]
    name = choose(title) if motif == "drawing" else motif
    panel = (x - radius, -y - radius, 2 * radius, 2 * radius)  # Down the page, as it is drawn.
    c.saveState()
    for item in draw(name, title, panel, mood != "night", "round", "back"):
        path = c.beginPath()
        for i, (u, v) in enumerate(item["points"]):
            place = item["x"] + u * item["w"], -item["y"] - v * item["h"]
            (path.lineTo if i else path.moveTo)(*place)
        path.close()
        c.setFillColor(HexColor(shades[item["fill"]]))
        c.drawPath(path, stroke=0, fill=1)
    c.setStrokeColor(HexColor(shades["back"]))
    c.setLineWidth(0.7)
    for ring in (4, 7):
        c.circle(x, y, radius + ring)
    c.restoreState()


def display_panel(c, e, kind, settings, image, w, h, edge, fore, dark, light):
    """Clip the plate at its focal point, then set live type in independent bands."""
    brand = e.s.recipe.brand
    style = brand.style
    display = e.t.names.get("display", e.t.names["b"])
    bold = e.t.names["b"]
    body = e.t.names["r"]
    title = e.s.meta["title"]
    author = e.s.meta.get("author", "")
    byline = author if author.casefold() != brand.imprint.casefold() else ""
    treatment = settings.treatment
    sky = treatment == "celestial"
    arch = treatment == "arch"
    picture = treatment in ("atlas", "panorama", "arch", "poster")
    poster = treatment == "poster"
    if picture:
        require(image is not None, "cover", "Choose cover artwork for this treatment")
    metallic = "#DDBD80"
    if arch:
        dark, light = style.paper, style.headings
        c.setFillColor(HexColor(dark))
        c.rect(0, -edge, w + fore, h + 2 * edge, fill=1, stroke=0)
        metallic = style.rule
    elif sky or poster:
        dark = style.ink if sky else style.headings
        c.setFillColor(HexColor(dark))
        c.rect(0, -edge, w + fore, h + 2 * edge, fill=1, stroke=0)
        metallic = "#82D9D1" if sky else "#FF7854"
    c.setLineWidth(0.8)
    c.setStrokeColor(HexColor(metallic))
    c.setFillColor(HexColor(metallic))
    ppi = None
    if picture:
        iw, ih = image.getSize()
        # Preserve a full bleed on the fore-edge and the top of the poster. A jacket has a
        # flap beside the front: the picture ends at that fold.
        if treatment == "atlas":
            ratio = min(w * 0.841 / iw, h * 0.433 / ih, 72 / 300)
            dw, dh = iw * ratio, ih * ratio
            left, bottom = (w - dw) / 2, h * 0.38 - dh / 2
        elif arch:
            dw, dh = 0.68 * w, 0.425 * h
            f = min(1, iw * 0.24 / dw, ih * 0.24 / dh)
            dw *= f
            dh *= f
            left, bottom = (w - dw) / 2, h * 0.38 - dh / 2
        elif poster:
            left, bottom, dw, dh = 0, h * 0.435, w + fore, h * 0.565 + edge
        else:
            left, bottom, dw, dh = 0, h * 0.139, w + fore, h * 0.48
        scale = max(dw / iw, dh / ih)
        ppi = round(72 / scale, 1)
        c.saveState()
        path = c.beginPath()
        if arch:
            r = min(dw / 2, dh * 0.54)
            path.moveTo(left, bottom)
            path.lineTo(left, bottom + dh - r)
            path.curveTo(
                left,
                bottom + dh + r * 0.333,
                left + dw,
                bottom + dh + r * 0.333,
                left + dw,
                bottom + dh - r,
            )
            path.lineTo(left + dw, bottom)
            path.close()
        else:
            path.rect(left, bottom, dw, dh)
        c.clipPath(path, stroke=0, fill=0)
        c.drawImage(
            image,
            left - (iw * scale - dw) * settings.focus_x,
            bottom - (ih * scale - dh) * (1 - settings.focus_y),
            iw * scale,
            ih * scale,
            mask="auto",
        )
        c.restoreState()
        c.setLineWidth(2 if arch else 1.3)
        if treatment == "atlas":
            for offset in (5, 9):
                c.rect(left - offset, bottom - offset, dw + 2 * offset, dh + 2 * offset)
        elif arch:
            c.drawPath(path, fill=0, stroke=1)
            for xx in (0.11 * w, 0.89 * w):
                for j in range(7):
                    c.circle(xx, h * (0.24 + 0.042 * j), 1.5 if j != 3 else 4, fill=1, stroke=0)
        else:
            c.line(0, bottom, w + fore, bottom)
            if not poster:
                c.line(0, bottom + dh, w + fore, bottom + dh)
    elif sky:
        c.saveState()
        c.translate(w * 0.5, h * 0.357)
        c.setLineWidth(0.55)
        for i in range(74):
            a = i * 2.39996
            r = h * (0.012 + 0.215 * ((i * 29) % 73 / 73) ** 0.5)
            c.circle(r * cos(a), r * sin(a), 0.5 + (i % 11 == 0), stroke=0, fill=1)
        c.rotate(24)
        for i in range(5):
            r = w * (0.13 + i * 0.052)
            c.ellipse(-r, -r * 0.42, r, r * 0.42)
            a = i * 2.1
            c.circle(r * cos(a), r * 0.42 * sin(a), 3 + i, fill=1, stroke=0)
        c.setFillColor(HexColor(dark))
        c.circle(0, 0, 0.115 * w, fill=1, stroke=1)
        for i in range(-13, 14):
            y = w * 0.008 * i
            x = ((w * 0.115) ** 2 - y * y) ** 0.5
            c.line(-x, y, x, y)
        c.restoreState()
    else:
        c.saveState()
        c.translate(w / 2, h * 0.36)
        n = settings.petals
        for j in range(n):
            c.rotate(360 / n)
            c.bezier(0, 0, -w * 0.17, h * 0.085, 0, h * 0.119, 0, h * 0.20)
            c.bezier(0, 0, w * 0.17, h * 0.085, 0, h * 0.119, 0, h * 0.20)
            c.circle(0, h * 0.207, 1.6, fill=1, stroke=0)
        c.setFillColor(HexColor(dark))
        c.circle(0, 0, w * 0.095, fill=1)
        text(c, title[:1], display, w * 0.15, h * 0.11, h * 0.082, 0, 0, metallic)
        c.restoreState()
    if not poster:
        c.line(0.085 * w, 0.882 * h, 0.915 * w, 0.882 * h)
        if not picture:
            c.line(0.085 * w, 0.119 * h, 0.915 * w, 0.119 * h)
    if kind in ("hardcover", "collector"):
        c.setLineWidth(1)
        c.rect(0.048 * w, 0.036 * h, 0.904 * w, 0.928 * h)
    text(
        c,
        settings.kicker or brand.imprint.upper(),
        bold,
        w * 0.82,
        h * 0.05,
        13,
        w * 0.5,
        h * (0.385 if poster else 0.922),
        metallic,
    )
    text(
        c,
        title.upper() if settings.uppercase else title,
        bold if poster or sky else display,
        w * 0.857,
        h * 0.218,
        w * 0.137 * settings.title_scale,
        w * 0.5,
        h * (0.247 if poster else 0.752),
        light,
    )
    text(
        c,
        byline
        or {
            "digital": "Digital edition",
            "hardcover": "Hardcover",
            "paperback": "Paperback",
            "collector": "Collector’s edition",
        }[kind],
        body,
        w * 0.81,
        h * 0.062,
        18,
        w * 0.5,
        h * 0.079,
        light,
    )
    return ppi


def illustrated(c, e, art, d, settings, display, bold, body, framed):
    """Bleed through the outer edge or turn-in and protect live type from the folds."""
    w, h, edge, hinge, flap = (
        d[key] * mm for key in ("panel_w", "panel_h", "edge", "hinge", "flap")
    )
    outer = edge if not flap else 0
    iw, ih = art.getSize()
    width = w + outer + hinge
    height = h + 2 * edge
    if framed:
        scale = min(w * 0.74 / iw, h * 0.448 / ih, 72 / 300)
        dx, dy = iw * scale, ih * scale
        left, bottom = (w - dx) / 2, h * 0.398 - dy / 2
        c.saveState()
        c.setStrokeColor(HexColor("#ECD5AC"))
        c.setLineWidth(0.65)
        c.rect(left - 5, bottom - 5, dx + 10, dy + 10, fill=0)
        c.rect(w * 0.049, h * 0.042, w * 0.902, h * 0.916, fill=0)
        c.drawImage(art, left, bottom, dx, dy, mask="auto")
        c.restoreState()
    else:
        scale = max(width / iw, height / ih)
        dx, dy = iw * scale, ih * scale
        c.saveState()
        path = c.beginPath()
        path.rect(-hinge, -edge, width, height)
        c.clipPath(path, stroke=0)
        c.drawImage(
            art,
            -hinge + (width - dx) * settings.focus_x,
            -edge + (height - dy) * (1 - settings.focus_y),
            dx,
            dy,
            mask="auto",
        )
        c.restoreState()
        # Draw over a graduated dark field. Leave the central illustration unobstructed.
        # A single continuous alpha mask avoids stitching between adjacent paths.
        shade = Image.new("RGBA", (1, 1024))
        for j in range(1024):
            y = j * height / 1023
            fade = max(0, 1 - y / (h * 0.45 + edge), 1 - (height - y) / (h * 0.23 + edge))
            shade.putpixel((0, j), (9, 13, 20, round(230 * fade**0.85)))
        c.drawImage(ImageReader(shade), -hinge, -edge, width, height, mask="auto")
    brand = e.s.recipe.brand
    title = e.s.meta["title"]
    author = e.s.meta.get("author", "")
    if author.casefold() == brand.imprint.casefold():
        author = ""
    ink = "#FFF7E4"
    text(
        c,
        settings.kicker or brand.imprint.upper(),
        bold,
        w * 0.77,
        h * 0.046,
        11,
        w * 0.5,
        h * 0.917,
        ink,
    )
    c.setLineWidth(0.8)
    c.setStrokeColor(HexColor(ink))
    c.line(w * 0.44, h * 0.876, w * 0.56, h * 0.876)
    text(
        c,
        title.upper() if settings.uppercase else title,
        display,
        w * 0.84,
        h * 0.21,
        min(64, w * 0.119) * settings.title_scale,
        w * 0.5,
        h * 0.756,
        ink,
    )
    text(c, author, body, w * 0.8, h * 0.065, 18, w * 0.5, h * 0.09, ink)
    return round(72 / scale, 1)


def cover(e, kind, d, settings, image, *, illustration=None, framed=False):
    brand = e.s.recipe.brand
    style = brand.style
    title = e.s.meta["title"]
    author = e.s.meta.get("author", "")
    display = e.t.names.get("display", e.t.names["b"])
    body = e.t.names["r"]
    bold = e.t.names["b"]
    W, H, x, w, h, y, spine, hinge, flap = (
        mm * d[k]
        for k in (
            "width",
            "height",
            "front_x",
            "panel_w",
            "panel_h",
            "edge",
            "spine",
            "hinge",
            "flap",
        )
    )
    digital = kind == "digital"
    dark = style.headings if kind != "hardcover" else style.ink
    light = style.paper
    out = BytesIO()
    c = Canvas(
        out,
        pagesize=(W, H),
        invariant=1,
        initialFontName=body,
        trimBox=(y, y, W - y, H - y),
        bleedBox=(0, 0, W, H),
    )
    c.setTitle(title + " / " + kind)
    c.setAuthor(author)
    c.setFillColor(HexColor(dark))
    c.rect(0, 0, W, H, stroke=0, fill=1)
    if not digital:
        back = y + flap
        if flap:
            for left in (0, W - flap - y):
                c.setFillColor(HexColor(light))
                c.rect(left, 0, flap + y, H, stroke=0, fill=1)
                place = left + (flap + y) / 2, H * 0.62, flap * 0.28
                if settings.motif in MOTIFS[3:]:
                    emblem(c, e, settings.motif, *place, "night")
                else:
                    orbits(c, *place, dark)
                text(
                    c,
                    brand.imprint,
                    bold,
                    flap * 0.82,
                    h * 0.15,
                    13,
                    left + (flap + y) / 2,
                    H * 0.32,
                    dark,
                )
        c.setFillColor(HexColor(style.accent))
        c.rect(back + w + hinge, 0, spine, H, stroke=0, fill=1)
        if spine >= 6.35 * mm and not d["estimated"] and d.get("allow_spine", True):
            c.saveState()
            c.translate(back + w + hinge + spine / 2, H / 2)
            c.rotate(-90)
            text(c, title, display, h * 0.78, spine * 0.7, min(18, spine * 0.5), 0, 0, light)
            c.restoreState()
        mid = back + w / 2
        text(c, title, display, w * 0.77, h * 0.19, 27, mid, y + h * 0.75, light)
        text(c, settings.blurb, body, w * 0.7, h * 0.34, 13, mid, y + h * 0.47, light)
        if brand.logo:
            logo = ImageReader(BytesIO(decode_logo(brand.logo.png)))
            c.setFillColor(HexColor(brand.ground))
            c.rect(mid - w * 0.23, y + h * 0.13, w * 0.46, h * 0.1, stroke=0, fill=1)
            c.drawImage(
                logo,
                mid - w * 0.20,
                y + h * 0.145,
                w * 0.40,
                h * 0.07,
                mask="auto",
                preserveAspectRatio=True,
            )
        else:
            text(c, brand.imprint, bold, w * 0.75, h * 0.1, 14, mid, y + h * 0.18, light)
        c.setLineWidth(0.8)
        c.setStrokeColor(HexColor(light))
        c.line(mid - w * 0.08, y + h * 0.64, mid + w * 0.08, y + h * 0.64)
    c.translate(x, y)
    if illustration is not None:
        ppi = illustrated(c, e, illustration, d, settings, display, bold, body, framed)
    elif settings.treatment != "classic":
        fore = 0 if flap else y
        ppi = display_panel(c, e, kind, settings, image, w, h, y, fore, dark, light)
    else:
        c.setLineWidth(0.7)
        c.setStrokeColor(HexColor(light))
        c.rect(w * 0.045, h * 0.035, w * 0.91, h * 0.93)
        if kind in ("collector", "hardcover"):
            c.rect(w * 0.055, h * 0.042, w * 0.89, h * 0.916)
        text(c, brand.imprint.upper(), bold, w * 0.76, h * 0.05, 11, w / 2, h * 0.90, light)
        text(c, title, display, w * 0.81, h * 0.255, min(59, w * 0.115), w / 2, h * 0.73, light)
        ppi = None
        if image and kind != "hardcover" and settings.motif == "plate":
            iw, ih = image.getSize()
            scale = min(0.797 * w / iw, 0.392 * h / ih, 72 / 300)
            ppi = round(72 / scale, 1)
            dx, dy = iw * scale, ih * scale
            left = (w - dx) / 2
            bottom = h * 0.369 - dy / 2
            c.rect(left - 4, bottom - 4, dx + 8, dy + 8)
            c.drawImage(image, left, bottom, dx, dy, mask="auto")
        elif settings.motif == "type" or kind == "hardcover":
            c.saveState()
            c.translate(w * 0.5, h * 0.37)
            for n in range(18):
                c.rotate(5)
                c.rect(-h * 0.115, -h * 0.115, h * 0.23, h * 0.23)
            c.restoreState()
            text(c, title[:1], display, w * 0.25, h * 0.17, h * 0.12, w * 0.5, h * 0.37, light)
        elif settings.motif in MOTIFS[3:]:
            emblem(c, e, settings.motif, w * 0.5, h * 0.37, min(h * 0.182, w * 0.36), "day")
        else:
            orbits(c, w * 0.5, h * 0.37, h * 0.182, light)
        text(
            c,
            author
            if author.casefold() != brand.imprint.casefold()
            else {
                "digital": "DIGITAL EDITION",
                "collector": "COLLECTOR’S EDITION",
                "paperback": "PAPERBACK",
                "hardcover": "HARDCOVER",
            }[kind],
            body,
            w * 0.77,
            h * 0.072,
            17,
            w / 2,
            h * 0.105,
            light,
        )
    c.showPage()
    c.save()
    data = out.getvalue()
    page = PdfReader(BytesIO(data)).pages[0]
    require(
        all(
            abs(a - b) < 0.02
            for a, b in [(float(page.mediabox.width), W), (float(page.mediabox.height), H)]
        ),
        "cover",
        "Panel size changed",
    )
    return data, ppi


def load_cover(e, binding):
    art = binding.artwork
    source = None
    if art and (
        binding.treatment in ("arch", "atlas", "panorama", "poster")
        or (binding.treatment == "classic" and binding.motif == "plate")
    ):
        # A cover links to a library file, independent of interior slot overrides.
        from .source import Source

        raw = Source(e.s.root).asset(art).read_bytes()
        with open_picture(BytesIO(raw), name=f"{art} (cover art)") as im:
            require(im.width * im.height <= 80_000_000, "art", "Choose smaller cover artwork")
            bounds = (
                (round(e.W * 6), round(e.H * 6))
                if binding.treatment != "classic"
                else (round(e.W * 4), round(e.H * 2))
            )
            im = in_srgb(with_clear_areas(im))
            im.info.pop("icc_profile", None)
            im.thumbnail(bounds, Image.Resampling.LANCZOS)
            encoded = BytesIO()
            if "A" in im.getbands() and im.getchannel("A").getextrema()[0] < 255:
                im.save(encoded, format="PNG")
            else:
                im.convert("RGB").save(encoded, format="JPEG", quality=96, subsampling=0)
        source = ImageReader(encoded)
    return source, digest(raw) if source else None


def editions(e, r, interior, out, binding):
    """A single shared print interior, plus reader PDF and distinct print components."""
    require(e.s.recipe.brand, "brand", "Select an imprint")
    require(digest(interior) == r["pdf_sha256"], "stale", "Interior has changed")
    out.mkdir()
    source, art_hash = load_cover(e, binding)
    result = dict(
        status="Proof only",
        settings=binding.model_dump(),
        revision=r["revision"],
        units="mm",
        art_sha256=art_hash,
        editions={},
    )
    for kind in ("digital", "paperback", "hardcover", "collector"):
        dimensions = binding.dimensions(kind, e.d.trim_mm, len(e.pages))
        front, ppi = cover(e, kind, dimensions, binding, source)
        item = dict(geometry=dimensions, ppi=ppi, notes=[])
        if ppi and ppi < 300:
            item["notes"].append("Replace the cover art or reduce its size for 300 ppi.")
        if kind == "digital":
            (out / "front.pdf").write_bytes(front)
            data, item["verification"] = join(
                interior, front, [p.number for p in e.pages if p.kind == "turned"]
            )
        else:
            data = front
            item["interior"] = "../interior.pdf"
            item["notes"].append(
                "Confirm binding, page minimum, stock, barcode, bleed and printer profile before release."
            )
            if dimensions["estimated"]:
                item["notes"].append("Replace the estimated spine with the printer’s dimensions.")
        item.update(file=kind + ".pdf", sha256=digest(data))
        (out / item["file"]).write_bytes(data)
        result["editions"][kind] = item
    if binding.profiles:
        from .printers import proofs

        result["printers"] = proofs(e, r, interior, out, binding, source)
    write(out / "production.json", result)
    return result
