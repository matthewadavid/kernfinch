"""1.8 regression checks for print, screen, agent and local library workflows."""

import base64
import json
import shutil
import threading
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image
from pydantic import ValidationError

import kernfinch.server as agent
from kernfinch.edition.brands import audit, catalog
from kernfinch.edition.editor import server
from kernfinch.edition.idml import export_book
from kernfinch.edition.library import gallery
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.publication import check, publish, review
from kernfinch.edition.sheets import DIGITAL, sample
from kernfinch.edition.templates import Plan, find, library, plan
from kernfinch.edition.templates import catalog as search
from kernfinch.handoff import verify
from kernfinch.idml import check_package
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "examples/edition"
ART = ROOT / "examples/illustrated"
ITEMS = library()


def test_collections_are_complete_and_never_share_definitions():
    assert list(Counter(t.collection for t in ITEMS.values()).values()) == [
        5,
        5,
        8,
        5,
        4,
        4,
        3,
        3,
        3,
    ]
    assert len({t.parts.model_dump_json() for t in ITEMS.values() if t.parts}) == 31
    assert (
        len(search("two column adventure")) >= 1
        and search("two column adventure")[0]["key"] == "expedition"
    )
    assert len(search(group="profiles")) == 5
    assert len(search()) == 40 and search("absentquery") == []
    with pytest.raises(LayoutError):
        find("../bad")
    with pytest.raises(LayoutError):
        search(group="missing")


@pytest.mark.parametrize("key", [k for k, v in ITEMS.items() if v.parts])
def test_real_edition_templates(key):
    t = find(key)
    p = plan(key, catalog()["ravenwood"])
    root = ART if t.collection == "illustrated" else MAIN
    e, r = compose_edition(root, p.patch())
    assert len(e.pages) >= 2 and not r["issues"] and r["template"]["key"] == key
    assert r["template"]["recipe"] == p.revision() and audit(r, p.brand)["ok"]
    thumb = ROOT / "src/kernfinch/edition/previews" / (key + ".webp")
    with Image.open(thumb) as im:
        assert im.width >= 400


@pytest.mark.parametrize("key", [k for k, v in ITEMS.items() if not v.parts])
def test_print_sheets_and_campaign_exports(key, tmp_path):
    t = find(key)
    out = tmp_path / key
    bundle = publish(plan(key), MAIN, out, sheet=sample(t), idml=True)
    assert bundle["ok"] and check(out)["ok"] and verify(out / "InDesign")["pages"] == 1
    with Image.open(out / "sheet.png") as im:
        if key in DIGITAL:
            assert im.size == DIGITAL[key]
    assert (out / "sheet.pdf").read_bytes()[:4] == b"%PDF"
    assert len(bundle["report"]["folds_pt"]) == {"jacket": 4, "wrap": 2}.get(key, 0)


def test_no_clipping_no_partial_build(tmp_path):
    for k, data in [
        ("jacket", dict(title="T", credit="A")),
        ("wrap", dict(title="T", credit="A", body="x", spine_mm=0)),
        ("briefing", dict(title="T", credit="A", body="a long sentence " * 220)),
        ("launch", dict(title="T", credit="A", callout=" ")),
        ("player", dict(title="T", credit="A", body="abc", art="../other.png", alt="Outside")),
    ]:
        with pytest.raises((LayoutError, ValidationError)):
            publish(plan(k), MAIN, tmp_path / k, sheet=data)
        assert not (tmp_path / k).exists()
    bogus = plan("wrap").model_dump()
    bogus["template"]["requires"] = []
    with pytest.raises(ValidationError):
        Plan.model_validate(bogus)


def test_template_changes_require_new_recipe_and_stay_out_of_source(tmp_path):
    brand = catalog()["undertow"]
    choice = plan("serial", brand, {"ebb": "hearth"}, parts={"folio": "wings"})
    draft = choice.patch()
    original = compose_edition(MAIN)[1]
    e, r, impact = review(choice, MAIN)
    assert impact["ok"] and impact["changed"]
    assert r["template"]["sections"] == {"ebb": "hearth"}
    assert e.s.recipe.template.parts.folio == "wings"
    assert compose_edition(MAIN)[1]["revision"] == original["revision"]
    draft["brand"]["version"] += 1
    with pytest.raises(ValidationError):
        Plan.model_validate(draft)
    draft = choice.patch()
    draft["sections"]["ebb"]["parts"]["space"] = 11
    with pytest.raises(ValidationError):
        Plan.model_validate(draft)
    out = tmp_path / "proof"
    publish(choice, MAIN, out)
    assert check(out)["ok"]
    with pytest.raises(LayoutError):
        publish(choice, MAIN, out)
    (out / "edition/interior.pdf").write_bytes(b"wrong")
    with pytest.raises(LayoutError):
        check(out)


def test_template_guards_and_layout_locks(tmp_path):
    with pytest.raises(LayoutError):
        compose_edition(MAIN, plan("storybook").patch())
    with pytest.raises(LayoutError):
        compose_edition(MAIN, plan("serial", sections={"absent": "hearth"}).patch())
    with pytest.raises(ValidationError):
        plan("hearth", parts={"gutter": -4})
    with pytest.raises(ValidationError):
        plan("hearth", parts={"fonts": "../face.ttf"})
    with pytest.raises(ValidationError):
        plan("hearth", sections={"ebb": "player"})
    root = shutil.copytree(MAIN, tmp_path / "project")
    data = json.loads((root / "system.json").read_bytes())
    data["trim_mm"] = [236, 300]
    (root / "system.json").write_text(json.dumps(data))
    with pytest.raises(LayoutError):
        compose_edition(root, plan("hearth").patch())


