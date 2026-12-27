"""Measurements and compact, path-free data for the publishing interface."""

import re
from base64 import b64encode
from io import BytesIO

import pypdfium2 as pdf
from PIL import Image, ImageChops

from ..model import digest, require
from ..pictures import open_picture
from .desk import candidates
from .direction import EDITABLE
from .spreadedit import apply_page, story_page


def thumbnail(image, width):
    image.thumbnail((width, width * 2), Image.Resampling.LANCZOS)
    data = BytesIO()
    image.save(data, "WEBP", quality=88, method=1)
    return data.getvalue()


def render(doc, n, width=None):
    page = doc[n - 1]
    try:
        bitmap = page.render(scale=width / page.get_width() if width else 1)
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
    finally:
        page.close()


def compare_pages(out, current, reference=None):
    """Compare uncompressed RGB at one pixel per PDF point, before making previews."""
    results = []
    with pdf.PdfDocument(current) as new, pdf.PdfDocument(reference or current) as old:
        for n in range(1, max(len(old), len(new)) + 1):
            b = render(new, n) if n <= len(new) else None
            a = render(old, n) if reference and n <= len(old) else None
            if b:
                (out / f"page-{n}.webp").write_bytes(thumbnail(render(new, n, 960), 960))
            if not reference:
                continue
            if a and b and a.size == b.size:
                diff = ImageChops.difference(a, b)
                box = diff.getbbox()
                if not box:
                    continue
                r, g, blue = diff.split()
                mask = ImageChops.lighter(ImageChops.lighter(r, g), blue)
                pixels = a.width * a.height - mask.histogram()[0]
                results.append(
                    dict(
                        page=n,
                        pixels=pixels,
                        bounds=list(box),
                        pct=round(100 * pixels / (a.width * a.height), 3),
                    )
                )
            else:
                results.append(
                    dict(page=n, change="added" if not a else "removed" if not b else "resized")
                )
            if a:
                (out / f"prior-{n}.webp").write_bytes(thumbnail(render(old, n, 960), 960))
    return results


def spreads(e, r):
    pages = {}
    layout = e.s.recipe.builder
    for p in e.pages:
        parts = None
        if (
            layout
            and layout.masters
            and p.kind in ("chapter", "continuation", "portrait", "statblock")
        ):
            parts = {
                key: value.model_dump()
                for key, value in apply_page(
                    e, p, layout.placed(p.number, p.kind, e.W, e.H, e.d)
                ).items()
            }
        pages[str(p.number)] = dict(kind=p.kind, parts=parts, story=story_page(e, p))
    return dict(
        pages=pages,
        width=e.W,
        height=e.H,
        bleed=e.b,
        locks=r["spread_fingerprints"],
        breaks={
            str(n): [{k: v for k, v in q.items() if k != "design"} for q in candidates(e, n)]
            for n in range(2, len(e.pages), 2)
        },
        headings={b.key: r["outline"].get(b.key, b.key) for _, b in e.s.headings},
        count=len(e.pages),
    )


def inventory(e, r, out):
    from .source import Source

    reader = Source(e.s.root)
    folder = reader.root / "art"
    files = {}
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            stem = path.stem
            if (
                not re.fullmatch(r"[a-zA-Z0-9_-]{1,140}", stem)
                or path.suffix not in (".png", ".jpg", ".jpeg")
                or path.is_symlink()
                or not path.is_file()
                or stem in files
                or stem == "logo"
            ):
                continue
            files[stem] = reader.asset(stem)
    if r.get("brand", {}).get("logo"):
        files["logo"] = e.s.asset("logo")
    images = {}
    for key, path in files.items():
        sha = digest(path.read_bytes())
        with open_picture(path) as im:
            require(im.width * im.height <= 80_000_000, "art", "Image exceeds 80 megapixels")
            images[key] = dict(width=im.width, height=im.height, sha256=sha)
            (out / f"art-{sha}.webp").write_bytes(thumbnail(im, 360))
    slots = {}
    for b in e.s.art:
        k = b.attr["slot"]
        role = b.attr["layout"]
        slots[k] = dict(
            asset=getattr(e.s, "relinked", {}).get(k, k),
            role=role,
            editable=role in EDITABLE,
            picture=e.d.pictures[k].model_dump() if k in e.d.pictures else {},
        )
    return dict(images=images, slots=slots, placements=r["art"], fonts=e.t.face_info)


def recommendations(r, critique, prior):
    notes = [dict(page=row["page"], **note) for row in critique["pages"] for note in row["notes"]]
    notes.extend(critique.get("editorial", {}).get("findings", []))
    for key, n in r["anchor_pages"].items():
        before = prior["anchor_pages"].get(key)
        if before and before != n:
            notes.append(
                dict(
                    page=n,
                    level="review",
                    code="reference",
                    reason=f"{key} moved from page {before} to {n}.",
                    action="Check literal cross-references and the contents page before approving.",
                )
            )
    return notes


def preview_pages(e, page):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .printpdf import draw

    require(1 <= page <= len(e.pages), "page", "Choose a page in this book")
    start = page - page % 2
    result = {}
    with TemporaryDirectory() as temp:
        for n in (start, start + 1):
            if not 1 <= n <= len(e.pages):
                continue
            stream = BytesIO()
            draw(e, stream, Path(temp), only=n)
            with pdf.PdfDocument(stream.getvalue()) as doc:
                result[n] = (
                    "data:image/webp;base64,"
                    + b64encode(thumbnail(render(doc, 1, 980), 980)).decode()
                )
    return result
