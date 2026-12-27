"""The visual design controls must round-trip as searchable, reproducible type."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from kernfinch.edition.critic import critique, weight
from kernfinch.edition.explore import explore
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Design, Picture, Source
from kernfinch.edition.subjects import exclusions, protect, salient
from kernfinch.edition.type import Type
from kernfinch.model import LayoutError


@pytest.fixture
def source(tmp_path):
    root = shutil.copytree(
        Path(__file__).resolve().parents[1] / "examples/edition", tmp_path / "src"
    )
    (root / "art").mkdir(exist_ok=True)
    mask = Image.new("RGBA", (192, 236), (255, 255, 255, 0))
    ImageDraw.Draw(mask).polygon([(180, 12), (180, 224), (6, 154)], fill="black")
    mask.save(root / "art/sail.png")
    return root


def append(root, text):
    with (root / "manuscript/02_marks.md").open("a") as f:
        f.write("\n" + text + "\n")


def test_v6_compatibility():
    old = Design(version="0.6")
    assert old.direction == "legacy" and old.caption_style == "classic"
    assert not old.contour_wrap and not old.subject_focus and not old.page_balance
    assert old.repair and old.mirror_binding and old.soft_edges
    assert Design().version == "1.1"


@pytest.mark.parametrize(
    "subject", [[0.3, 0.2, 0.8, 0.1], [-0.1, 0.1, 0.3, 0.2], [0.1, 0.1, 0.2, 0]]
)
def test_rectangle_rejection(subject):
    with pytest.raises(ValidationError):
        Picture(subject=subject)


def test_subject_coverage_and_locks():
    f, meta = protect([0.7, 0.2, 0.24, 0.3], (0.55, 1), (0.1, 0.5), False)
    assert f[0] > 0.8 and meta["before"] == 0 and meta["retained"] == 1
    assert protect([0.7, 0.2, 0.24, 0.3], (0.55, 1), (0.1, 0.5), True)[0] == (0.1, 0.5)
    assert salient(Image.new("L", (90, 90), 255)) is None
    im = Image.new("L", (160, 90), 255)
    ImageDraw.Draw(im).rectangle([121, 20, 154, 74], fill=0)
    assert salient(im)[0] > 0.6


def test_native_features_and_search(source, tmp_path):
    f = Type(Source(source))
    sc = pdfmetrics.getFont(f.names["sc"]).face
    normal = pdfmetrics.getFont(f.names["b"]).face
    assert sc.charToGlyph[ord("a")] != normal.charToGlyph[ord("a")]
    append(
        source,
        '::: art {slot="sail" layout="plate"}\n**Low tide.** At 1948 the boat returned.\n:::',
    )
    out = tmp_path / "book"
    produce(source, out, design={"features": {"onum": True, "kern": False}})
    r = json.loads((out / "report.json").read_text())
    assert "onum" in r["opentype"]["r"]["enabled"]
    assert not r["opentype"]["r"]["kerning"]
    page = next(iter(r["captions"].values()))
    text = PdfReader(out / "interior.pdf").pages[page - 1].extract_text()
    assert "Lowtide.At1948theboatreturned." in "".join(text.split())
    assert Type(Source(source)).names["b"] == f.names["b"]


@pytest.mark.parametrize(
    "features", [{"onum": True, "lnum": True}, {"tnum": True, "pnum": True}, {"fake": True}]
)
def test_unsupported_combinations(features):
    with pytest.raises(ValidationError):
        Design(features=features)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("shape", ["contour", "oval", "box"])
def test_wrap(source, side, shape):
    bands = exclusions(Source(source), "sail", shape, side, 96, 118, 15, 0, 8)
    idx = int(side == "right")
    assert all(b[1 - idx] == 0 for b in bands)
    if shape != "box" and not (shape == "contour" and side == "left"):
        assert min(b[idx] for b in bands) < max(b[idx] for b in bands)
    append(
        source,
        f'### The sail\n\n::: art {{slot="sail" layout="cameo" name="The sail" wrap="{shape}" side="{side}"}}\n:::\n\n'
        + ("The tide had turned at the old pier. " * 6)
        + "\n\nA quiet afternoon.",
    )
    e, r = compose_edition(source)
    assert r["wraps"][0]["shape"] == shape and not r["issues"]
    lines = [q for p in e.pages for q in p.box.ops if q[0] == "line"]
    assert sum(" ".join(w for _, _, w in q[6]) == "The sail" for q in lines) == 1


def test_critic_and_rendered_imbalance(source, tmp_path):
    im = Image.new("L", (120, 160), 255)
    ImageDraw.Draw(im).rectangle([3, 40, 29, 80], fill=0)
    assert weight(im)["center"][0] < 0.2
    assert weight(Image.new("L", (100, 100), 255))["center"] is None
    single = critique(source, 4)
    out = tmp_path / "output"
    produce(source, out)
    all_pages = json.loads((out / "critique.json").read_text())
    assert single["pages"] == [all_pages["pages"][3]]
    assert single["revision"] == all_pages["revision"]
    with pytest.raises(LayoutError):
        critique(source, 200)


def test_studies_are_reusable(source, tmp_path):
    before = (source / "system.json").read_bytes()
    dest = tmp_path / "gallery"
    result = explore(source, dest, 3)
    assert len(result["directions"]) == 3
    assert (dest / "index.html").is_file()
    hashes = set()
    for key, record in result["directions"].items():
        folder = dest / key
        assert (folder / "3.webp").exists()
        patch = json.loads((folder / "design.json").read_text())
        assert produce(source, design=patch)["revision"] == record["revision"]
        hashes.add((folder / "interior.pdf").read_bytes())
    assert len(hashes) == 3
    assert before == (source / "system.json").read_bytes()
    with pytest.raises(LayoutError):
        explore(source, dest)
