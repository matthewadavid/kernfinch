"""Faults a reader would see in a finished book: white boxes on tinted paper, captions and
sheet text that go missing, wrapped text in another size, and blank spines."""

import json
import re
import shutil
from pathlib import Path

import pypdfium2
import pytest
from PIL import Image, ImageDraw
from test_book_idml import parts

from kernfinch.compose import compose
from kernfinch.edition.brandbook import guide
from kernfinch.edition.brands import Selection, catalog
from kernfinch.edition.idml import export_book, story_text
from kernfinch.edition.printpdf import Raster, backing, compose_edition, produce
from kernfinch.edition.sheets import build, sample
from kernfinch.edition.templates import library, plan
from kernfinch.idml import export
from kernfinch.model import Document, LayoutError
from kernfinch.operations import starter
from kernfinch.output import proof

ROOT = Path(__file__).resolve().parents[1]
CAPTION = "**Salt gate.** Two gulls wait on the wall."
PROSE = "The ferry crossed at noon and the bell rang twice for the last of the boats. " * 10
CLAY = Selection(brand=catalog()["atelier"]).patch()


def book(tmp_path, layout, caption=CAPTION, attrs="", heading="", family="", cut=True):
    """The example book with a short chapter that holds one picture: a dark disc, cut out or
    on a plain field."""
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (root / "art").mkdir(exist_ok=True)
    image = Image.new("RGBA", (900, 1200), (0, 0, 0, 0) if cut else (70, 96, 110, 255))
    ImageDraw.Draw(image).ellipse((200, 300, 700, 900), fill=(40, 90, 80, 255))
    image.save(root / "art/gate.png")
    picture = f'::: art {{slot="gate" layout="{layout}" {attrs}}}\n{caption}\n:::\n'
    head = f"# The wall {{#wall {family}}}\n"
    rows = [head, PROSE, heading, picture, PROSE, "A quiet afternoon followed."]
    if layout in ("opener", "frontispiece", "portrait"):
        rows = [picture, head, PROSE]
    (root / "manuscript/wall.md").write_text("\n\n".join(r for r in rows if r) + "\n")
    meta = json.loads((root / "manuscript/book.json").read_text())
    meta["chapters"] = {**meta["chapters"], "wall": {"running": "The wall"}}
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    return root


def drawn(e):
    """The page that shows the picture, and the words on it in the order they are drawn."""
    (page,) = [p for p in e.pages if any(o[0] == "art" and o[3] == "gate" for o in p.box.ops)]
    lines = [" ".join(w for _, _, w in o[6]) for o in page.box.ops if o[0] == "line"]
    return page, " ".join(" ".join(lines).split())


# Tinted paper --------------------------------------------------------------------------------


@pytest.mark.parametrize("layout", ["cameo", "half", "inset", "vignette"])
def test_clear_areas_and_soft_edges_take_the_paper_colour(tmp_path, layout):
    root = book(tmp_path, layout, caption="")
    page, _ = drawn(compose_edition(root, CLAY)[0])
    produce(root, tmp_path / "out", design=CLAY)
    with pypdfium2.PdfDocument(tmp_path / "out/interior.pdf") as pdf:
        image = pdf[page.number - 1].render(scale=1).to_pil().convert("RGB")
    assert image.getpixel((4, 4)) == (251, 236, 225)
    pixels = image.tobytes()
    assert not any(pixels[i : i + 3] == b"\xff\xff\xff" for i in range(0, len(pixels), 3))
    # The disc itself still prints.
    assert sum(pixels[i] < 60 < pixels[i + 1] for i in range(0, len(pixels), 3)) > 900


@pytest.mark.parametrize(
    "design, ground", [(CLAY, (251, 236, 225)), ({}, (255, 255, 255))], ids=["tinted", "white"]
)
def test_the_paper_of_a_scanned_picture_becomes_the_paper_of_the_page(tmp_path, design, ground):
    """A drawing on cream paper, with that cream given in paper_white."""
    root = book(tmp_path, "half", caption="")
    scan = Image.new("RGB", (900, 1200), (245, 236, 219))
    ImageDraw.Draw(scan).ellipse((200, 300, 700, 900), fill=(40, 90, 80))
    scan.save(root / "art/gate.png")
    system = json.loads((root / "system.json").read_text())
    system.update(paper_white={"gate": "#F5ECDB"}, soft_edges=False)
    (root / "system.json").write_text(json.dumps(system))
    page, _ = drawn(compose_edition(root, design)[0])
    produce(root, tmp_path / "out", design=design)
    with pypdfium2.PdfDocument(tmp_path / "out/interior.pdf") as pdf:
        image = pdf[page.number - 1].render(scale=1).to_pil().convert("RGB")
    _, x, y, _, w, h, *_ = next(o for o in page.box.ops if o[0] == "art" and o[3] == "gate")
    beside = image.getpixel((round(x + 14), round(y + h / 2)))
    assert max(abs(a - b) for a, b in zip(beside, ground)) <= 1
    disc = image.getpixel((round(x + w / 2), round(y + h / 2)))
    assert disc[0] < 60 < disc[1]


