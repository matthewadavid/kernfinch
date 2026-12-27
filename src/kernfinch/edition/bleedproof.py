"""Make a separate three-edge proof when a print PDF still contains the extra artwork."""

from io import BytesIO
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdf
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.lib.units import mm

from ..model import digest, require
from ..output import LOCK
from .brandbook import write
from .printers import PROFILES, contains, media, within


def extents(page, trim, n):
    x, y, r, t = trim
    plates = []
    spine_strips = []
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        left, b, right, top = obj.get_bounds()
        if right <= x or left >= r or b >= t or top <= y:
            continue
        # The three-edge profile omits the spine. Record seam overlaps on dedicated
        # gutter strips separately. Still test every pixel in the rendered bleed.
        overlap = r - left if n % 2 == 0 else right - x
        gutter = right - r if n % 2 == 0 else x - left
        if overlap <= 0.35 and gutter >= 3 * mm - 0.01 and b <= y and top >= t:
            spine_strips.append(round(overlap / mm, 4))
            continue
        depth = {
            key: round(v / mm, 4)
            for key, v in (
                ("top", top - t),
                ("bottom", y - b),
                ("outside", x - left if n % 2 == 0 else right - r),
            )
            if v >= -0.001
        }
        if depth:
            plates.append(depth)
    return plates, spine_strips


def trim_hash(page, trim):
    page.set_mediabox(*trim)
    page.set_cropbox(*trim)
    return digest(page.render(scale=2).to_pil().tobytes())


def check_edges(page, n, bleed):
    """Require an opaque painted strip, including the corners. No flattening or padding."""
    factor = 300 / 72
    depth = ceil(bleed * factor)
    alpha = page.render(scale=factor, fill_color=(0, 0, 0, 0)).to_pil().getchannel("A")
    w, h = alpha.size
    regions = [
        (0, 0, w, depth),
        (0, h - depth, w, h),
        (0, 0, depth, h) if n % 2 == 0 else (w - depth, 0, w, h),
    ]
    require(
        all(alpha.crop(area).getextrema()[0] == 255 for area in regions),
        "bleed",
        "Unpainted bleed. Supply an extended original",
        page=n,
    )


def recover(source, out):
    """Use existing paint only. Restrict this to already-bleeding, static print interiors."""
    source, out = Path(source), Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new proof folder")
    require(
        source.is_file() and source.stat().st_size <= 512_000_000,
        "pdf",
        "Choose a local print PDF up to 512 MB",
    )
    profiles = ["kdp", "ingram"]
    amount = PROFILES[profiles[0]]["bleed_mm"]
    require(
        all(
            PROFILES[k]["bleed_mm"] == amount and not PROFILES[k]["gutter_bleed"] for k in profiles
        ),
        "printer",
        "Profile geometries differ",
    )
    with LOCK:
        raw = source.read_bytes()
        reader = PdfReader(BytesIO(raw))
        require(
            not reader.is_encrypted and 1 <= len(reader.pages) <= 1024,
            "pdf",
            "Choose an unencrypted print interior of up to 1024 pages",
        )
        require(
            not any(k in reader.root_object for k in ("/AcroForm", "/OpenAction", "/AA")),
            "pdf",
            "Use a static print interior",
        )
        writer = PdfWriter(clone_from=reader)
        writer.pdf_header = reader.pdf_header
        rows = []
        reference = reader.pages[0].trimbox
        size = [float(reference.width), float(reference.height)]
        require(min(size) > 36 and max(size) <= 1440, "trim", "Check book dimensions")
        for n, pg in enumerate(writer.pages, 1):
            require(
                "/TrimBox" in pg
                and not pg.rotation
                and pg.user_unit == 1
                and not pg.get("/Annots")
                and "/AA" not in pg,
                "pdf",
                "Use explicit trim, no rotation or annotations, and point units",
                page=n,
            )
            trim = pg.trimbox
            require(
                within([trim.width, trim.height], size)
                and all(
                    contains(box, media(trim, 3 * mm, False, n))
                    for box in (pg.mediabox, pg.cropbox, pg.bleedbox)
                ),
                "trim",
                "Expected uniform trim with at least 3 mm bleed on the outer three edges",
                page=n,
            )
            target = media(trim, amount * mm, False, n)
            pg.mediabox = pg.cropbox = pg.bleedbox = RectangleObject(target)
            if "/ArtBox" in pg:
                del pg["/ArtBox"]
        buf = BytesIO()
        writer.write(buf)
        data = buf.getvalue()
        with pdf.PdfDocument(raw) as before, pdf.PdfDocument(data) as after:
            require(len(before) == len(after) == len(reader.pages), "pdf", "Page count changed")
            for n in range(1, len(after) + 1):
                original, page = before[n - 1], after[n - 1]
                trim = original.get_trimbox()
                target = media(trim, amount * mm, False, n)
                require(
                    within(trim, page.get_trimbox())
                    and all(
                        within(box, target)
                        for box in (page.get_mediabox(), page.get_cropbox(), page.get_bleedbox())
                    ),
                    "trim",
                    "Incorrect exported page boxes",
                    page=n,
                )
                plates, strips = extents(page, trim, n)
                require(
                    all(depth >= amount for obj in plates for depth in obj.values()),
                    "bleed",
                    "Insufficient original image beyond trim",
                    page=n,
                    images=plates,
                )
                blank = not reader.pages[n - 1].get_contents() and not any(page.get_objects())
                if not blank:
                    check_edges(page, n, amount * mm)
                expected = trim_hash(original, trim)
                require(trim_hash(page, trim) == expected, "trim", "Rendered trim changed", page=n)
                rows.append(
                    dict(
                        page=n,
                        blank=blank,
                        images=plates,
                        gutter_overlap_mm=strips,
                        trim_sha256=expected,
                    )
                )
                original.close()
                page.close()
        summary = dict(
            status="Local proof only",
            profiles=profiles,
            bleed_mm=amount,
            trim_mm=[round(v / mm, 4) for v in size],
            pages=len(rows),
            blank_pages=[r["page"] for r in rows if r["blank"]],
            pages_with_edge_images=sum(bool(r["images"]) for r in rows),
            source_sha256=digest(raw),
            proof_sha256=digest(data),
            trim_dpi=144,
            edge_dpi=300,
            review="Inspect white edges, clipping paths, marks, vector art, trim eligibility, stock and printer settings before use.",
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as td:
            package = Path(td) / "proof"
            package.mkdir()
            (package / "interior.pdf").write_bytes(data)
            write(package / "bleed.json", dict(**summary, checks=rows))
            package.rename(out)
        return summary
