"""Whole-book fit, reference binding and physical shell regression checks."""

import json
from types import SimpleNamespace as NS

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from test_production25 import kit as kit
from test_production26 import stock

from kernfinch.cli import dispatch, parse
from kernfinch.edition import chapterfit, completion, factory, semantic, visualcheck
from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.production import Binding
from kernfinch.edition.source import Source
from kernfinch.edition.templates import plan
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError, digest


def book(tmp_path, body):
    m = tmp_path / "book.md"
    m.write_text("# At Sea\n\n" + body)
    root = tmp_path / "project"
    ingest([m], root, "Book", "Test")
    return root


def test_division_too_wide(tmp_path, monkeypatch):
    root = book(tmp_path, "Long words.")
    t = Type(Source(root))
    monkeypatch.setattr(t, "divisions", lambda word: [6] if len(word) > 7 else [])
    rows = t._wrap("Krummtann", 33.93, 10, "r", 0, 0, "left", 0, True)
    assert len(rows) > 1 and "".join(x[0][0][0][1].rstrip("-") for x in rows) == "Krummtann"
    with pytest.raises(LayoutError):
        t._wrap("WW", 1, 10, "r", 0, 0, "left", 0, True)


def test_runes_counted(tmp_path):
    root = book(tmp_path, "ᚨ ᚨ ☐")
    assert (root / "originals/001.md").read_text().endswith("ᚨ ᚨ ☐")
    items = json.loads((root / "intake.json").read_bytes())["details"]["transformations"]
    assert items[0]["count"] == 2 and items[0]["substitute"] == "[Ansuz]"


def test_named_and_qualified(tmp_path):
    root = book(
        tmp_path,
        "See {{Bestiary/Tern}} and {{A Day}}.\n\n## Bestiary entry\n\n### Tern\n\nLong wings.\n\n***A Day***\n\nOne tide.",
    )
    source = Source(root)
    assert source.refs == ["ref-tern", "ref-a-day"]
    # The IDs stand in the manuscript, on the heading and the paragraph they name.
    text = (root / "manuscript/chapter1.md").read_text()
    assert "### Tern {#ref-tern}\n" in text and "***A Day*** {#ref-a-day}\n" in text
    assert "locators" not in json.loads((root / "manuscript/book.json").read_bytes())
    assert not completion.inspect(root)["findings"]


def test_ambiguous_name_stays_open(tmp_path):
    root = book(tmp_path, "See {{Reef}} and {{Quay}}.\n\n## Reef\n\nWet.\n\n## Reef\n\nDry.")
    assert not Source(root).refs
    assert completion.inspect(root)["counts"] == {"unresolved_reference": 2}


@pytest.mark.parametrize("code", ["page:404", "page:two words", "page:"])
def test_invalid_live_reference_rejected(tmp_path, code):
    with pytest.raises(LayoutError):
        book(tmp_path, "See {{" + code + "}}.")


def test_printed_auto_and_range(tmp_path):
    root = book(
        tmp_path,
        "See The Tower (p. 7), also (pp. 4–5) and (core p. 4).\n\n## The Tower\n\nOne.\n\n## The Bridge\n\nTwo.",
    )
    original = (root / "manuscript/chapter1.md").read_bytes()
    audit = semantic.bind(root)
    assert audit["linked"] == 1 and audit["pending"] == 1
    mapping = tmp_path / "map.json"
    mapping.write_text(
        json.dumps(dict(project=audit["project"], pages={"4": "The Tower", "5": "The Bridge"}))
    )
    dest = tmp_path / "copy"
    result = dispatch(
        parse(["reference-bind", str(root), "--map", str(mapping), "--out", str(dest)])
    )
    assert result["linked"] == 2 and len(Source(dest).refs) == 3
    assert verify_intake(dest)["status"] == "Verified"
    assert "(core p. 4)" in (dest / "manuscript/chapter1.md").read_text()
    assert (root / "manuscript/chapter1.md").read_bytes() == original
    (root / "manuscript/chapter1.md").write_bytes(original + b"\nMore.")
    with pytest.raises(LayoutError, match="revision"):
        semantic.bind(root, mapping)


def test_range_never_partly_linked(tmp_path):
    root = book(tmp_path, "See (pp. 4–5).\n\n## Rocks\n\nWet.")
    mapping = tmp_path / "map.json"
    mapping.write_text(
        json.dumps(dict(project=semantic.bind(root)["project"], pages={"4": "Rocks"}))
    )
    result = semantic.bind(root, mapping, tmp_path / "copy")
    assert not result["linked"] and not Source(tmp_path / "copy").refs
    with pytest.raises(LayoutError):
        semantic.bind(root, out=root / "inside")


