"""Regression checks for reversible reflow, printer proofs and cover art."""

from io import BytesIO
from pathlib import Path
from shutil import copytree

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader

from kernfinch.edition import publishing
from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft
from kernfinch.edition.critic import weight
from kernfinch.edition.inspection import spreads
from kernfinch.edition.printers import PROFILES, sheet_pdf
from kernfinch.edition.production import Binding, cover
from kernfinch.edition.remedy import evaluate, repair_plan, safe
from kernfinch.edition.spreadedit import Edits
from kernfinch.edition.templates import Plan
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1] / "examples/edition"


def recipe(root=ROOT):
    return draft(root, "A classic literary book", catalog()["lamplight"], "hearth")


def frame(**params):
    v = recipe()
    v.edits = Edits(
        stories={"ebb": dict({"x": 80, "y": 70, "w": 330, "h": 565, "leading": 17}, **params)}
    )
    return v


def test_paper_weight_is_relative():
    im = Image.new("RGB", (100, 200), "#e6ddd4")
    assert weight(im)["paper_pct"] == 0
    assert weight(im, "#e6ddd4")["center"] is None
    im.paste("black", (0, 0, 50, 200))
    q = weight(im, "#e6ddd4")
    assert q["paper_pct"] == 50 and q["center"] == [0.25, 0.5]


def test_repair_uses_real_contents_and_preserves_source(tmp_path):
    root = tmp_path / "book"
    copytree(ROOT, root)
    chapter = root / "manuscript/01_tide.md"
    chapter.write_text(chapter.read_text().replace("Field notes", "Chapter One"))
    old = recipe(root)
    patch = old.patch()
    result = repair_plan(root, old)
    assert result["applied"] and result["before"] > result["after"] == 0
    assert result["original"] == patch == old.patch()
    updated = Plan.model_validate(result["design"])
    assert updated.builder.parent == old.revision() and updated.edits.toc_pt == 7.3
    assert not repair_plan(root, updated)["applied"]
    assert "Chapter One" in chapter.read_text()


def test_frames_reflow_and_reset():
    v = frame()
    legacy = recipe()
    e, report = publishing.compose_edition(ROOT, v.patch())
    s = spreads(e, report)
    assert s["pages"]["3"]["story"] == dict(section="ebb", x=80, y=70, w=330, h=565, leading=17)
    assert s["pages"]["4"]["story"]["leading"] is None
    assert e.pages[3].x == pytest.approx(e.d.outer)
    _, prior = publishing.compose_edition(ROOT, legacy.patch())
    assert report["anchor_pages"] == prior["anchor_pages"]
    assert report["spread_fingerprints"]["2"] != prior["spread_fingerprints"]["2"]
    assert not set(Edits().model_dump()) & {
        "stories",
        "balance_stats",
        "paragraph_leading",
        "toc_pt",
    }
    v.edits.locks = prior["spread_fingerprints"]
    with pytest.raises(LayoutError, match="Approved spreads"):
        publishing.compose_edition(ROOT, v.patch())


@pytest.mark.parametrize(
    "params", [dict(x=20), dict(y=23), dict(w=100), dict(h=700), dict(leading=11)]
)
def test_frame_safety(params):
    with pytest.raises(LayoutError):
        publishing.compose_edition(ROOT, frame(**params).patch())


def test_nonexistent_targets_and_bad_spacing():
    for edits in [
        dict(balance_stats=[99]),
        dict(paragraph_leading={"unknown": 16}),
        dict(stories={"contents": dict(x=75, y=70, w=325, h=550)}),
    ]:
        v = recipe()
        v.edits = Edits(**edits)
        with pytest.raises(LayoutError):
            publishing.compose_edition(ROOT, v.patch())
    with pytest.raises(ValidationError):
        Edits(toc_pt=5.5)


def test_candidate_rejected_when_structure_changes():
    v = recipe()
    e, a, _ = evaluate(ROOT, v)
    for delta in [
        dict(references=990),
        dict(page_count=11),
        dict(tables={}),
        dict(anchor_pages={}),
        dict(sources={}),
    ]:
        with pytest.raises(LayoutError):
            safe(a, {**a, **delta}, e.typography, e.typography, v)