def test_a_scanned_picture_stays_readable_on_dark_paper(tmp_path):
    root = book(tmp_path, "half", caption="")
    Image.new("RGB", (900, 1200), (245, 236, 219)).save(root / "art/gate.png")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, "paper_white": {"gate": "#F5ECDB"}}))
    source = compose_edition(root)[0].s
    colours = []
    for paper in ("#FFFFFF", "#FBECE1", "#101820"):
        with Image.open(Raster(source, tmp_path).get("gate", None, 60, 80, None, paper)) as im:
            colours.append(im.getpixel((9, 9)))
    expected = [(255, 255, 255), (251, 236, 225), (255, 255, 255)]
    assert all(abs(a - b) <= 1 for x, y in zip(colours, expected) for a, b in zip(x, y))


def test_a_picture_on_a_panel_takes_the_panel_colour(tmp_path):
    e, _ = compose_edition(book(tmp_path, "half", caption=""), CLAY)
    page, _ = drawn(e)
    index = next(i for i, o in enumerate(page.box.ops) if o[0] == "art" and o[3] == "gate")
    assert backing(e, page, index) == "#FBECE1"
    _, x, y, _, w, h, *_ = page.box.ops[index]
    page.box.ops.insert(index, ("rect", x, y, w / 2, h, "#112233"))
    assert backing(e, page, index + 1) == "#FBECE1"  # Behind half of the picture only.
    page.box.ops.insert(index, ("rect", x - 5, y - 5, w + 10, h + 10, "#445566"))
    assert backing(e, page, index + 2) == "#445566"


def test_white_paper_still_shows_white_around_a_cut_out(tmp_path):
    root = book(tmp_path, "half", caption="")
    page, _ = drawn(compose_edition(root)[0])
    produce(root, tmp_path / "out")
    with pypdfium2.PdfDocument(tmp_path / "out/interior.pdf") as pdf:
        image = pdf[page.number - 1].render(scale=1).to_pil().convert("RGB")
    _, x, y, _, w, h, *_ = next(o for o in page.box.ops if o[0] == "art")
    assert image.getpixel((round(x + 14), round(y + h / 2))) == (255, 255, 255)


# Captions ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "layout,attrs,design",
    [
        ("cameo", 'wrap="oval" side="right"', {}),
        ("cameo", 'wrap="contour" side="left" name="The wall in winter"', {}),
        ("cameo", 'wrap="box" side="left"', {}),
        ("cameo", "", {"contour_wrap": False}),
        ("vignette", "", {}),
        ("portrait", "", {}),
        ("opener", "", {}),
        ("frontispiece", 'side="right"', {}),
        ("opener", "", {"art_direction": "source"}),
        ("inset", 'kit="map"', {}),
    ],
)
def test_every_layout_prints_its_caption(tmp_path, layout, attrs, design):
    root = book(tmp_path, layout, attrs=attrs, cut=layout in ("cameo", "vignette"))
    e, report = compose_edition(root, design)
    page, words = drawn(e)
    assert not report["issues"]
    assert "gulls wait on the wall." in words and words.casefold().count("salt gate.") == 1
    assert page.number in report["captions"].values()
    # Nothing of the caption leaves the page or its margins.
    for op in page.box.ops:
        if op[0] == "line":
            assert op[1] > 18 and op[1] + op[7] < e.W - 18 and op[2] < e.H - 18
    _, trees = parts(export_book(root, design=design)[0])
    stories = [story_text(t) for n, t in trees.items() if n.startswith("Stories/")]
    assert sum("gulls wait on the wall." in " ".join(s.split()) for s in stories) == 1


