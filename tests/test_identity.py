"""Check the native design chain, approval locks, lettering, extraction and proof overlays."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from kernfinch.edition.desk import spread_desk
from kernfinch.edition.extract import extract_style
from kernfinch.edition.identity import Hierarchy
from kernfinch.edition.lettering import pieces
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Design
from kernfinch.edition.words import compare_words
from kernfinch.model import LayoutError

EX = Path(__file__).resolve().parents[1] / "examples" / "edition"


def test_layers(tmp_path):
    spec = dict(
        publisher="winter",
        series={"ink": "#202125", "title": 20},
        book={"title": 22},
        chapters={"02_marks": {"title": 24, "ink": "#30232A", "display_font": "dm-italic"}},
    )
    src = shutil.copytree(EX, tmp_path / "demo")
    f = src / "system.json"
    system = json.loads(f.read_text())
    e, r = compose_edition(src, dict(hierarchy=spec))
    assert e.d.title == 22 and e.d.ink == "#202125"
    assert r["hierarchy"]["overrides"]["series"] == ["ink", "title"]
    assert {p.types.d.title for p in e.pages} == {22, 24}
    assert "display" in e.appearances["02_marks"].faces
    f.write_text(json.dumps({**system, "hierarchy": spec}))
    e2, r2 = compose_edition(src)
    assert r["spread_fingerprints"] == r2["spread_fingerprints"]
    assert e2.d.hierarchy == e.d.hierarchy
    with pytest.raises(LayoutError):
        compose_edition(src, {"hierarchy": {**spec, "chapters": {"absent": {}}}})
    with pytest.raises(LayoutError):
        compose_edition(src, {"hierarchy": spec, "style": "grove"})


@pytest.mark.parametrize("bad", [{"ink": "#FFFFFF"}, {"layout": "no-such-layout"}, {"unknown": 1}])
def test_bad_inherited_style(bad):
    with pytest.raises(ValidationError):
        Hierarchy(publisher="winter", series=bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"breaks": {"intro": -5}},
        {"locks": {"1": "b" * 64}},
        {"locks": {"2": "fake"}},
        {"speakers": {"art": [0, 1.1]}},
        {"voices": {"art": ["absent"]}},
    ],
)
def test_bad_directives(bad):
    with pytest.raises(ValidationError):
        Design.model_validate(bad)


def test_compatibility():
    assert not Design(version="0.8").rhythm
    assert Design().rhythm


def test_lock_and_desk(tmp_path):
    folder = tmp_path / "desk"
    spread_desk(EX, folder, [2])
    data = json.loads((folder / "choices.json").read_text())
    approved = data["spreads"]["2"]["options"][0]["fingerprint"]
    patch = dict(base_revision=data["revision"], locks={"2": approved})
    _, r = compose_edition(EX, patch)
    assert r["spread_fingerprints"]["2"] == approved
    with pytest.raises(LayoutError) as err:
        compose_edition(EX, {**patch, "ink": "#222266"})
    assert err.value.detail["code"] == "spread_lock"
    _, turn = compose_edition(EX, {"locks": {"3": compose_edition(EX)[0].pair_digests["3"]}})
    assert "3" in turn["spread_fingerprints"]
    with pytest.raises(LayoutError):
        spread_desk(EX, tmp_path / "bad", [1])


def test_letters(tmp_path):
    src = shutil.copytree(EX, tmp_path / "demo")
    (src / "art").mkdir(exist_ok=True)
    Image.new("RGB", (600, 420), "teal").save(src / "art" / "sea.png")
    with (src / "manuscript/02_marks.md").open("a") as f:
        f.write('\n::: panels {title="Harbour"}\nsea | Hello there.\n:::\n')
    options = dict(lettering=True, voices={"sea": ["bal"]}, speakers={"sea": [0.45, 0.64]})
    out = tmp_path / "panels"
    produce(src, out, design=options)
    r = json.loads((out / "report.json").read_text())
    assert r["lettering"][0]["mode"] == "overlay"
    assert (
        sum("Hello there." in page.extract_text() for page in PdfReader(out / "interior.pdf").pages)
        == 1
    )
    assert pieces("yes · no", ["bal", "off"]) == [("bal", "yes"), ("off", "no")]
    with pytest.raises(LayoutError):
        pieces("line", ["bal", "off"])


def fixture_pdf(path, left=50, blank=False):
    c = Canvas(str(path), pagesize=(360, 510))
    if not blank:
        c.setFont("Times-Roman", 11)
        for i in range(10):
            c.drawString(left, 428 - 14 * i, "Safe harbour on the open ocean.")
    c.showPage()
    c.save()
    return path


@pytest.mark.skipif(not shutil.which("pdftohtml"), reason="Poppler")
def test_extraction(tmp_path):
    f = fixture_pdf(tmp_path / "example.pdf")
    out = tmp_path / "sample"
    r = extract_style(f, out, EX, "Coast")
    assert r["style"]["name"] == "Coast"
    assert r["evidence"]["leading_pt"] == 14
    assert r["evidence"]["median_left_pt"] == 50
    assert json.loads((out / "style.json").read_text()) == r["style"]
    with pytest.raises(LayoutError):
        extract_style(fixture_pdf(tmp_path / "blank.pdf", blank=True), tmp_path / "blank")


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="Poppler")
def test_visual_proof(tmp_path):
    a = fixture_pdf(tmp_path / "a.pdf")
    b = fixture_pdf(tmp_path / "b.pdf", 58)
    out = tmp_path / "comparison"
    compare_words(a, b, out, visual=True)
    summary = json.loads((out / "summary.json").read_text())
    assert summary["counts"] == {"same": 60}
    assert summary["shifts_over_two_points"] == 60
    assert (out / "visual.html").exists() and list(out.rglob("*.webp"))


def test_exception_review_and_diff(tmp_path):
    from kernfinch.edition.identity import changes
    from kernfinch.edition.source import Source

    src = shutil.copytree(EX, tmp_path / "project")
    with (src / "manuscript/02_marks.md").open("a") as f:
        f.write(
            "\n::: statblock\nname: The skipper\ntype: Human\n### Notes\nA watchful sailor.\n:::\n"
        )
    data = Source(src)
    sheet = next(b.src for _, _, blocks in data.chapters for b in blocks if b.kind == "statblock")
    grid = next(iter(data.table_rows))
    before = {"publisher": "winter"}
    after = {
        **before,
        "tables": {grid: {"header": "plain", "padding": 3.5}},
        "sheets": {sheet: {"accent": "#143638"}},
    }
    diff = changes(before, after)
    assert {r["path"][0] for r in diff["changes"]} == {"tables", "sheets"}
    spec = {**after, "approved": diff["after"]}
    e, report = compose_edition(src, {"hierarchy": spec})
    assert report["hierarchy"]["approved"] == diff["after"]
    assert e.d.grids[grid].header == "plain"
    assert next(p for p in e.pages if p.kind == "statblock").types.d.accent == "#143638"
    assert e.d.accent != "#143638"
    with pytest.raises(ValidationError):
        Hierarchy.model_validate({**spec, "series": {"title": 17}})
    with pytest.raises(LayoutError):
        compose_edition(src, {"hierarchy": spec, "grids": {grid: {"header": "caps"}}})
    with pytest.raises(LayoutError):
        compose_edition(src, {"hierarchy": {**before, "sheets": {"wrong": {"ink": "#202124"}}}})


def test_style_diff_stable():
    from kernfinch.edition.identity import changes

    a = {"publisher": "winter", "chapters": {"02_marks": {"title": 24}}}
    b = {"hierarchy": {**a, "series": {"title": 22}}}
    log = changes(a, b)
    assert all("chapters" not in c["path"] for c in log["changes"])
    assert changes(a, a)["changes"] == []
    assert changes(b, a)["before"] == log["after"]


@pytest.mark.parametrize(
    ("version", "present", "attributes"),
    [("0.9", True, ""), ("0.8", False, ""), ("0.9", False, 'index="omit"')],
)
def test_portraits_in_illustration_list(tmp_path, version, present, attributes):
    src = shutil.copytree(EX, tmp_path / "book")
    (src / "art").mkdir(exist_ok=True)
    Image.new("RGB", (960, 600), "teal").save(src / "art" / "sailor.png")
    with (src / "manuscript/02_marks.md").open("a") as f:
        f.write(
            f'\n::: art {{slot="sailor" layout="portrait" {attributes}}}\n:::\n\n# Captain Vera {{#captain family="bestiary" kicker="Locals"}}\n\nAn old hand.\n\n# Illustrations {{#illustrations family="back"}}\n\n::: illustrations\n:::\n'
        )
    out = tmp_path / "proof"
    produce(src, out, design={"version": version})
    r = json.loads((out / "report.json").read_text())
    index = (
        PdfReader(out / "interior.pdf").pages[r["anchor_pages"]["illustrations"] - 1].extract_text()
    )
    assert ("Captain Vera" in index) == present
    if present:
        assert str(r["anchor_pages"]["art-sailor"]) in index
