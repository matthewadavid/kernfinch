"""Synthetic regressions for structured layout, approval history and cover fit."""

import json
from types import SimpleNamespace as NS
from zipfile import ZipFile

import pytest
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from test_book_idml import copy, first_chapter
from test_production24 import para, word
from test_production25 import kit as kit

from kernfinch.cli import dispatch, parse
from kernfinch.edition import bound, chapterfit, factory, signoff
from kernfinch.edition.idml import export_book, proof_lines
from kernfinch.edition.intake import ingest
from kernfinch.edition.production import Binding
from kernfinch.edition.templates import plan
from kernfinch.model import LayoutError, digest


def split(text, words, links=()):
    return proof_lines(
        NS(
            letters=[("roman", ch) for ch in text],
            origin=NS(initial=False),
            links=links,
            ops=[(0, 0, j, 0, 0, 0, [(0, 0, w)]) for j, w in enumerate(words)],
        )
    )


def test_line_breaks_only_at_spaces():
    assert split("one two three", ["one", "two", "three"]) == {3, 7}
    assert not split("one two", ["one", "two"], [(0, 7)])
    assert not split("one two", ["one", "more"])
    assert not split("one\u00a0two", ["one", "two"])
    assert not split("cedar", ["ce-", "dar"])


def test_preserved_table_is_editable(tmp_path):
    root = copy(tmp_path)
    f = first_chapter(root)
    f.write_text(
        f.read_text()
        + "\n\n| Day | Route |\n| --- | --- |\n| East | "
        + "over the ridge " * 14
        + "|\n"
    )
    data, r = export_book(root, preserve_pages=True)
    assert r["structured_breaks"]["table"] > 0
    assert export_book(root)[1]["structured_breaks"] == {}
    from io import BytesIO

    with ZipFile(BytesIO(data)) as archive:
        stories = b"".join(archive.read(n) for n in archive.namelist() if n.startswith("Stories/"))
        assert b"<Cell " in stories and stories.count(b"ridge") >= 14


def test_word_mission_symbol(tmp_path):
    f = word(tmp_path, para("One ⊕ bonus."))
    data = ingest([f], tmp_path / "project", "Book", "Writer")
    assert data["details"]["coverage"]["ordered_match"]
    assert any("⊕" in item["what"] for item in data["details"]["left_out"])


def test_markdown_keeps_symbol_history(tmp_path):
    f = tmp_path / "story.md"
    f.write_text("# Jobs\n\n★ first ★ second")
    data = ingest([f], tmp_path / "project", "Book", "Writer")
    item = data["details"]["transformations"][0]
    assert item["count"] == 2 and item["original"] == "★" and item["substitute"] == "◆"
    assert f.read_text().count("★") == 2


def test_turn_alternatives_are_independent():
    original = plan("hearth")
    batch = [
        chapterfit.Turn("one", 3, "isolated_list_item", "end", "start", False, {"p": 13.0}),
        chapterfit.Turn("two", 7, "stranded_heading", "title", "title", True, {}),
    ]
    a, rows = chapterfit.propose(original, batch, "carry")
    b, _ = chapterfit.propose(original, batch, "recover")
    assert len(rows) == 2 and a.edits.heading_turns == ["title"] and a.edits.breaks == {"start": 0}
    assert b.edits.paragraph_leading == {"p": 13.0} and not original.edits


def test_chapter_budget(monkeypatch):
    turns = [
        chapterfit.Turn("one", i, "isolated_list_item", str(i), str(i), False, {})
        for i in range(18)
    ]
    monkeypatch.setattr(chapterfit, "choices", lambda *_: {"one": turns})
    base = plan("hearth")
    sizes = []
    result = chapterfit.coordinate(
        lambda: (None, None, None, base), lambda d, rows, m: sizes.append(len(rows)), budget=3
    )
    assert sizes == [18, 9, 9] and result["tested"] == 3 and not result["accepted"]


def book():
    return dict(
        review=dict(
            completion=dict(
                findings=[dict(code="pending_art", source="Maps", pages=[2], excerpt="Map pending")]
            )
        ),
        assets=dict(slots={}, placements=[], images={}),
    )


