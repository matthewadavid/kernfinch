"""Regressions reproduced in the review of ef34b50. All edits use temporary projects."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/agent_eval"))
import wordfile  # noqa: E402

from kernfinch.edition import manuscript as ms  # noqa: E402
from kernfinch.edition.printpdf import compose_edition, produce  # noqa: E402
from kernfinch.edition.reading import reading_pdf  # noqa: E402
from kernfinch.model import LayoutError  # noqa: E402

P = wordfile.paragraph
FIRST = "manuscript/01_tide.md"


@pytest.fixture
def book(tmp_path):
    return shutil.copytree(
        ROOT / "examples/edition",
        tmp_path / "book",
        ignore=shutil.ignore_patterns(".kernfinch", "builds"),
    )


def fresh_word_project(tmp_path, *blocks):
    folder = tmp_path / "word"
    (folder / "manuscript").mkdir(parents=True)
    shutil.copyfile(ROOT / "examples/edition/system.json", folder / "system.json")
    (folder / "manuscript/book.json").write_text(
        json.dumps(dict(title="Test", author="Author", parts=[], chapters={}))
    )
    wordfile.write(folder / "test.docx", *blocks)
    return folder


def test_import_preserves_stats_after_a_reference(tmp_path):
    root = fresh_word_project(
        tmp_path,
        P("The Marsh PDF 08", style="Heading1"),
        P("See page 9 for armor class (10) and hit points (8)."),
        P("The Fort PDF 09", style="Heading1"),
        P("Watch the gate."),
        P("The Chapel PDF 10", style="Heading1"),
        P("Light the lamps."),
    )
    info = ms.import_docx(root, "test.docx", "ch", split=True)["imported"]
    out = tmp_path / "proof"
    produce(root, out)
    text = " ".join(
        " ".join(p.extract_text().split()) for p in PdfReader(out / "interior.pdf").pages
    )
    assert "armor class (10) and hit points (8)" in text, text
    assert [ref["page"] for ref in info["page_references"]] == [9]
    assert [row["pages"] for row in info["typed_pages"]] == [[10], [8]]
    assert "See page 4 for armor class" in text


def test_price_remains_in_its_source_column(tmp_path):
    table = wordfile.table(
        [["Item", "Weight", "Price"], ["Starter kit", "75 gp"], ["Rope", "2 lb", "3 gp"]]
    )
    table = table.replace(
        "<w:tbl>", "<w:tbl><w:tblGrid>" + '<w:gridCol w:w="1800"/>' * 3 + "</w:tblGrid>"
    )
    cell = "<w:tr><w:tc>" + P("Starter kit")
    table = table.replace(
        cell, '<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' + P("Starter kit")
    )
    root = fresh_word_project(tmp_path, P("Equipment", style="Heading1"), table)
    ms.import_docx(root, "test.docx", "gear")
    row = next(
        s for s in (root / "manuscript/gear.md").read_text().splitlines() if "Starter kit" in s
    )
    assert row.strip("|").split("|")[2].strip() == "75 gp", row


def test_import_keeps_unregistered_draft(tmp_path):
    root = fresh_word_project(tmp_path, P("The Fort", style="Heading1"), P("Watch the gate."))
    draft = root / "manuscript/ch-01.md"
    original = b"# Draft\n\nPrivate revisions.\n"
    draft.write_bytes(original)
    try:
        ms.import_docx(root, "test.docx", "ch", split=True)
    except LayoutError as exc:
        assert exc.detail["code"] == "exists"
    assert draft.read_bytes() == original


def test_batch_write_rolls_back_on_second_file_error(book, monkeypatch):
    old = ms.read(book, FIRST)
    second = (book / "manuscript/extra.md").resolve()
    replace = Path.replace

    def fail_once(path, dest):
        if Path(dest).resolve() == second:
            raise OSError("simulated I/O failure")
        return replace(path, dest)

    monkeypatch.setattr(Path, "replace", fail_once)
    with pytest.raises((OSError, LayoutError)):
        ms.write(
            book,
            [
                dict(path=FIRST, sha256=old["sha256"], text=old["text"] + "\nNew text.\n"),
                dict(path="manuscript/extra.md", text="Draft"),
            ],
        )
    assert ms.read(book, FIRST)["sha256"] == old["sha256"]
    assert not second.exists()


def test_undo_creation_of_pins(book):
    previous = ms.write(book, [dict(path="pins.json", text='{"markers":{}}')])["project"][
        "previous"
    ]
    ms.restore(book, previous)
    assert not (book / "pins.json").exists()
    ms.restore(book, ms.history(book)["later"][0], expect=previous)
    assert ms.read(book, "pins.json")["text"] == '{"markers":{}}'
    with pytest.raises(LayoutError, match="Only manuscript"):
        ms.write(
            book, [dict(path="pins.json", delete=True, sha256=ms.read(book, "pins.json")["sha256"])]
        )


def test_undo_windows_line_endings(book):
    old = ms.read(book, FIRST)
    updated = old["text"].replace("a second town", "an old town").replace("\n", "\r\n")
    previous = ms.write(book, [dict(path=FIRST, sha256=old["sha256"], text=updated)])["project"][
        "previous"
    ]
    ms.restore(book, previous)
    assert ms.read(book, FIRST)["sha256"] == old["sha256"]
    ms.restore(book, ms.history(book)["later"][0], expect=previous)
    assert (book / FIRST).read_bytes() == updated.encode()


def test_right_hand_request_on_hidden_map_heading(book):
    (book / "art").mkdir(exist_ok=True)
    Image.new("RGB", (1800, 1200), "lightblue").save(book / "art/chart.png")
    Image.new("RGB", (600, 600), "red").save(book / "art/compass.png")
    meta = book / "manuscript/book.json"
    m = json.loads(meta.read_text())
    chapters = {}
    for i, (name, value) in enumerate(m["chapters"].items()):
        chapters[name] = value
        if i == 0:
            chapters["chart"] = {"running": "The Chart"}
    m["chapters"] = chapters
    meta.write_text(json.dumps(m))
    (book / "manuscript/chart.md").write_text(
        '# The Chart {#the-chart side="right" lead="compass"}\n\n:::art {#chart slot="chart" layout="turned" heading="hide"}\n:::\n'
    )
    engine, _ = compose_edition(book)
    assert engine.anchors["the-chart"] % 2 == 1, engine.anchors
    assert engine.anchors["art-chart"] == engine.anchors["the-chart"]
    assert engine.pages[engine.anchors["the-chart"] - 2].kind == "vignette"
    chapter = book / "manuscript/chart.md"
    chapter.write_text(chapter.read_text().replace('heading="hide"', 'heading="hide" side="left"'))
    with pytest.raises(LayoutError, match="disagree"):
        compose_edition(book)


def test_reading_pdf_accepts_inline_cover_art(book, tmp_path):
    engine, _ = compose_edition(book)
    front = tmp_path / "front.pdf"
    c = Canvas(str(front), pagesize=(engine.W, engine.H))
    c.drawInlineImage(Image.new("RGB", (85, 120), "green"), 0, 0, engine.W, engine.H)
    c.save()
    out = tmp_path / "reading.pdf"
    reading_pdf(book, out, front)
    assert len(PdfReader(out).pages) == len(engine.pages) + 1
    with pdfium.PdfDocument(out) as doc:
        cover = doc[0].render(scale=0.3).to_pil().convert("RGB")
        assert cover.getpixel((cover.width // 2, cover.height // 2)) == (0, 128, 0)


def test_git_records_executable_launchers():
    scripts = ("kernfinch", "ilayout", "dev")
    if (ROOT / ".git").exists():
        lines = subprocess.check_output(
            ["git", "ls-files", "-s", "--", *scripts], cwd=ROOT, text=True
        ).splitlines()
        assert len(lines) == 3 and all(line.startswith("100755 ") for line in lines), lines
    else:
        # Users can also run the suite in a distribution without a Git index.
        assert all((ROOT / name).stat().st_mode & 0o111 for name in scripts)


def test_merge_in_header_and_middle_preserves_rendered_price(tmp_path):
    from kernfinch.edition.words import extract, trace

    tbl = wordfile.table(
        [
            ["Item", "Shipping", "Price"],
            ["Box", "Included", "75 gp"],
            ["Map", "1 lb", "2 days", "3 gp"],
        ]
    )
    tbl = tbl.replace("<w:tbl>", "<w:tbl><w:tblGrid>" + "<w:gridCol/>" * 4 + "</w:tblGrid>")
    for label in ["Shipping", "Included"]:
        tbl = tbl.replace(
            "<w:tc>" + P(label), '<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' + P(label)
        )
    root = fresh_word_project(tmp_path, P("Costs", style="Heading1"), tbl)
    ms.import_docx(root, "test.docx", "costs")
    out = tmp_path / "proof"
    produce(root, out)
    words = extract(out / "interior.pdf")
    checks = trace(root, json.loads((out / "report.json").read_text()), words)
    cells = {
        c["source"].split("/")[-1]: " ".join(words[n - 1].text for n in c["word_ids"])
        for c in checks
        if c["kind"] == "cell"
    }
    assert cells["r0c4"].casefold() == "price"
    assert cells["r1c4"] == "75 gp" and cells["r2c4"] == "3 gp"
    assert "r1c3" not in cells and "r0c3" not in cells


def test_malformed_table_refused_before_writing(tmp_path):
    tbl = wordfile.table([["Name", "Cost"], ["Box", "4"]]).replace(
        "<w:tbl>", "<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid>"
    )
    root = fresh_word_project(tmp_path, P("Costs", style="Heading1"), tbl)
    old = ms.files(root)
    with pytest.raises(LayoutError, match="grid"):
        ms.import_docx(root, "test.docx", "costs")
    assert ms.files(root) == old


def test_short_lists_require_explicit_choice(tmp_path):
    from kernfinch.edition.pagerefs import link

    line = "Maps (p. 8), Docks (9)."
    made = [("maps", f"# Maps {{#maps}}\n\n{line}\n\n# Docks {{#docks}}", "Maps")]
    labels = [("Maps", (8, 8)), ("Docks", (9, 9))]
    _, found, left = link(made, labels, set())
    assert [r["page"] for r in found] == [8] and left[0]["pages"] == [9]
    _, found, left = link(made, labels, set(), short_lists=True)
    assert not left and [r["inferred"] for r in found] == [False, True]


def test_front_collision_requires_the_callers_hash(tmp_path):
    root = fresh_word_project(tmp_path, P("The Fort", style="Heading1"), P("Outside."))
    front = "manuscript/front.md"
    (root / front).write_text("Draft")
    old = ms.files(root)
    for expected, code in [(None, "exists"), ({front: "0" * 64}, "stale_file")]:
        with pytest.raises(LayoutError) as error:
            ms.import_docx(root, "test.docx", "fort", expected=expected)
        assert error.value.detail["code"] == code and ms.files(root) == old
    result = ms.import_docx(
        root, "test.docx", "fort", expected={front: ms.read(root, front)["sha256"]}
    )
    undo = ms.restore(root, result["project"]["previous"])
    assert undo["empty"] and undo["pages"] == 0 and ms.files(root) == old
    assert ms.restore(root, result["project"]["revision"])["pages"] == result["pages"]


@pytest.mark.parametrize("fail_at", range(1, 10))
def test_import_failure_at_each_replacement(book, monkeypatch, fail_at):
    from test_pictures import manuscript

    manuscript(book / "harbour.docx")
    old = ms.files(book)
    orig = Path.replace
    count = 0

    def fail_once(path, dest):
        nonlocal count
        count += 1
        if count == fail_at:
            raise OSError("simulated write failure")
        return orig(path, dest)

    monkeypatch.setattr(Path, "replace", fail_once)
    # Two chapters, manifest, three pictures, two snapshots and the history chain.
    with pytest.raises(OSError, match="simulated"):
        ms.import_docx(book, "harbour.docx", "harbour", split=True)
    assert ms.files(book) == old
    assert not list((book / "art").glob("harbour-*"))
    folder = book / ".kernfinch/edition"
    assert not list(folder.glob("*.json")) and not (folder / ".pending").exists()


def test_reopen_after_process_stops_during_history(book):
    from test_pictures import manuscript

    manuscript(book / "harbour.docx")
    old = ms.files(book)
    before = ms.history(book)
    child = """
