"""Unfamiliar manuscripts, prepress coverage and revision-specific physical checks."""

from pathlib import Path
from types import SimpleNamespace as NS
from zipfile import ZipFile

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.lib.units import mm

from kernfinch import docx, native
from kernfinch.edition import publishing
from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft
from kernfinch.edition.idml import export_book
from kernfinch.edition.printers import PROFILES, art_bleed
from kernfinch.edition.printpdf import position
from kernfinch.edition.remedy import local_edits
from kernfinch.edition.samples import Observation, assess, record, records
from kernfinch.edition.source import Picture
from kernfinch.edition.spreadedit import Edits
from kernfinch.idml import check_package, story_text
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1] / "examples/edition"


def recipe():
    return draft(ROOT, "A classic literary book", catalog()["lamplight"], "hearth")


def placement(tmp_path, n=2, extra=0.4, alpha=False):
    f = tmp_path / "plate.png"
    Image.new("RGBA" if alpha else "RGB", (830, 1120)).save(f)
    b = 3 * mm
    op = (
        "art",
        -b,
        -b,
        "plate",
        400 + 2 * b,
        560 + 2 * b,
        "leaf_left" if n == 2 else "leaf_right",
        (0.5, 0.5, 1),
        None,
    )
    e = NS(
        b=b,
        W=400,
        H=560,
        edges={},
        s=NS(asset=lambda k: f, placements={}),
        d=NS(pictures={}, overscan_mm=extra),
        pages=[NS(number=n, box=NS(ops=[op]))],
    )
    return e, op


@pytest.mark.parametrize("page", [1, 2])
def test_three_edge_bleed_uses_existing_pixels(tmp_path, page):
    e, op = placement(tmp_path, page)
    before = position(e, op)
    clips, checks, short = art_bleed(e, PROFILES["kdp"])
    assert not short and checks[0]["status"] == "clip extended"
    assert checks[0]["available_mm"]["top"] == 3.4
    assert set(checks[0]["available_mm"]) == {"left" if page == 2 else "right", "top", "bottom"}
    assert clips[page, 0][1] == pytest.approx(-9)
    assert position(e, op) == before
    assert art_bleed(e, PROFILES["bookvault"]) == ({}, [], [])


@pytest.mark.parametrize("why", ["short", "alpha", "soft", "spine"])
def test_uncertain_bleed_stays_withheld(tmp_path, why):
    e, _ = placement(tmp_path, extra=0.1 if why == "short" else 0.4, alpha=why == "alpha")
    if why == "soft":
        e.edges[2, 0] = "feather"
    profile = dict(PROFILES["kdp"], gutter_bleed=why == "spine")
    clips, checks, short = art_bleed(e, profile)
    assert not clips and short == [2] and checks[0]["status"] == "withheld"


def test_inspection_is_bound_to_exact_files(tmp_path):
    out = tmp_path / "proof"
    publishing.build_family(ROOT, recipe(), out, publishing.Binding(profiles=["kdp"]))
    state = publishing.sample_status(out)
    row = state["printers"]["kdp"]
    folder = out / "production/printers/kdp"
    ticket = PdfReader(folder / "ticket.pdf")
    assert len(ticket.pages) == 1 and row["proof_id"] in ticket.pages[0].extract_text()
    assert not state["inspections"]
    sample = Observation(
        printer="kdp",
        proof_id=row["proof_id"],
        reviewer="Test",
        sample="Test 1",
        stock="Paper",
        width_mm=row["trim_mm"][0],
        height_mm=row["trim_mm"][1],
        spine_mm=row["geometry"]["spine"],
        trim_tolerance_mm=1,
        spine_tolerance_mm=0.5,
        edge="pass",
        registration="pass",
        color="pass",
        binding="pass",
        sequence="unchecked",
    )
    assert record(out, sample)["result"]["status"] == "Incomplete"
    sample.sequence = "pass"
    assert assess(row, sample)["status"] == "Sample checks passed"
    sample.width_mm += 1.1
    sample.color = "fail"
    result = record(out, sample)["result"]
    assert result["status"] == "Rework" and result["failures"] == ["width", "color"]
    assert result["printer_issues"] and len(records(out)) == 2
    assert publishing.verify_folder(out) == state["revision"]
    with pytest.raises(LayoutError, match="exact print pair"):
        record(out, sample.model_copy(update={"proof_id": "0" * 64}))
    with pytest.raises(ValidationError):
        Observation.model_validate({**sample.model_dump(), "spine_mm": float("nan")})
    (folder / "wrap.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError, match="Modified"):
        record(out, sample)
    next((tmp_path / "inspections/proof").glob("*.json")).write_text("{}")
    with pytest.raises(LayoutError, match="modified"):
        records(out)


def test_word_grid_and_full_width_tail(tmp_path):
    def para(t):
        return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"

    def cell(t):
        return f"<w:tc>{para(t)}</w:tc>"

    def wide(text):
        return '<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' + text + "</w:tc></w:tr>"

    grid = "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>"
    table = (
        grid
        + "<w:tr>"
        + cell("Stage")
        + cell("Sky")
        + "</w:tr><w:tr>"
        + cell("One")
        + cell("Blue")
        + "</w:tr>"
        + wide(para("Spoken words") + para("Second line"))
        + "</w:tbl>"
    )
    box = (
        grid
        + wide("")
        + '<w:tr><w:trPr><w:gridAfter w:val="1"/></w:trPr>'
        + cell("Box")
        + "</w:tr></w:tbl>"
    )
    f = tmp_path / "case.docx"
    with ZipFile(f, "w") as book:
        book.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{docx.W[1:-1]}"><w:body>{table}{box}</w:body></w:document>',
        )
    blocks, _ = docx.read(f)
    assert blocks[0]["rows"][-1] == ["Spoken words Second line", ""]
    result, _ = docx.to_markdown(blocks, chapter="Rules")
    assert "| One | Blue |" in result and "Spoken words\n\nSecond line" in result
    assert "| Spoken" not in result and "Box" in result and "| Box" not in result


