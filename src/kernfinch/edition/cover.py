"""Single-sheet book wraps composed from copy, a painting and binding dimensions."""

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import Image
from pydantic import Field
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .. import __version__
from ..model import Model, digest, require
from ..output import LOCK
from ..pictures import open_picture
from .color import ink
from .pdfx import finish
from .printpdf import Raster
from .shapes import named
from .source import Design, Source
from .type import Type

MM = 72 / 25.4
# Printers commonly refuse spine type below a quarter inch; thinner spines stay blank.
SPINE_TEXT_MM = 6.35
IVORY = "#f4edda"
GOLD = "#ceb176"


class Binding(Model):
    spine_mm: float = Field(ge=1, le=60)
    turn_in_mm: float = Field(default=0, ge=0, le=30)
    hinge_mm: float = Field(default=0, ge=0, le=15)
    barcode: str
    isbn: str = Field(pattern=r"^97[89][0-9]{10}$")


class CoverSource(Source):
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.hashes = {}
        with named("system.json"):
            self.design = Design.model_validate(self.read("system.json"))
        self.meta = self.read("cover.json")
        self.editions = {}
        for key, settings in self.meta["editions"].items():
            require(
                key.isascii() and key.isalnum() and len(key) <= 40,
                "name",
                "Use a short alphanumeric binding ID",
            )
            with named("cover.json"):
                b = Binding.model_validate(settings)
            require(
                sum(int(n) * (1 if i % 2 == 0 else 3) for i, n in enumerate(b.isbn)) % 10 == 0,
                "isbn",
                "Invalid ISBN checksum",
                binding=key,
            )
            self.editions[key] = b
        require(0 < len(self.editions) <= 10, "editions", "Expected one to ten cover bindings")


