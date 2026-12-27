"""Portable styles, pagination constraints and independent word reconciliation."""

import json
import shutil
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from kernfinch.book import Book, compile_book
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Source, read_blocks
from kernfinch.edition.spreads import optimize
from kernfinch.edition.studio import gallery
from kernfinch.edition.styles import Style, compare_checks, library, load_style, resolve, restyle
from kernfinch.edition.subjects import guide
from kernfinch.edition.words import Word, align, compare_words
from kernfinch.flow import flow
from kernfinch.model import Document, LayoutError

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize("preset", list(library()))
def test_presets(tmp_path, preset):
    style = resolve(preset)
    path = tmp_path / "custom.json"
    path.write_text(style.model_dump_json())
    assert load_style(str(path)) == style
    e, r = compose_edition(EX / "edition", {"style": preset})
    e2, r2 = compose_edition(EX / "edition", {"style": style.model_dump()})
    assert r2["revision"] == r["revision"] and r["style_check"]["consistent"]
    assert e.d.ink == style.ink and e.d.direction == style.layout and e2.d.title == style.title
    assert ("display" in e.t.faces) == (style.display() != "body")
    assert e.d.inner == e.s.unstyled.inner + style.measure


@pytest.mark.parametrize(
    "opts",
    [
        {"ink": "#FDFDFD"},
        {"tabs": ["white"]},
        {"body_font": "../../private.ttf"},
        {"display_font": "ftp://bad"},
        {"scale": 1.5},
        {"format": "other"},
    ],
)
def test_reject_invalid_styles(opts):
    with pytest.raises(ValidationError):
        Style(name="Paper", **opts)


def test_mixing(tmp_path):
    root = shutil.copytree(EX / "edition", tmp_path / "sample")
    file = root / "system.json"
    s = json.loads(file.read_text())
    file.write_text(json.dumps({**s, "style": "grove"}))
    e, b = compose_edition(root)
    updated, r = compose_edition(root, {"style": "grove", "base_revision": b["revision"]})
    assert updated.d == e.d
    assert compare_checks(r, b)["ok"]
    _, custom = compose_edition(root, {"ink": "#102030"})
    assert compare_checks(custom, b)["issues"] == ["overrides"]
    mismatch = deepcopy(r)
    mismatch["style_check"]["faces"]["r"]["sha256"] = "mismatch"
    assert compare_checks(r, mismatch)["issues"] == ["fonts"]
    file.write_text(json.dumps({**s, "style": {}}))
    with pytest.raises(LayoutError, match="system.json: name is missing"):
        Source(root)


def test_style_with_manuscripts():
    s = resolve("copper")
    b = Book.model_validate_json((EX / "chapters.json").read_text())
    doc = compile_book(b, style=s)
    assert doc.styles["chapter"].font == "displayItalic"
    f = flow("Rain on the water.\nSun over the hill.", "Harbour", style=s)
    assert f.styles["title"].font == "displayItalic" and f.colors["ink"] == s.ink
    fixed = Document.model_validate_json((EX / "starter.json").read_text())
    copy = restyle(fixed, resolve("soundings"))
    assert fixed.styles["title"].font == "display" and copy.styles["title"].font == "mono"
    with pytest.raises(LayoutError):
        restyle(doc, s)
    with pytest.raises(LayoutError):
        restyle(fixed, s, {"unknown": "accent"})


def test_gallery(tmp_path):
    out = tmp_path / "gallery"
    result = gallery(EX / "edition", out, [1, 2])
    assert len(result["styles"]) == 6 and len(list(out.glob("source-*.webp"))) == 12
    assert "/*DATA*/" not in (out / "index.html").read_text()
    assert len((out / "revision.txt").read_text()) == 64
    with pytest.raises(LayoutError):
        gallery(EX / "edition", out, [1])
    with pytest.raises(LayoutError):
        gallery(EX / "edition", tmp_path / "bad", [1000])


@pytest.mark.parametrize(
    "layout,edge,k,rect,visible",
    [
        ("spread", "hard", "gutter", [0.47, 0.4, 0.06, 0.1], (0.6, 1)),
        ("plate", "bottom", "feather", [0.35, 0.65, 0.2, 0.13], (1, 0.6)),
    ],
)
def test_subject_guard(layout, edge, k, rect, visible):
    def frame(fixed):
        return guide(rect, visible, (0.5, 0.5), fixed, layout, edge, 20, 8, 100, 100)

    pan, record = frame(False)
    assert pan != (0.5, 0.5)
    assert record["before"][k] > record["after"][k] == 0
    assert record["after"]["clipped"] == 0
    assert frame(True)[0] == (0.5, 0.5)