def decide(report, action):
    row = report["items"][0]
    return signoff.Decision(
        revision=report["revision"],
        item=row["item"],
        previous=row["previous"],
        action=action,
        reviewer="Editor",
        reason="Scale",
    )


def test_replacement_is_separate_from_proof(tmp_path):
    d = tmp_path / "000001"

    def view(*args):
        return signoff.review(d, book(), digest(b"one"), *args)

    art = tmp_path / "map.png"
    Image.new("RGB", (40, 25)).save(art)
    supply = decide(view(), "supply")
    assert view(supply, art)["events"] == 1 and view()["events"] == 0
    with pytest.raises(LayoutError):
        view(decide(view(), "approve"))
    saved = view(supply, art, True)
    assert saved["items"][0]["replacement"]["sha256"] == digest(art.read_bytes())
    with pytest.raises(LayoutError):
        view(supply, art, True)
    view(decide(saved, "approve-replacement"), None, True)
    assert view()["items"][0]["status"] == "approved for placement" and view()["open"] == 1
    next((tmp_path / "decisions").rglob("*.png")).write_bytes(b"changed")
    with pytest.raises(ValueError):
        view()


def test_decisions_reject_changed_proofs(tmp_path):
    f = tmp_path / "000001"
    row = decide(signoff.review(f, book(), digest(b"one")), "return")
    with pytest.raises(LayoutError):
        signoff.review(f, book(), digest(b"two"), row)
    signoff.review(f, book(), row.revision, row, None, True)
    log = next(tmp_path.rglob("*.json"))
    log.write_text(log.read_text().replace("Scale", "New scale"))
    with pytest.raises(LayoutError):
        signoff.review(f, book(), row.revision)


def test_signoff_in_packets(kit):
    library, packet = kit
    report = dispatch(parse(["signoff", str(library), "book"]))
    with ZipFile(packet) as archive:
        assert (
            json.loads(archive.read("Inspection/approvals.json"))["revision"] == report["revision"]
        )
    assert report["events"] == 0 and report["schema"]["additionalProperties"] is False


def template(tmp_path, width=496, rotate=False, extra=False):
    f = tmp_path / "example.pdf"
    c = Canvas(str(f), pagesize=(width * mm, 325 * mm))
    if rotate:
        c.setPageRotation(90)
    rows = [
        "Wraparound Area",
        "20 mm",
        "Safety Margin - Content close to the edge could be trimmed off",
        "5 mm",
        "Spine - Keep content central and avoid the edges",
        "14 mm",
        "Document Size",
        "19x12In (w x h) / 496x325mm",
        "Finished Size",
        "8x11In (w x h) / 216x279mm",
    ]
    if extra:
        rows += rows[:2]
    for j, text in enumerate(rows):
        c.drawString(20, 100 + 16 * j, text)
    c.save()
    return f


def test_vendor_dimensions(tmp_path):
    result = dispatch(parse(["cover-template", str(template(tmp_path))]))
    assert result["geometry"]["hinge"] == 2 and result["inferred_overhang_mm"] == 3
    assert result["holds"] and "review" not in result


@pytest.mark.parametrize("kw", [dict(width=498), dict(rotate=True), dict(extra=True)])
def test_vendor_ambiguity(tmp_path, kw):
    with pytest.raises(LayoutError):
        factory.measure(template(tmp_path, **kw))


def test_wrong_trim_does_not_build(kit, tmp_path):
    out = tmp_path / "out"
    result = factory.measure(template(tmp_path), library=kit[0], book="book", out=out)
    assert len(result["holds"]) == 2 and not (out / "wrap.pdf").exists()


def stock():
    return dict(
        printer="bookvault",
        reference="Test",
        template_sha256=digest(b"one"),
        name="Fictional",
        pages=101,
        caliper_mm=0.1,
        allowance_mm=1,
        trim_tolerance_mm=1,
        spine_tolerance_mm=0.1,
    )


def test_whole_leaves_and_wrong_template(tmp_path):
    s = factory.Stock.model_validate(stock())
    assert s.estimate() == 6.1
    with pytest.raises(LayoutError):
        factory.extract(template(tmp_path).read_bytes(), s)


