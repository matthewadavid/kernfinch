"""The last faults from the 3.4 audit: covers with links, repeatable exports, words set partly
in bold, very long Word files and edits left behind by an undo."""

import json
import re
import shutil
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DictionaryObject, NameObject, StreamObject

from kernfinch import docx
from kernfinch.cli import main
from kernfinch.edition import proofing
from kernfinch.edition.manuscript import history, read, restore, write
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.readiness import accessibility
from kernfinch.edition.reading import marks, reading_pdf
from kernfinch.edition.tagged import verify_structure
from kernfinch.handoff import export_edition, verify
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "examples/edition"
NAME = "Unverbesserlichkeitsnachweispflichtverordnungsgesetzesentwurf"


@pytest.fixture
def book(tmp_path):
    return shutil.copytree(BOOK, tmp_path / "book")


def add(root, text, chapter="02_marks"):
    path = root / f"manuscript/{chapter}.md"
    path.write_text(path.read_text() + "\n" + text + "\n")
    return len(path.read_text().splitlines())


# Covers -----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    out = tmp_path_factory.mktemp("plain") / "book.pdf"
    reading_pdf(BOOK, out)
    return out


def drawn(path, page):
    with pdfium.PdfDocument(path) as pdf:
        return pdf[page].render(scale=1).to_pil().tobytes()


def cover(folder, plain, paint=b"", links=()):
    """A cover of the book's size with a green panel, any other paint, and links."""
    pdf = PdfWriter()
    box = PdfReader(plain).pages[0].trimbox
    page = pdf.add_blank_page(box.width, box.height)
    stream = StreamObject()
    stream.set_data(b"q 0.2 0.5 0.3 rg 40 40 200 300 re f Q\n" + paint)
    page[NameObject("/Contents")] = pdf._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject()
    for n, link in enumerate(links):
        where = dict(url=link) if isinstance(link, str) else dict(target_page_index=link)
        pdf.add_annotation(0, Link(rect=(40, 40 + 30 * n, 140, 60 + 30 * n), **where))
    pdf.write(folder / "cover.pdf")
    return folder / "cover.pdf"


def test_a_cover_can_hold_web_links(tmp_path, plain):
    front = cover(tmp_path, plain, links=["https://example.org/tide", 0])
    out = tmp_path / "book.pdf"
    result = reading_pdf(BOOK, out, front)
    links, before = marks(PdfReader(out))[1], marks(PdfReader(plain))[1]
    # The second link led to the cover's own file, so it has nowhere to go.
    assert links[0] == (0, "https://example.org/tide") and len(links) == len(before) + 1
    assert links[1:] == [(a + 1, b + 1) for a, b in before]
    assert result["links"] == len(links)


def test_the_front_cover_is_first_in_the_reading_order(tmp_path, plain):
    front = cover(tmp_path, plain, links=["https://example.org/tide"])
    out = tmp_path / "book.pdf"
    reading_pdf(BOOK, out, front)
    pdf = PdfReader(out)
    verify_structure(pdf)
    first, second, third = (
        tag.get_object() for tag in pdf.root_object["/StructTreeRoot"]["/K"][0]["/K"][:3]
    )
    assert first["/S"] == "/Figure" and first["/Alt"] == "The Quiet Estuary. Kernfinch"
    assert first.raw_get("/Pg") == pdf.pages[0].indirect_reference
    assert second["/S"] == "/Link" and second["/Alt"] == "https://example.org/tide"
    assert third.raw_get("/Pg") == pdf.pages[1].indirect_reference
    # The report finds nothing on the cover to add to what it says about the book.
    assert accessibility(out)["findings"] == accessibility(plain)["findings"]
    assert drawn(out, 0) == drawn(front, 0) and drawn(out, 1) == drawn(plain, 0)


