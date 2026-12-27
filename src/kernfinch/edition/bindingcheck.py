"""Compare saved editions with the actual supplier sheets, without scaling either PDF."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader
from reportlab.lib.units import mm

from ..model import digest, require, strict_load
from ..output import LOCK
from .brandbook import write
from .factory import Sheet, Stock, audit, folds, guides, matches, measure
from .publishing import entries, read, sample_status, verify_catalog
from .qualification import coverage


def interior(data, pages, trim):
    doc = PdfReader(BytesIO(data))
    require(len(doc.pages) == pages, "binding", "Wrong interior page count")
    for n, page in enumerate(doc.pages, 1):
        box = page.trimbox
        require(
            not page.rotation
            and page.user_unit == 1
            and matches([float(box.width) / mm, float(box.height) / mm], trim),
            "binding",
            "Unexpected interior trim or scaling",
            page=n,
        )
    return dict(sha256=digest(data), pages=pages, trim_mm=trim)


def differences(actual, requested):
    """Signed deltas. A wider hinge can hide an incorrect spine at equal overall width."""
    keys = ("width", "height", "panel_w", "panel_h", "edge", "spine", "hinge", "front_x", "flap")
    return {
        k: round(actual[k] - requested[k], 5) for k in keys if abs(actual[k] - requested[k]) > 0.01
    }


def compare(library, book, templates, out, stocks=()):
    library, out = Path(library).resolve(), Path(out)
    require(
        not out.exists() and not out.is_symlink() and not out.resolve().is_relative_to(library),
        "path",
        "Choose a new comparison folder outside the library",
    )
    require(1 <= len(templates) <= 32, "template", "Supply one to 32 cover sheets")
    records = {}
    for path in stocks:
        stock = Stock.model_validate(strict_load(path.read_bytes()))
        require(stock.template_sha256 not in records, "template", "Duplicate stock specification")
        records[stock.template_sha256] = path
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        verify_catalog(library)
        config = read(library / "catalog.json")
        require(book in config, "book", "Select a current edition")
        folder = entries(library, book)[-1]
        state = sample_status(folder)
        info = coverage(config[book]["root"], folder)
        production = folder / "production"
        package = read(production / "production.json")
        front = package["editions"]["digital"]["geometry"]
        trim = [front["width"], front["height"]]
        source = interior((folder / "interior.pdf").read_bytes(), info["pages"], trim)
        dest = Path(tmp) / "review"
        dest.mkdir()
        results = []
        seen = set()
        for i, path in enumerate(templates, 1):
            require(path.stat().st_size <= 50_000_000, "template", "Use a PDF under 50 MB")
            data = path.read_bytes()
            sha = digest(data)
            require(sha not in seen, "template", "Repeated supplier PDF")
            seen.add(sha)
            record = records.pop(sha, None)
            measurement = measure(path, record)
            require(measurement["template_sha256"] == sha, "stale", "Supplier PDF changed")
            sheet = Sheet.model_validate(measurement["sheet"])
            stock = Stock.model_validate(measurement["stock"]) if record else None
            saved = package["editions"][sheet.kind]
            holds = list(measurement["holds"])
            wrap = (production / (sheet.kind + ".pdf")).read_bytes()
            expected = saved["sha256"]
            if stock and sheet.binding == "paperback":
                profile = package["printers"].get(stock.printer)
                if not profile or not profile.get("checked_pages"):
                    holds.append("Missing printer-specific pair")
                else:
                    saved = profile
                    wrap = (production / "printers" / stock.printer / "wrap.pdf").read_bytes()
                    expected = profile["wrap_sha256"]
                    if state["validation"][stock.printer]["files"] != "Geometry verified":
                        holds.append("Printer pair has unresolved geometry")
                    if state["validation"][stock.printer]["physical"] == "Rework":
                        holds.append("Physical sample requires rework")
            require(digest(wrap) == expected, "stale", "Rebuild the saved wrap")
            actual = saved["geometry"]
            requested = measurement["geometry"]
            delta = differences(actual, requested)
            if delta:
                holds.append("Rebuild for the supplier dimensions")
            if not matches(trim, sheet.trim_mm):
                holds.append("Interior trim differs from the template")
            if stock and stock.pages != info["pages"]:
                holds.append("Stock page count differs from this revision")
            if sheet.binding != "paperback" and (not stock or stock.fold_tolerance_mm is None):
                holds.append("Confirm fold tolerance and board allowances")
            if actual["estimated"]:
                holds.append("Replace the estimated spine with a confirmed value")
            check = audit(wrap, actual, sheet.safety_mm)
            if check["unsafe_glyphs"]:
                holds.append("Live lettering violates the requested safety margin")
            if saved.get("ppi") is not None and saved["ppi"] < 300:
                holds.append("Check low-resolution cover artwork")
            overlay = guides(sheet, requested, data)
            name = f"{i:02d}-{sheet.binding}-inspection.pdf"
            (dest / name).write_bytes(overlay)
            results.append(
                dict(
                    binding=sheet.binding,
                    template=path.name,
                    supplier=measurement,
                    actual=actual,
                    wrap_sha256=expected,
                    preflight=check,
                    delta_mm=delta,
                    required_folds_mm=folds(requested),
                    actual_folds_mm=folds(actual),
                    inspection=name,
                    inspection_sha256=digest(overlay),
                    holds=holds,
                    geometry_matches=not delta and matches(trim, sheet.trim_mm),
                )
            )
        require(not records, "template", "Unmatched supplier specification")
        result = dict(
            book=book,
            revision=state["revision"],
            interior=source,
            comparisons=results,
            physical="Awaiting bound copy",
            approved=False,
            scope="Saved wrap minus supplier in millimetres. Guides overlay the supplier sheet only. Confirm the edition, spine, stock, barcode, colour and a bound copy before release.",
        )
        write(dest / "comparison.json", result)
        dest.rename(out)
        return result
