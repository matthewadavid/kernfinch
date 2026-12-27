"""Builder contracts across persisted designs, agent, interchange, editor and approval."""

import json
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

import kernfinch.server as agent
from kernfinch.edition import builder, workbench
from kernfinch.edition.brands import audit, catalog
from kernfinch.edition.masters import Layout
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.publication import check, publish
from kernfinch.edition.sheets import build, sample
from kernfinch.edition.templates import Plan, library, plan
from kernfinch.edition.trace import trace
from kernfinch.model import LayoutError, digest

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "examples/edition"
BRAND = catalog()["lamplight"]


def draft(**kwargs):
    return builder.draft(
        BOOK, "indexed two column adventure, left aligned, rail opener, gutter 14", BRAND, **kwargs
    )


def test_unmodified_18_recipe_keeps_its_exact_digest():
    old = plan("expedition", BRAND).patch()
    assert "builder" not in old
    assert old["checksum"] == digest({k: v for k, v in old.items() if k != "checksum"})
    assert Plan.model_validate(old).patch() == old


@pytest.mark.parametrize("theme", ["classic", "quiet", "indexed", "editorial"])
def test_real_master_application(theme):
    d = builder.draft(BOOK, theme + " single column novel, top margin 72 pt, inner 23 mm", BRAND)
    assert d.builder.grid.inner == round(23 * 72 / 25.4, 3)
    e, r = compose_edition(BOOK, d.patch())
    assert e.d.top == 72 and not r["issues"] and audit(r, BRAND)["ok"]
    assert r["template"]["builder"] == d.builder.model_dump()
    for n in (1, 2):
        q = d.builder.placed(n, "continuation", e.W, e.H, e.d)
        assert ("head" in q) == (theme != "quiet")
        assert "number" in q


def test_named_components_mirror_and_reject_dangerous_placements():
    d = draft()
    w, h, grid = builder.geometry(BOOK)
    layout = d.builder
    a, b = [layout.placed(n, "continuation", w, h, grid)["number"] for n in [1, 2]]
    assert b.x == pytest.approx(w - a.w - a.x) and b.align == "left"
    layout.components["number"].y = 170
    with pytest.raises(LayoutError, match="story area"):
        compose_edition(BOOK, d.patch())
    layout.components["number"].y = 999
    with pytest.raises(LayoutError, match="inside the page"):
        compose_edition(BOOK, d.patch())
    layout.components["number"] = layout.components["head"].model_copy()
    with pytest.raises(LayoutError, match="Separate"):
        compose_edition(BOOK, d.patch())
    layout.masters[0].parts.append("absent")
    with pytest.raises((ValidationError, LayoutError)):
        Plan.model_validate(d.patch())


def test_fitted_type_and_grid_limits():
    d = draft()
    assert d.template.parts.columns == 2 and d.template.parts.gutter == 14
    d.builder.components["head"].w = 12
    d.builder.masters[1].pages = "all"
    with pytest.raises(LayoutError):
        compose_edition(BOOK, d.patch())
    d = draft()
    d.builder.grid.outer = 129
    d.builder.grid.inner = 129
    with pytest.raises((LayoutError, ValidationError), match="narrow|Type area"):
        compose_edition(BOOK, d.patch())


def test_version_and_share():
    t = draft()
    prior = Plan.model_validate(t.patch())
    t.builder.grid.step = 6
    t.sections = {"marks": library()["hearth"]}
    next_design = builder.revise(prior, t)
    assert next_design.builder.version == 2 and next_design.builder.parent == prior.checksum
    assert next_design.revision() != prior.revision()
    transfer = builder.share(next_design)
    assert not transfer.sections and not transfer.brand and not transfer.builder.parent
    assert transfer.builder.version == 1 and transfer.builder.grid.step == 6
    patch = next_design.patch()
    patch["builder"]["grid"]["step"] = 9
    with pytest.raises(ValidationError):
        Plan.model_validate(patch)
    with pytest.raises(LayoutError):
        builder.revise(t, prior)


def test_native_proposal_is_constrained(monkeypatch):
    monkeypatch.setattr(
        builder,
        "local_model",
        lambda q: dict(key="nightfall", opener="banner", style="classic", columns=1),
    )
    t = draft(engine="apple")
    assert (
        t.template.key == "nightfall"
        and t.template.parts.columns == 2
        and t.template.parts.opener == "rail"
    )
    monkeypatch.setattr(builder, "local_model", lambda q: dict(key="../other"))
    with pytest.raises(LayoutError):
        draft(engine="apple")
    with pytest.raises(LayoutError):
        draft(engine="remote")