def test_turn_competition(monkeypatch):
    base = plan("hearth")
    turn = chapterfit.Turn("s", 3, "isolated_list_item", "b", "a", False, {"z": 12.8}, {"z": 13.1})
    monkeypatch.setattr(chapterfit, "choices", lambda *_: {"s": [turn]})

    def compare(options):
        assert len(options) == 3 and not base.edits
        return options[1]

    result = chapterfit.coordinate(
        lambda: (None, None, None, base), lambda draft, items, name: name, choose=compare
    )
    assert result["rounds"] == ["chapters-recover"] and result["tested"] == 3


def test_split_penalty():
    b = NS(s=NS(chapters=[("s", {}, [NS(kind="number", src="a")])]), typography=[])

    def rank(pages):
        return chapterfit.score(b, dict(sources={"a": pages}), 1, 1, [])

    assert rank([1]) < rank([1, 2])


def test_raster_gap_on_dark_paper():
    image = Image.new("RGB", (480, 620), "#111111")
    draw = ImageDraw.Draw(image)
    for n in range(100, 480, 20):
        draw.rectangle((65, n, 390, n + 5), fill="white")
    before = visualcheck.measure(image)
    draw.rectangle((0, 200, 479, 380), fill="#111111")
    after = visualcheck.measure(image)
    assert after["gap_pct"] > 30 > before["gap_pct"] and after["ink_pct"] < before["ink_pct"]


def test_visual_proof(kit, tmp_path):
    folder = kit[0] / "books/book/000001"
    check = dispatch(parse(["visual-check", str(folder)]))
    assert check["pdf_sha256"] == digest((folder / "interior.pdf").read_bytes())
    assert not any(row["routine"] for row in check["pages"] if row["kind"] == "title")
    (tmp_path / "report.json").write_bytes((folder / "report.json").read_bytes())
    (tmp_path / "interior.pdf").write_bytes(b"stale")
    with pytest.raises(LayoutError):
        visualcheck.inspect(tmp_path)


def test_illustrated_studies(kit, tmp_path):
    path = tmp_path / "art.png"
    Image.new("RGB", (300, 500), "orange").save(path)
    dest = tmp_path / "study"
    result = factory.study(kit[0], "book", path, dest)
    assert len(result["studies"]) == 3 and len(result["holds"]) >= 5
    for kind, item in result["studies"].items():
        sheet = factory.Sheet.model_validate(item["sheet"])
        g = sheet.fit(Binding())[1]
        assert factory.folds(g) == item["folds_mm"]
        assert not item["preflight"]["unsafe_glyphs"]
        assert "INSPECTION ONLY" not in PdfReader(dest / (kind + ".pdf")).pages[0].extract_text()
        assert "INSPECTION ONLY" in PdfReader(dest / (kind + "-guides.pdf")).pages[0].extract_text()
    assert len(result["studies"]["jacket"]["folds_mm"]) == 6


def test_jacket_requires_independent_folds():
    sheet = factory.Sheet(
        binding="jacket",
        document_mm=[554, 266],
        trim_mm=[178, 254],
        edge_mm=3,
        safety_mm=5,
        spine_mm=12,
        flap_mm=80,
    )
    with pytest.raises(LayoutError):
        sheet.fit(Binding())
    with pytest.raises(LayoutError):
        sheet.model_copy(update=dict(overhang_mm=3, hinge_mm=3)).fit(Binding())


