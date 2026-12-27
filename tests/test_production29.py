"""Reference, spread, InDesign and press checks on generated books and stock."""

import json
from types import SimpleNamespace as NS

import pytest
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from test_production25 import kit as kit
from test_production27 import book

from kernfinch import handoff, native
from kernfinch.cli import dispatch, parse
from kernfinch.edition import ordercheck, reconciliation, semantic, spread
from kernfinch.edition import pressprofile as press
from kernfinch.edition.production import Binding
from kernfinch.model import LayoutError, digest


def queue(tmp_path):
    root = book(
        tmp_path,
        "Read on (pp. 2–4).\n\n## First\n\nOpening.\n\n## Last\n\nClosing.\n\nWhich (p. 3)?",
    )
    data = reconciliation.review(root)
    first, last = data["records"]
    refs = {t["text"]: t["id"] for t in data["targets"]}
    return root, dict(
        format="kernfinch.reconciliation/1",
        project=data["project"],
        folio_sha256=None,
        citations={first["id"]: [refs["First"], refs["Last"]], last["id"]: ""},
        notes={first["id"]: "Reviewed"},
    )


def test_range_and_keep(tmp_path):
    root, plan = queue(tmp_path)
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps(plan))
    report = semantic.bind(root, mapping, tmp_path / "copy")
    assert report["linked"] == report["pending"] == 1
    assert report["verified_only"] and report["review_notes"] == plan["notes"]
    assert len(report["records"][0]["targets"]) == 2
    assert report["records"][1]["evidence"] == "withheld"


@pytest.mark.parametrize(
    "bad", ["stale", "inverted", "single", "missing", "notes", "companion", "self"]
)
def test_invalid_decision(tmp_path, bad):
    root, plan = queue(tmp_path)
    choices = plan["citations"]
    key = next(iter(choices))
    if bad == "stale":
        plan["project"] = "f" * 64
    elif bad == "inverted":
        choices[key].reverse()
    elif bad == "single":
        choices[key] = choices[key][0]
    elif bad == "missing":
        choices[key][1] = "nothing"
    elif bad == "notes":
        plan["notes"]["absent"] = "No"
    elif bad == "companion":
        plan["folio_sha256"] = "f" * 64
    elif bad == "self":
        choices[key][0] = key.rpartition(":")[0]
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps(plan))
    with pytest.raises(LayoutError):
        semantic.bind(root, mapping, tmp_path / "copy")
    assert not (tmp_path / "copy").exists()


def test_offline_review(tmp_path):
    root = book(tmp_path, "A </script> tag (p. 9).")
    dest = tmp_path / "review.html"
    result = dispatch(parse(["reference-studio", str(root), "--out", str(dest)]))
    assert result["open"] == 1 and "__QUEUE__" not in dest.read_text()
    assert dest.read_text().count("</script>") == 1
    with pytest.raises(LayoutError):
        reconciliation.studio(root, dest)
    with pytest.raises(LayoutError):
        reconciliation.studio(root, root / "inside.html")


def test_action_groups():
    blocks = [
        NS(src=str(n), kind=k, text=t)
        for n, (k, t) in enumerate(
            [
                ("statblock", "Wolf"),
                ("h3", "Actions"),
                ("bullet", "Bite"),
                ("bullet", "Claws"),
                ("h2", "More"),
            ]
        )
    ]
    g = list(spread.groups(NS(chapters=[("title", "", blocks)])))
    assert g == [("0",), ("1", "2", "3")]
    assert spread.fractures(g, {"sources": {"0": [1, 2], "1": [3], "2": [3], "3": [4]}}) == {
        ("0", "0"),
        ("2", "3"),
    }


def test_open_foot_credit_is_local(monkeypatch):
    monkeypatch.setattr(spread, "signature", lambda b: b.sig)
    monkeypatch.setattr(spread, "fill", lambda b, p: p)
    old = NS(sig=dict(open_feet=[], facing={2: 0.6}, imbalance=0.44))
    new = NS(sig=dict(open_feet=[2], facing={2: 0.1}, imbalance=0), pages=[1, 0.6, 0.7])
    spread.improves(old, new, [{"page": 3}], paired=True)
    new.pages[2] = 0.49
    with pytest.raises(LayoutError):
        spread.improves(old, new, [])
    new.pages[2] = 0.7
    new.sig["open_feet"] = [3]
    with pytest.raises(LayoutError):
        spread.improves(old, new, [])


@pytest.mark.parametrize("local", [True, False])
def test_source_links_in_idml(tmp_path, local):
    url = "https://www.example.org/item?name=12&code=32"
    root = book(tmp_path, f"- [Source guide]({url})")
    semantic.bind(root, out=tmp_path / "copy", web_sources=True)
    out = tmp_path / "handoff"
    handoff.export_edition(tmp_path / "copy", out, preserve_pages=local)
    handoff.verify(out)
    nav = json.loads((out / "manifest.json").read_bytes())["navigation"]
    assert [v["anchor"] for v in nav["links"] if v["page"] is None] == [url]


