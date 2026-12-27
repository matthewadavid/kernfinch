"""A single-sided actual-size sheet and measurements from a local output device."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import Field
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from .brandbook import write
from .identity import Hash
from .samples import Result

PAPER = {"letter": (612, 792), "a4": (210 * mm, 297 * mm)}
RULER = 100


class Measurement(Model):
    sheet_sha256: Hash
    device: str = Field(min_length=1, max_length=100)
    stock: str = Field("", max_length=100)
    visual: Result = "unchecked"
    reviewer: str = Field(min_length=1, max_length=90)
    horizontal_mm: float | None = Field(None, gt=0, le=200)
    vertical_mm: float | None = Field(None, gt=0, le=200)
    tolerance_mm: float | None = Field(None, ge=0, le=5)
    fine_type: Result = "unchecked"
    corners: Result = "unchecked"
    neutrals: Result = "unchecked"
    color: Result = "unchecked"
    notes: str = Field("", max_length=1200)


def render(paper: Literal["letter", "a4"] = "letter"):
    require(paper in PAPER, "paper", "Choose Letter or A4")
    output = BytesIO()
    w, h = PAPER[paper]
    c = Canvas(output, pagesize=(w, h), invariant=1, pageCompression=1)
    c.setTitle("Kernfinch 2.3 / print scale and detail")
    c.translate((w - 612) / 2, (h - 792) / 2)
    green = "#143D33"
    ink = "#121817"

    def text(x, y, s, size=10, font="Helvetica", color=ink):
        c.setFillColor(HexColor(color))
        c.setFont(font, size)
        c.drawString(x, y, s)

    def line(x, y, u, v, thick=0.5, color=ink):
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(thick)
        c.line(x, y, u, v)

    for i in [-1, 1]:
        for j in [-1, 1]:
            x, y = 306 + i * 260, 396 + j * 348
            line(x - 6, y, x + 6, y, 0.7)
            line(x, y - 6, x, y + 6, 0.7)
    text(65, 738, "K E R N F I N C H     /     2 . 3", 10, "Helvetica-Bold", green)
    text(404, 738, "US LETTER" if paper == "letter" else "A4", 9, "Helvetica-Bold", green)
    text(473, 738, "ACTUAL SIZE", 9, "Helvetica-Bold", green)
    text(56, 695, "Print scale and detail", 28, "Times-Bold", green)
    text(
        56,
        671,
        "Print one side at 100%. Disable fit, shrink and borderless expansion. Use a separate metric ruler.",
    )
    line(56, 654, 556, 654, 0.7, green)
    text(56, 633, "01    MEASURE BOTH AXES", 10, "Helvetica-Bold", green)
    text(56, 612, "Measure between the centers of the long end marks.", 10)
    x0, y0 = 76, 301
    for vert in (False, True):

        def point(at, offset, vertical=vert):
            return (x0 + offset, y0 + at * mm) if vertical else (x0 + at * mm, y0 + offset)

        line(*point(0, 0), *point(RULER, 0), 0.6)
        for i in range(RULER + 1):
            length = 12 if i in (0, 100) else 7 if i % 10 == 0 else 4 if i % 5 == 0 else 2
            line(*point(i, -length), *point(i, length), 0.6 if i % 10 == 0 else 0.3)
            if i % 20 == 0 and i:
                x, y = point(i, 0)
                text(x - 29 if vert else x - 6, y - 3 if vert else y - 24, str(i), 8)
    text(57, 279, "0", 8)
    text(118, 564, "Horizontal", 10, "Helvetica-Bold")
    text(118, 535, "Vertical", 10, "Helvetica-Bold")
    for y in (564, 535):
        line(184, y - 2, 250, y - 2)
        text(256, y, "mm    /    target 100 mm", 10)
    text(118, 496, "Small type", 11, "Helvetica-Bold", green)
    for i, size in enumerate((7, 8, 9, 10, 11, 12)):
        y = 475 - i * 22
        text(118, y, f"{size} pt", 8)
        text(154, y, "The finch crossed the field.  018  B8  Il1", size, "Times-Roman", "#000000")
    text(118, 333, "Check the smallest line you can read cleanly.", 9)
    text(393, 580, "Line detail", 11, "Helvetica-Bold", green)
    for i, size in enumerate((0.25, 0.5, 0.75, 1)):
        y = 554 - i * 21
        line(393, y, 501, y, size, "#000000")
        text(510, y - 3, f"{size:g} pt", 9)
    text(393, 454, "Tone steps", 11, "Helvetica-Bold", green)
    for i, level in enumerate((0, 5, 10, 20, 35, 50, 65, 80, 90, 95, 100)):
        x = 393 + i * 14.6
        c.setFillGray(1 - level / 100)
        c.rect(x, 417, 14.6, 20, fill=1, stroke=0)
    text(393, 402, "Paper", 8)
    text(461, 402, "50%", 8)
    text(533, 402, "Solid", 8)
    text(393, 366, "Color and banding", 11, "Helvetica-Bold", green)
    for i, col in enumerate(["#00A8BC", "#D61D73", "#F2CA12", "#D65925", "#467644", "#343379"]):
        c.setFillColor(HexColor(col))
        c.rect(393 + i * 27, 330, 25, 21, fill=1, stroke=0)
    text(393, 309, "Look for gaps and horizontal streaks.", 9)
    text(393, 293, "Visual check only. No color standard.", 9)
    line(56, 258, 556, 258, 0.7, green)
    text(56, 236, "02    RECORD THE PRINTED RESULT", 10, "Helvetica-Bold", green)
    for x, y, title, span in [
        (56, 210, "Printer", 190),
        (320, 210, "Stock", 178),
        (56, 184, "Reviewer", 190),
        (320, 184, "Date", 178),
    ]:
        text(x, y, title)
        line(x + 54, y - 1, x + 54 + span, y - 1)
    for j, label in enumerate(
        ("Four crosses visible", "Small type clear", "Tones distinct", "Colors complete")
    ):
        x = 56 + j * 128
        c.setStrokeColor(HexColor(ink))
        c.setLineWidth(0.6)
        c.rect(x, 150, 9, 9)
        text(x + 14, 151, label, 9)
    text(56, 123, "Notes")
    line(94, 121, 556, 121)
    text(
        56,
        89,
        "This sheet tests local output. A bound copy is required to check trim, registration and binding.",
        10,
    )
    text(
        65,
        50,
        "PRINT CHECK     /     KF 2.3     /     " + paper.upper(),
        8,
        "Helvetica-Bold",
        green,
    )
    text(428, 50, "ONE SHEET    /    1 OF 1", 8, "Helvetica-Bold", green)
    c.showPage()
    c.save()
    return output.getvalue()


def assess(m):
    require(
        all(k.strip() for k in (m.device, m.reviewer)),
        "device",
        "Identify the device and reviewer",
    )
    axes = (m.horizontal_mm, m.vertical_mm, m.tolerance_mm)
    measured = all(value is not None for value in axes)
    require(
        (measured and m.stock.strip())
        or (all(value is None for value in axes) and m.visual != "unchecked"),
        "device",
        "Enter stock, both measurements and a tolerance, or record a visual check alone",
    )
    delta = (
        {k: round(getattr(m, k + "_mm") - RULER, 5) for k in ("horizontal", "vertical")}
        if measured
        else {}
    )
    failures = [k for k, d in delta.items() if abs(d) > m.tolerance_mm]
    if m.visual == "fail":
        failures.append("visual")
    checks = ("corners", "fine_type", "neutrals", "color")
    failures.extend(k for k in checks if getattr(m, k) == "fail")
    pending = [k for k in checks if getattr(m, k) == "unchecked"]
    if not measured:
        pending.extend(["horizontal_mm", "vertical_mm", "tolerance_mm"])
    status = "Incomplete" if pending else "Local checks passed"
    if not measured:
        status = "Visual pass, scale pending"
    return dict(
        status="Recheck device" if failures else status,
        errors_mm=delta,
        failures=failures,
        unchecked=pending,
    )


def create(out, paper="letter"):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Use a new test folder")
    data = render(paper)
    doc = PdfReader(BytesIO(data), strict=True)
    require(
        len(doc.pages) == 1
        and all(
            abs(float(a) - b) < 0.01
            for a, b in zip(doc.pages[0].mediabox, [0, 0, *PAPER[paper]], strict=True)
        ),
        "paper",
        "Unexpected test page geometry",
    )
    manifest = dict(paper=paper, sheet_sha256=digest(data), target_mm=RULER)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp) / "kit"
        root.mkdir()
        (root / "sheet.pdf").write_bytes(data)
        write(root / "kit.json", manifest)
        write(
            root / "measurement.json",
            dict(
                sheet_sha256=manifest["sheet_sha256"],
                device="",
                stock="",
                visual="unchecked",
                reviewer="",
                horizontal_mm=None,
                vertical_mm=None,
                tolerance_mm=None,
                fine_type="unchecked",
                corners="unchecked",
                neutrals="unchecked",
                color="unchecked",
                notes="",
            ),
        )
        root.rename(out)
    return dict(**manifest, path=str(out / "sheet.pdf"), status="Awaiting measurement")


def check(folder, measurement=None):
    folder = Path(folder).resolve()
    require(
        all(
            (folder / name).is_file() and not (folder / name).is_symlink()
            for name in ("kit.json", "sheet.pdf")
        ),
        "path",
        "Use a local scale kit",
    )
    kit = strict_load((folder / "kit.json").read_bytes())
    sha = digest((folder / "sheet.pdf").read_bytes())
    require(
        sha == kit["sheet_sha256"] == digest(render(kit["paper"])) and kit["target_mm"] == RULER,
        "stale",
        "Use the unchanged scale sheet",
    )
    ledger = folder / "measurements"
    require(not ledger.is_symlink(), "path", "Use a local measurement directory")
    with LOCK:
        history = []
        for f in ledger.glob("*.json"):
            require(f.is_file() and not f.is_symlink(), "path", "Use local records")
            entry = strict_load(f.read_bytes())
            m = Measurement.model_validate(entry["measurement"])
            require(
                f.stem == digest(entry) and m.sheet_sha256 == sha and entry["result"] == assess(m),
                "stale",
                "Invalid test record",
            )
            history.append(entry)
        if measurement:
            require(
                measurement.sheet_sha256 == sha, "stale", "Measurements belong to another sheet"
            )
            entry = dict(
                recorded=datetime.now(timezone.utc).isoformat(),
                measurement=measurement.model_dump(),
                result=assess(measurement),
            )
            ledger.mkdir(exist_ok=True)
            write(ledger / (digest(entry) + ".json"), entry)
            history.append(entry)
        history.sort(key=lambda r: r["recorded"], reverse=True)
        return dict(
            **kit,
            status=history[0]["result"]["status"] if history else "Awaiting measurement",
            measurements=history,
            scope="Single-sheet device check only. Inspect a bound copy separately.",
        )