def test_supplier_fit_tamper_and_reading(kit, tmp_path):
    library = kit[0]
    folder = library / "books/book/000001"
    record = json.loads((folder / "production/production.json").read_bytes())
    front = record["editions"]["digital"]["geometry"]
    trim = [front["width"], front["height"]]
    pages = len(PdfReader(folder / "interior.pdf").pages)
    g = Binding(case_spine_mm=5).dimensions("collector", trim, pages)
    template = tmp_path / "test.pdf"
    c = Canvas(str(template), pagesize=(g["width"] * mm, g["height"] * mm))
    c.showPage()
    c.save()
    sheet = dict(
        binding="jacket",
        document_mm=[g["width"], g["height"]],
        trim_mm=trim,
        edge_mm=3,
        safety_mm=5,
        spine_mm=5,
        flap_mm=80,
        hinge_mm=7,
        overhang_mm=3,
    )
    settings = dict(
        stock(),
        sheet=sheet,
        pages=pages,
        fold_tolerance_mm=0.4,
        allowance_mm=5 - ((pages + 1) // 2) * 0.1,
        template_sha256=digest(template.read_bytes()),
    )
    spec = tmp_path / "stock.json"
    spec.write_text(json.dumps(settings))
    dest = tmp_path / "paired"
    result = factory.measure(template, spec, library, "book", dest)
    assert (
        result["holds"] and factory.inspect_fit(library, dest)["physical"] == "Awaiting bound copy"
    )
    form = result["fit_form"]
    form["observation"] = dict(
        reviewer="Synthetic",
        inspected_on="2020-01-01",
        stock_confirmed=True,
        trim_mm=trim,
        spine_mm=5,
        folds_mm=result["folds_mm"],
        opens_flat=True,
        boards_and_joints_fit=True,
        type_clear=True,
        color_approved=True,
    )
    (dest / "fit.json").write_text(json.dumps(form))
    assert all(factory.inspect_fit(library, dest)["checks"].values())
    form["observation"]["folds_mm"][0] += 3
    (dest / "fit.json").write_text(json.dumps(form))
    assert factory.inspect_fit(library, dest)["physical"] == "Hold"
    (dest / "wrap.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError):
        factory.inspect_fit(library, dest)


def test_two_destinations_on_same_old_page(tmp_path):
    root = book(
        tmp_path, "See (p. 8) and (p. 8).\n\n## High tide\n\nTop.\n\n## Low tide\n\nBottom."
    )
    result = semantic.bind(root)
    m = tmp_path / "map.json"
    m.write_text(
        json.dumps(
            dict(
                project=result["project"],
                pages={"8": "High tide"},
                citations={result["records"][1]["id"]: "Low tide"},
            )
        )
    )
    status = semantic.bind(root, m)
    a, b = status["records"]
    assert a["targets"] != b["targets"] and b["method"] == "citation"


def test_mcp_reference_audit(tmp_path, monkeypatch):
    from kernfinch import server

    root = book(tmp_path, "See The Bay (p. 8).\n\n## The Bay\n\nShallow.")
    monkeypatch.setattr(server, "edition_root", root)
    assert server.layout_reference_audit()["linked"] == 1
    assert server.layout_rendered_review("../escape").isError


def test_marked_source_recovery(tmp_path):
    root = book(
        tmp_path, "Read (p. 5), check (p. 6).\n\n## A very long heading\n\nThe water rises at noon."
    )
    marked = tmp_path / "companion.md"
    marked.write_text(
        "<!-- p.5 -->\n## A very long heading\n<!-- p.5 -->\nThe water rises at noon.\n<!-- p.6 -->\nSomething else."
    )
    status = dispatch(parse(["reference-bind", str(root), "--folio-source", str(marked)]))
    assert status["linked"] == status["pending"] == 1
    assert status["records"][0]["destinations"] == ["chapter1:5"]
    marked.write_text("<!-- p.5 -->\n<!-- p.1 -->\n")
    with pytest.raises(LayoutError):
        semantic.bind(root, folio_source=marked)


def test_identical_passages_do_not_create_a_folio(tmp_path):
    root = book(tmp_path, "Read (p. 5).\n\nThe water rises at noon.\n\nThe water rises at noon.")
    marked = tmp_path / "old.md"
    marked.write_text("<!-- p.5 -->\nThe water rises at noon.\n")
    assert semantic.bind(root, folio_source=marked)["pending"] == 1


def test_framed_small_art(kit, tmp_path):
    path = tmp_path / "small.jpg"
    Image.new("RGB", (540, 870), "teal").save(path)
    result = dispatch(
        parse(
            [
                "cover-study",
                str(kit[0]),
                "book",
                "--framed",
                "--art",
                str(path),
                "--out",
                str(tmp_path / "result"),
            ]
        )
    )
    assert result["framed"]
    assert all(
        s["ppi"] >= 300 and s["preflight"]["unsafe_glyphs"] == 0 for s in result["studies"].values()
    )


def test_rule_clearance(tmp_path):
    path = tmp_path / "lines.pdf"
    c = Canvas(str(path), pagesize=(220, 300))
    for level in (155, 125):
        c.drawString(30, 150, "The quick brown fox")
        c.line(20, level, 180, level)
        c.showPage()
    c.save()
    result = visualcheck.rule_clearance(path)
    assert [x["page"] for x in result["findings"]] == [1] and result["findings"][0]["overlap"]


def test_page_local_table_has_fixed_rows(tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    from test_book_idml import copy, first_chapter

    from kernfinch.edition.idml import export_book

    root = copy(tmp_path)
    chapter = first_chapter(root)
    chapter.write_text(
        chapter.read_text() + "\n\n| Start | End |\n| --- | --- |\n| North | South |\n"
    )
    for preserve, value in [(True, b"false"), (False, b"true")]:
        data, _ = export_book(root, preserve_pages=preserve)
        with ZipFile(BytesIO(data)) as archive:
            stories = b"".join(
                archive.read(f) for f in archive.namelist() if f.startswith("Stories/")
            )
            assert b'AutoGrow="' + value + b'"' in stories


def test_library_displays_installed_version(kit):
    from kernfinch import __version__

    html = (kit[0] / "index.html").read_text()
    assert f"Publishing &nbsp; / &nbsp; {__version__}</span>" in html
