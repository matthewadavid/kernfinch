"""Independent raster measurements of a saved interior and its line ledger."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import pypdfium2 as pdf
from PIL import Image

from ..model import digest, require, strict_load
from ..output import LOCK


def measure(image):
    """Sample inside trim, omitting the outer margins and running furniture."""
    w, h = image.size
    box = image.convert("L").crop(
        (round(0.08 * w), round(0.09 * h), round(0.92 * w), round(0.91 * h))
    )
    hist = box.histogram()
    ground = max(range(256), key=hist.__getitem__)
    mask = box.point([255 if abs(i - ground) >= 32 else 0 for i in range(256)])
    w, h = mask.size
    rows = mask.resize((1, h), Image.Resampling.BOX).tobytes()
    active = [i for i, v in enumerate(rows) if v >= 3]
    runs = [i for i in active if not i or rows[i - 1] < 3]
    steps = [j - i for i, j in zip(runs, runs[1:])]
    gap = max((j - i - 1 for i, j in zip(active, active[1:])), default=0)
    return dict(
        paper=ground,
        ink_pct=round(100 * mask.histogram()[255] / (w * h), 2),
        active_pct=round(100 * len(active) / h, 1),
        bottom_pct=round(100 * (h - 1 - active[-1]) / h, 1) if active else 100,
        gap_pct=round(100 * gap / h, 1),
        bands=len(runs),
        median_step_pct=round(100 * median(steps) / h, 2) if steps else None,
    )


def inspect(folder):
    from .publishing import verified

    folder = Path(folder)
    with LOCK:
        r = verified(folder)
        data = (folder / "interior.pdf").read_bytes()
        require(digest(data) == r["pdf_sha256"], "stale", "Proof changed during inspection")
        lines = defaultdict(list)
        ledger = (folder / "typography.json").read_bytes()
        for line in strict_load(ledger)["lines"]:
            lines[line["page"]].append(line)
        art = {item["page"] for item in r["art"]}
        rows = []
        with pdf.PdfDocument(data) as doc:
            require(len(doc) == len(r["pages"]) == r["page_count"], "proof", "Page count changed")
            for i, pg in enumerate(r["pages"]):
                n = i + 1
                page = doc[i]
                try:
                    x, y, u, v = page.get_trimbox()
                    bmp = page.render(
                        scale=480 / (u - x),
                        crop=(x, y, page.get_width() - u, page.get_height() - v),
                    )
                    try:
                        m = measure(bmp.to_pil())
                    finally:
                        bmp.close()
                finally:
                    page.close()
                body = lines[n]
                flags = sum(bool(line["flags"]) for line in body)
                stretched = sum(not line["last"] and line["space_ratio"] > 1.4 for line in body)
                routine = pg["kind"] == "continuation" and n not in art
                rows.append(
                    dict(
                        page=n,
                        kind=pg["kind"],
                        art=n in art,
                        chapter=pg["chapter"],
                        routine=routine,
                        lines=len(body),
                        flags=flags,
                        wide_spaces=stretched,
                        **m,
                    )
                )
        notes = []

        def add(row, code, detail):
            notes.append(dict(page=row["page"], code=code, detail=detail))

        pairs = []
        for i, row in enumerate(rows):
            n = i + 1
            if row["flags"] or row["wide_spaces"] >= 3:
                add(
                    row,
                    "type_spacing",
                    f"{row['flags']} flagged lines and {row['wide_spaces']} lines with wide spaces",
                )
            if not row["routine"]:
                continue
            if row["gap_pct"] > 22:
                add(row, "internal_gap", f"{row['gap_pct']}% of body height is an internal gap")
            if (
                n < len(rows)
                and rows[n]["chapter"] == row["chapter"]
                and rows[n]["routine"]
                and row["bottom_pct"] > 32
            ):
                add(
                    row,
                    "open_foot",
                    f"{row['bottom_pct']}% clear below content before a continuation",
                )
            peers = [
                x["active_pct"]
                for x in rows[max(0, i - 4) : i + 5]
                if x["page"] != n and x["routine"] and x["chapter"] == row["chapter"]
            ]
            if len(peers) >= 3:
                row["rhythm_delta"] = round(row["active_pct"] - median(peers), 1)
                if abs(row["rhythm_delta"]) > 28:
                    add(
                        row,
                        "rhythm",
                        f"{row['rhythm_delta']:+} points of active rows against nearby pages",
                    )
            if (
                n % 2
                or n == len(rows)
                or not rows[n]["routine"]
                or rows[n]["chapter"] != row["chapter"]
            ):
                continue
            other = rows[n]
            difference = round(abs(row["active_pct"] - other["active_pct"]), 1)
            pairs.append(dict(left=n, right=n + 1, difference=difference))
            if difference > 27:
                add(
                    row,
                    "facing_density",
                    f"Pages {n} and {n + 1} differ by {difference} points of active rows",
                )
        return dict(
            pdf_sha256=r["pdf_sha256"],
            ledger_sha256=digest(ledger),
            pages=rows,
            spreads=pairs,
            counts=dict(Counter(note["code"] for note in notes)),
            findings=notes,
            scope="Raster at 480 pixels across trim plus line records. Facing pages and local rhythm compare continuation text within a chapter. Review suggestions require human judgment.",
        )


def rule_clearance(path):
    """Flag visible horizontal rules near text. Object bounds are a screening signal."""
    data = Path(path).read_bytes()
    findings = []
    with LOCK, pdf.PdfDocument(data) as doc:
        for i in range(len(doc)):
            page = doc[i]
            try:
                rules = []
                text = []
                for obj in page.get_objects():
                    if obj.type == pdf.raw.FPDF_PAGEOBJ_TEXT:
                        text.append(obj.get_bounds())
                    elif obj.type == pdf.raw.FPDF_PAGEOBJ_PATH:
                        x, y, x2, y2 = obj.get_bounds()
                        if x2 - x > 44 and 0 < y2 - y <= 2 and 44 < y < page.get_height() - 44:
                            rules.append((x, x2, (y + y2) / 2))
                gaps = [
                    max(y - top, bottom - y)
                    for x, x2, y in rules
                    for left, bottom, right, top in text
                    if x2 > left and x < right and bottom - 1 < y < top + 1
                ]
                if gaps:
                    findings.append(
                        dict(page=i + 1, minimum_pt=round(min(gaps), 3), overlap=min(gaps) < 0)
                    )
            finally:
                page.close()
    return dict(
        pdf_sha256=digest(data),
        findings=findings,
        scope="Long horizontal paths within one point of a text run. Inspect possible collisions and intentional rules manually.",
    )