@pytest.mark.parametrize("lock", ["none", "art", "tables", "other", "location", "explicit"])
def test_spread_safety(lock):
    intro, quote = (
        NS(src="a", kind="body", text="Harbour."),
        NS(src="b", kind="quote", text="Bell."),
    )
    e = NS(
        d=NS(facing=True, top=0, keep_breaks=["a"] if lock == "explicit" else []),
        limit=100,
        s=NS(chapters=[("", {}, [intro, quote])]),
        typography=[],
        turn_before=set(),
        events=[],
    )

    def run(prior):
        changed = "a" in e.turn_before
        e.anchors = {"section": 3 if changed and lock == "location" else 2}
        e.tables = {"t": {"placements": [3 if changed and lock == "tables" else 2]}}
        page = dict(y=50, kind="continuation", paired=[])
        e.pages = [NS(number=i + 1, box=NS(ops=[]), **page) for i in range(3)]
        if changed and lock == "art":
            e.pages[2].box.ops.append(("art", 0, 0, "bird"))
        e.sources = {
            "a": [3 if changed else 2],
            "b": [3],
            "c": [2 if changed and lock == "other" else 1],
        }

    e.pass_once = run
    run({})
    optimize(e)
    assert e.spreads["selected"] == (["a"] if lock == "none" else [])
    assert e.sources["a"] == ([3] if lock == "none" else [2])
    assert e.anchors["section"] == 2 and e.tables["t"]["placements"] == [2]


def test_panels(tmp_path):
    src = shutil.copytree(EX / "edition", tmp_path / "project")
    (src / "art").mkdir(exist_ok=True)
    Image.new("RGB", (480, 320), "blue").save(src / "art" / "sea.png")
    with (src / "manuscript/02_marks.md").open("a") as f:
        f.write(
            '\n::: scene\n:::\n\nAgain.\n\n::: panels {title="Harbour"}\nsea | Waves.\nsea | Foam.\n:::\n'
        )
    produce(src, tmp_path / "book", design={"style": "night"})
    pdf = PdfReader(tmp_path / "book/interior.pdf")
    assert any("Waves." in p.extract_text() and "Foam." in p.extract_text() for p in pdf.pages)
    with pytest.raises(LayoutError):
        read_blocks("::: scene\nLost text\n:::", "chapter")


def test_word_alignment():
    def tokens(text):
        return [Word(w, 1, []) for w in text.split()]

    before = tokens("one two three FIRST red blue gray old")
    after = tokens("one two three second red blue gray next")
    after[2].page = 2
    rows = list(align(before, after))
    assert ("moved", 2, 2) in rows and ("changed", 3, 3) in rows
    assert ("removed", 7, None) in rows and ("added", None, 7) in rows
    assert sorted(i for _, i, _ in rows if i is not None) == list(range(len(before)))
    assert sorted(i for _, _, i in rows if i is not None) == list(range(len(after)))


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="Poppler required")
def test_audit(tmp_path):
    a = tmp_path / "a.pdf"
    c = Canvas(str(a))
    c.drawString(100, 600, "Blue rain in May")
    c.showPage()
    c.save()
    out = tmp_path / "check"
    result = compare_words(a, a, out)
    assert result["counts"] == {"same": 4}
    assert (out / "index.html").exists()
    with pytest.raises(LayoutError):
        compare_words(a, a, out)
    produce(EX / "edition", tmp_path / "b")
    proof = tmp_path / "b/interior.pdf"
    report = tmp_path / "b/report.json"
    checks = compare_words(proof, proof, tmp_path / "audit", EX / "edition", report)
    assert checks["trace"]["found"] > 0 and not checks["trace"]["unresolved"]
    with pytest.raises(LayoutError):
        compare_words(proof, a, tmp_path / "stale", EX / "edition", report)


def test_cell_order():
    from kernfinch.edition.words import table_words

    block = NS(src="b:1", body=[["One", "Two"], ["Three", "Four"]])
    table = dict(
        widths=[50, 50], regions=[dict(page=1, x=0, y=0, first=1, last=1, heights=[20, 20])]
    )
    words = [
        Word(name, 1, [x, y, x + 8, y + 8])
        for name, x, y in [("One", 10, 4), ("Three", 10, 28), ("Two", 60, 4), ("Four", 60, 28)]
    ]

    def cells():
        return list(table_words(block, table, {1: range(4)}, words, {}, 0))

    assert [c["word_ids"] for c in cells()] == [[1], [3], [2], [4]]
    assert all(c["status"] == "found" for c in cells())
    words[1].text = "wrong"
    assert cells()[2]["status"] == "unresolved"
