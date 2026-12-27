"""End-to-end pagination, print safeguards and local comparison."""

import json
from io import BytesIO
from pathlib import Path

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

from kernfinch.book import Book, compile_book
from kernfinch.comparison import compare
from kernfinch.compose import compose
from kernfinch.model import Document, LayoutError
from kernfinch.output import proof, publish

ROOT = Path(__file__).resolve().parents[1]


def sample():
    return json.loads((ROOT / "examples/chapters.json").read_text())


def compile_spec(raw):
    return compile_book(Book.model_validate(raw))


def test_linked_contents_blanks_and_readback(tmp_path):
    doc = compile_spec(sample())
    assert doc.book.blanks == ["blank-2", "endpaper"]
    assert doc.stories["story-1"].paragraphs[-1].text.endswith("page 5.")
    assert doc.book.passes == 2
    result = publish(compose(doc), tmp_path / "proof")
    assert result["page_count"] == 6
    assert Document.model_validate_json((tmp_path / "proof/layout.json").read_bytes()) == doc
    pdf = PdfReader(tmp_path / "proof/proof.pdf")
    assert [pdf.get_destination_page_number(item) for item in pdf.outline] == [0, 1, 2, 4]
    assert [a.get_object()["/Dest"][0].idnum for a in pdf.pages[1]["/Annots"]] == [
        pdf.pages[i].indirect_reference.idnum for i in (2, 2, 4, 4)
    ]
    assert not pdf.pages[3].extract_text() and not pdf.pages[5].extract_text()
    assert not pdf.pages[0].get("/Annots")
    assert pdf.metadata.author == "The editors"


def test_long_book_and_multipage_contents():
    chapters = [dict(id=f"act{i}", title=f"Chapter {i}", text="A short note.") for i in range(110)]
    doc = compile_spec({**sample(), "chapters": chapters})
    data, _ = proof(compose(doc))
    pdf = PdfReader(BytesIO(data))
    assert 220 <= len(pdf.pages) <= 230
    assert len(pdf.outline) == 112
    assert len([p for p in doc.pages if p.id.startswith("contents-")]) > 1
    assert sum(len(p.get("/Annots", [])) for p in pdf.pages) == 220
    assert all(pdf.get_destination_page_number(mark) % 2 == 0 for mark in pdf.outline[2:])


def test_reference_repaginates_and_binding_mirrors():
    raw = sample()
    raw["chapters"][0]["text"] += "\nThe keeper left a note beside the door." * 160
    raw["chapters"][1]["start"] = "verso"
    doc = compile_spec(raw)
    page = [p.id for p in doc.pages].index("chapter-notes") + 1
    assert page > 5 and page % 2 == 0
    assert doc.stories["story-1"].paragraphs[4].text.endswith(f"page {page}.")
    assert next(i.x for i in doc.pages[2].items if i.id == "c1-f1") == 66
    assert next(i.x for i in doc.pages[3].items if i.id == "c1-f2") == 54
    assert any(i.id == "head-1-2" and i.text == "SOUNDINGS" for i in doc.pages[3].items)
    doc.pages[2].items[0].x = 8
    assert "unsafe_type" in {e["code"] for e in compose(doc).issues}


def test_excerpt_preserves_number_and_can_end_odd():
    raw = {**sample(), "title_page": False, "contents": False, "first": 17, "pad_even": False}
    raw["chapters"][1]["start"] = "next"
    doc = compile_spec(raw)
    assert not doc.book.blanks
    assert doc.stories["story-1"].paragraphs[-1].text.endswith("page 18.")
    assert doc.pages[0].id == "chapter-island"
    assert "17" in PdfReader(BytesIO(proof(compose(doc))[0])).pages[0].extract_text()
    raw["chapters"] = raw["chapters"][1:]
    assert len(compile_spec(raw).pages) == 1


@pytest.mark.parametrize("bad", ["{{page:unknown}}", "{{page:broken", "{{page:}}"])
def test_bad_reference(bad):
    raw = sample()
    raw["chapters"][1]["text"] = bad
    with pytest.raises(ValidationError):
        compile_spec(raw)


def test_duplicate_and_long_chapter_keys():
    for key in ("island", "a" * 57):
        raw = sample()
        raw["chapters"][1]["id"] = key
        with pytest.raises(ValidationError):
            compile_spec(raw)


def test_invalid_book_metadata_and_margins():
    raw = sample()
    with pytest.raises(ValidationError):
        compile_spec({**raw, "binding_safe": 78})
    for name, value in (("blanks", ["chapter-island"]), ("links", {"entry-1": "endpaper"})):
        exported = compile_spec(raw).model_dump()
        exported["book"][name] = value
        with pytest.raises(ValidationError):
            Document.model_validate(exported)


def test_unsupported_chapter_ending():
    raw = sample()
    raw["chapters"][0]["text"] += "\n## Left alone"
    with pytest.raises(LayoutError, match="ending"):
        compile_spec(raw)


