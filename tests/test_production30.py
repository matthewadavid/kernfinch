"""Production 3.0. All books, tags and decisions here are disposable fixtures."""

import json

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
from test_production25 import kit as kit
from test_production27 import book

from kernfinch.cli import dispatch, parse
from kernfinch.edition import brands, builder, readiness
from kernfinch.edition.compositions import study
from kernfinch.edition.incremental import Session
from kernfinch.edition.intake import verify_intake
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.source import Source
from kernfinch.edition.templates import Plan
from kernfinch.model import LayoutError


def test_alternatives(tmp_path):
    root = book(tmp_path, "Chapter one.\n\n# Return\n\nBack at home.")
    plan = builder.draft(root, "A quiet literary story", brands.load("lamplight"), "hearth")
    original = plan.patch()
    out = tmp_path / "study"
    result = study(root, plan, "A quiet fairy story", out)
    assert len(result["options"]) == 3
    assert all(x.get("imprint_check") and (out / x["sample"]).exists() for x in result["options"])
    assert result["selected"] == "Story"
    assert Plan.model_validate(result["design"]).brand == plan.brand
    assert original == plan.patch()
    with pytest.raises(LayoutError):
        study(root, plan, "", out)


def test_intelligent_art(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    for name in ("Green Boat", "Gold Coin", "Swallows", "Eagle"):
        Image.new("RGB", (200, 300), "navy").save(pool / (name + ".png"))
    (pool / "cues.json").write_text(
        json.dumps({"Eagle.png": {"phrase": "the big bird", "alt": "A soaring eagle"}})
    )
    md = tmp_path / "text.md"
    md.write_text(
        "# Night\n\nA green boat with a gold coin.\n\nThe big bird flies overhead.\n\n# Day\n\nAnother gold coin."
    )
    out = tmp_path / "book"
    info = dispatch(
        parse(
            ["ingest", str(md), "--out", str(out), "--title", "Test", "--illustrations", str(pool)]
        )
    )
    rows = {x["file"]: x for x in info["details"]["narrative_art"]}
    assert rows["Eagle.png"]["alt_pending"] is False
    assert rows["Gold Coin.png"]["reason"] == "Ambiguous section"
    assert rows["Swallows.png"]["status"] == "review"
    assert info["art"] == 2 and verify_intake(out)["status"] == "Verified"
    assert Source(out).art[-1].attr["alt"] == "A soaring eagle"
    assert not compose_edition(out)[1]["issues"]


def test_incremental_matches_clean_after_edits(tmp_path):
    root = book(tmp_path, "The road is long.\n\n# House\n\nHome.\n\n# Inn\n\nOther text.")
    path = root / "manuscript/chapter1.md"
    session = Session()
    session.compose(root)
    path.write_text(path.read_text().replace("Home.", "Resting at home."))
    report = session.compose(root)
    assert report == compose_edition(root)[1]
    assert len(session.metrics["reused"]) == 2
    assert len(session.metrics["composed"]) == 1
    changed = session.compose(root, {"leading": 16.2})
    assert changed == compose_edition(root, {"leading": 16.2})[1] and not session.metrics["reused"]
    path.write_text(path.read_text().replace("Resting at home.", "Resting at home. " * 260))
    assert session.compose(root, {"leading": 16.2}) == compose_edition(root, {"leading": 16.2})[1]
    assert len(session.metrics["reused"]) == 1


def test_wide_grid_and_symbols(tmp_path):
    def row(cells):
        return "|" + "|".join(cells) + "|\n"

    headers = ["Day"] + [""] * 12
    values = ["One"] + [str(i + 1) for i in range(12)]
    root = book(
        tmp_path, "☿ ♃ ♄\n\nTable: {compact}\n" + row(headers) + row(["---"] * 13) + row(values)
    )
    source = Source(root)
    assert len(source.table_rows) == 1
    assert "[Mercury] [Jupiter] [Saturn]" in (root / "manuscript/chapter1.md").read_text()
    assert len(json.loads((root / "intake.json").read_text())["details"]["transformations"]) == 3
    assert not compose_edition(root)[1]["issues"]


def test_tag_presence_is_insufficient(tmp_path):
    pdf = PdfWriter()
    pdf.add_metadata({"/Title": "Test"})
    page = pdf.add_blank_page(180, 220)

    def element(tag):
        return DictionaryObject(
            {
                NameObject("/S"): NameObject("/" + tag),
                NameObject("/K"): NumberObject(1),
                NameObject("/Pg"): page.indirect_reference,
            }
        )

    root = pdf.root_object
    root[NameObject("/Lang")] = TextStringObject("en")
    root[NameObject("/MarkInfo")] = DictionaryObject({NameObject("/Marked"): BooleanObject(True)})
    root[NameObject("/StructTreeRoot")] = DictionaryObject(
        {NameObject("/K"): ArrayObject([element(t) for t in ["H1", "H3", "Figure", "Table"]])}
    )
    path = tmp_path / "tagged.pdf"
    pdf.write(path)
    check = readiness.accessibility(path)
    assert check["marked"] and check["tables_without_headers"] == [1]
    assert check["counts"]["missing_alt"] == check["counts"]["heading_jumps"] == 1


def test_final_decisions(tmp_path):
    log = tmp_path / "decisions"
    evidence = "b" * 64
    action = readiness.FinalDecision(
        evidence=evidence,
        previous=None,
        reviewer="Test only",
        reason="Fixture",
        action="approve",
        assistive_review=True,
    )
    with pytest.raises(LayoutError):
        readiness.ledger(log, evidence, ["Not inspected"], action, True)
    assert not readiness.ledger(log, evidence, [], action)["approved"]
    assert readiness.ledger(log, evidence, [], action, True)["approved"]
    assert not readiness.ledger(log, "c" * 64, [])["approved"]
    with pytest.raises(LayoutError):
        readiness.ledger(log, evidence, [], action, True)
    (log / "000001.json").write_text(
        (log / "000001.json").read_text().replace("Fixture", "Changed")
    )
    with pytest.raises(LayoutError):
        readiness.ledger(log, evidence, [])


def test_current_revision_pending(kit):
    library, _ = kit
    report = readiness.readiness(library, "book", "bookvault")
    assert report["status"] == "Held" and not report["approved"]
    assert "Supplier confirmation pending" in report["holds"]


def test_model_only_controls_validated_components(tmp_path, monkeypatch):
    root = book(tmp_path, "Some words.")
    plan = builder.draft(root, "A quiet story", brands.load("lamplight"), "hearth")

    def propose(prompt):
        assert "Lamplight" in prompt and "Some words" not in prompt
        return dict(
            opener="folio", alignment="right", divider="dash", space=8, columns=2, brand=None
        )

    monkeypatch.setattr(builder, "local_model", propose)
    f = tmp_path / "design.json"
    f.write_text(json.dumps(plan.patch()))
    out = tmp_path / "study"
    result = dispatch(
        parse(["composition-study", str(root), str(f), "--engine", "apple", "--out", str(out)])
    )
    assert result["options"][-1]["imprint_check"]
    model = Plan.model_validate_json((out / "Model.json").read_bytes())
    assert model.brand == plan.brand and model.template.parts.columns == plan.template.parts.columns
    assert model.template.parts.opener == "folio"


def test_mcp_session_reset_and_reflow(tmp_path, monkeypatch):
    from kernfinch import server

    root = book(tmp_path, "Words.\n\n# Two\n\nMore.")
    monkeypatch.setattr(server, "edition_root", root)
    monkeypatch.setattr(server, "_edit_session", None)
    first = server.layout_recompose(reset=True)
    second = server.layout_recompose()
    assert first["revision"] == second["revision"] and second["cache"]["reused"]
    assert not server.layout_recompose(reset=True)["cache"]["reused"]


def test_page_references_update_across_cache(tmp_path):
    root = book(tmp_path, "See page {{page:end}}.\n\n# Middle\n\nShort.\n\n# Last {#end}\n\nDone.")
    session = Session()
    original = session.compose(root)
    path = root / "manuscript/chapter1.md"
    path.write_text(path.read_text().replace("Short.", "At the quiet end of the lane. " * 270))
    changed = session.compose(root)
    assert changed["anchor_pages"]["end"] > original["anchor_pages"]["end"]
    assert changed == compose_edition(root)[1]


def test_rendered_comparison_holds_and_stale_input(tmp_path):
    from kernfinch.edition.printpdf import produce

    root = book(tmp_path, "One small story.")
    plan = builder.draft(root, "A quiet story", brands.load("lamplight"), "hearth")
    folder = tmp_path / "options"
    proposal = study(root, plan, "A quiet fairy story", folder)
    original = tmp_path / "original"
    candidate = tmp_path / "candidate"
    produce(root, original, design=plan.patch())
    produce(root, candidate, design=proposal["design"])

    def check():
        return dispatch(parse(["composition-check", str(folder), str(original), str(candidate)]))

    assert check()["keep"] == proposal["selected"]
    report = candidate / "report.json"
    data = json.loads(report.read_bytes())
    data["critique"]["counts"]["crop"] = 42
    report.write_text(json.dumps(data))
    assert check()["keep"] == "Original" and "visual" in check()["holds"]
    (candidate / "interior.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError):
        check()


@pytest.mark.parametrize("count", [13, 16, 17])
def test_word_wide_table_import(tmp_path, count):
    from test_production24 import grid, para, word

    from kernfinch.edition.intake import ingest

    header = grid(*(para(str(i + 1)) for i in range(count)))
    row = "<w:tr>" + ("<w:tc>" + para("A") + "</w:tc>") * count + "</w:tr>"
    file = word(tmp_path, para("Opening") + header.replace("</w:tbl>", row + "</w:tbl>"))
    root = tmp_path / "project"
    intake = ingest([file], root, "Book")
    _, report = compose_edition(root)
    assert not report["issues"]
    if count <= 16:
        assert len(next(iter(report["tables"].values()))["widths"]) == count
    else:
        assert not report["tables"]
        assert any("kept as paragraphs" in item["what"] for item in intake["details"]["left_out"])
        assert ("A " * 16 + "A") in "\n".join(
            f.read_text() for f in (root / "manuscript").glob("*.md")
        )
