"""Reviewed references, optical copyfitting and portable IDML handoffs."""

import json
import shutil
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from pypdf import PdfReader
from test_pictures import image
from test_release_141 import P, fresh_word_project, wordfile

from kernfinch.edition import manuscript as ms
from kernfinch.edition.idml import export_book
from kernfinch.edition.paragraph import copyfit, describe, quality
from kernfinch.edition.printpdf import produce
from kernfinch.edition.source import Source
from kernfinch.edition.type import Type
from kernfinch.handoff import package, verify
from kernfinch.idml import check_package
from kernfinch.model import LayoutError, digest

ROOT = Path(__file__).resolve().parents[1]


def draft(tmp_path):
    p = fresh_word_project(
        tmp_path,
        P("The gate", style="Heading1"),
        P("See page 10 for strength (9)."),
        P("The harbor", style="Heading1"),
        P("Reeds", style="Heading2"),
        P("Green reeds."),
    )
    return p, dict(
        source_sha256=digest((p / "test.docx").read_bytes()),
        anchors={"reed-bed": dict(chapter="ch-02", heading="Reeds")},
        changes=[dict(chapter="ch-01", old="page 10", new="page {{page:reed-bed}}")],
    )


def test_unlabelled_word_citation_reaches_the_section(tmp_path):
    p, plan = draft(tmp_path)
    r = ms.import_docx(p, "test.docx", "ch", split=True, references=plan)["imported"]
    assert r["typed_pages"] == []
    (entry,) = r["page_references"]
    assert entry["reviewed"] and entry["original_pages"] == [10] and entry["target"] == "reed-bed"
    out = tmp_path / "proof"
    produce(p, out)
    report = json.loads((out / "report.json").read_bytes())
    dest = report["anchor_pages"]["reed-bed"]
    pdf = PdfReader(out / "interior.pdf")
    assert f"See page {dest} for strength (9)" in pdf.pages[2].extract_text()
    assert any(
        a.get_object()["/Dest"][0].idnum == pdf.pages[dest - 1].indirect_reference.idnum
        for a in pdf.pages[2]["/Annots"]
    )


@pytest.mark.parametrize(
    "fault", ["hash", "heading", "partial", "target", "overlap", "quantity", "newline", "ambiguous"]
)
def test_unsafe_or_stale_citation_refused_before_writes(tmp_path, fault):
    p, plan = draft(tmp_path)
    edit = plan["changes"][0]
    if fault == "hash":
        plan["source_sha256"] = "0" * 64
    if fault == "heading":
        plan["anchors"]["reed-bed"]["heading"] = "Elsewhere"
    if fault == "partial":
        edit["old"] = "page 1"
    if fault == "target":
        edit["new"] = "page {{page:nowhere}}"
    if fault == "overlap":
        plan["changes"].append(dict(edit))
    if fault == "quantity":
        edit["old"] = "page 10 for strength (9)"
    if fault == "newline":
        edit["new"] += "\nOther"
    if fault == "ambiguous":
        wordfile.write(
            p / "test.docx",
            P("The gate", style="Heading1"),
            P("See page 10, then page 10."),
            P("The harbor", style="Heading1"),
            P("Reeds", style="Heading2"),
            P("Wait."),
        )
        plan["source_sha256"] = digest((p / "test.docx").read_bytes())
    old = ms.files(p)
    with pytest.raises(LayoutError) as e:
        ms.import_docx(p, "test.docx", "ch", split=True, references=plan)
    assert e.value.detail["code"] == "reference" and ms.files(p) == old


