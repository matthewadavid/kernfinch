"""2.8 production tests use fabricated sources and dimensioned supplier sheets."""

import json
from types import SimpleNamespace as NS

import pytest
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from test_production25 import kit as kit
from test_production27 import book

from kernfinch.cli import dispatch, parse
from kernfinch.edition import bindingcheck, factory, reading, semantic, sparse
from kernfinch.edition.builder import draft
from kernfinch.edition.intake import verify_intake
from kernfinch.edition.paragraph import repair_cache
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.remedy import repair_plan
from kernfinch.edition.source import Source, web_host
from kernfinch.edition.templates import plan
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError


def test_numbered_heading_over_summary(tmp_path):
    root = book(
        tmp_path,
        "See North Point (p. 7).\n\n## C.1 North Point\n\nCold.\n\n## North Point\n\nShorter.",
    )
    marked = tmp_path / "old.md"
    marked.write_text("<!-- p.7 -->\n## C.1 North Point\n<!-- p.8 -->\n## North Point\n")
    target = tmp_path / "review"
    result = dispatch(
        parse(
            [
                "reference-bind",
                str(root),
                "--verified-only",
                "--folio-source",
                str(marked),
                "--out",
                str(target),
            ]
        )
    )
    rec = result["records"][0]
    assert result["supported"] == 1 and rec["evidence"] == "heading_on_folio"
    assert rec["destinations"] == ["chapter1:5"] and verify_intake(target)["status"] == "Verified"
    assert Source(target).refs == rec["targets"]


def test_location_is_not_evidence(tmp_path):
    root = book(tmp_path, "See the boats (p. 1).\n\nThe water is twelve feet deep.")
    marked = tmp_path / "old.md"
    marked.write_text("<!-- p.1 -->\nThe water is twelve feet deep.")
    assert semantic.bind(root, folio_source=marked)["linked"] == 1
    result = semantic.bind(root, folio_source=marked, verified_only=True)
    assert result["linked"] == 0 and result["evidence_counts"] == {"location_only": 1}


def test_conflicting_evidence(tmp_path):
    root = book(
        tmp_path, "See Upper Town (p. 1).\n\n## Lower Town\n\nHarbour.\n\n## Upper Town\n\nMarket."
    )
    marked = tmp_path / "old.md"
    marked.write_text("<!-- p.1 -->\n## Lower Town\n<!-- p.2 -->\n## Upper Town")
    result = semantic.bind(root, folio_source=marked, verified_only=True)
    assert not result["linked"] and result["evidence_counts"] == {"heading_outside_evidence": 1}


def test_guarded_references(tmp_path):
    root = book(
        tmp_path,
        "See (pp. 4–5) and (p. 6).\n\n## A census (p. 7)\n\nWhy?\n\n## High water\n\nWind.\n\n## Safe passage\n\nLand.",
    )
    result = semantic.bind(root, verified_only=True)
    assert len(result["outside_scope"]) == 1 and result["pending"] == 2
    path = tmp_path / "map.json"
    path.write_text(
        json.dumps(
            dict(
                project=result["project"],
                pages={"4": "High water", "5": "Safe passage"},
                citations={result["records"][1]["id"]: ""},
            )
        )
    )
    checked = semantic.bind(root, path, verified_only=True)
    assert checked["linked"] == 1 and checked["records"][1]["evidence"] == "withheld"


def test_web_readback_and_drift(tmp_path):
    url = "https://www.example.org/path?x=42&b=2"
    root = book(tmp_path, f"- [A ferry timetable]({url})")
    target = tmp_path / "copy"
    record = dispatch(parse(["reference-bind", str(root), "--web-sources", "--out", str(target)]))
    assert record["web_sources"]["chapter1:3"]["url"] == url
    assert verify_intake(target)["status"] == "Verified"
    dest = tmp_path / "proof"
    produce(target, dest)
    data = (dest / "interior.pdf").read_bytes()
    _, review = reading.join(data)
    assert review["links"] >= 1
    links = reading.marks(PdfReader(dest / "interior.pdf"))[1]
    assert any(b == url for _, b in links)
    text = target / "manuscript/chapter1.md"
    text.write_text(text.read_text().replace("timetable", "schedule"))
    with pytest.raises(LayoutError, match="label"):
        Source(target)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/foo",
        "file:///tmp/example",
        "https://x@y.org/path",
        "https://example.org/path\n",
        "https://example.org/\\x",
    ],
)
def test_reject_web_url(url):
    with pytest.raises(LayoutError):
        web_host(url)


def test_twelve_columns(tmp_path):
    def row(values):
        return "| " + " | ".join(values) + " |"

    root = book(
        tmp_path,
        "\n".join(
            [
                row(["", "", "MOD", "SAVE"] * 3),
                row(["---"] * 12),
                row(["ABC", "10", "+0", "+1"] * 3),
            ]
        ),
    )
    _, report = compose_edition(root)
    table = next(iter(report["tables"].values()))
    assert len(table["widths"]) == 12 and len(table["placements"]) == 1


def test_table_over_bound(tmp_path):
    with pytest.raises(LayoutError):
        book(tmp_path, "| A " * 17 + "|\n" + "|---" * 17 + "|\n" + "| X " * 17 + "|")


