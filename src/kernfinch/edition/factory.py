"""Read physical cover dimensions from a single supplier sheet and check a local edition."""

import re
import zlib
from io import BytesIO
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import pypdfium2 as pdf
from pydantic import Field
from pypdf import PdfReader, PdfWriter
from pypdf.generic import EncodedStreamObject
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from .bound import Review, Specification, form
from .brandbook import write
from .color import art_reader
from .identity import Hash
from .production import Binding, cover, load_cover
from .samples import Printer

Size = Annotated[list[Annotated[float, Field(gt=0, le=2000)]], Field(min_length=2, max_length=2)]


class Sheet(Model):
    binding: Literal["paperback", "hardcover", "jacket"]
    document_mm: Size
    trim_mm: Size
    spine_mm: float = Field(gt=0, le=100)
    edge_mm: float = Field(gt=0, le=40)
    safety_mm: float = Field(gt=0, le=40)

    flap_mm: float | None = Field(None, ge=35, le=125)
    hinge_mm: float | None = Field(None, ge=0, le=22)
    overhang_mm: float | None = Field(None, ge=0, le=10)

    @property
    def kind(self):
        return "collector" if self.binding == "jacket" else self.binding

    def fit(self, original):
        width, height = self.document_mm
        w, h = self.trim_mm
        case = self.binding != "paperback"
        jacket = self.binding == "jacket"
        require(
            jacket == (self.flap_mm is not None), "template", "Specify equal flaps for jackets only"
        )
        if jacket:
            require(
                self.hinge_mm is not None and self.overhang_mm is not None,
                "template",
                "Specify the jacket hinge and overhang independently",
            )
        require(
            case or self.hinge_mm is self.overhang_mm is None,
            "template",
            "Case dimensions on paperback",
        )
        flap = self.flap_mm or 0
        edge = self.edge_mm
        over = (height - h - 2 * edge) / 2 if case else 0
        hinge = (width - self.spine_mm - 2 * (edge + flap + w + over)) / 2 if case else 0
        require(min(w, h) > 2 * self.safety_mm, "template", "Check the safety inset")
        data = original.model_dump()
        if case:
            require(
                (self.hinge_mm is None or abs(hinge - self.hinge_mm) <= 0.005)
                and (self.overhang_mm is None or abs(over - self.overhang_mm) <= 0.005),
                "template",
                "Declared hinge or overhang conflicts with the sheet",
            )
            data.update(
                overhang_mm=round(over, 5),
                hinge_mm=round(hinge, 5),
                turn_in_mm=original.turn_in_mm if jacket else edge,
                case_spine_mm=self.spine_mm,
            )
            if jacket:
                data.update(flap_mm=flap, bleed_mm=edge)
        else:
            data.update(bleed_mm=edge, spine_mm=self.spine_mm)
        binding = Binding.model_validate(data)
        geometry = binding.dimensions(self.kind, self.trim_mm, 1)
        require(
            matches(self.document_mm, [geometry["width"], geometry["height"]]),
            "template",
            "Panel geometry disagrees with the template",
        )
        return binding, geometry


class Stock(Model):
    template_sha256: Hash
    printer: Printer
    reference: str = Field(pattern=r"\S", max_length=150)
    name: str = Field(pattern=r"\S", max_length=120)
    pages: int = Field(ge=1, le=1024)
    caliper_mm: float = Field(ge=0.02, le=0.5)
    allowance_mm: float = Field(ge=0, le=30)
    trim_tolerance_mm: float = Field(ge=0, le=10)
    spine_tolerance_mm: float = Field(ge=0, le=10)
    fold_tolerance_mm: float | None = Field(None, ge=0, le=10)
    sheet: Sheet | None = None

    def estimate(self):
        return round(ceil(self.pages / 2) * self.caliper_mm + self.allowance_mm, 4)


def matches(a, b):
    return all(abs(x - y) <= 0.01 for x, y in zip(a, b, strict=True))