def test_two_old_pages_can_become_one_picture_reference(tmp_path):
    p = fresh_word_project(tmp_path, P("Map", style="Heading1"))
    wordfile.write(
        p / "test.docx",
        P("Map", style="Heading1"),
        P("See pages 6 and 7."),
        P(extra=wordfile.picture("rId7")),
        media={"rId7": ("map.png", image("PNG", (1600, 900)))},
    )
    plan = dict(
        source_sha256=digest((p / "test.docx").read_bytes()),
        changes=[
            dict(chapter="atlas", old="pages 6 and 7", new="page {{page:picture-atlas-pic-01}}")
        ],
    )
    r = ms.import_docx(p, "test.docx", "atlas", references=plan)["imported"]
    assert r["page_references"][0]["original_pages"] == [6, 7] and not r["typed_pages"]
    assert "See page {{page:picture-atlas-pic-01}}." in (p / "manuscript/atlas.md").read_text()
    produce(p, tmp_path / "proof")


@pytest.mark.parametrize(
    "text,width",
    [
        ("A short message arrived from the archivist before evening.", 247),
        ("The lanterns were lit before sundown. Three doors opened.", 201),
        ("Autumn at the harbor brought another extraordinary surprise.", 261),
    ],
)
def test_copyfit_preserves_copy_and_passes_unchanged_spacing_checks(text, width):
    t = Type(Source(ROOT / "examples/edition"))
    t.d.composer = "quality"
    args = (text, width, 11, "r", 0, 0, 0)
    original, reason = t.paragraph(*args, False)
    assert quality(describe(t, original, width, 11, "", reason))[0]
    pt, lines = copyfit(t, args, original, 16)
    result = describe(t, lines, width, pt, "", reason)
    assert abs(pt / 11 - 1) <= t.d.copyfit_limit + 0.00001
    assert not quality(result)[0]
    assert "".join(r["text"].removesuffix("-").replace(" ", "") for r in result) == text.replace(
        " ", ""
    )
    t.d.copyfit_limit = 0
    assert copyfit(t, args, original, 16) is None


@pytest.fixture()
def handoff(tmp_path):
    data, report = export_book(ROOT / "examples/illustrated", installed=frozenset())
    folder = tmp_path / "transfer"
    r = package(data, report, folder)
    assert all(f["file"] and not f["installed"] for f in r["fonts"])
    assert str(ROOT) not in (folder / "manifest.json").read_text()
    assert (folder / "Document fonts/spectral-OFL.txt").is_file()
    return folder


def test_moved_idml_links_are_read_back_from_the_new_folder(handoff, tmp_path):
    dest = handoff.rename(tmp_path / "Proofs & pictures é")
    result = verify(dest, "Open.idml")
    assert result["placements"] and result["packaged_faces"] and not result["external_faces"]
    trees, _ = check_package((dest / "Open.idml").read_bytes())
    sources = [a.get("LinkResourceURI") for tree in trees.values() for a in tree.iter("Link")]
    assert len(sources) == result["placements"]
    for src in sources:
        path = Path(unquote(urlsplit(src).path))
        assert path.is_file() and path.parent == dest / "Links"
    with pytest.raises(LayoutError, match="new IDML"):
        verify(dest, "Open.idml")
    with pytest.raises(LayoutError):
        verify(dest, "../outside.idml")
    assert not (tmp_path / "outside.idml").exists()


@pytest.mark.parametrize("pattern", ["Links/*", "Document fonts/*.ttf", "Book.idml"])
def test_damaged_handoff_blocks_local_copy(handoff, pattern):
    next(handoff.glob(pattern)).write_bytes(b"incomplete")
    with pytest.raises(LayoutError, match="Missing or changed"):
        verify(handoff, "Open.idml")
    assert not (handoff / "Open.idml").exists()


def test_unlicensed_project_font_is_never_copied(tmp_path):
    data, report = export_book(ROOT / "examples/edition", installed=frozenset())
    font = report["fonts"][0]
    font["file"] = str(shutil.copyfile(font["file"], tmp_path / "custom.ttf"))
    result = package(data, report, tmp_path / "package")
    assert (
        result["warnings"][0]["code"] == "external_font"
        and result["verification"]["external_faces"] == 1
    )
    assert not (tmp_path / "package/Document fonts/custom.ttf").exists()