def test_stock_mismatch(tmp_path):
    f = template(tmp_path)
    path = tmp_path / "stock.json"
    path.write_text(json.dumps(dict(stock(), template_sha256=digest(f.read_bytes()))))
    result = factory.measure(f, path)
    assert result["delta_mm"] == -7.9 and result["holds"]


def test_reject_false_paperback():
    with pytest.raises(LayoutError):
        factory.Sheet(
            binding="paperback",
            document_mm=[400, 260],
            trim_mm=[178, 254],
            spine_mm=12,
            edge_mm=3,
            safety_mm=5,
        ).fit(Binding())


def test_supplier_proof_and_empty_inspection(kit, tmp_path):
    library, packet = kit
    with ZipFile(packet) as archive:
        target = json.loads(archive.read("Inspection/specs.json"))
        f = tmp_path / "wrap.pdf"
        f.write_bytes(archive.read("Proof/wrap.pdf"))
    box = PdfReader(f).pages[0].mediabox
    sheet = dict(
        binding="paperback",
        trim_mm=target["trim_mm"],
        spine_mm=target["spine_mm"],
        edge_mm=target["bleed_mm"],
        safety_mm=5,
        document_mm=[float(v) / mm for v in [box.width, box.height]],
    )
    spec = dict(
        stock(),
        template_sha256=digest(f.read_bytes()),
        sheet=sheet,
        pages=target["pages"],
        allowance_mm=0,
    )
    path = tmp_path / "stock.json"
    path.write_text(json.dumps(spec))
    out = tmp_path / "out"
    result = factory.measure(f, path, library, "book", out)
    assert not result["holds"] and result["review"]["observation"] is None
    assert f.read_bytes() == (out / "wrap.pdf").read_bytes()
    assert "INSPECTION ONLY" in PdfReader(out / "guides.pdf").pages[0].extract_text()
    assert bound.inspect(library, out / "review.json")["physical"] == "Awaiting bound copy"
    with pytest.raises(LayoutError):
        factory.measure(f, path, library, "book", out)


def test_capitalized_column_hyphen_points():
    p = NS(
        letters=[("r", c) for c in "Corruption Score"],
        origin=NS(initial=False),
        links=[],
        ops=[(0, 0, n, 0, 0, 0, [(0, 0, w)]) for n, w in enumerate(["CORRUP-", "TION", "SCORE"])],
    )
    assert proof_lines(p, discretionary=True) == {5}
    assert proof_lines(p) == {10}
    p.links = [(0, 10)]
    assert not proof_lines(p, discretionary=True)


def test_printed_page_review():
    from kernfinch.edition.completion import scan

    project = NS(
        meta={"author": "Test"},
        chapters=[
            (
                "one",
                "",
                [NS(kind="body", text="See (p. 7) or (pp. 3–4), from (core p. 18).", src="m:2")],
            )
        ],
    )
    items = scan(project)
    assert items["counts"] == {"printed_reference": 2}
    data = book()
    data["review"]["completion"] = items
    assert len(signoff.checklist(data, digest(b"one"))) == 2


def test_confirm_deliberate_note(tmp_path):
    f = tmp_path / "000001"
    result = signoff.review(f, book(), digest(b"one"))
    d = decide(result, "confirm-intent")
    assert not signoff.review(f, book(), d.revision, d)["open"]


def test_stock_api_no_supplier_confirmation():
    from kernfinch import server

    assert server.layout_stock_check(stock()) == {
        "estimated_spine_mm": 6.1,
        "verified_template": False,
    }


def test_decision_and_stock_schema():
    for name in ["stock", "decision"]:
        assert dispatch(parse(["schema", name]))["additionalProperties"] is False


def test_check_via_library_alias(kit, tmp_path):
    library, packet = kit
    link = tmp_path / "catalog"
    link.symlink_to(library, target_is_directory=True)
    with ZipFile(packet) as archive:
        review = tmp_path / "review.json"
        review.write_bytes(archive.read("Inspection/review.json"))
    assert bound.inspect(link, review) == bound.inspect(library, review)


def test_no_guides_inside_saved_revision(kit, tmp_path):
    library, _ = kit
    out = library / "books/book/000001/extra"
    with pytest.raises(LayoutError, match="saved book revisions"):
        factory.measure(template(tmp_path), library=library, book="book", out=out)
    assert not out.exists()