def test_print_geometry_and_page_minimum(tmp_path):
    folder = tmp_path / "proofs"
    publishing.build_family(
        ROOT, recipe(), folder, Binding(profiles=list(PROFILES), treatment="celestial")
    )
    specs = publishing.read(folder / "production/production.json")["printers"]
    for key, spec in specs.items():
        doc = PdfReader(folder / f"production/printers/{key}/interior.pdf")
        assert spec["checked_pages"] == len(doc.pages)
        bleed = PROFILES[key]["bleed_mm"] * mm
        for i, p in enumerate(doc.pages):
            assert not p.get("/Annots")
            assert p.trimbox.left - p.mediabox.left == pytest.approx(
                bleed if key == "bookvault" or i % 2 else 0, abs=0.01
            )
            assert p.mediabox.right - p.trimbox.right == pytest.approx(
                bleed if key == "bookvault" or not i % 2 else 0, abs=0.01
            )
        assert spec["status"] == "Proof only"
    assert not specs["kdp"]["geometry"]["allow_spine"]
    assert not specs["ingram"]["geometry"]["allow_spine"]
    assert any("24" in message for message in specs["kdp"]["issues"])
    assert publishing.verify_folder(folder)


def test_never_stretch_art_or_synthesize_missing_bleed(tmp_path):
    e, r = publishing.compose_edition(ROOT, recipe().patch())
    out = tmp_path / "family"
    publishing.build_family(ROOT, recipe(), out, Binding())
    with pytest.raises(LayoutError, match="Insufficient bleed"):
        sheet_pdf((out / "interior.pdf").read_bytes(), e.d.trim_mm, len(e.pages), PROFILES["kdp"])


def test_picture_crops_and_vector_proofs():
    e, r = publishing.compose_edition(ROOT, recipe().patch())
    art = Image.new("RGB", (1100, 700), "#e4bc62")
    art.paste("#23322a", (0, 20, 375, 590))
    picture = ImageReader(art)

    def proof(style, focus=0):
        b = Binding(treatment=style, focus_x=focus)
        return cover(e, "digital", b.dimensions("digital", e.d.trim_mm, len(e.pages)), b, picture)

    for key in ["arch", "atlas", "panorama", "poster", "rosette", "celestial"]:
        data, ppi = proof(key)
        page = PdfReader(BytesIO(data)).pages[0]
        assert page.extract_text().strip()
        if key in {"arch", "atlas"}:
            assert ppi >= 300
        if key in {"rosette", "celestial"}:
            assert ppi is None
    assert proof("arch")[0] != proof("arch", 1)[0]
    assert proof("atlas")[0] == proof("atlas", 1)[0]
    with pytest.raises(ValidationError):
        Binding(focus_x=2)


def test_draft_cover_and_story_history(tmp_path):
    spec = tmp_path / "test.json"
    publishing.write(
        spec,
        {"books": [dict(id="estuary", project=str(ROOT), brand="lamplight", template="hearth")]},
    )
    folder = tmp_path / "library"
    publishing.create(spec, folder)

    def request(operation, **data):
        book = publishing.state(folder)["books"][0]
        return publishing.live(
            folder,
            (folder / "revision.txt").read_text(),
            dict(
                action=operation,
                id="estuary",
                current=book["current"],
                checksum=book["checksum"],
                **data,
            ),
        )

    proposal = dict(
        design=publishing.compact(frame()),
        binding={"treatment": "rosette", "profiles": ["bookvault"]},
    )
    assert request("cover", **proposal)["preview"].startswith("data:image/webp;base64,")
    assert not request("repair", **proposal)["applied"]
    assert request("preview", page=3, **proposal)["spread"]["pages"]["3"]["story"]["w"] == 330
    assert request("save", **proposal)["current"] == "000002"
    assert request("restore", target="000001")["current"] == "000003"
    books = folder / "books/estuary"
    assert (books / "000002/production/printers/bookvault/interior.pdf").is_file()
    for file in ["interior.pdf", "production/front.pdf"]:
        old = (books / "000001" / file).read_bytes()
        assert old != (books / "000002" / file).read_bytes()
        assert old == (books / "000003" / file).read_bytes()
    assert publishing.verify_catalog(folder)["ok"]