def test_comparison_including_added_or_removed_pages(tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    a.write_bytes(proof(compose(compile_spec(sample())))[0])
    raw = {**sample(), "pad_even": False, "width": 440}
    raw["chapters"][1]["text"] = "Changed copy."
    b.write_bytes(proof(compose(compile_spec(raw)))[0])
    same = compare(a, a, tmp_path / "same", b, first=2)
    assert same["exact_text"] == same["exact_pixels"] == same["exact_geometry"] == 6
    data = json.loads((tmp_path / "same/comparison.json").read_text())
    assert "sample" not in data["pages"][0] and data["pages"][1]["sample"]
    assert same["lock_passed"] and same["matching_bookmarks"]
    different = compare(a, b, tmp_path / "different", lock=True)
    assert not different["ok"] and not different["lock_passed"]
    assert different["changed_text_pages"][-2:] == [5, 6]
    pages = json.loads((tmp_path / "different/comparison.json").read_text())["pages"]
    assert pages[2]["compact"] and not pages[4]["compact"]
    assert different["exact_geometry"] == 0
    assert "/*DATA*/" not in (tmp_path / "different/index.html").read_text()
    with pytest.raises(LayoutError, match="new comparison"):
        compare(a, b, tmp_path / "different")
    with pytest.raises(LayoutError, match="outside original"):
        compare(a, b, tmp_path / "invalid", b, first=3)
    assert not (tmp_path / "invalid").exists()


def test_public_book_schemas():
    from kernfinch.edition.identity import Hierarchy
    from kernfinch.edition.presscheck import PrintProfile
    from kernfinch.edition.source import Design
    from kernfinch.edition.styles import Style

    for name, typ in dict(
        book=Book, design=Design, style=Style, hierarchy=Hierarchy, printer=PrintProfile
    ).items():
        saved = json.loads((ROOT / f"schemas/{name}.json").read_text())
        assert saved == typ.model_json_schema(), name


def test_illustrated_opening_packages_art_and_relinks(tmp_path):
    from PIL import Image

    project = tmp_path / "input"
    project.mkdir()
    art = project / "plate.png"
    Image.new("RGB", (64, 96), "#602011").save(art)
    raw = sample()
    raw["chapters"][0].update(
        opener=dict(src="plate.png", alt="Illustration"),
        tailpiece=dict(src="plate.png", alt="A small figure"),
    )
    spec = Book.model_validate(raw)
    with pytest.raises(LayoutError, match="local PNG"):
        compile_book(spec)
    doc = compile_book(spec, project)
    assert [p.id for p in doc.pages[2:5]] == ["blank-1", "plate-island", "chapter-island"]
    assert doc.pages[3].items[0].x == -doc.bleed
    assert doc.pages[4].items[-1].fit == "contain"
    assert doc.stories["story-1"].paragraphs[-1].text.endswith("page 7.")
    plan = compose(doc, project)
    assert sum(i["code"] == "low_resolution" for i in plan.issues) == 2
    dest = tmp_path / "proof"
    publish(plan, dest)
    assert (dest / "plate.png").read_bytes() == art.read_bytes()
    art.unlink()
    replay = compose(Document.model_validate_json((dest / "layout.json").read_bytes()), dest)
    assert proof(replay)[0] == (dest / "proof.pdf").read_bytes()


def test_two_links_to_one_image_package_once(tmp_path):
    from PIL import Image

    Image.new("RGB", (64, 96), "#602011").save(tmp_path / "plate.png")
    raw = sample()
    raw["chapters"][0].update(
        opener=dict(src="./plate.png", alt="Illustration"),
        tailpiece=dict(src="plate.png", alt="A small figure"),
    )
    plan = compose(compile_book(Book.model_validate(raw), tmp_path), tmp_path)
    publish(plan, tmp_path / "proof")
    assert (tmp_path / "proof/plate.png").read_bytes() == (tmp_path / "plate.png").read_bytes()


def test_long_titles_wrap_in_contents_and_shorten_in_running_heads():
    raw = sample()
    raw["title"] = "The Long and Winding Account of Soundings Taken Along the Northern Coast"
    raw["chapters"][0]["title"] = (
        "The crossing at low water, when the footpath opens between the two piers of Bell Island"
    )
    raw["chapters"][0]["text"] = "\n".join(["The keeper walked the path and counted stones."] * 80)
    doc = compile_spec(raw)
    plan = compose(doc)
    assert plan.ok, plan.issues
    entry = next(i for p in doc.pages for i in p.items if i.id == "entry-0")
    assert entry.kind == "frame" and entry.h == 2 * doc.styles["toc"].leading
    heads = [i.text for p in doc.pages for i in p.items if i.id.startswith("head-")]
    assert heads and all(h.endswith("\u2026") for h in heads)


def test_italic_passage_across_lines_and_bad_marks():
    raw = sample()
    chapter = raw["chapters"][0]
    chapter["text"] = (
        "A *note left on the steps of the empty shop at high tide for the next person* to visit."
    )
    doc = compile_spec(raw)
    render = compose(doc)
    lines = render.lines[3, "c1-f1"]
    assert len(lines) >= 2 and len([line for line in lines if line.run.parts]) >= 2
    extracted = PdfReader(BytesIO(proof(render)[0])).pages[2].extract_text()
    assert "note left" in extracted and "*" not in extracted
    chapter["text"] = "A *note."
    with pytest.raises(LayoutError, match="Pair"):
        compile_spec(raw)


def test_illustrated_opening_cannot_face_away_from_its_text():
    raw = sample()
    raw["chapters"][0].update(opener=dict(src="plate.png", alt="A tree"), start="verso")
    with pytest.raises(ValidationError, match="right-hand"):
        compile_spec(raw)


def test_tailpiece_does_not_cover_live_type():
    raw = sample()
    raw["height"] = 430
    raw["chapters"][0].update(
        text="One.\nTwo.\nThree.", tailpiece=dict(src="plate.png", alt="A tree", height=175)
    )
    with pytest.raises(LayoutError, match="closing art"):
        compile_spec(raw)