def test_two_column_page_balance_and_idml_thread(tmp_path):
    root = shutil.copytree(MAIN, tmp_path / "columns")
    f = root / "manuscript/02_marks.md"
    f.write_text(
        "# A narrow passage {#marks}\n\n"
        + ("Eight small boats followed the coast until the last light faded. " * 4 + "\n\n") * 10
    )
    design = plan("expedition").patch()
    e, r = compose_edition(root, design)
    pages = [p for p in e.pages if p.paired]
    assert pages and r["template"]["two_column_pages"] and not r["issues"]
    p = pages[-1]
    assert p.column_end is not None
    assert any(op[0] == "line" and op[1] >= p.right_column for op in p.box.ops)
    data, _ = export_book(root, design)
    trees, _ = check_package(data)
    assert any(
        f.get("NextTextFrame") not in (None, "n")
        for t in trees.values()
        for f in t.iter("TextFrame")
    )
    assert "marks" in compose_edition(MAIN, design)[1]["template"]["wide_sections"]


def test_template_agents_use_preloaded_project(monkeypatch, tmp_path):
    src = shutil.copytree(MAIN, tmp_path / "edition")
    monkeypatch.setattr(agent, "edition_root", src)
    assert len(agent.layout_templates()["templates"]) == 40
    d = agent.layout_template_plan("field-manual", "starfall", parts={"folio": "outer"})
    assert agent.layout_edition_template(d)["ok"]
    assert agent.layout_edition_template(d, name="../escape").isError
    assert agent.layout_template_plan("field-manual", "../secret.json").isError
    assert agent.layout_edition_template(d, name="survey", idml=True)["ok"]
    assert check(src / "builds/survey")["ok"]
    parts = json.loads((ROOT / "examples/templates/supplements.json").read_text())
    assert agent.layout_edition_template(d, supplements=parts).isError
    assert agent.layout_edition_template(d, name="set", supplements=parts)["ok"]
    assert check(src / "builds/set/supplements/launch")["ok"]


def test_live_library_serves_fresh_proofs(tmp_path):
    src = shutil.copytree(MAIN, tmp_path / "edition")
    out = tmp_path / "library"
    r = gallery(out, src)
    assert r["templates"] == 40
    assert "/*DATA*/" not in (out / "index.html").read_text()
    with server(src, out) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def post(origin=True, **body):
            req = Request(
                http.url + "template",
                data=json.dumps(dict(revision=r["project"]["revision"], **body)).encode(),
                headers={"Content-Type": "application/json"},
            )
            if origin:
                req.add_header("Origin", "http://" + http.address)
            with urlopen(req, timeout=18) as res:
                return res.read()

        try:
            with pytest.raises(HTTPError) as err:
                post(False)
            assert err.value.code == 403
            for k in ("hearth", "jacket"):
                patch = plan(k, catalog()["undertow"]).patch()
                s = None if k == "hearth" else sample(find(k))
                resp = json.loads(post(action="proof", design=patch, sheet=s))
                assert resp["report"]["ok"] and resp["design"] == patch
                assert base64.b64decode(resp["image"]).startswith(b"\x89PNG")
                assert post(action="export", design=patch, sheet=s).startswith(b"%PDF")
            with (src / "manuscript/02_marks.md").open("a") as f:
                f.write("\nA late change.\n")
            with pytest.raises(HTTPError) as err:
                post(action="proof", design=patch, sheet=s)
            assert err.value.code == 422
        finally:
            http.shutdown()
            thread.join()


def test_publication_set_keeps_brand_and_validates_every_file(tmp_path):
    parts = json.loads((ROOT / "examples/templates/supplements.json").read_text())
    choice = plan("expedition", catalog()["lamplight"], {"marks": "field-manual"})
    out = tmp_path / "set"
    result = publish(choice, MAIN, out, supplements=parts, idml=True)
    assert set(result["report"]["supplements"]) == set(parts) and check(out)["ok"]
    for name in parts:
        sub = out / "supplements" / name
        assert check(sub)["ok"] and verify(sub / "InDesign")["pages"] == 1
        assert json.loads((sub / "design.json").read_text())["brand"] == choice.brand.model_dump()
    (sub / "sheet.pdf").unlink()
    with pytest.raises(LayoutError):
        check(out)


def test_supplements_are_atomic_and_cannot_escape_build(tmp_path):
    parts = json.loads((ROOT / "examples/templates/supplements.json").read_text())
    choice = plan("hearth", catalog()["ravenwood"])
    out = tmp_path / "book"
    for invalid in (
        {"../other": parts["launch"]},
        {"inside": {"template": "hearth", "sheet": {}}},
        {},
        {"one": {}},
    ):
        with pytest.raises(LayoutError):
            publish(choice, MAIN, out, supplements=invalid)
    parts["launch"]["sheet"]["credit"] = "   "
    with pytest.raises(LayoutError):
        publish(choice, MAIN, out, supplements=parts)
    assert not out.exists() and not (tmp_path / "other").exists()
