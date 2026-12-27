"""Physical sample inspections are observations against specific, immutable print files."""

from datetime import datetime, timezone
from io import BytesIO
from typing import Literal

from pydantic import Field
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from ..model import Model, digest, require, strict_load
from .identity import Hash

Printer = Literal["bookvault", "kdp", "ingram"]
Result = Literal["pass", "fail", "unchecked"]


class Observation(Model):
    """Measured sample, with the tolerances from its own printer specification."""

    printer: Printer
    proof_id: Hash
    reviewer: str = Field(min_length=1, max_length=90)
    sample: str = Field(min_length=1, max_length=120)
    stock: str = Field(min_length=1, max_length=120)
    width_mm: float = Field(gt=0, le=2000)
    height_mm: float = Field(gt=0, le=2000)
    spine_mm: float = Field(gt=0, le=150)
    trim_tolerance_mm: float = Field(ge=0, le=10)
    spine_tolerance_mm: float = Field(ge=0, le=10)
    edge: Result
    registration: Result
    color: Result
    binding: Result
    sequence: Result
    notes: str = Field("", max_length=1200)


def identify(key, row, revision):
    return digest(
        [
            revision,
            key,
            row.get("interior_sha256"),
            row["wrap_sha256"],
            row["trim_mm"],
            row["geometry"],
        ]
    )


def assess(row, obs):
    require(
        row.get("checked_pages") and obs.proof_id == row.get("proof_id"),
        "stale",
        "Use the ticket for this exact print pair",
    )
    require(
        all(value.strip() for value in (obs.reviewer, obs.sample, obs.stock)),
        "sample",
        "Identify the sample, stock and reviewer",
    )
    dims = row["trim_mm"]
    delta = dict(
        width=round(obs.width_mm - dims[0], 4),
        height=round(obs.height_mm - dims[1], 4),
        spine=round(obs.spine_mm - row["geometry"]["spine"], 4),
    )
    failures = [
        k
        for k, v in delta.items()
        if abs(v) > (obs.spine_tolerance_mm if k == "spine" else obs.trim_tolerance_mm)
    ]
    checks = {k: getattr(obs, k) for k in ("edge", "registration", "color", "binding", "sequence")}
    failures.extend(k for k, v in checks.items() if v == "fail")
    missing = [k for k, v in checks.items() if v == "unchecked"]
    return dict(
        status="Rework" if failures else "Incomplete" if missing else "Sample checks passed",
        delta_mm=delta,
        failures=failures,
        unchecked=missing,
        printer_issues=row["issues"],
    )