def test_returned_url_page_and_uri(tmp_path):
    url = "https://www.example.org/1"
    f = tmp_path / "return.pdf"
    c = Canvas(str(f))
    for y in (30, 45):
        c.linkURL(url, (10, y, 88, y + 10))
    c.showPage()
    c.save()
    row = dict(source=1, page=None, anchor=url)
    m = dict(pages=1, navigation=dict(links=[row], bookmarks=[]))
    result = native.navigation(f, m)
    assert (
        result["ok"]
        and result["web_targets"] == 1
        and result["web_annotations"] == 2
        and not result["tagged"]
    )
    row["anchor"] = url + "2"
    assert not native.navigation(f, m)["ok"]
    row.update(anchor=url, source=2)
    assert not native.navigation(f, m)["ok"]


def test_reading_bands():
    a = [(10, 40, 10, "star"), (10, 40, 20, "light"), (80, 95, 10, "sea")]
    b = [(10, 50, 10, "starlight"), (80, 95, 10, "sea")]
    assert ordercheck.regions(a, b) == 2
    assert not ordercheck.regions(a, [(10, 50, 10, "lightstar"), b[1]])
    assert not ordercheck.regions(a, [(10, 20, 10, "sea"), (80, 110, 10, "starlight")])
    assert not ordercheck.regions(a, [])


def paper(**kwargs):
    values = dict(
        format="kernfinch.paper/1",
        printer="bookvault",
        binding="paperback",
        reference="Fixture",
        name="Test",
        min_pages=1,
        max_pages=100,
        multiple=1,
        caliper_mm=0.1,
        allowance_mm=0.4,
        trim_tolerance_mm=0.5,
        spine_tolerance_mm=0.1,
    )
    return press.Paper.model_validate(values | kwargs)


def test_odd_leaf_and_signatures():
    assert paper(multiple=4).estimate("bookvault", 5) == dict(
        estimated_spine_mm=0.7, eligible=False
    )
    with pytest.raises(LayoutError):
        paper().estimate("kdp", 5)
    with pytest.raises(LayoutError):
        paper(binding="jacket").estimate("bookvault", 5)
    with pytest.raises(LayoutError):
        paper(min_pages=200).estimate("bookvault", 5)


def test_blank_spec_cannot_pass(tmp_path, kit):
    out = tmp_path / "press"
    result = press.prepare(kit[0], "book", "bookvault", out)
    assert result["holds"] and not result["inspection"]
    with pytest.raises(LayoutError):
        press.check(kit[0], out)
    with pytest.raises(LayoutError):
        press.prepare(kit[0], "book", "bookvault", out)


def test_confirmed_jacket_profile(tmp_path, kit):
    library = kit[0]
    result = press.prepare(library, "book", "bookvault", tmp_path / "blank")
    trim = result["trim_mm"]
    pages = result["pages"]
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
    p = paper(binding="jacket", fold_tolerance_mm=0.4, allowance_mm=5 - ((pages + 1) // 2) * 0.1)
    record = press.Confirmation.model_validate(
        dict(
            profile_sha256=digest(p.model_dump()),
            reference="Test",
            pages=pages,
            sheet=sheet,
            template_sha256=digest(template.read_bytes()),
        )
    )
    with pytest.raises(LayoutError):
        record.stock(p, pages + 1)
    with pytest.raises(LayoutError):
        record.stock(paper(), pages)
    profile, proof = tmp_path / "profile.json", tmp_path / "proof.json"
    profile.write_text(p.model_dump_json())
    proof.write_text(record.model_dump_json())
    out = tmp_path / "job"
    x = press.prepare(library, "book", "bookvault", out, profile, template, proof)
    assert x["inspection"] == "fit.json"
    assert press.check(library, out)["physical"] == "Awaiting bound copy"
    (out / "fit/wrap.pdf").write_bytes(b"stale")
    with pytest.raises(LayoutError):
        press.check(library, out)


def test_live_reference_route(kit):
    from threading import Thread
    from urllib.error import HTTPError
    from urllib.request import urlopen

    from kernfinch.edition.editor import server

    with server(kit[0], kit[0]) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(http.url + "books/book/000001/references.html") as response:
                assert b"Reference Studio" in response.read()
            with pytest.raises(HTTPError) as stale:
                urlopen(http.url + "books/book/000009/references.html")
            assert stale.value.code == 409
        finally:
            http.shutdown()
            thread.join()


def test_local_repair_never_bisects_numbered_actions():
    from kernfinch.edition.remedy import local_edits
    from kernfinch.edition.spreadedit import Edits

    blocks = [
        NS(src=str(n), kind=k, text=t)
        for n, (k, t) in enumerate(
            [("h3", "Lair Actions"), ("number", "One"), ("number", "Two"), ("number", "Three")]
        )
    ]
    p = NS(section="s", story_top=0, story_height=100)
    engine = NS(
        d=NS(locks=[], keep_breaks=[], breaks=[]),
        pages=[p, p],
        s=NS(chapters=[("name", "", blocks)]),
        typography=[
            dict(page=1, section="s", line=1, source=b.src, baseline=43 + 4 * i)
            for i, b in enumerate(blocks)
        ],
    )
    base = NS(edits=Edits(), model_copy=lambda deep: NS(edits=Edits()))
    draft, _ = local_edits(engine, {}, base, base, [(2, "sparse_page")], False, 0.15, set(), {})
    assert draft.edits.breaks == {"0": 0}
