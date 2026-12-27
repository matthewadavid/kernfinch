"""Production acceptance on synthetic complete books. No publisher files or print jobs."""

import json
from types import SimpleNamespace as NS
from zipfile import ZipFile

import pytest
from PIL import Image

from kernfinch import docx, server
from kernfinch.cli import dispatch, parse
from kernfinch.edition import publishing
from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.qualification import qualify
from kernfinch.edition.quality import fitted_frame, flow_review, preflight
from kernfinch.edition.source import Block, Picture, Source
from kernfinch.model import LayoutError, digest


def word(tmp_path, body):
    f = tmp_path / "original.docx"
    with ZipFile(f, "w") as z:
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{docx.W[1:-1]}"><w:body>{body}</w:body></w:document>',
        )
    return f


def para(text):
    return "<w:p><w:r><w:t>" + text + "</w:t></w:r></w:p>"


def grid(*cells):
    return (
        "<w:tbl><w:tblGrid>"
        + "<w:gridCol/>" * len(cells)
        + "</w:tblGrid><w:tr>"
        + "".join("<w:tc>" + c + "</w:tc>" for c in cells)
        + "</w:tr></w:tbl>"
    )


def test_nested_grid_preserves_cell_and_reading_order(tmp_path):
    inner = grid(para("One"), para("Two"))
    f = word(tmp_path, grid(para("A") + inner + para("B"), para("C")))
    rows, log = docx.read(f)
    assert rows[0]["rows"] == [["A One · Two B", "C"]]
    assert any("nested" in x["what"] for x in log)
    assert f.read_bytes()


def test_nested_word_box_and_control(tmp_path):
    passage = grid(para("Before") + grid(para("A"), para("B")) + para("After"))
    f = word(
        tmp_path,
        "<w:sdt><w:sdtContent>"
        + para("Opening")
        + passage
        + "</w:sdtContent></w:sdt>"
        + para("Ending"),
    )
    original = f.read_bytes()
    result = ingest([f], tmp_path / "project", "An example", "An author")
    assert result["details"]["coverage"]["ordered_match"]
    assert result["details"]["coverage"]["source_characters"] == len("OpeningBeforeABAfterEnding")
    assert f.read_bytes() == original


def test_nested_limit(tmp_path):
    raw = para("End")
    for _ in range(15):
        raw = grid(raw)
    with pytest.raises(LayoutError, match="deeply"):
        docx.read(word(tmp_path, raw))


@pytest.mark.parametrize("mark", ["⚜ ⚜ ⚜", "————— ⚔ —————", "❧", "★ ★ ★", "✦"])
def test_plain_ornament_preserves_surrounding_prose(tmp_path, mark):
    assert not docx.scene_break(dict(role="body", text=mark + " Prose"))
    assert not docx.scene_break(dict(role="heading2", text=mark))
    f = word(tmp_path, para("A") + para(mark) + para("B"))
    markdown, _ = docx.to_markdown(docx.read(f)[0], chapter="Chapter")
    assert markdown.index("A") < markdown.index(":::scene") < markdown.index("B")


def test_external_targets_and_internal_links(tmp_path):
    one, two = [tmp_path / f"{i}.md" for i in [1, 2]]
    one.write_text("# First\n\nSee page {{page:local}} and page {{page:other}}.\n")
    two.write_text("# Another {#local}\n\n[Full work](#other)\n")
    dest = tmp_path / "book"
    with pytest.raises(LayoutError, match="Unknown cross-reference"):
        ingest([one, two], dest, "Testing")
    assert not dest.exists()
    with pytest.raises(LayoutError, match="local destination"):
        ingest([one, two], dest, "Testing", external={"local": "Skip"})
    r = ingest([one, two], dest, "Testing", external={"other": "Volume II, chapter 4"})
    assert len(r["details"]["external"]) == 2
    assert Source(dest).refs == ["local"]
    assert "Volume II, chapter 4" in (dest / "manuscript/chapter2.md").read_text()
    assert verify_intake(dest)["status"] == "Verified"
    (dest / r["files"][0]["path"]).write_text("replacement")
    assert verify_intake(dest)["status"] == "Changed"


def test_external_word_reference(tmp_path):
    f = word(tmp_path, para("See page {{page:east}}."))
    d = tmp_path / "book"
    info = ingest([f], d, "Test", external={"east": "Atlas, East"})
    assert info["details"]["external"][0]["target"] == "east"
    assert "See Atlas, East." in (d / "manuscript/text-01.md").read_text()


def test_ingest_art_preflight_before_layout(tmp_path, monkeypatch):
    from kernfinch.edition.book import Edition

    f = tmp_path / "text.md"
    f.write_text("# Day one\n\n![Hill](hill.png)\n\nAt noon.\n")
    Image.new("RGB", (320, 480), "red").save(tmp_path / "hill.png")
    d = tmp_path / "book"
    info = dispatch(parse(["ingest", str(f), "--out", str(d), "--title", "A day"]))
    assert info["art"] == 1
    assert (d / "art/img-1-3-hill.png").read_bytes() == (tmp_path / "hill.png").read_bytes()
    monkeypatch.setattr(Edition, "build", lambda self: pytest.fail("preflight paginated the book"))
    monkeypatch.setattr(server, "edition_root", d)
    v = dispatch(parse(["art-check", str(d)]))
    assert v["warnings"] == 1 and v["items"][0]["max_mm"] == [27.09, 40.64]
    assert v == server.layout_edition_art_check()
    assert server.layout_edition_intake_status()["status"] == "Verified"
    with pytest.raises(LayoutError):
        preflight(d, ppi=0)


