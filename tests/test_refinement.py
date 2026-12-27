"""Regression cases for optical fitting, edge rendering and proof review."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError
from pypdf import PdfReader

from kernfinch.edition.edges import feather
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.registration import register
from kernfinch.edition.repair import single_lines
from kernfinch.edition.revisions import review_revision
from kernfinch.edition.source import Design
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"


@pytest.fixture
def project(tmp_path):
    return shutil.copytree(DEMO, tmp_path / "source")


def add_art(root, role="half"):
    (root / "art").mkdir(exist_ok=True)
    image = Image.new("RGB", (600, 430), "#171f2a")
    draw = ImageDraw.Draw(image)
    for i in range(30, 570, 21):
        draw.line([(i, 5), (i, 421)], fill="#eee4ce", width=5)
    image.save(root / "art/bay.png")
    with (root / "manuscript/02_marks.md").open("a") as f:
        f.write(f'\n::: art {{slot="bay" layout="{role}"}}\nA ship in the harbour.\n:::\n')


@pytest.mark.parametrize("old", ["0.3", "0.4", "0.5"])
def test_migration(old):
    d = Design(version=old)
    assert not d.repair and not d.expansion and not d.soft_edges and not d.mirror_binding
    assert Design(version=old, repair=True).repair


def test_optical_output(project, tmp_path):
    e, r = compose_edition(project)
    orig, old = compose_edition(project, {"expansion": 0, "repair": False})
    assert r["typography"]["flagged_lines"] < old["typography"]["flagged_lines"]
    assert [a["page"] for a in e.typography] == [a["page"] for a in orig.typography]
    assert any(r["glyph_scale"] != 1 for r in e.typography)
    assert all(abs(r["glyph_scale"] - 1) <= 0.018001 for r in e.typography)
    out = tmp_path / "new"
    produce(project, out)
    stream = PdfReader(out / "interior.pdf").pages[2].get_contents().get_data()
    assert b" Tz" in stream and b"100 Tz" in stream
    assert not r["issues"]


def test_edge_coordinates():
    im = Image.new("RGB", (300, 140), "black")
    frame = (50, 20, 200, 100, 300, 140, 10)
    soft = feather(im, ("soft", *frame))
    bottom = feather(im, ("bottom", *frame))
    assert im.getpixel((50, 20)) == (0, 0, 0)
    assert soft.getpixel((50, 20))[0] > 245 and soft.getpixel((150, 65))[0] == 0
    assert soft.getpixel((57, 55))[0] < soft.getpixel((53, 55))[0]
    assert bottom.getpixel((50, 20))[0] == 0 and bottom.getpixel((50, 119))[0] > 245


@pytest.mark.parametrize(
    "patch",
    [
        dict(expansion=0.05),
        dict(repair_limit=99),
        dict(pictures={"bay": {"feather_mm": 0}}),
        dict(pictures={"bay": {"edge": "sharpen"}}),
    ],
)
def test_invalid_overrides(patch):
    with pytest.raises(ValidationError):
        Design(**patch)


def test_binding_and_fade_guards(project):
    add_art(project, "spread")
    with pytest.raises(LayoutError, match="full bleed"):
        compose_edition(project, {"pictures": {"bay": {"edge": "soft"}}})
    with pytest.raises(LayoutError, match="Unknown protected"):
        compose_edition(project, {"keep_breaks": ["bogus"]})


def test_edited_edge_and_stale_revision(project):
    add_art(project)
    d = review_revision(project, {"pictures": {"bay": {"edge": "hard"}}})
    assert d["check"]["clear"] and len(d["check"]["changed"]) == 1
    with pytest.raises(LayoutError, match="changed"):
        review_revision(project, {"base_revision": "old"})
    assert review_revision(project)["revision"] == d["revision"]


def test_isolation_counts_repeated_sources():
    def rows(numbers):
        return [dict(page=n, line=i, source="same") for i, n in enumerate(numbers, 1)]

    flags = single_lines(rows([1, 1, 2]) + rows([2, 3, 3]) + rows([3]) + rows([4, 4, 5, 5]))
    assert [(r["page"], r["kind"]) for r in flags] == [(2, "widow"), (2, "orphan")]


def test_revision_guard_flags_resolution_and_retests(project):
    add_art(project, "plate")
    r = review_revision(project, {"pictures": {"bay": {"zoom": 1.5}}})
    assert not r["ok"] and r["check"]["pictures"][0]["kind"] == "resolution"
    assert r["retry"]["clear"] and not r["retry"]["changed"]
    assert r["proposal"]["design"]["base_revision"] == r["revision"]


def test_registration_uses_the_design_only(project, tmp_path):
    add_art(project, "spread")
    produce(project, tmp_path / "a", design={"overscan_mm": 0})
    pdf = tmp_path / "a/interior.pdf"
    output = tmp_path / "fit"
    before = (project / "system.json").read_bytes()
    result = register(project, pdf, output)
    assert result["ok"] and len(result["pages"]) == 2
    r = json.loads((output / "report.json").read_text())
    assert all(r["after"][n] <= v for n, v in r["before"].items())
    assert r["improved"] >= 1
    assert (project / "system.json").read_bytes() == before
    with pytest.raises(LayoutError, match="unused"):
        register(project, pdf, output)
    pdf.unlink()
    produce(project, tmp_path / "b", design=r["design"])


def test_unrelated_reference_rejected(project, tmp_path):
    produce(project, tmp_path / "a")
    add_art(project, "spread")
    with pytest.raises(LayoutError, match="same page count"):
        register(project, tmp_path / "a/interior.pdf", tmp_path / "attempt")
    assert not (tmp_path / "attempt").exists()


def test_widow_repair_and_source_opt_out(project):
    with (project / "manuscript/02_marks.md").open("a") as f:
        f.write(
            "\n" + "The port was still.\n\n" * 14 + "Four old lamps burned on the quay. " * 5 + "\n"
        )
    controls = {"leading": 15.2, "balance": False}
    _, native = compose_edition(project, controls)
    r = native["repairs"]
    assert len(r["before"]["single_lines"]) == 1 and not r["after"]["single_lines"]
    key = r["before"]["single_lines"][0]["source"]
    assert r["selected"][key] == "keep"
    _, locked = compose_edition(project, {**controls, "keep_breaks": [key]})
    assert locked["repairs"]["after"]["single_lines"] == r["before"]["single_lines"]
    assert (
        locked["anchor_pages"] == native["anchor_pages"]
        and locked["page_count"] == native["page_count"]
    )
