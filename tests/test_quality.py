"""Native edition composition, diagnosis, comparison and output profiles."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageCms
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from kernfinch.cli import main
from kernfinch.comparison import compare, review_notes
from kernfinch.edition.color import PressColor, parse_icc
from kernfinch.edition.cover import CoverSource, Wrap, covers
from kernfinch.edition.paragraph import describe, stats
from kernfinch.edition.pdfx import check
from kernfinch.edition.printpdf import agent_view, produce
from kernfinch.edition.source import Design, Source
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"


@pytest.fixture
def printer():
    choices = [
        Path(os.environ.get("KERNFINCH_TEST_ICC", ".")),
        Path("/Library/ColorSync/Profiles/Recommended/CoatedFOGRA39.icc"),
        Path("/usr/share/color/icc/ghostscript/default_cmyk.icc"),
    ]
    for path in choices:
        if path.is_file():
            return PressColor(path)
    pytest.skip("Set KERNFINCH_TEST_ICC to a CMYK printer profile")


def test_design_migration_and_control():
    old = Design(version="0.3")
    assert old.composer == "legacy" and not old.optical
    assert Design().composer == "preserve"
    assert Design(version="0.3", composer="quality").composer == "quality"
    for edit in [
        dict(letter_space=-1),
        dict(space_min=1.3),
        dict(composer="random"),
        dict(hyphen_limit=0),
    ]:
        with pytest.raises(ValidationError):
            Design(**edit)


def test_optical_and_page_diagnostics():
    diag = agent_view(DEMO, 3, {"opening_caps": 2}, False, diagnose=True)
    line = diag["lines"][0]
    assert line["initial"]["ink_gap"] >= 1.59 and line["opening_caps"]["count"] == 2
    assert diag["review_pages"][0]["metrics"] == stats(diag["lines"])
    assert "source" in line and line["method"] == "optimized"
    assert agent_view(DEMO, 3, {"optical": False}, False, True)["metrics"]["optical_lines"] == 0
    with pytest.raises(LayoutError):
        agent_view(DEMO, 5, {}, False, True)


@pytest.mark.parametrize("mode", ["legacy", "preserve", "quality"])
@pytest.mark.parametrize("rhythm", [True, False])
def test_type_integrity_and_bounds(mode, rhythm):
    source = Source(DEMO)
    source.design.composer = mode
    source.design.rhythm = rhythm
    t = Type(source)
    text = (
        "“Weather-beaten” *boats* are making **another** careful crossing. Photographers on the waterfront followed the extraordinary procession. "
        * 3
    )
    args = (text, 185, 10, "r", 0, 0, 0)
    legacy = t.wrap(text, 185, 10, "r", 0, 0, "justify", 0, True)
    lines, reason = t.paragraph(*args)
    assert reason == ("legacy" if mode == "legacy" else "optimized")
    if mode == "legacy":
        assert lines == legacy
    elif mode == "preserve":
        assert len(lines) == len(legacy)
    else:
        assert len(lines) <= len(legacy) + 2
    rows = describe(t, lines, 185, 10, "story", reason)
    assert rows == describe(t, t.paragraph(*args)[0], 185, 10, "story", reason)
    assert "Weather-beaten" in rows[0]["text"]
    assert max(abs(r["tracking"]) for r in rows) <= (0.21 if rhythm else 0.14)
    if mode != "legacy":
        assert rows[0]["hang_left"] > 0
        assert all("adjacent_hyphens" not in r["flags"] for r in rows)
    assert "".join(r["text"].replace(" ", "").removesuffix("-") for r in rows) == text.replace(
        "*", ""
    ).replace(" ", "")


def test_large_paragraph_fallback():
    t = Type(Source(DEMO))
    lines, reason = t.paragraph("wind " * 901, 280, 10, "r", 0, 0, 0)
    assert reason == "paragraph_limit" and sum(len(row[0]) for row in lines) == 901
    assert describe(t, lines, 280, 10, "book", reason)[0]["flags"][-1] == "paragraph_limit"


def test_comparison_requires_matching_reports(tmp_path):
    out = tmp_path / "book"
    # Retain the intentionally flagged sample after optical repair became the default.
    summary = produce(DEMO, out, design={"expansion": 0, "repair": False})
    pdf = out / "interior.pdf"
    reports = [out / "report.json"] * 2
    typography = out / "typography.json"
    result = compare(pdf, pdf, tmp_path / "compare", reports=reports, typography=typography)
    assert result["lock_passed"]
    page = json.loads((tmp_path / "compare/comparison.json").read_text())["pages"][2]
    assert page["inspection"]["initials"] and page["inspection"]["lines"]
    with pytest.raises(LayoutError):
        review_notes(typography, None, summary["pdf_sha256"], 4)
    data = json.loads(typography.read_text())
    data["revision"] = "wrong"
    typography.write_text(json.dumps(data))
    with pytest.raises(LayoutError):
        review_notes(typography, reports, summary["pdf_sha256"], 4)


def test_rgb_proof_and_bad_inputs(tmp_path, capsys):
    produce(DEMO, tmp_path / "rgb")
    findings = check(tmp_path / "rgb/interior.pdf")
    assert not findings["ok"]
    assert {"output_intent", "unmanaged_paint", "xmp_identity"} <= {
        i["check"] for i in findings["failures"]
    }
    bad = tmp_path / "test.icc"
    bad.write_bytes(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    with pytest.raises(LayoutError):
        PressColor(bad)
    with pytest.raises(LayoutError):
        parse_icc(b"bad")
    assert main(["preflight", str(bad)]) == 2
    assert not json.loads(capsys.readouterr().out)["ok"]


def test_press_roundtrip_and_rejection(tmp_path, printer):
    source = shutil.copytree(DEMO, tmp_path / "project")
    (source / "art").mkdir()
    Image.new("RGB", (360, 540), "green").save(source / "art/reed.png")
    with (source / "manuscript/02_marks.md").open("a") as f:
        f.write('\n:::art {slot="reed" layout="plate"}\nReed\n:::\n')
    folder = tmp_path / "press"
    result = produce(source, folder, printer)
    pdf = folder / "interior.pdf"
    report = json.loads((folder / "report.json").read_text())
    assert report["color"]["source_profiles"] == {"untagged (assumed sRGB)": 1}
    assert result["pdfx"] == check(pdf, printer.sha)
    assert result["pdfx"]["images"] and result["pdfx"]["black_only_paint_operators"]
    assert not result["pdfx"]["independent_validation"]
    assert result["pdfx"]["status"] == "candidate"
    assert result["pdf_sha256"] == produce(source, tmp_path / "again", printer)["pdf_sha256"]
    assert check(pdf, "wrong")["failures"][0]["check"] == "wrong_profile"
    with pytest.raises(LayoutError):
        produce(source, folder, printer)
    writer = PdfWriter(clone_from=str(pdf))
    stream = DecodedStreamObject()
    stream.set_data(b"0 1 0 rg 10 10 30 40 re f")
    writer.pages[0][NameObject("/Contents")] = writer._add_object(stream)
    writer.pages[0].trimbox.lower_left = (-1, -1)
    broken = tmp_path / "broken.pdf"
    writer.write(broken)
    failures = check(broken)["failures"]
    assert {"box_order", "unmanaged_paint"} <= {f["check"] for f in failures}
    assert check(pdf)["ok"]


def cover_project(root, bleed, spine, turn_in, hinge):
    root.mkdir()
    settings = json.loads((DEMO / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**settings, "bleed_mm": bleed}))
    cover = json.loads((DEMO.parent / "illustrated/cover.json").read_text())
    edition = {**cover["editions"]["hardcover"], "spine_mm": spine}
    cover["editions"] = {"case": {**edition, "turn_in_mm": turn_in, "hinge_mm": hinge}}
    (root / "cover.json").write_text(json.dumps(cover))
    return root


def test_wrap_profile_and_boxes(tmp_path, printer):
    source = shutil.copytree(DEMO, tmp_path / "project")
    (source / "art").mkdir()
    Image.new("RGB", (512, 720), "navy").save(source / "art/harbour.png")
    for name in ("paperback", "hardcover"):
        Image.new("RGB", (900, 540), "white").save(source / "art" / (name + ".png"))
    shutil.copyfile(DEMO.parent / "illustrated/cover.json", source / "cover.json")
    folder = tmp_path / "press"
    covers(source, folder, printer)
    report = json.loads((folder / "report.json").read_text())["editions"]
    # Both covers, the spine and any hinges: 178 + 12 + 178, and 178 + 5 + 18 + 5 + 178.
    for name, box in [("paperback", [3, 3, 371, 257]), ("hardcover", [20, 23, 404, 277])]:
        path = folder / (name + ".pdf")
        assert check(path, printer.sha)["ok"]
        page = PdfReader(path).pages[0]
        assert [float(v) * 25.4 / 72 for v in page.trimbox] == pytest.approx(box, abs=0.001)
        assert report[name]["trim_mm"] == [box[2] - box[0], box[3] - box[1]]


@pytest.mark.parametrize("bleed", [3, 5])
@pytest.mark.parametrize(
    "spine,turn_in,hinge", [(12, 0, 0), (8.5, 15, 0), (18, 20, 5), (24, 17, 8.5), (10, 5, 12)]
)
def test_cover_trim_box_holds_both_covers(tmp_path, spine, turn_in, hinge, bleed):
    root = cover_project(tmp_path / "book", bleed, spine, turn_in, hinge)
    source = CoverSource(root)
    wrap = Wrap(source, source.editions["case"], tmp_path / "case.pdf")
    w, h = source.design.trim_mm
    left, bottom, right, top = [v * 25.4 / 72 for v in wrap.trim]
    assert right - left == pytest.approx(2 * (w + hinge) + spine)
    assert top - bottom == pytest.approx(h)
    # The covers reach the box at both outer edges, and it sits in the middle of the sheet.
    assert (wrap.back_x, wrap.front_x + wrap.w) == pytest.approx((wrap.trim[0], wrap.trim[2]))
    assert (left + right, bottom + top) == pytest.approx((wrap.W * 25.4 / 72, wrap.H * 25.4 / 72))
    assert min(left, bottom) >= bleed - 0.001


def test_a_hinge_needs_a_turn_in(tmp_path):
    # Without one the covers would end at the edge of the sheet, with nothing to trim.
    source = CoverSource(cover_project(tmp_path / "book", 3, 12, 0, 5))
    with pytest.raises(LayoutError) as fail:
        Wrap(source, source.editions["case"], tmp_path / "case.pdf")
    assert fail.value.detail["code"] == "cover_bleed"