def test_a_cover_keeps_its_layers_and_loses_its_own_tags(tmp_path, plain):
    paint = (
        b"/P <</MCID 0>> BDC /OC /Layer1 BDC 0 0 1 rg 60 60 50 50 re f EMC EMC\n"
        b"/Span BMC 1 0 0 rg 160 60 50 50 re f EMC"
    )
    front = cover(tmp_path, plain, paint)
    out = tmp_path / "book.pdf"
    reading_pdf(BOOK, out, front)
    pdf = PdfReader(out)
    verify_structure(pdf)
    data = pdf.pages[0].get_contents().get_data()
    assert re.findall(rb"/(\w+) (?:<<.*?>>|/\w+)? ?B[DM]C", data) == [b"Figure", b"OC"]
    assert data.count(b"EMC") == 2
    assert drawn(out, 0) == drawn(front, 0)


# InDesign packages and spelling -----------------------------------------------------------


def test_an_export_is_the_same_every_time(tmp_path):
    first, second = (export_edition(BOOK, tmp_path / name) for name in ("one", "two"))
    assert first["sha256"] == second["sha256"] and first["seal"] == second["seal"]
    with zipfile.ZipFile(tmp_path / "one/Book.idml") as package:
        assert {part.date_time for part in package.infolist()} == {(1980, 1, 1, 0, 0, 0)}


@pytest.mark.parametrize("note", ["left_out", "not_checked", "warnings", "checks", "treatments"])
def test_changed_notes_in_a_handoff_are_noticed(tmp_path, note):
    folder = tmp_path / "handoff"
    export_edition(BOOK, folder)
    assert verify(folder)["notes"] == "unchanged"
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text())
    path.write_text(json.dumps({**manifest, note: "All fine"}))
    with pytest.raises(LayoutError, match="notes in manifest.json have changed"):
        verify(folder, "Open.idml")
    assert not (folder / "Open.idml").exists()
    # One exported before there was a seal still opens, and says what was not checked.
    path.write_text(json.dumps({k: v for k, v in manifest.items() if k != "seal"}))
    assert verify(folder)["notes"].startswith("not checked")


def test_equal_spelling_suggestions_do_not_change_from_run_to_run(book, monkeypatch):
    from spellchecker import SpellChecker

    add(book, "They sorted the brakemtn and the eponyy by lamplight.")
    seen = []
    for backwards in (False, True):

        class Checker(SpellChecker):
            """A set has no fixed order. Give the candidates in one order, then the other."""

            def candidates(self, word):
                return sorted(super().candidates(word) or (), reverse=self.backwards)

        Checker.backwards = backwards
        spell = Checker(language="en", distance=1)
        monkeypatch.setattr(proofing, "checker", lambda language, spell=spell: spell)
        words = proofing.spelling(compose_edition(book)[0])["words"]
        seen.append({w["word"]: w.get("suggestion") for w in words})
    assert seen[0] == seen[1]
    assert seen[0]["brakemtn"] == "brakeman" and seen[0]["eponyy"] == "eponym"


# Long words -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "A line with {} in it.",
        "> {}",
        "- {}",
        "### {}",
        "| A | B |\n| --- | --- |\n| {} | x |",
        ":::dm\n{}\n:::",
        "Word.[^z]\n\n[^z]: {}",
    ],
)
def test_a_long_word_partly_in_bold_is_divided(book, text):
    add(book, text.format(f"{NAME}**{NAME}**"))
    edition, report = compose_edition(book)
    assert not report["issues"]
    lines = [
        "".join(run[2] for run in op[6])
        for page in edition.pages
        for op in page.box.ops
        if op[0] == "line"
    ]
    # Every letter is there once the hyphens added at line ends are taken out.
    assert NAME * 2 in "".join(line.removesuffix("-") for line in lines).replace(" ", "")


def test_a_table_widens_a_column_before_it_divides_such_a_word(book):
    word = "Harbour**masters**"
    filler = "the tide comes in and the tide goes out again " * 3
    add(book, f"| A | B | C |\n| --- | --- | --- |\n| {word} | {filler} | {filler} |")
    edition, _ = compose_edition(book)
    runs = [
        op[6]
        for page in edition.pages
        for op in page.box.ops
        if op[0] == "line" and op[6] and op[6][0][2].startswith("Harbour")
    ]
    assert [[run[2] for run in line] for line in runs] == [["Harbour", "masters"]]