def test_repair_reuses_same_measurements_only(tmp_path):
    root = book(tmp_path, "Body text.")
    token = repair_cache.set({})
    try:
        s = Source(root)
        a, b = Type(s), Type(s)
        assert a.fit_cache is b.fit_cache and a.table_cache is b.table_cache
        s.design.table += 0.1
        c = Type(s)
        assert c.fit_cache is not a.fit_cache and c.table_cache is not a.table_cache
    finally:
        repair_cache.reset(token)
    assert Type(Source(root)).fit_cache is not a.fit_cache


def test_locks_and_art_do_not_move(monkeypatch):
    pages = [NS(kind="continuation", chapter="a", section="a", number=i) for i in range(1, 7)]
    engine = NS(
        pages=pages, meta_art=[dict(page=5)], d=NS(locks={"1": "x"}), s=NS(recipe=plan("hearth"))
    )
    monkeypatch.setattr(sparse, "fill", lambda e, p: 0.15)
    assert sparse.light_turns(engine) == {4: 0.15}


def test_light_turn_is_reversible(tmp_path):
    root = book(tmp_path, "\n\n".join("A short entry in the log." for _ in range(35)))
    design = draft(root, "A literary novel with one column", plan("hearth").brand, "hearth")
    # New imports now address this turn during composition. Exercise the
    # independent manual repair path on the same input with finishing off.
    _, automatic = compose_edition(root, design.patch())
    assert any(turn["kind"] == "rebalance" for turn in automatic["finishing"]["selected"])
    settings = root / "system.json"
    settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()), finish_pages=False)))
    first = design.patch()
    result = repair_plan(root, design)
    assert design.patch() == first
    assert result["light_turns"]["tested"] <= 10
    assert result["light_turns"]["before"]
    assert len(result["light_turns"]["after"]) < len(result["light_turns"]["before"])
    for field in ("page_count", "anchor_pages", "inputs", "tables"):
        assert (
            compose_edition(root, first)[1][field]
            == compose_edition(root, result["design"])[1][field]
        )


def vendor(tmp_path, jacket=False, fold=3):
    w, h = (546, 266) if jacket else (376, 260)
    path = tmp_path / ("jacket.pdf" if jacket else "paper.pdf")
    canvas = Canvas(str(path), pagesize=(w * mm, h * mm))
    labels = [
        "Jacket Template" if jacket else "Cover Template",
        "Bleed Area - Trimmed off after print 3 mm",
        "Safety Margin - Content close to the edge could be trimmed off 5 mm",
        "Spine - Keep content central and avoid the edges 14 mm",
        f"Document Size in / {w}x{h}mm",
        "Finished Size in / 178x254mm",
    ]
    if jacket:
        labels.extend(
            [
                "Flap Size in / 80mm",
                f"Fold - Where the jacket wraps around the front cover {fold} mm",
            ]
        )
    for i, label in enumerate(labels):
        canvas.drawString(30, 50 + 17 * i, label)
    canvas.save()
    return path


@pytest.mark.parametrize("jacket", [True, False])
def test_metric_vendor(tmp_path, jacket):
    m = factory.measure(vendor(tmp_path, jacket))
    assert m["sheet"]["binding"] == ("jacket" if jacket else "paperback")
    assert m["geometry"]["flap"] == (80 if jacket else 0)
    assert m["holds"] and m["physical"] == "Awaiting bound copy"


def test_asymmetric_jacket(tmp_path):
    with pytest.raises(LayoutError):
        factory.measure(vendor(tmp_path, True, 4))


def test_same_width_different_hinge():
    g = factory.Binding(case_spine_mm=11).dimensions("hardcover", [178, 254], 120)
    other = dict(g, hinge=g["hinge"] + 1, spine=g["spine"] - 2)
    assert bindingcheck.differences(g, other) == {"hinge": -1, "spine": 2}


def test_commercial_comparison_is_not_approval(kit, tmp_path):
    out = tmp_path / "out"
    template = vendor(tmp_path)
    other = vendor(tmp_path, True)
    args = ["binding-check", str(kit[0]), "book", str(template), str(other), "--out", str(out)]
    result = dispatch(parse(args))
    assert len(result["comparisons"]) == 2 and not result["approved"]
    for row in result["comparisons"]:
        assert row["holds"] and row["delta_mm"] and (out / row["inspection"]).is_file()
    with pytest.raises(LayoutError):
        dispatch(parse(args))


def test_repeated_template_fails_atomically(kit, tmp_path):
    path = vendor(tmp_path)
    out = tmp_path / "double"
    with pytest.raises(LayoutError, match="Repeated"):
        bindingcheck.compare(kit[0], "book", [path, path], out)
    assert not out.exists()


@pytest.mark.parametrize("replacement", ["{}", "{", None])
def test_binding_evidence_is_required(tmp_path, replacement):
    root = book(tmp_path, "See The Beacon (p. 7).\n\n## The Beacon\n\nFog.")
    dest = tmp_path / "linked"
    semantic.bind(root, out=dest, verified_only=True)
    assert verify_intake(dest)["status"] == "Verified"
    f = dest / "reference-bind.json"
    if replacement is None:
        f.unlink()
    else:
        f.write_text(replacement)
    assert verify_intake(dest)["changed"] == ["reference-bind.json"]


def test_inspection_stream_trailer():
    import zlib

    text = bytes(range(256)) * 4
    encoded = zlib.compress(text)
    assert factory.complete_flate(encoded[:-4]) == encoded
    for other in (encoded, encoded[:-6], encoded[:-2], encoded + b"end", b"bad"):
        assert factory.complete_flate(other) == other
