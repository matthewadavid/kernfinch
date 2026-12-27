"""End-to-end regression checks on original, synthetic manuscripts."""

import json

import pytest
from pypdf import PdfReader
from pypdf.generic import NumberObject
from test_production27 import book
from test_production31 import illustrations

from kernfinch import server
from kernfinch.cli import dispatch, parse
from kernfinch.edition import intent, pagination, proofreview, readiness
from kernfinch.edition.logical import transcript
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Source
from kernfinch.model import LayoutError, digest


def test_recorded_rule_substitutions(tmp_path):
    root = book(tmp_path, "─ Thin rule ✧")
    rec = json.loads((root / "intake.json").read_bytes())
    assert {v["original"] for v in rec["details"]["transformations"] if v["kind"] == "symbol"} == {
        "─",
        "✧",
    }
    assert not compose_edition(root)[1]["issues"]


def test_write_in_and_missing_map(tmp_path):
    root = book(
        tmp_path,
        '# Manifest {#sheet purpose="worksheet"}\n\n| Notes |\n| --- |\n| \u200b |\n\n# Straits {#passage purpose="map"}\n\n# River {#river}\n\nThe boat.',
    )
    r = compose_edition(root)[1]
    by_key = {a["section"]: a for a in r["page_intent"]["pages"] if a["purpose"] != "blank"}
    assert by_key["sheet"]["status"] == "reserved"
    assert by_key["passage"]["status"] == "missing_art"
    assert intent.protected_sections(Source(root)) == {"sheet", "passage"}


def test_inferred_tracker_does_not_lock_flow(tmp_path):
    root = book(tmp_path, "# Tracker {#notes}\n\n- An item\n- A second\n- A third")
    assert not intent.protected_sections(Source(root))
    r = compose_edition(root)[1]
    assert any(
        q["status"] == "confirm" and q["section"] == "notes" for q in r["page_intent"]["pages"]
    )


def test_divider_with_content(tmp_path):
    root = book(tmp_path, '# Shore {#shore purpose="divider"}\n\nBody text.')
    assert "conflict" in compose_edition(root)[1]["page_intent"]["counts"]


def test_no_reclassifying_errors():
    report = dict(
        page_intent=dict(
            pages=[dict(page=2, purpose="worksheet", status="reserved", action="Leave space")]
        )
    )
    rows = [dict(page=2, notes=[dict(code=c) for c in ("sparse_page", "overset")])]
    q = intent.triage(report, rows, dict(findings=[dict(code="empty_heading", page=2)]))
    assert [x["code"] for x in q["review"]] == ["overset", "empty_heading"]
    assert len(q["reserved"]) == 1 and len(rows[0]["notes"]) == 2


def tab(pages):
    return dict(a=dict(headers=[4, 5], rows=5, placements=pages))


def test_whole_row_moves():
    a, b = tab([4, 4, 4, 5, 5]), tab([4, 4, 5, 5, 5])
    assert pagination.row_moves(a, b, {4, 5}) == [dict(source="a", row=3, before=4, after=5)]
    with pytest.raises(LayoutError):
        pagination.row_moves(a, b, {4})


@pytest.mark.parametrize("positions", [[4, 5, 5, 5, 5], [4, 4, 5, 4, 5], [4, 4, 5, 5]])
def test_unsafe_table_turns(positions):
    with pytest.raises(LayoutError):
        pagination.row_moves(tab([4, 4, 4, 5, 5]), tab(positions), {4, 5})


def test_native_heading_and_link_order(tmp_path):
    root = book(
        tmp_path, "### Seagulls\n\nRead {{page:second}}.\n\n# Harbour {#second}\n\nAt last."
    )
    proof = tmp_path / "proof"
    produce(root, proof)
    data = json.loads((proof / "reading-order.json").read_bytes())
    report = json.loads((proof / "report.json").read_bytes())
    screen = readiness.accessibility(proof / "interior.pdf")
    assert "heading_jumps" not in screen["counts"] and not screen["link_review"]["unresolved"]
    assert screen["link_review"]["annotations"] > 0 and not screen["order_review"]
    assert "Harbour" in json.dumps(data) and '"role": "Link"' in json.dumps(data)
    assert report["reading_order"]["headings"]
    assert len(data) == len(PdfReader(proof / "interior.pdf").pages)
    assert any(x["role"] == "H2" for page in data for x in page)


def test_duplicate_mark_rejected(tmp_path):
    proof = tmp_path / "proof"
    produce(book(tmp_path, "Text."), proof)
    pdf = PdfReader(proof / "interior.pdf")
    first = pdf.root_object["/StructTreeRoot"]["/K"][0].get_object()["/K"][0].get_object()
    first["/K"].append(NumberObject(0))
    with pytest.raises(LayoutError, match="duplicate"):
        transcript(pdf, [[""] * 200 for _ in pdf.pages])


def test_resume_review_binds_proof(tmp_path):
    root, _ = illustrations(
        tmp_path, "# Last stop\n\nA railway station.\n\nAnother.", ["Railway Station", "Unknown"]
    )
    proof = tmp_path / "proof"
    produce(root, proof)
    report = json.loads((proof / "report.json").read_bytes())
    art = report["illustration_review"]
    assert art["counts"] == dict(missing_alt=1, low_resolution=1, unplaced=1)
    assert art["items"][0]["minimum_pixels"][0] > 192
    form = dict(
        format="kernfinch.review/1",
        proof=report["pdf_sha256"],
        revision=report["revision"],
        inventory=digest(art),
        notes={"0": dict(decision="replace", alt="View <here>", comment="</script><bad>")},
    )
    out = tmp_path / "review.html"
    assert proofreview.export(proof, out, form)["notes"] == 1
    html = out.read_text()
    assert (
        "View &lt;here&gt;" in html and "</script><bad>" not in html and "data:image/jpeg" in html
    )
    with pytest.raises(LayoutError, match="different"):
        proofreview.export(proof, tmp_path / "other.html", dict(form, proof="x"))
    with pytest.raises(LayoutError, match="new HTML"):
        proofreview.export(proof, out)


def test_cli_reading_file_guard(tmp_path):
    proof = tmp_path / "proof"
    produce(book(tmp_path, "# Sailing\n\nA blue boat."), proof)
    out = tmp_path / "review.html"
    assert dispatch(parse(["proof-review", str(proof), "--out", str(out)]))["pages"] > 1
    (proof / "reading-order.json").write_text("[]")
    with pytest.raises(LayoutError, match="Reading copy"):
        proofreview.export(proof, tmp_path / "bad.html")


def test_mcp_review_path(tmp_path, monkeypatch):
    root = book(tmp_path, "The evening bell.")
    monkeypatch.setattr(server, "edition_root", root)
    server.layout_edition_build(name="test")
    assert server.layout_edition_proof_review("test")["pages"] > 0
    assert (
        server.layout_edition_proof_review("../test").structuredContent["error"]["code"] == "name"
    )


def test_line_ornaments_keep_scene_semantics(tmp_path):
    root = book(tmp_path, "Before.\n\n─ ❧ ─\n\nAfter.")
    assert any(b.kind == "scene" for _, _, seq in Source(root).chapters for b in seq)
