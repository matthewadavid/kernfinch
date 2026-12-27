"""Finished PDFs to read on screen: the cover and the book in one file."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from kernfinch.cli import main
from kernfinch.edition.reading import marks, reading_pdf
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "examples/edition"


def cover(folder, width, height):
    """A cover document with one large picture."""
    folder.mkdir(exist_ok=True)
    Image.effect_noise((900, 1200), 60).convert("RGB").save(folder / "art.png")
    art = dict(kind="image", id="art", src="art.png", alt="Noise", x=-9, y=-9)
    doc = dict(
        version="0.1",
        title="Cover",
        width=width,
        height=height,
        bleed=9,
        colors={"paper": "#FFFFFF", "ink": "#000000"},
        styles={"text": dict(font="display", size=10, leading=13, color="ink")},
        pages=[dict(id="cover", items=[dict(art, w=width + 18, h=height + 18)])],
    )
    (folder / "cover.json").write_text(json.dumps(doc))
    return folder / "cover.json"


@pytest.fixture(scope="module")
def trim(tmp_path_factory):
    out = tmp_path_factory.mktemp("plain") / "book.pdf"
    assert reading_pdf(BOOK, out)["cover"] is False
    page = PdfReader(out).pages[0]
    assert page.cropbox == page.trimbox
    return float(page.trimbox.width), float(page.trimbox.height), out


def test_the_cover_goes_in_front_and_links_still_lead_home(tmp_path, trim):
    out = tmp_path / "book.pdf"
    result = reading_pdf(BOOK, out, cover(tmp_path / "c", *trim[:2]))
    made, plain = PdfReader(out), PdfReader(trim[2])
    assert result["pages"] == len(made.pages) == len(plain.pages) + 1
    assert made.page_labels[:3] == ["i", "1", "2"]
    (titles, links), (old_titles, old_links) = marks(made), marks(plain)
    assert links == [(a + 1, b + 1) for a, b in old_links] and len(links) == 4
    assert titles == [(t, n + 1) for t, n in old_titles] and titles
    # The picture is stored as JPEG, without a mask that hides nothing.
    (art,) = (v.get_object() for v in made.pages[0]["/Resources"]["/XObject"].values())
    assert art["/Filter"] == "/DCTDecode" and "/SMask" not in art


def test_a_finished_pdf_serves_as_the_cover(tmp_path, trim, capsys):
    one = tmp_path / "one.pdf"
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(*trim[:2])
    writer.write(one)
    main(["reading-pdf", str(BOOK), "--cover", str(one), "--out", str(tmp_path / "x.pdf")])
    assert json.loads(capsys.readouterr().out)["cover"] is True


def test_a_cover_that_does_not_fit_is_refused(tmp_path, trim):
    with pytest.raises(LayoutError) as failed:
        reading_pdf(BOOK, tmp_path / "a.pdf", cover(tmp_path / "c", 612, 792))
    assert failed.value.detail["code"] == "cover_size" and not (tmp_path / "a.pdf").exists()
    with pytest.raises(LayoutError) as failed:
        reading_pdf(BOOK, tmp_path / "a.pdf", trim[2])
    assert failed.value.detail["code"] == "cover"  # More than one page.
    (tmp_path / "a.pdf").write_bytes(b"mine")
    with pytest.raises(LayoutError):
        reading_pdf(BOOK, tmp_path / "a.pdf")
    assert (tmp_path / "a.pdf").read_bytes() == b"mine"


def test_the_tool_stays_inside_the_edition(tmp_path, monkeypatch, trim):
    from kernfinch import server

    root = shutil.copytree(BOOK, tmp_path / "book")
    cover(root / "cover", *trim[:2])
    monkeypatch.setattr(server, "edition_root", root)
    tool = server.layout_edition_reading
    made = tool(cover="cover/cover.json")
    assert Path(made["output"]) == (root / "builds/reading.pdf").resolve()
    cover(tmp_path / "outside", *trim[:2])
    refused = tool(cover="../outside/cover.json", name="two")
    assert "inside the edition folder" in str(refused)
    assert not (root / "builds/two.pdf").exists()


def test_the_command_builds_the_book_with_a_saved_design(tmp_path):
    from kernfinch.edition.templates import plan

    saved = tmp_path / "design.json"
    saved.write_text(json.dumps(plan("rules").patch()))
    for name, more in (("plain", []), ("rules", ["--design", str(saved)])):
        main(["reading-pdf", str(BOOK), *more, "--out", str(tmp_path / f"{name}.pdf")])
    expected = tmp_path / "expected.pdf"
    reading_pdf(BOOK, expected, design=json.loads(saved.read_text()))
    assert (tmp_path / "rules.pdf").read_bytes() == expected.read_bytes()
    assert (tmp_path / "plain.pdf").read_bytes() != expected.read_bytes()
