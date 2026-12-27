"""Explain editorial review priorities from a rendered proof and its native display list."""

from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import Image, ImageColor

from ..model import require
from ..output import LOCK


def weight(im, ground="#FFFFFF"):
    """Visual weight and centroid of ink. Work in normalized trim coordinates."""
    im = im.convert("L").resize((72, 96), Image.Resampling.BOX)
    paper_value = ImageColor.getcolor(ground, "L")
    mass = mx = my = paper = 0
    for i, v in enumerate(im.tobytes()):
        amount = max(0, abs(paper_value - v) - 6)
        paper += amount == 0
        mass += amount
        mx += (i % 72 + 0.5) * amount
        my += (i // 72 + 0.5) * amount
    return dict(
        paper_pct=round(100 * paper / (72 * 96), 1),
        ink_pct=round(100 * mass / ((max(paper_value, 255 - paper_value) - 6) * 72 * 96), 2),
        center=[round(mx / (mass * 72), 3), round(my / (mass * 96), 3)] if mass else None,
    )


def measure_page(pg, bleed, ground="#FFFFFF"):
    """Use one trim crop and raster scale for critiques and native break studies."""
    bmp = pg.render(scale=0.45, crop=(bleed,) * 4)
    try:
        return weight(bmp.to_pil(), ground)
    finally:
        bmp.close()


def stock(e):
    return e.s.selection.brand.ground if hasattr(e.s, "selection") else "#FFFFFF"


def analyze(e, r, proof, page=None):
    from .pairing import evaluate, leaf
    from .quality import flow_review

    rows = []
    leaves = []
    with pdfium.PdfDocument(proof) as doc:
        for p in e.pages:
            n = p.number
            if page and page != n:
                continue
            pg = doc[0 if page else n - 1]
            try:
                pixels = measure_page(pg, e.b, stock(e))
            finally:
                pg.close()
            leaves.append(leaf(e, n, pixels))
            notes = []

            def flag(code, reason, action, level="review"):
                notes.append(dict(code=code, reason=reason, action=action, level=level))

            art = [a for a in r["art"] if a["page"] == n]
            pics = [a for a in r["direction"] if a["page"] == n]
            text = [o for o in p.box.ops if o[0] == "line" and e.d.top - 6 <= o[2] <= e.limit + 6]
            points = [o[3] for o in text]
            title = max(points, default=0)
            body = [line for line in e.typography if line["page"] == n]
            flags = sum(bool(line["flags"]) for line in body)
            c = pixels["center"]
            for issue in r["issues"]:
                if issue.get("page") == n:
                    flag(
                        issue["code"],
                        "Native preflight found a layout error.",
                        "Resolve the error before exporting.",
                        "error",
                    )
            for row in r.get("sparse_pages", []):
                if row["page"] == n:
                    flag(
                        "sparse_page",
                        f"The page is {row['fill_pct']}% full and page {row['next_page']} "
                        f"starts a {row['next_kind']} page in the same chapter.",
                        row["action"],
                    )
            for move in r.get("floats", []):
                for hit in move.get("check", []):
                    if n in r["sources"].get(hit["source"], [])[:1]:
                        flag(
                            "moved_picture",
                            f"The picture {move['art']} was moved {move['blocks_moved']} "
                            f'block(s) later, and the text here says "{hit["phrase"]}".',
                            "Check that the words still point at the right page, reword them, "
                            'or add float="no" to the picture.',
                        )
            if p.kind in ("chapter", "continuation") and c and not art:
                if c[1] < 0.23 and p.kind == "continuation":
                    flag(
                        "short_page",
                        "The ink is concentrated in the top quarter.",
                        "Check the previous page for a loose keep or an intentional section ending.",
                    )
                if abs(c[0] - 0.5) > 0.095:
                    flag(
                        "balance",
                        "The visual center sits far from the horizontal midpoint.",
                        "Check indents, column balance and the optical margin.",
                    )
                if p.kind == "chapter" and len(body) >= 5 and title < 1.25 * e.d.body:
                    flag(
                        "hierarchy",
                        "The largest type is close to body size.",
                        "Give the chapter heading more scale or contrast.",
                    )
                if pixels["paper_pct"] < 56:
                    flag(
                        "density",
                        "Less than 56% of the reduced page matches the paper tone.",
                        "Inspect line spacing and the distance between sections.",
                    )
            if flags:
                flag(
                    "spacing",
                    f"{flags} body lines have spacing or break warnings.",
                    "Inspect the highlighted lines before changing measure or leading.",
                )
            if points and min(points) < 7:
                flag(
                    "small_type",
                    f"Live type reaches {min(points):.1f} pt.",
                    "Check the smallest text at printed size.",
                )
            for image in art:
                if image["ppi"] < 300:
                    flag(
                        "resolution",
                        f"{image['key']} renders at {image['ppi']} ppi.",
                        "Check printed detail or supply higher resolution art.",
                    )
            for pic in pics:
                subject = pic.get("subject")
                risks = (subject or {}).get("risk", {}).get("after", {})
                for kind, description in (
                    ("feather", "feathered edge"),
                    ("gutter", "binding zone"),
                ):
                    if risks.get(kind, 0) > 0.025:
                        flag(
                            kind,
                            f"{pic['key']} has {risks[kind]:.1%} of its subject rectangle in the {description}.",
                            "Check the marked area at trim and adjust the focus or subject.",
                        )
                if subject and subject["retained"] < 0.97:
                    flag(
                        "crop",
                        f"{pic['key']} retains {subject['retained']:.1%} of the proposed subject.",
                        "Inspect the crop or supply a tighter subject rectangle.",
                    )
                caption = pic.get("caption", {})
                if caption.get("contrast") is not None and caption["contrast"] < 4.5:
                    flag(
                        "contrast",
                        "Caption field contrast is below 4.5 to 1.",
                        "Use a backing panel or choose a clearer corner.",
                    )
            rows.append(
                dict(
                    page=n,
                    kind=p.kind,
                    section=p.section,
                    **pixels,
                    headline_pt=round(title, 2) if title else None,
                    flagged_lines=flags,
                    notes=notes,
                    adjustments=[a for a in e.adjustments if a["page"] == n],
                    wraps=[a for a in e.wraps if a["page"] == n],
                )
            )
    counts = Counter(item["code"] for row in rows for item in row["notes"])
    from .intent import triage

    editorial = flow_review(e.s, r, e.typography)
    return dict(
        ok=not r["issues"],
        triage=triage(r, rows, editorial),
        revision=r["revision"],
        editorial=editorial,
        direction=e.d.direction,
        page_count=len(e.pages),
        ground=stock(e),
        method="Rendered ink and paper estimates relative to the selected paper tone at 72 by 96 cells, plus native geometry and line checks. Review prompts require editorial judgment.",
        pairs=evaluate(e, leaves),
        counts=dict(counts),
        review_pages=[row["page"] for row in rows if row["notes"]],
        pages=rows,
    )


def critique(root, page=None, design=None):
    from .printpdf import compose_edition, draw

    require(root is not None, "edition", "Start the server with --edition-root")
    with LOCK, TemporaryDirectory() as tmp:
        e, r = compose_edition(root, design)
        require(
            page is None or 1 <= page <= len(e.pages),
            "page",
            "Choose a physical page inside the edition",
        )
        path = BytesIO() if page else Path(tmp) / "proof.pdf"
        draw(e, path, Path(tmp), only=page)
        return analyze(e, r, path.getvalue() if page else path, page)