@pytest.mark.parametrize(
    "text, back",
    [
        ("Text 日 here.", 0),
        ("### A 日 name", 0),
        ("| A | B |\n| --- | --- |\n| 日 | x |", 2),
        (":::dm\nText 日.\n:::", 2),
        ("Word.[^z]\n\n[^z]: A 日.", 0),
    ],
)
def test_a_letter_the_font_lacks_is_reported_with_its_line(book, text, back):
    last = add(book, text)
    with pytest.raises(LayoutError) as caught:
        compose_edition(book)
    detail = caught.value.detail
    assert detail["code"] == "glyph" and detail["source"] == f"02_marks:{last - back}"


# Word files -------------------------------------------------------------------------------


def test_a_word_file_longer_than_any_book_is_refused_at_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(docx, "PARAGRAPHS", 20, raising=False)
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    for count in (20, 21):
        body = "<w:p><w:r><w:t>Tide.</w:t></w:r></w:p>" * (count - 1) + "<w:p/>"
        with zipfile.ZipFile(tmp_path / "long.docx", "w") as package:
            package.writestr(
                "word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>"
            )
        status = main(["import-docx", str(tmp_path / "long.docx")])
        result = json.loads(capsys.readouterr().out)
        assert status == (0 if count == 20 else 2)
        with open(tmp_path / "long.docx", "rb") as file, zipfile.ZipFile(file) as package:
            if count == 21:
                with pytest.raises(LayoutError, match="Split it into smaller files"):
                    docx.part(package, "word/document.xml")
    error = result["error"]
    assert error["code"] == "docx" and error["file"] == "long.docx" and error["paragraphs"] == 21


# History ----------------------------------------------------------------------------------


def edit(root, line):
    file = read(root, "manuscript/01_tide.md")
    text = file["text"] + f"\n{line}\n"
    change = dict(path=file["path"], sha256=file["sha256"], text=text)
    return write(root, [change])["project"]["revision"]


def test_an_edit_that_was_undone_and_replaced_can_be_found(book):
    start = history(book)["revision"]
    one, two, three = (edit(book, line) for line in ("One.", "Two.", "Three."))
    assert "branches" not in history(book) and "others" not in history(book)
    restore(book, one)
    other = edit(book, "Another.")
    seen = history(book)
    assert seen["earlier"] == [one, start] and seen["later"] == []
    assert seen["branches"] == [{"from": one, "current": three}] and "others" not in seen
    # Going to that line shows its own past, and the line just left.
    restore(book, three)
    seen = history(book)
    assert seen["earlier"] == [two, one, start]
    assert seen["branches"] == [{"from": one, "current": other}]


def test_a_history_from_before_branches_were_kept_lists_what_it_cannot_place(book):
    one, two = edit(book, "One."), edit(book, "Two.")
    restore(book, one)
    edit(book, "Another.")
    (book / ".kernfinch/edition/forks.json").unlink(missing_ok=True)
    seen = history(book)
    assert [row["revision"] for row in seen["others"]] == [two] and "branches" not in seen
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", seen["others"][0]["saved"])
    restore(book, two)
    assert read(book, "manuscript/01_tide.md")["text"].endswith("Two.\n")


def test_revisions_from_before_a_hand_edit_are_still_listed(book):
    start = history(book)["revision"]
    one = edit(book, "One.")
    add(book, "Typed by hand.", "01_tide")
    edit(book, "Two.")
    seen = history(book)
    assert {row["revision"] for row in seen["others"]} == {start, one}


# Guides -----------------------------------------------------------------------------------


def test_every_command_is_in_the_guides(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    listed = re.search(r"\{([^}]+)\}", capsys.readouterr().out)[1]
    guides = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
    text = "\n".join(path.read_text() for path in guides)
    commands = re.sub(r"\s", "", listed).split(",")
    missing = [c for c in commands if not re.search(rf"(?<![\w-]){re.escape(c)}(?![\w-])", text)]
    assert len(commands) > 90 and missing == []