def extract(data, stock):
    require(
        not stock or stock.template_sha256 == digest(data),
        "template",
        "Use a stock record for this exact template PDF",
    )
    reader = PdfReader(BytesIO(data))
    require(
        not reader.is_encrypted and len(reader.pages) == 1,
        "template",
        "Use one unencrypted cover sheet",
    )
    page = reader.pages[0]
    box = page.mediabox
    actual = [float(box.width) / mm, float(box.height) / mm]
    require(
        not page.rotation
        and page.user_unit == 1
        and matches(list(map(float, box)), list(map(float, page.cropbox)))
        and matches([float(box.left), float(box.bottom)], [0, 0]),
        "template",
        "Use an unrotated, uncropped sheet with an unscaled origin",
    )
    text = " ".join((page.extract_text() or "").split())
    sheet = stock.sheet if stock else None
    case = "Wraparound Area" in text
    jacket = "Jacket Template" in text or "Flap Size" in text
    bleed = "Bleed Area" in text
    automatic = "Document Size" in text and "Finished Size" in text and (case or bleed)
    require(
        not (automatic and case and (bleed or jacket)), "template", "Conflicting binding labels"
    )
    if automatic:

        def single(pattern):
            rows = re.findall(pattern, text, re.I)
            require(
                len(rows) == 1,
                "template",
                "Check the supplier's metric labels for duplicates or omissions",
            )
            return rows[0]

        def size(label):
            return list(
                map(float, single(label + r"\s+[^/]{1,65}/\s*([\d.]+)\s*[x×]\s*([\d.]+)\s*mm\b"))
            )

        def dim(label):
            return float(single(label + r"\s+([0-9.]+)\s*mm\b"))

        document = size("Document Size")
        trim = size("Finished Size")
        edge = dim("Wraparound Area" if case else r"Bleed Area\s*[-–—]\s*Trimmed off after print")
        spine = dim(r"Spine\s*[-–—]\s*Keep content central and avoid the edges")
        extra = {}
        if jacket:
            flap = float(single(r"Flap Size\s+[^/]{1,35}/\s*([\d.]+)\s*mm\b"))
            # Metric sheets specify the turn at the fore edge. Keep it distinct
            # from the remaining allowance on the spine side of the board.
            turn = dim(r"Fold\s*[-–—]\s*Where the jacket wraps around the front cover")
            overhang = (document[1] - trim[1] - 2 * edge) / 2
            require(
                abs(turn - overhang) <= 0.01,
                "template",
                "Asymmetric jacket fold requires manual interpretation",
            )
            hinge = (document[0] - spine) / 2 - edge - flap - trim[0] - overhang
            extra = dict(flap_mm=flap, overhang_mm=round(overhang, 5), hinge_mm=round(hinge, 5))
        parsed = Sheet(
            binding="hardcover" if case else "jacket" if jacket else "paperback",
            document_mm=document,
            trim_mm=trim,
            spine_mm=spine,
            edge_mm=edge,
            **extra,
            safety_mm=dim(
                r"Safety Margin\s*[-–—]\s*Content close to the edge could be trimmed off"
            ),
        )
        require(
            sheet is None or sheet == parsed,
            "template",
            "Supplied data conflicts with printed dimensions",
        )
        sheet = parsed
    require(
        sheet,
        "template",
        "Provide a hash-linked stock record with explicit sheet dimensions for this PDF",
        sha256=digest(data),
        schema=Stock.model_json_schema(),
    )
    require(
        matches(actual, sheet.document_mm),
        "template",
        "PDF media size disagrees with the supplier dimensions",
    )
    return sheet, automatic


def complete_flate(payload):
    """Complete only a missing four-byte zlib trailer on a finished PDF stream."""
    decoder = zlib.decompressobj()
    try:
        plain = decoder.decompress(payload, 32 * 1024 * 1024)
        if decoder.eof or decoder.unconsumed_tail:
            return payload
        trailer = zlib.adler32(plain).to_bytes(4, "big")
        if decoder.decompress(trailer, 1) or not decoder.eof or decoder.unused_data:
            return payload
    except zlib.error:
        return payload
    return payload + trailer


