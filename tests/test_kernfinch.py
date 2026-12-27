"""Kernfinch 1.1 regression and interoperability checks."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader

from kernfinch.branding import asset, branded
from kernfinch.cli import main
from kernfinch.edition.pairing import rate, recommend
from kernfinch.edition.presscheck import print_job
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.series import design_system
from kernfinch.edition.source import Design, Source
from kernfinch.edition.styles import Style, resolve
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError, digest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/edition"


def test_brand_and_compatibility():
    for name in ("designer", "desk", "studio"):
        html = branded(ROOT / "src/kernfinch/edition" / (name + ".html"))
        assert 'aria-label="Kernfinch"' in html
        assert (
            asset("kernfinch-logo.svg" if name == "studio" else "kernfinch-logo-dark.svg") in html
        )
    spec = resolve("winter").model_dump()
    spec["format"] = "ilayout.style/1"
    assert Style.model_validate(spec).format == "kernfinch.style/1"
    assert Design(version="1.0").version == "1.0"


def test_writing_and_baselines(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    (root / "fonts").mkdir()
    shutil.copy(ROOT / "src/kernfinch/fonts/Spectral-Italic.ttf", root / "fonts/Letter.ttf")
    s = Source(root)
    s.design = Design(
        hand_font="Letter.ttf", writing={"note": dict(face="hand", size=13, leading=18, indent=8)}
    )
    t = Type(s)
    assert t.text("In the estuary", 120, 13, 18, "hand", "left", indent=8).h == 18
    for patch in [
        dict(baseline_step=3),
        dict(writing={"note": dict(face="hand")}),
        dict(writing={"note": dict(size=21, leading=16)}),
        dict(hand_font="../Letter.ttf"),
    ]:
        with pytest.raises(ValidationError):
            Design(**patch)
    with pytest.raises(LayoutError):
        compose_edition(root, dict(writing={"absent": {}}))


def test_safe_spread_ranking():
    a = dict(
        page=2,
        kind="continuation",
        text_lines=14,
        illustrated=False,
        heading_ratio=1.0,
        vertical_center=0.45,
        baseline_end=640,
        flagged=0,
        paper=75,
    )
    b = dict(a, page=3, paper=92, baseline_end=530, vertical_center=0.64)
    risky = rate(a, b)
    assert risky["comparable_text"] and len(risky["notes"]) == 3
    assert rate(a, dict(b, illustrated=True))["penalty"] == 0
    assert rate(dict(a, kind="chapter"), b)["costs"]["hierarchy"] > 0
    options = [{"evaluation": risky}, {"evaluation": rate(a, dict(a, page=3, flagged=1))}]
    assert recommend(options) == 0
    options.append({"evaluation": rate(a, dict(a, page=3))})
    assert recommend(options) == 2


def test_portable_system_uses_consensus(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    (root / "system.json").write_text(
        json.dumps(dict(hierarchy=dict(publisher="winter", book=dict(name="An exception"))))
    )
    metrics = dict(folio_samples=7, outside_votes=0, dense_pages=10, initial_pages=3, small_pt=9)
    ref = dict(composition=metrics, trim_pt=[504, 720], size_pt=10, leading_pt=14)
    report = dict(
        evidence=[ref, dict(ref, composition=dict(metrics, outside_votes=7))],
        fields=dict(leading=dict(adopted=True)),
        retained_defaults=[],
    )
    patch, fresh = design_system(resolve("winter"), report, root)
    assert not report["system"]["decisions"]["outside"]["adopted"]
    assert patch["hierarchy"]["book"]["name"] == "An exception"
    assert not fresh["hierarchy"]["book"]
    assert Design.model_validate(fresh).baseline_step == 14
    assert fresh["body"] == 10 and fresh["trim_mm"] == [177.8, 254]


def test_source_locations_and_inset(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/book.json"
    meta = json.loads(path.read_text())
    meta["locators"] = {"first": "01_tide:1"}
    path.write_text(json.dumps(meta))
    (root / "art").mkdir()
    Image.new("RGB", (720, 360), "teal").save(root / "art/chart.jpg")
    with (root / "manuscript/02_marks.md").open("a") as f:
        f.write('\nSee page {{page:first}}.\n\n:::art {slot="chart" layout="inset"}\n:::\n')
    e, r = compose_edition(root)
    assert e.anchors["first"] == 1 and r["art"][0]["fit"] == "contain"
    for name, block in (("ebb", "01_tide:1"), ("missing", "01_tide:999")):
        meta["locators"] = {name: block}
        path.write_text(json.dumps(meta))
        with pytest.raises(LayoutError):
            Source(root)


@pytest.mark.parametrize("target", ["PDF/X-1a:2001", "PDF/X-3:2002"])
def test_printer_job(tmp_path, target, capsys):
    icc = next(
        (
            p
            for p in (
                Path(os.getenv("KERNFINCH_TEST_ICC", ".")),
                Path("/Library/ColorSync/Profiles/Recommended/CoatedFOGRA39.icc"),
                Path("/usr/share/color/icc/ghostscript/default_cmyk.icc"),
            )
            if p.is_file() and p.read_bytes()[8] == 2
        ),
        None,
    )
    if not icc or not all(shutil.which(p) for p in ["qpdf", "gs", "pdfimages"]):
        pytest.skip("Install qpdf, Ghostscript, Poppler and a version 2 CMYK profile")
    spec = dict(
        name="Test",
        trim_mm=[178, 254],
        bleed_mm=3,
        pages=4,
        preferred_formats=["unspecified", target],
        expected_icc=digest(icc.read_bytes()),
    )
    dest = tmp_path / "candidate"
    with pytest.raises(LayoutError):
        print_job(DEMO, dest, icc, dict(spec, expected_icc="1" * 64))
    blocked = print_job(DEMO, dest, icc, dict(spec, pages=5))
    assert blocked["decision"] == "blocked" and not dest.exists()
    p = tmp_path / "printer.json"
    p.write_text(json.dumps(spec))
    assert (
        main(["print-job", str(DEMO), "--profile", str(p), "--icc", str(icc), "--out", str(dest)])
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and not result["certified"]
    assert result["native"]["target"] == target
    assert PdfReader(dest / "interior.pdf").pdf_header == "%PDF-1.3"
    assert json.loads((dest / "press-check.json").read_text())["structural_checks"]


def test_missing_pdfx4_validator_is_named(tmp_path):
    icc = next(
        (
            p
            for p in (
                Path(os.getenv("KERNFINCH_TEST_ICC", ".")),
                Path("/Library/ColorSync/Profiles/Recommended/CoatedFOGRA39.icc"),
                Path("/usr/share/color/icc/ghostscript/default_cmyk.icc"),
            )
            if p.is_file() and p.read_bytes()[8] == 2
        ),
        None,
    )
    if not icc or not all(shutil.which(p) for p in ["qpdf", "gs", "pdfimages"]):
        pytest.skip("Install qpdf, Ghostscript, Poppler and a version 2 CMYK profile")
    spec = dict(
        name="Test",
        trim_mm=[178, 254],
        bleed_mm=3,
        pages=4,
        preferred_formats=["PDF/X-4"],
        expected_icc=digest(icc.read_bytes()),
    )
    dest = tmp_path / "job"
    result = print_job(DEMO, dest, icc, spec, command="kernfinch-no-such-validator")
    codes = [f["code"] for f in result["failures"]]
    assert "validator_unavailable" in codes and "independent_page_count" not in codes