def test_text_runs_around_a_wrapped_picture_and_its_caption(tmp_path):
    root = book(tmp_path, "cameo", attrs='wrap="box" side="left"')
    plain = book(tmp_path / "plain", "cameo", caption="", attrs='wrap="box" side="left"')
    (wrap,), (before,) = (compose_edition(r)[0].wraps for r in (root, plain))
    beside = [sum(b[0] > 90 for b in w["bands"]) for w in (wrap, before)]
    assert beside[0] >= beside[1] + 2  # Two lines of caption, and the space above it.
    page, _ = drawn(compose_edition(root)[0])
    lines = [(o[1], o[2], o[1] + o[7]) for o in page.box.ops if o[0] == "line"]
    caption = [r for r in lines if r[2] - page.x < 100]
    assert len(caption) >= 2
    for left, y, right in caption:
        assert not [a for a in lines if a[0] < right and a[2] > left and 0 < abs(a[1] - y) < 5]


def test_a_missing_caption_is_reported_for_any_layout(tmp_path):
    from kernfinch.edition.printpdf import inspect

    e, _ = compose_edition(book(tmp_path, "vignette"))
    page, _ = drawn(e)
    page.box.ops = [o for o in page.box.ops if o[0] != "line"]
    assert [i["code"] for i in inspect(e)["issues"]] == ["caption"]


def test_a_title_alone_on_an_opener_names_it_in_the_illustration_list(tmp_path):
    root = book(tmp_path, "opener", caption="**Salt gate.**", cut=False)
    assert "gate." in drawn(compose_edition(root)[0])[1].casefold()  # No list: it prints.
    with (root / "manuscript/wall.md").open("a") as f:
        f.write('\n# Pictures {#pictures family="back"}\n\n::: illustrations\n:::\n')
    e, report = compose_edition(root)
    assert drawn(e)[1] == "" and not report["issues"]
    listing = next(p for p in e.pages if p.number == e.anchors["pictures"])
    assert "Salt gate" in " ".join(
        " ".join(w for _, _, w in o[6]) for o in listing.box.ops if o[0] == "line"
    )


# Text beside a picture -----------------------------------------------------------------------


@pytest.mark.parametrize("family", ["", 'family="literary"'])
@pytest.mark.parametrize("contour", [True, False])
def test_text_beside_a_picture_matches_the_chapter(tmp_path, family, contour):
    root = book(tmp_path, "cameo", caption="", family=family)
    design = {"contour_wrap": contour, "expansion": 0, "copyfit_limit": 0}
    e, _ = compose_edition(root, design)
    page, _ = drawn(e)
    art = next(o for o in page.box.ops if o[0] == "art" and o[3] == "gate")
    rows = [o for o in page.box.ops if o[0] == "line" and o[7] > 150]
    beside = {round(o[3], 2) for o in rows if art[2] < o[2] < art[2] + art[5]}
    others = {round(o[3], 2) for o in rows if o[2] < art[2] - 20}
    # A chapter can be set a little smaller to end well: all of its text or none.
    assert beside == others == {round((11 if family else 10.5) * e.used_scale["wall"], 2)}


@pytest.mark.parametrize("contour", [True, False])
def test_a_name_that_matches_its_heading_prints_once(tmp_path, contour):
    root = book(
        tmp_path, "cameo", caption="", attrs='name="Anselm Rook"', heading="### Anselm Rook"
    )
    page, words = drawn(compose_edition(root, {"contour_wrap": contour})[0])
    assert words.count("Anselm Rook") == 1


# Sheets --------------------------------------------------------------------------------------


def test_a_sheet_refuses_text_it_would_not_print():
    refused = 0
    for key, template in library().items():
        if template.parts:
            continue
        values = sample(template)
        build(plan(key), values)
        for field in {"body", "callout", "flap_copy"} - set(template.requires):
            build(plan(key), {**values, field: "  "})
            with pytest.raises(LayoutError) as stop:
                build(plan(key), {**values, field: "Words with no place"})
            detail = stop.value.detail
            assert detail["code"] == "slot" and detail["field"] == field
            assert key not in detail["layouts"]
            assert all(field in library()[k].requires for k in detail["layouts"])
            refused += 1
    assert refused > 12


def spine(key="wrap", **values):
    result, report = build(plan(key), {**sample(library()[key]), **values})
    items = {i.id: i for i in result.doc.pages[0].items}
    return result, report, items.get("spine")