def guides(sheet, g, data):
    """Keep crop and safety annotations out of the clean wrap."""
    buffer = BytesIO()
    c = Canvas(buffer, pagesize=tuple(x * mm for x in sheet.document_mm), invariant=1)
    c.scale(mm, mm)
    c.setLineWidth(0.25)
    edge = g["edge"]
    if g["flap"]:
        c.setStrokeColor("#00c6cf")
        s = sheet.safety_mm
        require(g["flap"] > 2 * s, "template", "No space inside flap safety")
        for x in (edge, g["front_x"] + g["panel_w"]):
            c.rect(x + s, edge + s, g["flap"] - 2 * s, g["panel_h"] - 2 * s)
    c.setStrokeColor("#ed135b")
    c.setDash(2, 1)
    for x in folds(g):
        c.line(x, 0, x, g["height"])
    c.setDash()
    for x in [edge + g["flap"], g["front_x"]]:
        for delta, color in [(0, "#ed135b"), (sheet.safety_mm, "#00c6cf")]:
            c.setStrokeColor(color)
            c.rect(x + delta, edge + delta, g["panel_w"] - 2 * delta, g["panel_h"] - 2 * delta)
    c.setStrokeColor("#ed135b")
    c.rect((g["width"] - g["spine"]) / 2, edge, g["spine"], g["panel_h"])
    c.setFillColor("#ed135b")
    c.setFont("Helvetica-Bold", 2.4)
    c.drawCentredString(g["width"] / 2, g["height"] / 2, "INSPECTION ONLY")
    c.save()
    writer = PdfWriter()
    writer.add_page(PdfReader(BytesIO(data)).pages[0]).merge_page(PdfReader(buffer).pages[0])
    # Some supplier font and image streams omit Adler-32. Work only on the
    # cloned, encoded streams so predictors and the original file stay intact.
    for obj in writer._objects:
        if isinstance(obj, EncodedStreamObject) and obj.get("/Filter") == "/FlateDecode":
            obj._data = complete_flate(obj._data)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def compare(library, book, sheet, stock, result, files, art=None, framed=False):
    from .printpdf import compose_edition
    from .publishing import entries, read, sample_status, verify_catalog
    from .qualification import assess_pair, coverage, interior_holds

    library = Path(library).resolve()
    verify_catalog(library)
    config = read(library / "catalog.json")
    require(book in config, "book", "Select a current edition")
    folder = entries(library, book)[-1]
    state = sample_status(folder)
    root = Path(config[book]["root"])
    source = coverage(root, folder)
    production = read(folder / "production/production.json")
    current = Binding.model_validate(production["settings"])
    design = read(folder / "design.json")
    report = read(folder / "report.json")
    front = production["editions"]["digital"]["geometry"]
    trim = [front["width"], front["height"]]
    holds = result["holds"]
    result.update(book=book, revision=state["revision"], pages=source["pages"], trim_mm=trim)
    if not matches(trim, sheet.trim_mm):
        holds.append("Edition trim differs from the template")
    if stock and source["pages"] != stock.pages:
        holds.append("Edition page count differs from the stock record")
    if holds:
        return
    binding, g = sheet.fit(current)
    e, r = compose_edition(root, design)
    require(r["revision"] == report["revision"], "stale", "Rebuild the edition first")
    image, sha = load_cover(e, binding)
    require(sha == production["art_sha256"], "stale", "Cover artwork changed")
    if sheet.binding == "paperback":
        from .printers import PROFILES

        minimum = PROFILES[stock.printer]["spine_min"]
        g["allow_spine"] = not minimum or stock.pages >= minimum
    illustration = None
    if art:
        illustration, result["art_sha256"] = image_reader(art)
    data, ppi = cover(e, sheet.kind, g, binding, image, illustration=illustration, framed=framed)
    result["preflight"] = audit(data, g, sheet.safety_mm)
    if result["preflight"]["unsafe_glyphs"]:
        holds.append("Live type outside the safety area")
    if ppi is not None and ppi < 300:
        holds.append("Illustration below 300 ppi")
    result["folds_mm"] = folds(g)
    files["wrap.pdf"] = data
    files["guides.pdf"] = guides(sheet, g, data)
    result.update(wrap_sha256=digest(data), ppi=ppi, settings=binding.model_dump())
    if sheet.binding != "paperback":
        result["inspection"] = (
            "Inspect the finished case and each fold against the supplied template."
        )
        if stock.fold_tolerance_mm is None:
            holds.append("Confirm the supplier fold tolerance")
        holds.extend(interior_holds(report, source))
        pages = printed(folder, stock.printer)
        if pages is None:
            holds.append("Missing interior")
        if not holds:
            result["fit_form"] = fit_form(
                book, state["revision"], stock, sheet, g, data, digest(pages)
            )
            files["interior.pdf"] = pages
        holds.append("Confirm supplier folds, board fit and bound sample")
        return
    key = stock.printer
    row = state["printers"].get(key)
    if (
        not row
        or not matches([row["geometry"]["spine"], row["bleed_mm"]], [sheet.spine_mm, sheet.edge_mm])
        or digest(data) != row["wrap_sha256"]
    ):
        holds.append("Rebuild the selected paperback pair with the exact supplier wrap")
        return
    pair = assess_pair(key, row, state["validation"][key], report, source)
    holds.extend(pair["hold"])
    if not holds:
        spec = Specification(
            template_reference=stock.reference + " / " + stock.template_sha256,
            binding="paperback",
            stock=stock.name,
            pages=stock.pages,
            trim_mm=sheet.trim_mm,
            spine_mm=sheet.spine_mm,
            trim_tolerance_mm=stock.trim_tolerance_mm,
            spine_tolerance_mm=stock.spine_tolerance_mm,
        )
        review = Review.model_validate(form(book, state["revision"], key, row["proof_id"]))
        review.specification = spec
        result["review"] = review.model_dump()