class Wrap:
    def __init__(self, source, binding, path, profile=None):
        self.profile = profile
        self.s = source
        self.t = Type(source)
        self.spec = binding
        d = source.design
        self.w, self.h = [v * MM for v in d.trim_mm]
        self.bleed = d.bleed_mm * MM
        self.side = (
            binding.turn_in_mm + (binding.hinge_mm if binding.hinge_mm else d.bleed_mm)
        ) * MM
        self.top = (binding.turn_in_mm + d.bleed_mm) * MM
        self.spine = binding.spine_mm * MM
        self.W = 2 * (self.side + self.w) + self.spine
        self.H = 2 * self.top + self.h
        self.fold = (self.W + self.spine) / 2
        self.front_x = self.W / 2 + self.spine / 2 + binding.hinge_mm * MM
        self.back_x = self.W - self.front_x - self.w
        # The finished cover, from the outer edge of the back to that of the front. Beside a
        # hinge the sheet has only the turn-in outside it, without the bleed above and below.
        self.trim = [self.back_x, self.top, self.W - self.back_x, self.H - self.top]
        require(
            self.back_x >= self.bleed - 0.01,
            "cover_bleed",
            "A cover with a hinge needs a turn-in at least as wide as the bleed",
            turn_in_mm=binding.turn_in_mm,
            bleed_mm=d.bleed_mm,
        )
        self.c = Canvas(
            str(path),
            pagesize=(self.W, self.H),
            invariant=1,
            pageCompression=1,
            initialFontName=self.t.names["r"],
            lang=source.design.hyphen_language.replace("_", "-"),
        )
        self.c.setTitle(source.meta["front"]["title"])
        self.c.setAuthor(source.meta["front"]["author"])
        self.c.setCreator("Kernfinch " + __version__)
        self.text = []
        self.path = path
        self.layout = []

    def color(self, value):
        return ink(self.profile, value)

    def line(
        self,
        group,
        text,
        x,
        y,
        width,
        pt,
        lead,
        face="r",
        align="center",
        color=IVORY,
        track=0,
        single=False,
    ):
        block = self.t.text(text, width, pt, lead, face, align, color, track=track, hyphen=False)
        require(
            block.ops and (not single or len(block.ops) == 1),
            "cover_fit",
            "Text does not fit",
            group=group,
            text=text,
        )
        if group != "spine":
            require(
                x >= 0 and x + width <= self.W + 0.01 and y >= 0 and y + block.h <= self.H,
                "cover_fit",
                "Type outside canvas",
                group=group,
            )
        self.layout.append(
            dict(
                role=group,
                x=round(x, 2),
                top=round(y, 2),
                width=round(width, 2),
                height=round(block.h, 2),
                lines=len(block.ops),
            )
        )
        for _, u, v, size, spacing, tint, runs, _ in block.ops:
            self.c.setFillColor(self.color(tint))
            obj = self.c.beginText()
            obj.setCharSpace(spacing)
            for delta, style, word in runs:
                obj.setFont(self.t.names[style], size)
                obj.setTextOrigin(x + u + delta, -y - v)
                obj.textOut(self.t.metrics(style, word)[1])
                self.text.append(word)
            self.c.drawText(obj)
        return y + block.h

    def painting(self, folder):
        # Reflect only the outside margins of the case wrap. The face crop
        # stays independent of the width of the turn-ins and the spine.
        key = self.s.meta.get("art", "cover")
        w = self.w + self.bleed * 2
        h = self.h + self.bleed * 2
        x = self.front_x - self.bleed
        y = self.top - self.bleed
        with open_picture(self.s.asset(key)) as src:
            require(src.width * src.height < 36000000, "pixels", "Cover image too large")
            scale = max(w / src.width, h / src.height)
            ww, hh = scale * src.width, scale * src.height
        self.ppi = min(360, 72 / scale)
        image = ImageReader(Raster(self.s, folder, self.profile).get(key, None, ww, hh))
        for ix in (-1, 0, 1):
            for iy in (-1, 0, 1):
                left = max(self.fold, x + ix * w)
                right = min(self.W, x + (ix + 1) * w)
                top = max(0, y + iy * h)
                bottom = min(self.H, y + (iy + 1) * h)
                if left >= right - 0.001 or top >= bottom - 0.001:
                    continue
                self.c.saveState()
                rect = self.c.beginPath()
                rect.rect(left, -bottom, right - left, bottom - top)
                self.c.clipPath(rect, stroke=0, fill=0)
                self.c.translate(x + (ix + int(ix != 0)) * w, -y - (iy + int(iy != 0)) * h)
                # Older covers stretched the outside reflection by 4x. Mirror
                # at native scale in 1.0 so the turn-in keeps the face resolution.
                if ix == 1 and self.s.design.version not in ("1.0", "1.1"):
                    self.c.translate(3 * w, 0)
                    self.c.scale(4, 1)
                self.c.scale(-1 if ix else 1, -1 if iy else 1)
                self.c.drawImage(image, (w - ww) / 2, -(h + hh) / 2, ww, hh)
                self.c.restoreState()

    def face(self):
        f = self.s.meta["front"]
        w = self.w - 48
        x = self.front_x + 24
        y = self.top
        self.line(
            "series",
            f["series"].upper(),
            x,
            y + 28,
            w,
            7,
            12,
            "b",
            color=GOLD,
            track=2.15,
            single=True,
        )
        size = min(48, (w - 2) / self.t.width_of(f["title"], 1))
        require(size >= 30, "cover_fit", "Front title too long for a single line")
        self.line("title", f["title"], x, y + 40, w, size, 54, single=True)
        self.line("subtitle", f["subtitle"], x, y + 149, w, 14.8, 20, "i", single=True)
        self.line(
            "author",
            f["author"].upper(),
            x,
            y + self.h - 54,
            w,
            9.5,
            16,
            "b",
            track=3.5,
            single=True,
        )

    def rear(self):
        back = self.s.meta["back"]
        x = self.back_x + 61
        y = self.top + 69
        w = self.w - 122
        self.line(
            "series",
            back["series"].upper(),
            x,
            y,
            w,
            7,
            11,
            "b",
            color=GOLD,
            track=2.1,
            single=True,
        )
        y += 22
        for row in back["hook"].splitlines():
            y = self.line("hook", row, x, y, w, 17, 23, "i")
        y += 7
        self.line("ornament", self.s.design.ornament, x, y, w, 15, 18, "i", color=GOLD)
        self.c.setFillColor(self.color(GOLD))
        for u in (-80, 22):
            self.c.rect(x + w / 2 + u, -y - 11, 58, 0.55, stroke=0, fill=1)
        y += 29
        for text in back["blurb"]:
            y = self.line("blurb", text, x, y, w, 12, 15.8) + 8
        y = self.line(
            "list title",
            back["inside_label"].upper(),
            x,
            y + 4,
            w,
            7.7,
            14,
            "b",
            color=GOLD,
            track=2,
        )
        for row in back["inside"]:
            self.c.setFillColor(self.color(GOLD))
            self.c.circle(x + 31, -y - 7.6, 1.1, stroke=0, fill=1)
            y = self.line("list", row, x + 38, y, w - 51, 11.2, 16, align="left")
        y = self.line("note", back["content_note"], x, y + 12, w, 9.6, 14, "i")
        bottom = self.top + self.h
        require(y < bottom - 152 and w > 355, "cover_fit", "Back copy crowds credits or barcode")
        if self.s.meta.get("mark"):
            with open_picture(self.s.asset(self.s.meta["mark"])) as src:
                mark = src.convert("RGBA")
                if self.s.meta.get("reverse_ink"):
                    # Reverse dark ink on a transparent two-color mark at paint
                    # time. The second ink and source opacity are preserved.
                    dark = mark.convert("L").point([255 if i < 65 else 0 for i in range(256)])
                    stamp = Image.new("RGB", mark.size, IVORY)
                    stamp = Image.composite(stamp, mark.convert("RGB"), dark)
                    stamp.putalpha(mark.getchannel("A"))
                    mark = stamp
                factor = min(150 / mark.width, 43 / mark.height)
                self.c.drawImage(
                    self.profile.mark(
                        mark,
                        ((bottom - 79 - mark.height * factor) / self.H, (bottom - 79) / self.H),
                    )
                    if self.profile
                    else ImageReader(mark),
                    x,
                    -bottom + 79,
                    mark.width * factor,
                    mark.height * factor,
                    mask=None if self.profile and self.profile.legacy else "auto",
                )
        elif back.get("imprint"):
            self.line(
                "imprint",
                back["imprint"],
                x,
                bottom - 118,
                w - 158,
                15,
                19,
                align="left",
                single=True,
            )
        y = bottom - 72
        for name in ("credits", "tagline", "url"):
            y = self.line(
                name,
                back[name],
                x,
                y,
                w - 157,
                8.6,
                12.4,
                "i" if name == "tagline" else "r",
                align="left",
                single=True,
            )
        barcode = self.s.asset(self.spec.barcode)
        with open_picture(barcode) as pic:
            bw = 144
            bh = bw * pic.height / pic.width
            require(
                bh < 115 and pic.width >= 600,
                "barcode",
                "Check barcode aspect ratio and resolution",
            )
        self.c.drawImage(
            self.profile.barcode(barcode) if self.profile else ImageReader(str(barcode)),
            x + w + 36 - bw,
            -bottom + 14,
            bw,
            bh,
        )
        self.barcode = [x + w + 36 - bw, bottom - 14 - bh, bw, bh]

    def binding(self):
        c = self.c
        self.spine_text = self.spec.spine_mm >= SPINE_TEXT_MM
        if not self.spine_text:
            return
        data = self.s.meta["spine"]
        c.saveState()
        c.translate(self.W / 2, -self.top)
        c.rotate(-90)
        size = min(21, self.spine * 0.43)
        self.line(
            "spine",
            data["title"],
            43,
            -size * 0.62,
            self.h * 0.57,
            size,
            size * 1.24,
            align="left",
            track=1.25,
            single=True,
        )
        self.line(
            "spine",
            data["author"].upper(),
            self.h * 0.65,
            -6,
            self.h * 0.22,
            min(8, size * 0.4),
            12,
            "b",
            "right",
            GOLD,
            2,
            single=True,
        )
        c.restoreState()
        pt = min(self.spine * 0.60, 30)
        self.line(
            "mark",
            self.s.design.ornament,
            self.W / 2 - self.spine / 2,
            self.top + self.h - 74,
            self.spine,
            pt,
            38,
            "i",
            color=GOLD,
            single=True,
        )

    def build(self, folder):
        c = self.c
        c.linearGradient(0, self.H, 0, 0, [self.color("#081824"), self.color("#193445")])
        c.translate(0, self.H)
        self.painting(folder)
        self.face()
        self.rear()
        self.binding()
        c.showPage()
        c.save()
        check = None
        if self.profile:
            check = finish(self.path, self.profile, self.trim)
        with pdfium.PdfDocument(self.path) as doc:
            pg = doc[0]
            require(
                len(doc) == 1
                and max(abs(a - b) for a, b in zip(pg.get_size(), (self.W, self.H))) < 0.002,
                "cover_size",
                "Wrap dimensions changed",
            )
            text = pg.get_textpage()
            got = "".join(text.get_text_bounded().split())
            require(
                Counter(got) == Counter("".join(self.text)),
                "cover_copy",
                "Cover text differs after export",
            )
            text.close()
            pg.close()
        return dict(
            pdfx=check,
            binding=self.spec.model_dump(),
            size_mm=[round(v / MM, 3) for v in [self.W, self.H]],
            trim_mm=[
                round((b - a) / MM, 3) for a, b in zip(self.trim[:2], self.trim[2:], strict=True)
            ],
            front_ppi=round(self.ppi, 1),
            spine_text=self.spine_text,
            barcode_box_pt=self.barcode,
            type=self.layout,
            sha256=digest(self.path.read_bytes()),
        )


def covers(root, out, profile=None, component=None):
    with LOCK:
        s = CoverSource(root)
        require(
            component is None or component in s.editions,
            "component",
            "Missing binding in cover project",
        )
        require(
            not out.exists() and not out.is_symlink(), "exists", "Choose a fresh cover directory"
        )
        out.parent.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=out.parent) as temp, TemporaryDirectory() as cache:
            folder = Path(temp) / "wraps"
            folder.mkdir()
            editions = {
                key: Wrap(s, binding, folder / (key + ".pdf"), profile).build(Path(cache))
                for key, binding in s.editions.items()
                if component is None or key == component
            }
            require(
                all(digest(s.path(k).read_bytes()) == v for k, v in s.hashes.items()),
                "changed",
                "A cover input changed",
            )
            report = dict(
                version=__version__,
                inputs=s.hashes,
                editions=editions,
                profile="CMYK" if profile else "RGB cover proof",
                color=profile.report() if profile else None,
            )
            (folder / "report.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            folder.rename(out)
            return dict(
                ok=True,
                output=str(out.resolve()),
                wraps={k: v["size_mm"] for k, v in editions.items()},
            )
