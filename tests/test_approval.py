"""Final approval: the interior it checks, and books with deliberate blank pages."""

import json
import shutil

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from test_production29 import paper

from kernfinch.edition import pressprofile as press
from kernfinch.edition import publishing
from kernfinch.edition.intake import ingest
from kernfinch.edition.intent import blanks
from kernfinch.edition.production import Binding
from kernfinch.edition.qualification import native_distribution
from kernfinch.edition.readiness import accessibility, readiness
from kernfinch.model import digest


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """A one-chapter story of three pages, so the fourth is left blank."""
    base = tmp_path_factory.mktemp("approval").resolve()
    (base / "story.md").write_text("# Departure\n\nAs the sun set, the bird flew over the hill.")
    ingest([base / "story.md"], base / "book", "A Journey", "Test")
    spec = dict(id="book", project="book", brand="lamplight", template="hearth")
    spec["binding"] = dict(profiles=["bookvault"])
    (base / "catalog.json").write_text(json.dumps(dict(books=[spec])))
    publishing.create(base / "catalog.json", base / "library")
    return base / "library"


@pytest.fixture
def library(made, tmp_path):
    return shutil.copytree(made, tmp_path.resolve() / "library")


def folder(library):
    return publishing.entries(library, "book")[-1]


def measured_job(library, tmp):
    """A supplier job for a jacketed copy whose bound sample passed every measurement."""
    blank = press.prepare(library, "book", "bookvault", tmp / "blank")
    trim, pages = blank["trim_mm"], blank["pages"]
    g = Binding(case_spine_mm=5).dimensions("collector", trim, pages)
    canvas = Canvas(str(tmp / "sheet.pdf"), pagesize=(g["width"] * mm, g["height"] * mm))
    canvas.showPage()
    canvas.save()
    stock = paper(
        binding="jacket", fold_tolerance_mm=0.4, allowance_mm=5 - ((pages + 1) // 2) * 0.1
    )
    sheet = dict(binding="jacket", document_mm=[g["width"], g["height"]], trim_mm=trim)
    sheet |= dict(edge_mm=3, safety_mm=5, spine_mm=5, flap_mm=80, hinge_mm=7, overhang_mm=3)
    confirmed = press.Confirmation(
        profile_sha256=digest(stock.model_dump()),
        reference="Test",
        pages=pages,
        sheet=sheet,
        template_sha256=digest((tmp / "sheet.pdf").read_bytes()),
    )
    (tmp / "stock.json").write_text(stock.model_dump_json())
    (tmp / "confirmed.json").write_text(confirmed.model_dump_json())
    job = tmp / "job"
    files = (tmp / "stock.json", tmp / "sheet.pdf", tmp / "confirmed.json")
    press.prepare(library, "book", "bookvault", job, *files)
    form = json.loads((job / "fit/fit.json").read_text())
    checks = ("stock_confirmed", "opens_flat", "boards_and_joints_fit", "type_clear")
    form["observation"] = dict(
        reviewer="Test",
        inspected_on="2026-01-01",
        trim_mm=trim,
        spine_mm=5,
        folds_mm=form["facts"]["folds_mm"],
        color_approved=True,
        **dict.fromkeys(checks, True),
    )
    (job / "fit/fit.json").write_text(json.dumps(form))
    return job


def test_a_book_with_a_deliberate_blank_page_can_be_approved(library, tmp_path):
    report = json.loads((folder(library) / "report.json").read_text())
    assert blanks(report) == {4} and report["page_count"] == 4
    job = measured_job(library, tmp_path)
    state = readiness(library, "book", "bookvault", job)
    assert state["holds"] == [] and state["status"] == "Awaiting publisher"
    assert state["reading"]["blank_pages"] == [4] and state["reading"]["uncovered"] == []
    decision = dict(
        evidence=state["evidence"],
        previous=None,
        action="approve",
        reviewer="Test",
        reason="Read in full",
        assistive_review=True,
    )
    (tmp_path / "review.json").write_text(json.dumps(decision))
    state = readiness(library, "book", "bookvault", job, tmp_path / "review.json", True)
    assert state["approved"] and state["status"] == "Approved"


def test_an_indesign_pdf_added_to_a_saved_revision_is_not_used(library, tmp_path):
    book = folder(library)
    interior = digest((book / "interior.pdf").read_bytes())
    # The same text and page count, so nothing but the checksums tells the two apart.
    other = PdfWriter(clone_from=book / "interior.pdf")
    other.add_metadata({"/Title": "Another book"})
    other.write(book / "adobe.pdf")
    state = readiness(library, "book", "bookvault")
    assert state["reading"]["sha256"] == interior
    assert state["distribution"] is None and native_distribution(book) is None
    assert "Remove adobe.pdf, which was not saved with this revision" in state["holds"]
    # Saved with the revision, it is the reading copy that approval checks.
    files = json.loads((book / "checksums.json").read_text())
    files["adobe.pdf"] = digest((book / "adobe.pdf").read_bytes())
    (book / "checksums.json").write_text(json.dumps(files))
    state = readiness(library, "book", "bookvault")
    assert state["reading"]["sha256"] == files["adobe.pdf"] != interior
    assert state["distribution"]["same_character_counts"]
    assert not [h for h in state["holds"] if "adobe.pdf" in h]


@pytest.mark.parametrize("mark", ["shape", "hairline", "hidden text"])
def test_a_page_is_only_blank_if_nothing_shows_on_it(library, tmp_path, mark):
    source = folder(library) / "interior.pdf"
    finding = "Review pages without tagged content, including possible blanks"
    # Without a report to say so, an empty page may be a mistake.
    screen = accessibility(source)
    assert screen["uncovered"] == [4] and finding in screen["findings"]
    assert "blank_pages" not in screen
    screen = accessibility(source, {4})
    assert screen["uncovered"] == [] and finding not in screen["findings"]
    # Anything untagged on the same page needs a look, whatever the report says.
    page = PdfReader(source).pages[3].mediabox
    canvas = Canvas(str(tmp_path / "mark.pdf"), pagesize=(page.width, page.height))
    if mark == "shape":
        canvas.rect(40, 40, 60, 60, fill=1)
    elif mark == "hairline":
        canvas.setLineWidth(0.1)
        canvas.line(40, 40, 60, 40)
    else:
        canvas.setFillAlpha(0)
        canvas.drawString(40, 40, "Lost words")
    canvas.save()
    drawn = PdfWriter(clone_from=source)
    drawn.pages[3].merge_page(PdfReader(tmp_path / "mark.pdf").pages[0])
    drawn.write(tmp_path / "drawn.pdf")
    screen = accessibility(tmp_path / "drawn.pdf", {4})
    assert screen["uncovered"] == [4] and finding in screen["findings"]
    assert "blank_pages" not in screen
