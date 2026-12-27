"""End-to-end release gates on a distributable example."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError
from pypdf import PdfReader

from kernfinch.edition import presscheck
from kernfinch.edition.coach import choose, edge_error, tune
from kernfinch.edition.designer import build, changes
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.series import consensus
from kernfinch.edition.source import Balloon, Design, PanelPlan, Source
from kernfinch.edition.styles import resolve
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]

EX = Path(__file__).resolve().parents[1] / "examples/edition"


def sample(number, **changes):
    info = dict(
        pdf_sha256=str(number),
        body="Book-Regular",
        family_match=True,
        display="Book-Bold",
        notes=[],
        trim_pt=[400, 600],
        median_line_pt=275,
        leading_pt=13,
    )
    return resolve("winter").model_copy(update=changes), info


def test_majority():
    a, b = sample(1, accent="#800000", leading=1.02), sample(2, accent="#800000", leading=1.03)
    full, patch, report = consensus([a, b, sample(3)], "Sample")
    assert full.leading == 1.02 and report["fields"]["accent"]["support"] == 2
    assert "leading" not in patch["hierarchy"]["series"]
    assert patch["hierarchy"]["series"]["accent"] == "#800000"


def test_disagreement():
    a, b = sample(1, rule="#547424"), sample(2)
    b[1].update(trim_pt=[700, 800], family_match=False)
    _, patch, report = consensus([a, b], "Sample")
    assert {"rule", "body_font", "measure"} <= set(report["retained_defaults"])
    assert "rule" not in patch["hierarchy"]["series"]
    with pytest.raises(LayoutError):
        consensus([a, a], "Sample")


def test_no_regressions():
    assert choose([10, 10], [("x", [8, 11]), ("y", [8, 9])]) == ("y", [8, 9])
    assert choose([10], [("x", [None]), ("y", [9.99])]) == (None, [10])
    paper = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(paper).rectangle((10, 10, 89, 89), fill="#eeeeee")
    assert edge_error(paper, [(10, 10, 80, 80)], 1) == 17
    assert edge_error(paper, [(0, 0, 100, 100)], 1) is None


def test_reference_free(tmp_path):
    target = tmp_path / "study"
    result = tune(EX, target)
    assert result["ok"]
    patch = json.loads((target / "revision.json").read_bytes())
    _, r = compose_edition(EX, patch)
    assert not r["issues"]
    with pytest.raises(LayoutError):
        tune(EX, target)


@pytest.mark.parametrize(
    "wrong",
    [
        {"hyphen_exceptions": {"reader": "red-er"}},
        {"hyphen_exceptions": {"reader": "r-eader"}},
        {"paragraph_fit": {"x": 1.04}},
        {"paragraph_fit": {"x": 0.94}},
    ],
)
def test_typographic_limits(wrong):
    with pytest.raises(ValidationError):
        Design(**wrong)


def test_dictionary():
    src = Source(EX)
    src.design = Design(
        hyphen_language="en_GB",
        hyphen_exceptions={"Discovery": "Dis-cov-ery", "reading": "reading"},
    )
    face = Type(src)
    assert face.divisions("discovery", fine=True) == [3, 6]
    assert face.divisions("READING") == []
    with pytest.raises(LayoutError):
        compose_edition(EX, {"hyphen_language": "zz_ZZ"})
    with pytest.raises(LayoutError):
        compose_edition(EX, {"paragraph_fit": {"missing": 0.98}})


@pytest.mark.parametrize(
    "order,frames",
    [
        (["a", "a"], {}),
        (["a", "b"], {"a": [0, 0, 1, 1]}),
        (["a"], {"a": [0.1, 0.2, 0.7, 0.9]}),
        (["a", "b"], {"a": [0, 0, 1, 0.51], "b": [0, 0.5, 1, 0.5]}),
    ],
)
def test_panel_plan(order, frames):
    with pytest.raises(ValidationError):
        PanelPlan(order=order, frames=frames)


@pytest.mark.parametrize(
    "wrong",
    [
        dict(tail=[0.3, 0.3], hide_tail=True),
        dict(position=[0.3, -0.1]),
        dict(shape="circle"),
        dict(width=1.15),
    ],
)
def test_lettering_limits(wrong):
    with pytest.raises(ValidationError):
        Balloon(**wrong)


def test_comic(tmp_path):
    root = shutil.copytree(EX, tmp_path / "project")
    (root / "art").mkdir(exist_ok=True)
    for k in ("harbour", "boat"):
        Image.new("RGB", (480, 320), "blue").save(root / f"art/{k}.png")
    with (root / "manuscript/02_marks.md").open("a") as f:
        f.write(
            '\n::: scene\n:::\n\nAgain.\n\n::: panels {title="Harbour"}\nharbour | Waves.\nboat | Foam.\n:::\n'
        )
    config = dict(style="night", lettering=True, voices={"boat": ["bal"], "harbour": ["shout"]})
    _, first = compose_edition(root, config)
    src = first["lettering"][0]["source"]
    config.update(
        panel_plans={
            src: {
                "order": ["boat", "harbour"],
                "frames": {"boat": [0, 0, 1, 0.49], "harbour": [0, 0.51, 1, 0.49]},
            }
        },
        balloons={
            "boat/1": {"shape": "cloud", "tail": [0.5, 0.6]},
            "harbour/1": {"shape": "burst", "hide_tail": True},
        },
    )
    path = tmp_path / "output"
    produce(root, path, design=config)
    a, b = json.loads((path / "report.json").read_text())["lettering"]
    assert a["key"] == "boat" and a["items"][0]["shape"] == "cloud" and a["items"][0]["tail"]
    assert b["items"][0]["tail"] is None
    text = PdfReader(path / "interior.pdf").pages[a["page"] - 1].extract_text()
    assert "Waves." in text and "Foam." in text
    config["balloons"]["boat/1"]["position"] = [0.99, 0.99]
    with pytest.raises(LayoutError):
        compose_edition(root, config)
    config["balloons"] = {}
    config["panel_plans"][src] = {"order": ["harbour"]}
    with pytest.raises(LayoutError):
        compose_edition(root, config)


def test_designer(tmp_path):
    proof = tmp_path / "proof"
    produce(EX, proof)
    assert build(EX, proof, tmp_path / "view")["ok"]
    view = (tmp_path / "view/index.html").read_text()
    assert "/*BOOK*/" not in view and "Recompose" in view
    (tmp_path / "revision.txt").write_text("wrong")
    with pytest.raises(LayoutError):
        build(EX, proof, tmp_path / "other", studio=tmp_path)
    assert not (tmp_path / "other").exists()
    (tmp_path / "summary.json").write_text('{"candidate":"stale"}')
    with pytest.raises(LayoutError):
        list(changes(tmp_path, "different"))


def test_validator_failure(monkeypatch):
    monkeypatch.setattr(presscheck, "run_tool", lambda *a: {"status": "unavailable"})
    assert presscheck.independent("test", "dummy")["status"] == "unavailable"
    for body, status in [
        ("{}", "error"),
        ("bad", "error"),
        (
            json.dumps(
                {
                    "pageCount": 4,
                    "pdfxConformance": "PDF/X-4",
                    "pdfx": {"valid": True, "errors": ["missing"], "warnings": []},
                }
            ),
            "fail",
        ),
    ]:
        monkeypatch.setattr(presscheck, "run_tool", lambda *a: dict(code=0, stdout=body))
        assert presscheck.independent("test", "dummy")["status"] == status


@pytest.mark.parametrize(
    "bad",
    [{"pages": 0}, {"expected_icc": "ignore"}, {"trim_mm": [-10, 100]}, {"preferred_formats": []}],
)
def test_profile(bad):
    profile = dict(name="Lab", trim_mm=[148, 210], bleed_mm=3, pages=100, expected_icc="a" * 64)
    with pytest.raises(ValidationError):
        presscheck.PrintProfile.model_validate({**profile, **bad})


def test_designer_starts_from_project_style(tmp_path):
    # Without a style, Designer must show the book's own values, not a library preset.
    proof = tmp_path / "proof"
    produce(EX, proof)
    build(EX, proof, tmp_path / "view")
    view = (tmp_path / "view/index.html").read_text()
    assert "value('style')||m.project_style" in view
    gilt = Source(EX).design.gilt
    assert '"project_style": {"format": "kernfinch.style/1"' in view
    assert f'"headings": "{gilt}"' in view


def test_project_style_round_trip(tmp_path):
    # Applying the derived style unchanged must not alter the composed pages.
    from kernfinch.edition.styles import project_style

    a, b = shutil.copytree(EX, tmp_path / "a"), shutil.copytree(EX, tmp_path / "b")
    data = json.loads((b / "system.json").read_text())
    data["style"] = project_style(Source(a).design).model_dump()
    (b / "system.json").write_text(json.dumps(data))
    plain, styled = Source(a).design, Source(b).design
    for key in ("ink", "gilt", "accent", "rule", "pale", "title", "inner", "outer", "body"):
        assert getattr(plain, key) == getattr(styled, key), key
    assert produce(a)["pages"] == produce(b)["pages"]


def test_mcp_config_names_this_checkout(tmp_path):
    from kernfinch.cli import dispatch, parse

    config = dispatch(parse(["mcp-config", "--source", str(ROOT / "examples/soundings.json")]))
    server = config["mcpServers"]["kernfinch"]
    assert Path(server["command"]) == ROOT / "kernfinch"
    assert server["args"] == ["mcp", "--source", str(ROOT / "examples/soundings.json")]
    with pytest.raises(LayoutError):
        dispatch(parse(["mcp-config", "--source", str(tmp_path / "missing.json")]))


def test_illustrated_example_builds_interior_and_covers(tmp_path):
    """The shipped example with pictures: every layout it uses places art at print
    resolution, and its cover copy builds both bindings."""
    import json

    from kernfinch.edition.cover import covers

    example = ROOT / "examples/illustrated"
    produce(example, tmp_path / "interior")
    report = json.loads((tmp_path / "interior/report.json").read_text())
    assert report["issues"] == [] and report["page_count"] == 8
    art = report["art"]
    assert {a["key"] for a in art} == {"quay", "notebook", "mudflats"}
    assert min(a["ppi"] for a in art) >= 300
    assert covers(example, tmp_path / "covers")["wraps"].keys() == {"paperback", "hardcover"}