import os,sys
from pathlib import Path
from kernfinch.edition import manuscript
original=Path.replace
def stop(path,dest):
    result=original(path,dest)
    if dest.name=="successors.json":
        os._exit(93)
    return result
Path.replace=stop
manuscript.import_docx(Path(sys.argv[1]),"harbour.docx","harbour",split=True)
"""
    assert subprocess.run([sys.executable, "-c", child, str(book)]).returncode == 93
    assert (book / ".kernfinch/edition/.pending").is_dir() and (
        book / "art/harbour-pic-01.png"
    ).exists()
    compose_edition(book)
    assert ms.files(book) == old and ms.history(book) == before
    assert not list((book / "art").glob("harbour-*"))


def test_generated_mcp_command_runs_from_another_directory(tmp_path):
    from kernfinch import __version__

    cli = ROOT / "kernfinch"
    config = json.loads(subprocess.check_output([cli, "mcp-config"], cwd=tmp_path))
    server = config["mcpServers"]["kernfinch"]
    assert Path(server["command"]).samefile(cli) and server["args"] == ["mcp"]
    assert (
        subprocess.check_output([server["command"], "--version"], cwd=tmp_path, text=True).strip()
        == __version__
    )


def test_tampered_history_cannot_remove_optional_files(book):
    result = ms.write(book, [dict(path="pins.json", text='{"markers":{}}')])
    rev = result["project"]["previous"]
    snapshot = book / f".kernfinch/edition/{rev}.json"
    data = json.loads(snapshot.read_bytes())
    data[FIRST] += "Changed"
    snapshot.write_text(json.dumps(data))
    with pytest.raises(LayoutError, match="recorded revision"):
        ms.restore(book, rev)
    assert (book / "pins.json").is_file()


def test_omitted_word_cells_preserve_column_positions(tmp_path):
    from kernfinch import docx

    tbl = wordfile.table([["Item", "Weight", "Cost"], ["2 lb"]])
    tbl = tbl.replace(
        "<w:tr><w:tc>" + P("2 lb"),
        '<w:tr><w:trPr><w:gridBefore w:val="1"/><w:gridAfter w:val="1"/></w:trPr><w:tc>'
        + P("2 lb"),
    )
    root = fresh_word_project(tmp_path, tbl)
    blocks, _ = docx.read(root / "test.docx")
    assert blocks[0]["rows"][1] == ["", "2 lb", ""]


def test_ambiguous_list_preserves_combat_values(tmp_path):
    line = "Stats (p. 9), armor class (10), hit points (8)."
    root = fresh_word_project(
        tmp_path,
        P("Gate PDF 08", style="Heading1"),
        P(line),
        P("Keep PDF 09", style="Heading1"),
        P("Look."),
        P("Town PDF 10", style="Heading1"),
        P("Wait."),
    )
    info = ms.import_docx(root, "test.docx", "ch", split=True)["imported"]
    assert "armor class (10), hit points (8)" in (root / "manuscript/ch-01.md").read_text()
    assert [entry["pages"] for entry in info["typed_pages"]] == [[10], [8]]


def test_front_is_reserved_even_when_front_matter_is_disabled(book):
    wordfile.write(book / "draft.docx", P("Foreword", style="Heading1"), P("Opening."))
    before = ms.files(book)
    with pytest.raises(LayoutError, match="reserved"):
        ms.import_docx(book, "draft.docx", "front", front=False)
    assert ms.files(book) == before and not ms.history(book)["recorded"]