@pytest.mark.parametrize("key", ["wrap", "jacket"])
def test_the_spine_carries_the_title(key):
    result, report, item = spine(key)
    (line,) = result.lines[1, "spine"]
    assert str(line.run.text) == "The Quiet Estuary" and not report["warnings"]
    left, right = report["folds_pt"][-2:] if key == "wrap" else report["folds_pt"][1:3]
    x0, y0, x1, y1 = line.ink
    assert left + 4 < x0 < x1 < right - 4 and y1 - y0 > 100
    assert abs((x0 + x1) / 2 - (left + right) / 2) < 3  # In the middle of the spine.
    data, _ = proof(result)
    with pypdfium2.PdfDocument(data) as pdf:
        bleed = result.doc.bleed
        text = pdf[0].get_textpage().get_text_bounded(left + bleed, 0, right + bleed, 2000)
    assert "".join(text.split()) == "TheQuietEstuary"
    # The same place in the InDesign file: an upright frame turned a quarter.
    _, trees = parts(export(result.doc)[0])
    (frame,) = [
        f
        for n, t in trees.items()
        if n.startswith("Spreads/")
        for f in t.iter("TextFrame")
        if f.get("ItemTransform").startswith("0 1 -1 0 ")
    ]
    tx, ty = (float(v) for v in frame.get("ItemTransform").split()[4:])
    assert tx == pytest.approx(item.x + item.w, abs=0.01)
    assert ty == pytest.approx(item.y - result.doc.height / 2, abs=0.01)
    points = [tuple(map(float, p.get("Anchor").split())) for p in frame.iter("PathPointType")]
    assert max(p[0] for p in points) == pytest.approx(item.h, abs=0.01)
    assert max(p[1] for p in points) == pytest.approx(item.w, abs=0.01)


def test_a_spine_without_room_stays_blank_and_says_so():
    _, report, item = spine(spine_mm=6)
    assert item is None and [w["code"] for w in report["warnings"]] == ["blank_spine"]
    result, report, item = spine(spine_mm=6.35)
    assert item and not report["warnings"]
    short = result.doc.styles["spine"].size
    long = "A long account of the harbour, the ferry and the bell on the old wall"
    assert spine(title=long)[0].doc.styles["spine"].size <= 18 and short < 10
    _, report, item = spine(title=" ".join(["HARBOUR MEN AND WOMEN"] * 7)[:158], height_mm=178)
    assert item is None and "too long" in report["warnings"][0]["message"]


def test_a_turned_label_is_checked_against_its_own_box():
    data = starter()
    style = next(iter(data["styles"]))
    size = data["styles"][style]["size"]
    label = dict(kind="label", id="side", style=style, text="Tide tables", turn="clockwise")

    def check(**box):
        page = {**data["pages"][0], "parent": None, "items": [{**label, **box}]}
        return compose(Document.model_validate({**data, "pages": [page], "stories": {}}))

    box = dict(x=4, y=60, w=data["styles"][style]["leading"] + 2, h=size * 12)
    (line,) = check(**box).report(detail=True)["pages"][0]["items"][0]["content"]
    assert check(**box).ok and line["turn"] == "clockwise" and line["ink"][3] - line["ink"][1] > 40
    for wrong, code in (({"h": size * 2}, "line_width"), ({"w": size / 2}, "label_height")):
        assert code in {i["code"] for i in check(**{**box, **wrong}).issues}
    # Documents without a turned label keep their revision.
    assert "turn" not in json.dumps(Document.model_validate(starter()).model_dump())


# Brand guide ---------------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["imprint", "imagery", "decoration"])
def test_the_brand_guide_stops_on_a_letter_it_cannot_print(field):
    brand = catalog()["ravenwood"]
    with pytest.raises(LayoutError) as stop:
        guide(brand.model_copy(update={field: "Tide 潮 Press"}))
    assert stop.value.detail["code"] == "glyph" and stop.value.detail["letter"] == "潮"


def test_the_brand_guide_sets_a_name_in_a_font_that_has_its_letters():
    from kernfinch.edition.brandbook import lacking

    data = guide(catalog()["ravenwood"].model_copy(update={"imprint": "Łódź Şirket Дом"}))
    assert not lacking("Łódź Şirket Дом", "KFBody") and lacking("Дом", "KFHead")
    with pypdfium2.PdfDocument(data) as pdf:
        assert re.search("Łódź Şirket Дом", pdf[0].get_textpage().get_text_bounded())
    assert all(guide(b) for b in catalog().values())