def measure(template, spec=None, library=None, book=None, out=None, art=None, framed=False):
    require(not framed or art, "art", "Select artwork for the framed treatment")
    require(not art or library, "art", "Select a library and book for an illustrated cover")
    require(bool(library) == bool(book), "template", "Supply both library and book for a fit check")
    require(template.stat().st_size <= 50_000_000, "template", "Choose a PDF under 50 MB")
    data = template.read_bytes()
    stock = Stock.model_validate(strict_load(spec.read_bytes())) if spec else None
    sheet, automatic = extract(data, stock)
    binding, g = sheet.fit(Binding())
    holds = []
    result = dict(
        framed=framed,
        template_sha256=digest(data),
        method="Metric wrap labels" if automatic else "Manual specification and measured media",
        sheet=sheet.model_dump(),
        geometry=g,
        holds=holds,
        physical="Awaiting bound copy",
        scope="Local cover proof. Symmetric case overhang and hinge are inferred. Check panels, safety, barcode, spine and stock with the printer.",
    )
    if sheet.binding == "hardcover" or (automatic and sheet.binding == "jacket"):
        result["inferred_overhang_mm"] = binding.overhang_mm
        result["inferred_hinge_mm"] = binding.hinge_mm
    if not stock:
        holds.append("Awaiting edition-specific supplier stock and tolerances")
    else:
        estimated = stock.estimate()
        delta = round(estimated - sheet.spine_mm, 4)
        result.update(stock=stock.model_dump(), estimated_spine_mm=estimated, delta_mm=delta)
        if abs(delta) > stock.spine_tolerance_mm:
            holds.append("Stock and supplier spine differ beyond tolerance")
    files = {}
    with LOCK:
        if library:
            compare(library, book, sheet, stock, result, files, art, framed)
        if out:
            require(
                not out.exists() and not out.is_symlink(),
                "exists",
                "Choose a new inspection folder",
            )
            require(
                not library or not out.resolve().is_relative_to(Path(library).resolve() / "books"),
                "path",
                "Keep cover studies outside saved book revisions",
            )
            out.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=out.parent) as temp:
                dest = Path(temp) / "review"
                dest.mkdir()
                (dest / "supplier.pdf").write_bytes(data)
                for name, payload in files.items():
                    (dest / name).write_bytes(payload)
                if "fit_form" in result:
                    write(dest / "fit.json", result["fit_form"])
                if "review" in result:
                    write(dest / "review.json", result["review"])
                write(dest / "measurement.json", result)
                dest.rename(out)
    return result


def folds(g):
    x = g["edge"] + g["flap"]
    a = x + g["panel_w"]
    b = a + g["hinge"]
    values = [a, b, b + g["spine"], g["front_x"]]
    if g["flap"]:
        values.extend([x, g["front_x"] + g["panel_w"]])
    return sorted(set(round(v, 5) for v in values))


def image_reader(path):
    require(path.stat().st_size <= 100_000_000, "art", "Use artwork under 100 MB")
    raw = path.read_bytes()
    return art_reader(raw, path.name), digest(raw)