def ticket(title, row):
    """Separate inspection sheet. Never insert a page into a book."""
    buf = BytesIO()
    c = Canvas(buf, pagesize=(612, 792), invariant=1)
    c.setTitle("Kernfinch / print inspection")

    def label(x, y, value, size=10, face="Helvetica", color="#183833"):
        value = str(value)
        c.setFont(face, size)
        c.setFillColor(HexColor(color))
        c.drawString(x, y, value)

    def line(x1, x2, y):
        c.setStrokeColor(HexColor("#92A7A2"))
        c.setLineWidth(0.6)
        c.line(x1, y, x2, y)

    label(
        40, 749, "K E R N F I N C H     /     P R I N T   I N S P E C T I O N", 10, "Helvetica-Bold"
    )
    label(472, 749, "SAMPLE COPY", 9, "Helvetica-Bold", "#965631")
    line(40, 572, 734)
    face = "Times-Bold"
    try:
        title.encode("cp1252")
    except UnicodeEncodeError:  # Times lacks these letters.
        from .tablekit import card_font

        face = card_font()
    size = 25
    while size > 11 and c.stringWidth(title, face, size) > 528:
        size -= 1
    while c.stringWidth(title, face, size) > 525:
        title = title[:-2] + "…"
    label(40, 695, title, size, face)
    label(40, 668, f"{row['name']}   /   {row['pages']} pages   /   {row['bleed_mm']} mm bleed")
    label(40, 649, row["proof_id"], 9, "Courier")
    for i, key in enumerate(["Reviewer", "Sample ID", "Stock", "Date"]):
        x = 40 + 270 * (i % 2)
        y = 609 - 33 * (i // 2)
        label(x, y, key)
        line(x + 68, x + 257, y - 2)
    label(40, 532, "MEASURE THE BOUND COPY", 11, "Helvetica-Bold")
    for x, value in zip(
        [40, 160, 294, 437], ["Dimension", "Target", "Measured", "Allowed variance"], strict=True
    ):
        label(x, 507, value, 10, "Helvetica-Bold")
    for i, (k, v) in enumerate(
        zip(
            ["Trim width", "Trim height", "Spine"],
            [*row["trim_mm"], row["geometry"]["spine"]],
            strict=True,
        )
    ):
        y = 480 - 25 * i
        label(40, y, k)
        label(160, y, f"{v:.3f} mm")
        for x in (294, 437):
            line(x, x + 88, y - 2)
            label(x + 92, y, "mm")
    label(
        40,
        404,
        "Use the printer's tolerances. Verify spine width against the stock-specific template.",
        10,
    )
    label(40, 363, "INSPECT BOTH SIDES", 11, "Helvetica-Bold")
    for j, name in enumerate(
        [
            "Bleed and exposed paper at the corners",
            "Front to back registration and crop",
            "Color and shadow detail under neutral light",
            "Spine alignment, hinges and gutter",
            "Page order, blanks, legibility and folios",
        ]
    ):
        y = 336 - 24 * j
        label(40, y, name)
        for i, t in enumerate(("Pass", "Fail", "Unchecked")):
            x = 336 + i * 73
            c.rect(x, y, 8, 8)
            label(x + 13, y, t, 9)
    label(
        40,
        202,
        "Pages to inspect closely: "
        + (", ".join(map(str, row["inspect_pages"][:16])) or "all pages"),
        10,
        "Helvetica-Bold",
    )
    label(40, 175, "Notes")
    line(85, 572, 172)
    line(40, 572, 141)
    label(40, 106, "100 mm scale check   /   print this sheet at actual size", 10)
    line(40, 40 + 100 * mm, 86)
    for j in range(11):
        c.line(40 + j * 10 * mm, 80, 40 + j * 10 * mm, 92)
    label(
        40,
        46,
        "Local inspection record only. Check the current vendor template and review every printer warning.",
        9,
    )
    c.showPage()
    c.save()
    return buf.getvalue()


def record(folder, obs, *, specification=None):
    """Append outside the immutable folder. Verify the pair again before recording."""
    from ..output import LOCK
    from .publishing import read, verify_folder

    with LOCK:
        revision = verify_folder(folder)
        production = read(folder / "production/production.json")
        row = production.get("printers", {}).get(obs.printer)
        require(
            row and row.get("proof_id") == identify(obs.printer, row, production["revision"]),
            "proof",
            "Build a ticket for this printer",
        )
        result = assess(row, obs)
        validate(folder, revision, records(folder))
        entry = dict(
            revision=revision,
            observation=obs.model_dump(),
            result=result,
            recorded=datetime.now(timezone.utc).isoformat(),
        )
        if specification is not None:
            entry["specification"] = specification
        directory = folder.parent / "inspections" / folder.name
        require(
            directory.resolve() == directory.absolute(), "path", "Use a local inspection directory"
        )
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (digest(entry) + ".json")
        with path.open("x", encoding="utf-8") as f:
            import json

            json.dump(entry, f, ensure_ascii=False, indent=2)
        return entry


def records(folder):
    path = folder.parent / "inspections" / folder.name
    if not path.exists():
        return []
    require(path.resolve() == path.absolute(), "path", "Use a local inspection directory")
    results = []
    for f in path.glob("*.json"):
        require(f.is_file() and not f.is_symlink(), "path", "Choose local sample records")
        entry = strict_load(f.read_bytes())
        require(digest(entry) == f.stem, "inspection", "Sample record was modified")
        results.append(entry)
    return sorted(results, key=lambda q: q["recorded"], reverse=True)


def verify_pair(key, row, folder, revision):
    """Reopen the delivered files independently of the in-memory page geometry."""
    from pypdf import PdfReader

    from .printers import PROFILES, media, within

    spec = PROFILES[key]
    bleed = spec["bleed_mm"] * mm
    w, h = (v * mm for v in row["trim_mm"])
    g = row["geometry"]
    width, height = 2 * w + g["spine"] * mm + 2 * bleed, h + 2 * bleed
    require(
        row["bleed_mm"] == spec["bleed_mm"] == g["edge"]
        and row["gutter_bleed"] == spec["gutter_bleed"]
        and g["spine"] > 0
        and within([width, height], [g["width"] * mm, g["height"] * mm]),
        "printer",
        "Check wrap, bleed and spine dimensions",
    )

    def reopen(name, count):
        path = folder / (name + ".pdf")
        require(
            path.is_file() and not path.is_symlink(), "printer", "Missing print file", file=name
        )
        data = path.read_bytes()
        require(digest(data) == row[name + "_sha256"], "stale", "Printer files have changed")
        doc = PdfReader(BytesIO(data))
        require(len(doc.pages) == count, "printer", "Check page count", file=name)
        return doc

    def check(page, bounds, trim, name, n):
        require(
            not page.rotation
            and page.user_unit == 1
            and not page.get("/Annots")
            and within(page.trimbox, trim)
            and all(within(box, bounds) for box in (page.mediabox, page.cropbox, page.bleedbox)),
            "printer",
            "Check physical sheet size, trim, bleed and annotations",
            file=name,
            page=n,
        )

    wrap = reopen("wrap", 1)
    check(
        wrap.pages[0],
        [0, 0, width, height],
        [bleed, bleed, width - bleed, height - bleed],
        "wrap",
        1,
    )
    if not row["checked_pages"]:
        require(
            not row.get("proof_id")
            and not (folder / "interior.pdf").exists()
            and not (folder / "ticket.pdf").exists(),
            "printer",
            "Unexpected withheld pair",
        )
        return dict(status="Interior withheld", pages=0, wrap=True)
    require(
        row["pages"] == row["checked_pages"]
        and row["pages"] > 0
        and row.get("proof_id") == identify(key, row, revision),
        "stale",
        "Wrong printer, edition or print pair",
    )
    doc = reopen("interior", row["pages"])
    for n, page in enumerate(doc.pages, 1):
        x, y = map(float, page.trimbox.lower_left)
        trim = [x, y, x + w, y + h]
        check(page, media(trim, bleed, spec["gutter_bleed"], n), trim, "interior", n)
    ticket_path = folder / "ticket.pdf"
    require(
        ticket_path.is_file() and not ticket_path.is_symlink(),
        "printer",
        "Missing inspection ticket",
    )
    pages = PdfReader(BytesIO(ticket_path.read_bytes())).pages
    require(
        len(pages) == 1 and row["proof_id"] in pages[0].extract_text(),
        "printer",
        "Wrong inspection ticket",
    )
    return dict(status="Geometry verified", pages=row["pages"], wrap=True, ticket=True)


def validate(folder, revision, history):
    """Keep failures visible across samples and never promote a file check to a physical pass."""
    production = strict_load((folder / "production/production.json").read_bytes())
    printers = production.get("printers", {})
    latest = {key: {} for key in printers}
    for item in history:
        obs = Observation.model_validate(item["observation"])
        require(
            item["revision"] == revision
            and obs.printer in printers
            and item["result"] == assess(printers[obs.printer], obs),
            "inspection",
            "Sample or assessment does not match this revision",
        )
        latest[obs.printer].setdefault(obs.sample.strip(), item["result"]["status"])
    summary = {}
    for key, row in printers.items():
        if row.get("checked_pages") and not row.get("proof_id"):
            summary[key] = dict(files="Rebuild for tickets", physical="Unavailable")
            continue
        files = verify_pair(key, row, folder / "production/printers" / key, production["revision"])
        states = latest[key]
        physical = "Awaiting bound copy" if row["checked_pages"] else "Unavailable"
        if states:
            physical = next(
                s for s in ["Rework", "Incomplete", "Sample checks passed"] if s in states.values()
            )
        summary[key] = dict(
            files=files["status"],
            physical=physical,
            samples=states,
            warnings=row["issues"],
            inspect_pages=row.get("inspect_pages", []),
        )
    return summary