@pytest.mark.parametrize("key", [k for k, t in library().items() if not t.parts])
def test_sheet_move_resize_and_protection(key):
    t = plan(key, BRAND)
    fields = sample(t.template)
    t.builder = Layout(name="Sheet")
    surface = workbench.sheet_frames(t, fields, BOOK)
    r = surface["frames"]["area-title"]
    r["y"] += 1
    r["h"] -= 1
    t.builder = Layout(name="Sheet", frames={"area-title": r})
    doc, _ = build(t, fields, BOOK)
    assert next(i for i in doc.doc.pages[0].items if i.id == "area-title").y == r["y"]
    t.builder.frames["area-title"].x = 2000
    with pytest.raises(LayoutError):
        build(t, fields, BOOK)
    t.builder.frames = {
        "area-title": t.builder.frames["area-title"].model_copy(
            update=dict(x=0, y=0, w=surface["width"], h=surface["height"])
        )
    }
    with pytest.raises(LayoutError, match="Separate"):
        build(t, fields, BOOK)


def test_family_approval_and_integrity(tmp_path):
    t = draft()
    supplements = builder.family(BOOK, t)
    out = tmp_path / "proof"
    publish(t, BOOK, out, supplements=supplements)
    assert not check(out)["library_match"]
    receipt = builder.review_record(out, "Test reviewer")
    assert builder.validate_review(out, receipt)["ok"]
    with pytest.raises(LayoutError):
        builder.validate_review(out, {**receipt, "manifest": "0" * 64})
    for key in ["cover", "hero", "square"]:
        folder = out / "supplements" / key
        assert check(folder)["ok"]
        assert json.loads((folder / "design.json").read_text())["brand"] == t.brand.model_dump()
    (folder / "sheet.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError):
        builder.validate_review(out, receipt)


def test_extract_and_apply_pdf_idml_without_copy(tmp_path):
    folder = tmp_path / "source"
    publish(draft(), BOOK, folder, idml=True)
    for f in [folder / "edition/interior.pdf", folder / "InDesign/Book.idml"]:
        if not shutil.which("pdftohtml") and f.suffix == ".pdf":
            continue
        prev = f.read_bytes()
        d, e = trace(f, brand=BRAND, root=BOOK)
        assert f.read_bytes() == prev
        assert e["reference_sha256"] == digest(prev) and e["brand_override"]
        assert not compose_edition(BOOK, d.patch())[1]["issues"]
        assert d.builder.grid.top >= 48
        assert "My father could tell" not in json.dumps(d.patch())
    other = tmp_path / "fake.idml"
    with ZipFile(other, "w") as z:
        z.writestr("Resources/Preferences.xml", "<!ENTITY unsafe>")
    with pytest.raises(LayoutError):
        trace(other)
    with pytest.raises(LayoutError):
        trace(BOOK / "system.json")


def test_workspace_live_roundtrip_and_stale_guard(tmp_path):
    src = shutil.copytree(BOOK, tmp_path / "src")
    folder = tmp_path / "editor"
    result = workbench.workspace(src, folder, draft())
    assert "/*DATA*/" not in (folder / "index.html").read_text()
    rev = result["revision"]

    def send(action, **kw):
        return workbench.live(src, rev, dict(action=action, revision=rev, **kw))[1]

    d = json.loads(send("draft", brief="classic novel", brand=BRAND.model_dump()))
    assert d["ignored"] == []
    d = d["design"]
    assert json.loads(send("proof", design=d, page=2))["report"]["ok"]
    assert send("export", design=d)[:4] == b"%PDF"
    assert json.loads(send("share", design=d))["brand"] is None
    assert json.loads(send("revise", design=d, previous=d))["builder"]["version"] == 2
    with pytest.raises(LayoutError):
        workbench.workspace(src, folder)
    with pytest.raises(LayoutError):
        workbench.live(src, rev, dict(action="proof", revision="stale"))
    manuscript = src / "manuscript/01_tide.md"
    manuscript.write_text(manuscript.read_text() + "\n\nAnother line.\n")
    with pytest.raises(LayoutError, match="changed"):
        send("export", design=d)


def test_mcp_validation_and_family(tmp_path, monkeypatch):
    src = shutil.copytree(BOOK, tmp_path / "edition")
    monkeypatch.setattr(agent, "edition_root", src)
    result = agent.layout_template_builder("two column adventure in 3 colors", brand="lamplight")
    assert result["ignored"] == ["3 colors"]
    d = result["design"]
    assert d["builder"]["version"] == 1
    assert agent.layout_template_reference("../outside.idml").isError
    assert agent.layout_template_builder("novel", brand="../file").isError
    assert agent.layout_edition_template(d, name="kit", family=True)["ok"]
    assert check(src / "builds/kit/supplements/hero")["ok"]


@pytest.mark.skipif(not shutil.which("pdftohtml"), reason="Requires Poppler")
def test_narrow_source_margins_respect_new_binding():
    t, e = trace(ROOT / "output/pdf/soundings/proof.pdf", brand=catalog()["starfall"], root=BOOK)
    assert t.builder.grid.inner >= 17 * 72 / 25.4
    assert any("binding" in note for note in e["notes"])
    assert not compose_edition(BOOK, t.patch())[1]["issues"]