@pytest.mark.parametrize(
    "href", ["../else.png", "https://example.org/image.png", "bad.png", "escape.png"]
)
def test_art_paths_are_confined_and_atomic(tmp_path, href):
    d = tmp_path / "ms"
    d.mkdir()
    Image.new("RGB", (12, 12)).save(tmp_path / "else.png")
    (d / "escape.png").symlink_to(tmp_path / "else.png")
    f = d / "test.md"
    f.write_text("# A\n\n![x](" + href + ")")
    with pytest.raises(LayoutError):
        ingest([f], tmp_path / "book", "Book")
    assert not (tmp_path / "book").exists()


def test_no_scaling_up_and_no_bleed_shrinking():
    spec = Picture(min_ppi=300)
    x, y, w, h = fitted_frame(10, 30, 300, 200, 1125, 750, spec, "half")
    assert w == pytest.approx(270) and h == pytest.approx(180)
    assert (x + w / 2, y + h / 2) == (160, 130)
    assert fitted_frame(10, 30, 300, 200, 3000, 3000, spec, "plate") == (10, 30, 300, 200)
    for role in ["spread", "opener", "portrait", "half"]:
        with pytest.raises(LayoutError):
            fitted_frame(10, 30, 300, 200, 500, 100, spec, role)


def test_editorial_score_deduplicates_pages_and_keeps_evidence():
    seq = [
        Block(kind, text, src=f"chapter:{n}")
        for n, (kind, text) in enumerate(
            [
                ("h2", "Where"),
                ("body", "Clues:"),
                ("number", "First"),
                ("number", "Last"),
                ("number", "Third"),
            ]
        )
    ]
    # Written 1, 3, 4: the printed numbers part from them at the second item.
    seq[3].attr = {"typed": 3, "label": "2."}
    source = NS(chapters=[("chapter", {}, seq)])
    report = dict(
        sources={b.src: [p] for b, p in zip(seq, [1, 2, 3, 4, 4], strict=True)}, page_count=5
    )
    result = flow_review(source, report, [])
    assert result["counts"] == {
        "stranded_heading": 1,
        "isolated_list_item": 1,
        "detached_lead": 1,
        "list_sequence": 1,
    }
    assert result["pages"] == [1, 2, 3, 4] and result["clear_percent"] == 20
    assert all(n["source"].startswith("chapter:") for n in result["findings"])


def test_qualification_packages_only_eligible_profiles(tmp_path):
    f = tmp_path / "book.md"
    f.write_text("# Arrival\n\nIt was still early.\n\n## Birds\n\nA finch sang in the garden.")
    project = tmp_path / "project"
    ingest([f], project, "A Garden", "Test")
    cfg = tmp_path / "catalog.json"
    cfg.write_text(
        json.dumps(
            dict(
                books=[
                    dict(
                        id="sample",
                        project="project",
                        brand="lamplight",
                        template="hearth",
                        binding=dict(profiles=["bookvault", "kdp"]),
                    )
                ]
            )
        )
    )
    workspace = tmp_path / "library"
    publishing.create(cfg, workspace)
    target = tmp_path / "packets"
    result = qualify(workspace, target)
    assert result["bound_passes"] == 0 and result["profiles"] == 2 and result["on_hold"] == 1
    cases = result["books"]["sample"]["profiles"]
    assert cases["kdp"]["hold"] and "packet" not in cases["kdp"]
    selected = cases["bookvault"]
    assert selected["physical"] == "Awaiting bound copy"
    packet = target / selected["packet"]["path"]
    assert digest(packet.read_bytes()) == selected["packet"]["sha256"]
    with ZipFile(packet) as zip:
        assert zip.testzip() is None and {
            "Proof/interior.pdf",
            "Proof/wrap.pdf",
            "Inspection/ticket.pdf",
        } <= set(zip.namelist())
    with pytest.raises(LayoutError):
        qualify(workspace, target)
    (project / "originals/001.md").write_text("changed")
    with pytest.raises(LayoutError, match="modified originals"):
        qualify(workspace)


def test_nested_contents_control_keeps_outer_story(tmp_path):
    control = (
        '<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/>'
        "</w:docPartObj></w:sdtPr><w:sdtContent>"
        "<w:p><w:r><w:instrText> TOC </w:instrText><w:t>Old entries</w:t></w:r></w:p>"
        "</w:sdtContent></w:sdt>"
    )
    body = (
        "<w:sdt><w:sdtContent>"
        + para("Before")
        + control
        + para("After")
        + "</w:sdtContent></w:sdt>"
    )
    f = word(tmp_path, body)
    blocks, _ = docx.read(f)
    assert [b["text"] for b in blocks] == ["Before", "After"]
    info = ingest([f], tmp_path / "project", "Book")
    assert info["details"]["coverage"]["source_characters"] == len("BeforeAfter")


def test_native_recomposition_is_distinct_from_missing_text(tmp_path, monkeypatch):
    from reportlab.pdfgen.canvas import Canvas

    from kernfinch.edition.qualification import native_distribution

    def make(name, pages):
        c = Canvas(str(tmp_path / name))
        for text in pages:
            c.drawString(50, 100, text)
            c.showPage()
        c.save()

    make("interior.pdf", ["The red", "bird sang."])
    listed = tmp_path / "checksums.json"
    listed.write_text("{}")
    assert native_distribution(tmp_path) is None
    listed.write_text('{"adobe.pdf": ""}')
    make("adobe.pdf", ["The", "red bird sang."])
    for backend in ["default", "fallback"]:
        if backend == "fallback":
            monkeypatch.setattr("kernfinch.comparison.shutil.which", lambda name: None)
        result = native_distribution(tmp_path)
        assert result["same_character_counts"] and result["review_pages"] == [1, 2]
    make("adobe.pdf", ["The red"])
    result = native_distribution(tmp_path)
    assert not result["same_character_counts"] and result["review_pages"] == [2]