def audit(data, g, safety):
    """Reopen the actual PDF, including trim and bleed boxes. Check printed glyph bounds."""
    reader = PdfReader(BytesIO(data))
    page = reader.pages[0]
    w, h, edge = g["width"], g["height"], g["edge"]
    for box, margin in [(page.mediabox, 0), (page.bleedbox, 0), (page.trimbox, edge)]:
        require(
            matches([float(v) / mm for v in box], [margin, margin, w - margin, h - margin]),
            "cover",
            "Wrong PDF production boxes",
        )
    x = edge + g["flap"]
    back = x + g["panel_w"]
    spine = back + g["hinge"]
    front = g["front_x"]
    intervals = [(x, back), (front, front + g["panel_w"])]
    if g["flap"]:
        intervals.extend([(edge, x), (front + g["panel_w"], w - edge)])
    intervals.append((spine, spine + g["spine"]))
    bad = checked = 0
    with pdf.PdfDocument(data) as doc:
        page = doc[0]
        chars = page.get_textpage()
        try:
            for i in range(chars.count_chars()):
                if not chars.get_text_range(i, 1).strip():
                    continue
                left, bottom, right, top = (v / mm for v in chars.get_charbox(i))
                checked += 1
                if (
                    bottom < edge + safety
                    or top > h - edge - safety
                    or not any(left >= a + safety and right <= b - safety for a, b in intervals)
                ):
                    bad += 1
        finally:
            chars.close()
            page.close()
    require(checked, "cover", "Expected live cover lettering")
    return dict(
        document_mm=[w, h],
        trim_mm=[round(w - 2 * edge, 5), round(h - 2 * edge, 5)],
        safety_mm=safety,
        glyphs=checked,
        unsafe_glyphs=bad,
    )


def printed(folder, printer):
    """The pages made for a printer, or None when they were withheld."""
    path = folder / "production/printers" / printer / "interior.pdf"
    return path.read_bytes() if path.is_file() else None


def fit_form(book, revision, stock, sheet, g, data, interior):
    facts = dict(
        book=book,
        revision=revision,
        stock=stock.model_dump(),
        sheet=sheet.model_dump(),
        wrap=digest(data),
        interior=interior,
        folds_mm=folds(g),
    )
    return dict(facts=facts, proof_id=digest(facts), observation=None)


class FitReading(Model):
    reviewer: str = Field(pattern=r"\S", max_length=120)
    inspected_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    stock_confirmed: bool
    trim_mm: Size
    spine_mm: float = Field(gt=0, le=120)
    folds_mm: list[float] = Field(min_length=2, max_length=6)
    opens_flat: bool
    boards_and_joints_fit: bool
    type_clear: bool
    color_approved: bool


def inspect_fit(library, folder):
    """Verify the measured pair before assessing a reading. Never approve a release."""
    from datetime import date

    from .publishing import read

    form = read(folder / "fit.json")
    facts = form["facts"]
    require(
        form["proof_id"] == digest(facts)
        and all(
            digest((folder / (key + ".pdf")).read_bytes()) == facts[key]
            for key in ("wrap", "interior")
        ),
        "stale",
        "Use the unchanged proof pair",
    )
    stock = Stock.model_validate(facts["stock"])
    sheet = Sheet.model_validate(facts["sheet"])
    require(sheet.binding != "paperback", "template", "Use bound-check for paperbacks")
    report = read(folder / "measurement.json")
    require(
        report.get("fit_form", {}).get("facts") == facts,
        "stale",
        "Use the matching measurement record",
    )
    from .publishing import entries, sample_status, verify_catalog

    require(re.fullmatch(r"[a-z][a-z0-9-]{0,38}", facts["book"]), "book", "Invalid title ID")
    verify_catalog(library)
    latest = entries(library, facts["book"])[-1]
    require(
        sample_status(latest)["revision"] == facts["revision"]
        and digest(printed(latest, stock.printer) or b"") == facts["interior"],
        "stale",
        "The edition changed after the proof",
    )
    require(
        stock.fold_tolerance_mm is not None
        and facts["folds_mm"] == folds(sheet.fit(Binding())[1])
        and report["template_sha256"] == stock.template_sha256
        and report.get("wrap_sha256") == facts["wrap"]
        and report.get("stock") == facts["stock"]
        and report.get("sheet") == facts["sheet"]
        and report.get("pages") == stock.pages
        and abs(stock.estimate() - sheet.spine_mm) <= stock.spine_tolerance_mm + 1e-7
        and not report["preflight"]["unsafe_glyphs"],
        "sample",
        "Use the original geometry and a supplier fold tolerance",
    )
    template = folder / "supplier.pdf"
    require(
        template.is_file() and not template.is_symlink(),
        "sample",
        "Restore the original supplier sheet or regenerate the proof",
    )
    actual, _ = extract(template.read_bytes(), stock)
    require(
        actual == sheet
        and not audit((folder / "wrap.pdf").read_bytes(), sheet.fit(Binding())[1], sheet.safety_mm)[
            "unsafe_glyphs"
        ],
        "sample",
        "Recheck supplier geometry and live type",
    )
    if form["observation"] is None:
        return dict(physical="Awaiting bound copy", fields=FitReading.model_json_schema())
    obs = FitReading.model_validate(form["observation"])
    require(
        date.fromisoformat(obs.inspected_on) <= date.today(), "sample", "Enter the inspection date"
    )
    expected = facts["folds_mm"]
    require(
        len(expected) == len(obs.folds_mm)
        and all(a < b for a, b in zip(obs.folds_mm, obs.folds_mm[1:])),
        "sample",
        "Measure each fold from the same left origin",
    )
    checks = dict(
        stock=obs.stock_confirmed,
        opens=obs.opens_flat,
        fit=obs.boards_and_joints_fit,
        type=obs.type_clear,
        color=obs.color_approved,
        trim=all(
            abs(a - b) <= stock.trim_tolerance_mm + 1e-7
            for a, b in zip(sheet.trim_mm, obs.trim_mm, strict=True)
        ),
        spine=abs(obs.spine_mm - sheet.spine_mm) <= stock.spine_tolerance_mm + 1e-7,
        folds=all(
            abs(a - b) <= stock.fold_tolerance_mm + 1e-7
            for a, b in zip(expected, obs.folds_mm, strict=True)
        ),
    )
    return dict(
        physical="Sample checks passed" if all(checks.values()) else "Hold",
        checks=checks,
        proof_id=form["proof_id"],
        reviewer=obs.reviewer,
    )


