"""Public and local entry points share one imprint model and one proof."""

import base64
import json
import shutil
import threading
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader

import kernfinch.server as agent
from kernfinch.edition.brandbook import evaluate, kit, palette, verify_kit
from kernfinch.edition.brands import Brand, Mark, Selection, audit, catalog, propose
from kernfinch.edition.brandstudio import gallery
from kernfinch.edition.editor import server
from kernfinch.edition.printpdf import compose_edition
from kernfinch.handoff import export_edition, verify
from kernfinch.model import LayoutError


@pytest.fixture
def source(tmp_path):
    return shutil.copytree(Path("examples/edition"), tmp_path / "project")


def logo(color="#123456", size=(650, 400)):
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return Mark(png=base64.b64encode(buf.getvalue()).decode())


@pytest.mark.parametrize("key", ["ravenwood", "goldleaf", "lamplight", "starfall", "undertow"])
def test_imprint_stays_in_memory(source, key):
    before = compose_edition(source)[1]
    b = catalog()[key]
    _, r, impact = evaluate(source, Selection(brand=b))
    assert impact["audit"]["ok"] and not r["issues"]
    assert r["brand"]["sha256"] == b.fingerprint()
    assert compose_edition(source)[1]["revision"] == before["revision"]
    assert palette(b)["hex"]["ground"] == b.ground
    assert r["revision"] != before["revision"]


def test_local_advisor_and_mark():
    directions = propose("science fiction manual", "Orbit", logo())
    assert len(directions["directions"]) == 3
    best = directions["directions"][0]
    assert best["direction"] == "starfall"
    assert best["brand"]["style"]["headings"] == "#123456"
    assert (
        propose("urban noir", logo=logo("#ffdfcc"))["directions"][0]["brand"]["style"]["rule"]
        == "#FFDFCC"
    )
    with pytest.raises(ValidationError):
        Mark(png="badlogos")
    with pytest.raises(ValidationError):
        logo(size=(1, 800))


def test_lock_layers_revision_and_contrast():
    a = catalog()["atelier"]
    for override in (
        {"series": {"ink": "#222222"}},
        {"ground": "#000000"},
        {"locks": ["banded"], "tables": {"1": {"banded": False}}},
        {"sheets": {"handout": {"headings": "#002255"}}},
    ):
        with pytest.raises(ValidationError):
            Brand.model_validate({**a.model_dump(), **override})
    edited = Brand.model_validate({**a.model_dump(), "series": {"rule": "#141414"}})
    assert palette(edited)["hex"]["rule"] == "#141414"
    assert edited.fingerprint() != a.fingerprint()


def test_palette_preserves_body_and_audit_detects_drift(source):
    b = catalog()["starfall"]
    _, r, impact = evaluate(source, Selection(brand=b, mode="palette"))
    original = compose_edition(source)[1]
    assert r["design"]["body"] == original["design"]["body"] and not impact["moved"]
    assert impact["audit"]["ok"] and not audit(r, b)["ok"]
    r["brand"]["ground"] = "#ffffff"
    r["design"]["ink"] = "#777777"
    assert set(audit(r, b, "palette")["drift"]) == {"page color", "ink"}


def test_approve_only_exact_proof_and_detect_kit_changes(source, tmp_path):
    b = catalog()["lamplight"]
    review = evaluate(source, Selection(brand=b))[2]["review"]
    out = tmp_path / "kit"
    for mode, token in [("full", "1" * 64), ("palette", review)]:
        with pytest.raises(LayoutError):
            kit(b, out, source, mode, approve=token)
        assert not out.exists()
    kit(b, out, source, approve=review)
    assert verify_kit(out)["approved"]
    assert PdfReader(out / "guidelines.pdf").pages[0].extract_text().find("APPROVED") >= 0
    raw = json.loads((out / "brand.json").read_bytes())
    raw["version"] += 1
    with pytest.raises(ValidationError):
        Brand.model_validate(raw)
    (out / "palette.json").write_text("{}")
    with pytest.raises(LayoutError):
        verify_kit(out)
    with pytest.raises(LayoutError):
        kit(b, out, source)


def test_portable_logo(source, tmp_path):
    b = catalog()["lamplight"]
    b.logo = logo()
    f = source / "manuscript/01_tide.md"
    f.write_text('# Tide {#title family="title"}\n\n' + f.read_text())
    _, r = compose_edition(source, Selection(brand=b).patch())
    assert r["brand"]["logo"] and not (source / "art/logo.png").exists()
    dest = tmp_path / "package"
    export_edition(source, dest, Selection(brand=b).patch())
    assert verify(dest)["placements"] == 1
    assert any((dest / "Links").iterdir())


@pytest.mark.skipif(not shutil.which("pdftohtml"), reason="needs Poppler")
def test_propose_from_pdf(source, tmp_path):
    b = catalog()["ravenwood"]
    kit(b, tmp_path / "reference", source)
    results = propose("winter", reference=tmp_path / "reference/edition/interior.pdf")
    assert results["directions"][0]["direction"] == "reference"
    assert results["evidence"]["body"]


def test_agent_brands(source, tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "edition_root", source)
    assert len(agent.layout_brands()) == 26
    assert len(agent.layout_brands("fairy tales")["directions"]) == 3
    assert agent.layout_brands(reference="../outside.pdf").isError
    assert agent.layout_edition_brand("../outside.json").isError
    assert agent.layout_edition_brand("undertow", name="../outside").isError
    assert agent.layout_edition_brand("ravenwood")["audit"]["ok"]
    assert agent.layout_edition_brand("ravenwood", name="brand")["ok"]
    assert verify_kit(source / "builds/brand")["ok"]


def test_live_studio(source, tmp_path):
    out = tmp_path / "gallery"
    b = catalog()["lamplight"]
    b.imagery = "</script><script>alert(123)</script>"
    assert gallery(source, out, [1], {"first": b})["ok"]
    assert b.imagery not in (out / "index.html").read_text()
    rev = (out / "revision.txt").read_text()
    edit = Selection(brand=b).patch()
    with server(source, out) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def post(path="brand", **body):
            req = Request(
                http.url + path,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json", "Origin": "http://" + http.address},
            )
            with urlopen(req, timeout=15) as r:
                return r.read()

        try:
            assert (
                len(json.loads(post(revision=rev, action="suggest", brief="space"))["directions"])
                == 3
            )
            assert json.loads(post(revision=rev, action="impact", selection=edit))["audit"]["ok"]
            assert post(revision=rev, action="guide", selection=edit).startswith(b"%PDF")
            for path, signature in (("preview", b"\x89PNG"), ("export", b"%PDF")):
                assert post(path, page=1, design={**edit, "base_revision": rev}).startswith(
                    signature
                )
            with (source / "manuscript/02_marks.md").open("a") as f:
                f.write("\nA later change.\n")
            with pytest.raises(HTTPError) as err:
                post(revision=rev, action="impact", selection=edit)
            assert err.value.code == 422
        finally:
            http.shutdown()
            thread.join()
