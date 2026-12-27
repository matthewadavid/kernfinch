"""Draw an RGB review proof. Check output bytes before exposing them."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock

import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .assets import placement
from .grid import rule_weight
from .model import Graphic, LayoutError, Picture, Table, digest, require
from .typography import face

LOCK = RLock()


def draw_art(c, item, height, colors):
    c.saveState()
    if item.fill:
        c.setFillColor(HexColor(colors[item.fill]))
    if item.stroke:
        c.setStrokeColor(HexColor(colors[item.stroke]))
        c.setLineWidth(item.weight)
        c.setLineJoin(1)
    kwargs = {"fill": int(bool(item.fill)), "stroke": int(bool(item.stroke))}
    y = height - item.y
    if item.kind == "rect":
        c.rect(item.x, y - item.h, item.w, item.h, **kwargs)
    elif item.kind == "ellipse":
        c.ellipse(item.x, y - item.h, item.x + item.w, y, **kwargs)
    else:
        path = c.beginPath()
        for idx, (px, py) in enumerate(item.points):
            (path.lineTo if idx else path.moveTo)(item.x + px * item.w, y - py * item.h)
        if item.closed:
            path.close()
        c.drawPath(path, **kwargs)
    c.restoreState()


def draw_image(c, item, height, asset):
    c.saveState()
    clip = c.beginPath()
    clip.rect(item.x, height - item.y - item.h, item.w, item.h)
    c.clipPath(clip, stroke=0, fill=0)
    x, y, w, h, _ = placement(item, asset)
    c.drawImage(ImageReader(asset.image), x, height - y - h, width=w, height=h, mask="auto")
    c.restoreState()


def verify(data, doc, expected):
    pdf = PdfReader(BytesIO(data), strict=True)
    require(len(pdf.pages) == len(doc.pages), "page_count", "Unexpected proof page count")
    b = doc.bleed
    media = [0, 0, doc.width + 2 * b, doc.height + 2 * b]
    trim = [b, b, doc.width + b, doc.height + b]
    if doc.book:
        targets = {p.id: i for i, p in enumerate(doc.pages)}
        expected_outline = [
            (doc.book.outline[p.id], i) for i, p in enumerate(doc.pages) if p.id in doc.book.outline
        ]
        actual_outline = [(m.title, pdf.get_destination_page_number(m)) for m in pdf.outline]
        require(
            actual_outline == expected_outline, "outline", "PDF bookmark targets disagree with book"
        )
        for i, p in enumerate(doc.pages):
            links = [
                targets[doc.book.links[obj.id]]
                for obj in doc.objects(p)
                if obj.id in doc.book.links
            ]
            annots = pdf.pages[i].get("/Annots", [])
            dests = [a.get_object()["/Dest"][0] for a in annots]
            require(
                dests == [pdf.pages[j].indirect_reference for j in links],
                "link",
                "PDF link destinations disagree with contents",
                page=i + 1,
            )
    checks = []
    for pn, page in enumerate(pdf.pages, 1):
        for key, box in [("/MediaBox", media), ("/BleedBox", media), ("/TrimBox", trim)]:
            require(
                key in page
                and len(page[key]) == 4
                and all(abs(float(x) - y) < 0.005 for x, y in zip(page[key], box)),
                "page_box",
                f"{key} does not match source",
                page=pn,
            )
        actual = "".join(page.extract_text().split())
        planned = "".join(expected[pn - 1].split())
        require(
            actual == planned,
            "text_readback",
            "Extracted page text disagrees with composed display list",
            page=pn,
            expected=len(planned),
            extracted=len(actual),
        )
        checks.append(
            {"page": pn, "nonspace_characters": len(actual), "text_sha256": digest(actual.encode())}
        )
    return checks


def proof(plan, draft=False):
    """Render a verified proof. A draft also renders a document with errors, marked as such."""
    errors = [i for i in plan.issues if i["severity"] == "error"]
    require(
        plan.ok or draft,
        "preflight",
        "Resolve errors before export, or request a draft to see the pages as they stand",
        issues=errors,
    )
    doc = plan.doc
    buf = BytesIO()
    b = doc.bleed
    w, h = doc.width + 2 * b, doc.height + 2 * b
    expected = []
    with LOCK:
        c = Canvas(
            buf,
            pagesize=(w, h),
            invariant=1,
            pageCompression=1,
            initialFontName=face("roman")[1],
            trimBox=(b, b, b + doc.width, b + doc.height),
            bleedBox=(0, 0, w, h),
            pdfVersion=(1, 7),
        )
        c.setTitle(doc.title)
        c.setCreator("Kernfinch")
        if doc.book:
            c.setAuthor(doc.book.author)
        c.setSubject(
            f"DRAFT with {len(errors)} unresolved errors, not for print"
            if errors
            else "RGB proof for review"
        )
        for pn, p in enumerate(doc.pages, 1):
            if doc.book and p.id in doc.book.outline:
                c.bookmarkPage(p.id)
                c.addOutlineEntry(doc.book.outline[p.id], p.id)
            c.translate(b, b)
            transcript = []
            for item in doc.objects(p):
                if isinstance(item, Graphic):
                    draw_art(c, item, doc.height, doc.colors)
                elif isinstance(item, Picture):
                    draw_image(c, item, doc.height, plan.assets[item.src])
                else:
                    table = plan.tables.get(item.id) if isinstance(item, Table) else None
                    if table and item.band:
                        # Bands sit behind every other body row.
                        y = item.y
                        for r, h in enumerate(table["row_heights"]):
                            if r % 2:
                                c.setFillColor(HexColor(doc.colors[item.band]))
                                c.rect(item.x, doc.height - y - h, item.w, h, stroke=0, fill=1)
                            y += h
                    for line in plan.lines[pn, item.id]:
                        st = doc.styles[line.style]
                        c.setFillColor(HexColor(doc.colors[st.color]))
                        if line.turned:
                            c.saveState()
                            c.translate(line.x, doc.height - line.baseline)
                            c.rotate(-90)
                            obj = c.beginText(0, 0)
                        else:
                            obj = c.beginText(line.x, doc.height - line.baseline)
                        if line.run.parts:
                            shown = None  # Character style colour now set, if any.
                            for font, part, *color in line.run.parts:
                                want = color[0] if color else None
                                if want != shown:
                                    obj.setFillColor(HexColor(want or doc.colors[st.color]))
                                    shown = want
                                obj.setFont(face(font)[1], st.size)
                                obj.textOut(part)
                        else:
                            obj.setFont(face(plan.faces[st.font])[1], st.size)
                            obj.textOut(line.run.text)
                        c.drawText(obj)
                        if line.turned:
                            c.restoreState()
                        transcript.append(str(line.run.text))
                    if table and item.rule:
                        c.setStrokeColor(HexColor(doc.colors[item.rule]))
                        y = item.y
                        for r, h in enumerate(table["row_heights"]):
                            y += h
                            c.setLineWidth(rule_weight(r))
                            c.line(item.x, doc.height - y, item.x + item.w, doc.height - y)
                if doc.book and item.id in doc.book.links:
                    c.linkRect(
                        "",
                        doc.book.links[item.id],
                        (
                            item.x,
                            doc.height - item.y - item.h,
                            item.x + item.w,
                            doc.height - item.y,
                        ),
                        relative=1,
                        thickness=0,
                    )
            c.showPage()
            expected.append("".join(transcript))
        c.save()
    data = buf.getvalue()
    return data, verify(data, doc, expected)


def raster(data, page, scale=1.5):
    with LOCK, pdfium.PdfDocument(data) as pdf:
        require(1 <= page <= len(pdf), "page_range", "Page numbers start at 1")
        pg = pdf[page - 1]
        bitmap = pg.render(scale=scale)
        out = BytesIO()
        bitmap.to_pil().save(out, "PNG")
        bitmap.close()
        pg.close()
        return out.getvalue()


def publish(plan, destination, previews=False):
    dest = Path(destination)
    require(not dest.exists() and not dest.is_symlink(), "exists", "Choose a new output directory")
    data, checks = proof(plan)
    report = plan.report(detail=True)
    report.update(pdf_sha256=digest(data), readback=checks, previews={})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".kernfinch-", dir=dest.parent) as stage:
        # Rename the inner directory only after every artifact has been verified.
        folder = Path(stage) / "proof"
        folder.mkdir()
        (folder / "proof.pdf").write_bytes(data)
        if plan.doc.book:
            # Source files have been read and validated under the project root.
            # Package the exact same bytes with the relative links intact.
            for src, asset in plan.assets.items():
                target = folder / src
                require(
                    target.suffix.lower() in (".png", ".jpg", ".jpeg"),
                    "link",
                    "Use PNG/JPEG file extensions for book art",
                )
                target.parent.mkdir(exist_ok=True, parents=True)
                # Two links can name one file ("./a.png" and "a.png", or "A.png" and
                # "a.png" on a case-insensitive disk). Package it once.
                if target.exists():
                    require(
                        target.read_bytes() == asset.source,
                        "link",
                        "Two different images would be packaged as the same file",
                        src=src,
                    )
                    continue
                with target.open("xb") as linked:
                    linked.write(asset.source)
            (folder / "layout.json").write_text(
                json.dumps(plan.doc.model_dump(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        if previews:
            for pn in range(1, len(plan.doc.pages) + 1):
                preview = raster(data, pn)
                filename = f"page-{pn:02d}.png"
                require(
                    not (folder / filename).exists(),
                    "link",
                    "A linked picture has the name of a page preview. Rename the picture",
                    src=filename,
                )
                (folder / filename).write_bytes(preview)
                report["previews"][filename] = digest(preview)
        (folder / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        try:
            folder.rename(dest)
        except OSError as e:
            raise LayoutError("publish", "Could not publish proof to a fresh directory") from e
    return {
        "ok": True,
        "output": str(dest.resolve()),
        **{
            k: report[k]
            for k in ("revision", "build", "profile", "pdf_sha256", "page_count", "issues")
        },
    }