def study(library, book, art, out, framed=False):
    """Build provisional local wraps without inventing a supplier specification."""
    from .printpdf import compose_edition
    from .publishing import entries, read, sample_status, verify_catalog
    from .qualification import coverage

    library = Path(library).resolve()
    require(
        not out.exists() and not out.is_symlink() and not out.resolve().is_relative_to(library),
        "path",
        "Choose a new folder outside the library",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        verify_catalog(library)
        config = read(library / "catalog.json")
        require(book in config, "book", "Select a current edition")
        folder = entries(library, book)[-1]
        root = Path(config[book]["root"])
        source = coverage(root, folder)
        production = read(folder / "production/production.json")
        binding = Binding.model_validate(production["settings"])
        e, r = compose_edition(root, read(folder / "design.json"))
        require(
            r["revision"] == read(folder / "report.json")["revision"],
            "stale",
            "Rebuild the edition first",
        )
        front = production["editions"]["digital"]["geometry"]
        trim = [front["width"], front["height"]]
        picture, sha = image_reader(art)
        dest = Path(tmp) / "study"
        dest.mkdir()
        result = dict(
            book=book,
            revision=sample_status(folder)["revision"],
            framed=framed,
            art_sha256=sha,
            pages=source["pages"],
            trim_mm=trim,
            studies={},
            holds=["Supplier template and stock confirmation", "Physical inspection"],
            scope="Illustrated RGB studies. Verify all folds and any barcode with the printer. Do not submit for production.",
        )
        for label, kind in (
            ("paperback", "paperback"),
            ("hardcover", "hardcover"),
            ("jacket", "collector"),
        ):
            g = binding.dimensions(kind, trim, source["pages"])
            sheet = Sheet(
                binding=label,
                document_mm=[g["width"], g["height"]],
                trim_mm=trim,
                spine_mm=g["spine"],
                edge_mm=g["edge"],
                safety_mm=5,
                flap_mm=g["flap"] or None,
                hinge_mm=g["hinge"] if label != "paperback" else None,
                overhang_mm=binding.overhang_mm if label != "paperback" else None,
            )
            sheet.fit(binding)
            data, ppi = cover(e, kind, g, binding, None, illustration=picture, framed=framed)
            guide = guides(sheet, g, data)
            check = audit(data, g, sheet.safety_mm)
            if ppi < 300:
                result["holds"].append(label + " art below 300 ppi")
            if check["unsafe_glyphs"]:
                result["holds"].append(label + " type crosses a safety boundary")
            result["studies"][label] = dict(
                sheet=sheet.model_dump(),
                wrap_sha256=digest(data),
                guides_sha256=digest(guide),
                folds_mm=folds(g),
                ppi=ppi,
                preflight=check,
            )
            (dest / f"{label}.pdf").write_bytes(data)
            (dest / f"{label}-guides.pdf").write_bytes(guide)
        write(dest / "studies.json", result)
        dest.rename(out)
        return result
