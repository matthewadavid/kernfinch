"""Copying a design from a PDF: the color of the paper, and the parts of the layout."""

import json
import shutil
from pathlib import Path

import pytest
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from kernfinch.edition import look
from kernfinch.edition.brands import catalog, propose
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.templates import library, plan
from kernfinch.edition.trace import measure, trace

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "examples/edition"
pytestmark = pytest.mark.skipif(not shutil.which("pdftohtml"), reason="Requires Poppler")


@pytest.fixture
def book(tmp_path):
    """The sample with enough text for running pages and columns."""
    folder = shutil.copytree(BOOK, tmp_path / "book")
    text = " ".join(["The tide went out past the last lamp and the boats lay down."] * 14)
    for f in sorted((folder / "manuscript").glob("*.md")):
        f.write_text(f.read_text() + ("\n\n" + text) * 9 + "\n")
    return folder


def pages(path, paper, draw, count=6):
    """A PDF from another program: 504 x 720 points, drawn from the top."""
    c = Canvas(str(path), pagesize=(504, 720), bottomup=0)
    for n in range(1, count + 1):
        c.setFillColor(HexColor(paper))
        c.rect(0, 0, 504, 720, stroke=0, fill=1)
        c.setFillColor(HexColor("#222222"))
        c.setFont("Times-Roman", 11)
        for i in range(24):
            c.drawString(
                72,
                240 + 14 * i,
                "The tide went out past the last lamp and the boats lay down there",
            )
        draw(c, n)
        c.showPage()
    c.save()
    return path


@pytest.mark.parametrize("key", ["hearth", "nightfall", "gazetteer", "rules", "expedition@1"])
def test_a_copy_has_the_layout_the_columns_and_the_paper(book, tmp_path, key):
    brand = catalog()["lamplight" if key != "nightfall" else "undertow"]
    want = plan(key, brand)
    out = tmp_path / "built"
    produce(book, out, design=want.patch())
    got, evidence = trace(out / "interior.pdf", root=book)
    assert (got.template.key, got.template.version) == (want.template.key, want.template.version)
    assert got.template.parts.columns == want.template.parts.columns
    assert got.brand.ground == brand.ground
    assert got.brand.style.headings == brand.style.headings
    assert abs(got.brand.style.title - brand.style.title) < 3.5
    assert evidence["layout"]["match"] == f"{want.template.key}@{want.template.version}"
    assert not compose_edition(book, got.patch())[1]["issues"]


def test_parts_that_no_stock_layout_has_are_kept(book, tmp_path):
    parts = dict(opener="rail", alignment="left", divider="dash", running="center", folio="box")
    out = tmp_path / "built"
    produce(book, out, design=plan("hearth", catalog()["lamplight"], parts=parts).patch())
    got, evidence = trace(out / "interior.pdf", root=book)
    assert evidence["layout"]["match"] is None
    assert {k: getattr(got.template.parts, k) for k in parts} == parts
    assert any("No stock layout" in note for note in evidence["notes"])


def test_a_layout_named_by_hand_is_used(book, tmp_path):
    out = tmp_path / "built"
    produce(book, out, design=plan("nightfall", catalog()["undertow"]).patch())
    got, _ = trace(out / "interior.pdf", "hearth", root=book)
    assert got.template.key == "hearth" and got.brand.ground == catalog()["undertow"].ground


def test_an_imprint_keeps_its_own_paper(book, tmp_path):
    out = tmp_path / "built"
    produce(book, out, design=plan("hearth", catalog()["lamplight"]).patch())
    got, _ = trace(out / "interior.pdf", brand=catalog()["starfall"], root=book)
    assert got.template.key == "hearth" and got.brand == catalog()["starfall"]


def test_a_book_from_another_program(tmp_path):
    def draw(c, n):
        # Graph paper that runs past the page, a running head and a number.
        c.setStrokeColor(HexColor("#336688"))
        for x in range(-9, 520, 24):
            c.line(x, -9, x, 729)
        c.setFont("Times-Roman", 9)
        if n % 3 == 1:
            c.setFont("Times-Bold", 26)
            c.drawCentredString(214, 150, "A Quiet House")
        else:
            c.drawCentredString(214, 36, "The Book of Lamps")
        c.setFont("Times-Roman", 9)
        c.drawCentredString(214, 690, str(n + 4))

    got, e = trace(pages(tmp_path / "other.pdf", "#EADFC8", draw), root=BOOK)
    assert got.brand.ground == "#EADFC8"
    parts = got.template.parts
    assert (parts.alignment, parts.running, parts.folio) == ("center", "center", "middle")
    assert parts.page in (None, "plain") and parts.opener == "plain"
    assert not compose_edition(BOOK, got.patch())[1]["issues"]


def test_a_dark_book_gets_white_pages_and_says_so(tmp_path):
    def draw(c, n):
        c.setFillColor(HexColor("#101820"))
        c.rect(0, 0, 504, 720, stroke=0, fill=1)
        c.setFillColor(HexColor("#EEEEEE"))
        c.setFont("Times-Roman", 11)
        for i in range(30):
            c.drawString(
                72, 90 + 14 * i, "The tide went out past the last lamp and the boats lay down"
            )

    got, e = trace(pages(tmp_path / "dark.pdf", "#101820", draw), root=BOOK)
    assert got.brand.ground == "#FFFFFF"
    assert any("#101820" in note for note in e["notes"])


@pytest.mark.parametrize("beside", [-504, 504])
def test_a_page_cut_from_a_spread(tmp_path, beside):
    def draw(c, n):
        c.setFont("Times-Roman", 9)
        c.drawCentredString(214, 36, "The Book of Lamps")
        c.drawCentredString(214, 690, str(n))
        if n == 2:  # Only the text of the page beside it is in reach.
            c.setFillColor(HexColor("#FFFFFF"))
            c.rect(0, 0, 504, 720, stroke=0, fill=1)
        c.setFillColor(HexColor("#222222"))
        c.setFont("Times-Roman", 11)
        for i in range(40):
            c.drawString(
                beside + 72, 80 + 14 * i, "The tide went out past the last lamp and the boats lay"
            )
        c.rect(beside + 40, 0, 20, 720, stroke=0, fill=1)

    f = pages(tmp_path / "cut.pdf", "#EADFC8", draw)
    parts, _, seen = look.observe(f, 11, (504, 720), "#EADFC8")
    assert seen["others"] == 6
    assert (parts["running"], parts["folio"], parts["page"]) == ("center", "middle", "plain")


def test_a_brand_from_a_reference_has_its_paper(tmp_path):
    f = pages(tmp_path / "ref.pdf", "#F3E6D0", lambda c, n: None)
    found = propose("adventure", reference=f, root=BOOK)
    text = json.dumps(found, default=lambda v: v.model_dump()).upper()
    assert '"GROUND": "#F3E6D0", "FRAME"' in text  # In a brand, not only in the evidence.


def test_a_line_that_hangs_out_does_not_hide_the_columns():
    rows = {
        n: [(70, 80 + 14 * i, 180) for i in range(30)]
        + [(262, 80 + 14 * i, 180) for i in range(30)]
        + [(70, 520, 189)]
        for n in range(1, 7)
    }
    assert measure(504, 720, rows, [])[1] == 2


def test_every_stock_layout_can_be_told_apart():
    for version in (1, 2):
        for t in library(version).values():
            if t.parts is None:
                continue
            parts = {k: getattr(t.parts, k) or "plain" for k in look.MEASURED}
            key = look.match(parts, 25 * (t.parts.scale or 1), t.parts.columns)
            assert key == f"{t.key}@{version}"