def test_measured_second_pass_preserves_text(monkeypatch):
    attempts = []

    def measure(data, manifest):
        attempts.append(check_package(data)[0])
        return dict(
            ok=len(attempts) == 3, fit={1: ["ut1", "us4"], 2: ["us4"], 3: []}[len(attempts)]
        )

    monkeypatch.setattr(native, "measure", measure)
    _, r = export_book(ROOT.parents[1] / "tests/fixtures/lantern-tide", native=True)
    assert r["native"]["second_pass"]["stories"] == ["us4"]
    for path, tree in attempts[-1].items():
        if path.startswith("Stories/"):
            assert story_text(tree) == story_text(attempts[0][path])
    assert (
        attempts[-1]["Stories/Story_us4.xml"].find('.//CharacterStyleRange[@HorizontalScale="96"]')
        is not None
    )
    assert (
        attempts[-1]["Stories/Story_ut1.xml"].find('.//CharacterStyleRange[@HorizontalScale="98"]')
        is not None
    )


def test_shift_is_optical_and_checks_both_edges():
    plan = recipe()
    frame = dict(x=80, y=70, w=330, h=565, leading=17, shift=12)
    plan.edits = Edits(stories={"ebb": frame})
    book, _ = publishing.compose_edition(ROOT, plan.patch())
    assert book.pages[2].x == 92
    plan.edits.stories["ebb"].x = 32
    with pytest.raises(LayoutError, match="side margins"):
        publishing.compose_edition(ROOT, plan.patch())


def test_refocusing_requires_explicit_choice_and_unlocked_asset():
    plan = recipe()
    e, r = publishing.compose_edition(ROOT, plan.patch())
    r["direction"] = [dict(page=3, key="image", subject=dict(retained=0.72))]

    def edit(enabled):
        return local_edits(e, r, plan, plan, [(3, "crop")], enabled, 0.15, set(), {})[
            0
        ].edits.pictures

    assert not edit(False)
    assert edit(True)["image"].focus == [0.5, 0.5]
    plan.edits = Edits(pictures={"image": Picture(focus=[0.7, 0.2])})
    assert edit(True)["image"].focus == [0.7, 0.2]


@pytest.mark.parametrize("case", ["covered", "empty-strip", "short-image", "no-trim"])
def test_print_pdf_recovery(tmp_path, case):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from kernfinch.edition.bleedproof import recover

    f = tmp_path / "press.pdf"
    out = tmp_path / "proof"
    c = Canvas(
        str(f),
        pagesize=(134, 178),
        pdfVersion=(1, 6),
        trimBox=(8.51, 8.51, 125.49, 169.49) if case != "no-trim" else None,
    )
    c.setFillColorRGB(0.1, 0.4, 0.2)
    for index in [1, 2]:
        if case == "empty-strip":
            c.rect(0, 0, 134, 178, stroke=0, fill=1)
        else:
            c.rect(-1, -1, 136, 180, stroke=0, fill=1)
            short = case == "short-image"
            c.drawImage(
                ImageReader(Image.new("RGB", (160, 215), "red")),
                -1,
                0 if short else -1,
                136,
                178 if short else 180,
            )
        c.showPage()
    c.save()
    original = f.read_bytes()
    if case == "covered":
        report = recover(f, out)
        assert report["pages_with_edge_images"] == 2
        proof = PdfReader(out / "interior.pdf")
        assert proof.pdf_header == "%PDF-1.6"
        assert proof.pages[0].mediabox.left == proof.pages[0].trimbox.left
        assert proof.pages[1].mediabox.right == proof.pages[1].trimbox.right
        assert proof.pages[0].mediabox.top - proof.pages[0].trimbox.top == pytest.approx(9)
        with pytest.raises(LayoutError, match="new proof"):
            recover(f, out)
    else:
        with pytest.raises(LayoutError):
            recover(f, out)
        assert not out.exists()
    assert f.read_bytes() == original
