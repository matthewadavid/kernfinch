"""The second version of the layouts: 31 interiors with parts of their own, covers with a drawing
from the title, and designs of the first version that stay as they were."""

import io
import json
import shutil
import zipfile
from itertools import cycle
from pathlib import Path
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError

from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft, ignored
from kernfinch.edition.drawings import FORMS, ORNAMENTS, SUBJECTS, choose, draw
from kernfinch.edition.idml import export_book
from kernfinch.edition.library import data
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.production import MOTIFS, Binding, cover
from kernfinch.edition.sheetlooks import COVERS, POSTERS
from kernfinch.edition.sheetlooks import cover as arrangement
from kernfinch.edition.sheets import Sheet, build, sample
from kernfinch.edition.styles import contrast
from kernfinch.edition.templates import Plan, find, library, part_choices, plan
from kernfinch.edition.workbench import sheet_frames
from kernfinch.model import LayoutError, digest

BOOK = Path(__file__).resolve().parents[1] / "examples/edition"
LOOKS = ("headings", "boxes", "tables", "stats", "page")
BRANDS = catalog()
INSIDE = [k for k, t in library().items() if t.parts]

FOES = """# The wall {#marks}

The keeper counts the tide by the bell and writes the hour beside each boat that comes in late.

## What waits below

:::read-aloud
Salt runs down the steps. Something under the water knocks three times and stops.
:::

Table: What the tide brings
| d6 | Find |
| --- | --- |
| 1–2 | A lamp that still burns under water |
| 3–4 | Rope, tied in a knot that nobody knows |
| 5–6 | A bell without a tongue |

:::statblock {page="flow"}
name: The Undertow Keeper
type: Large elemental, neutral
Armor Class: 14 (natural armor)
Hit Points: 95 (10d10 + 40)
Speed: 20 ft., swim 60 ft.
abilities: 18 (+4) 11 (+0) 18 (+4) 8 (−1) 14 (+2) 10 (+0)
Senses: darkvision 60 ft., passive Perception 12
"""


def manuscript(tmp_path, traits):
    """The example book with a box, a table and a stat block of a chosen length."""
    root = shutil.copytree(BOOK, tmp_path / "book")
    rows = [
        f"***Hold {n}.*** The keeper drags a boat below the pier and holds it there until the "
        "bell rings or until somebody aboard gives up a name that they have never said aloud."
        for n in range(1, traits + 1)
    ]
    text = FOES + "\n\n".join(rows) + "\n:::\n\nThe water is quiet again after that.\n"
    (root / "manuscript/02_marks.md").write_text(text, encoding="utf-8")
    return root


def drawn(e):
    """What stands on the pages, apart from the words."""
    return digest([[o for o in p.box.ops if o[0] != "line"] for p in e.pages])


def sheet(key="front-cover", brand="lamplight", version=2, **values):
    recipe = plan(f"{key}@{version}", BRANDS[brand])
    built, report = build(recipe, {**sample(recipe.template), **values}, BOOK)
    return built, report


def test_every_layout_has_its_own_look():
    looks = {k: find(k).parts.model_dump() for k in INSIDE}
    assert len(looks) == 31
    chosen = [tuple(p[name] for name in LOOKS) for p in looks.values()]
    assert len(set(chosen)) >= 28 and all(None not in c for c in chosen)
    # Every form that a part can have is used in the library.
    for name, rules in part_choices().items():
        if "enum" in rules and name != "alignment":
            assert {p[name] for p in looks.values()} == set(rules["enum"]), name


def test_the_first_version_is_kept_for_saved_designs():
    for key, first in library(version=1).items():
        assert (find(f"{key}@1").version, find(key).version) == (first.version, 2) == (1, 2)
        saved = json.dumps(plan(f"{key}@1").patch())
        assert '"version": 1' in saved and '"boxes"' not in saved and '"scale"' not in saved
        assert Plan.model_validate(json.loads(saved)).template == first
    with pytest.raises(LayoutError, match="versions 1 and 2"):
        find("hearth@3")


@pytest.mark.parametrize("name", LOOKS)
def test_each_form_of_a_part_looks_different(tmp_path, name):
    root = manuscript(tmp_path, 20)
    seen = {}
    for form in part_choices()[name]["enum"]:
        e, r = compose_edition(root, plan("rules", BRANDS["ravenwood"], parts={name: form}).patch())
        assert not r["issues"], form
        seen[form] = drawn(e) if name != "headings" else digest([p.box.ops for p in e.pages])
    assert len(set(seen.values())) == len(seen)


@pytest.mark.parametrize("form", part_choices()["stats"]["enum"])
def test_a_long_stat_block_goes_on_overleaf_in_each_form(tmp_path, form):
    root = manuscript(tmp_path, 34)
    e, r = compose_edition(root, plan("hearth", BRANDS["goldleaf"], parts={"stats": form}).patch())
    assert not r["issues"]
    text = [
        " ".join(word[2] for o in p.box.ops if o[0] == "line" for word in o[6]) for p in e.pages
    ]
    pages = [n for n, words in enumerate(text) if "Hold" in words]
    assert len(pages) >= 2 and pages == list(range(pages[0], pages[-1] + 1))
    joined = " ".join(text)
    assert all(joined.count(f"Hold {n}. The") == 1 for n in range(1, 35))


@pytest.mark.parametrize(
    "brief,part,form",
    [
        ("A novel with framed boxes", "boxes", "frame"),
        ("An adventure with banded tables", "tables", "bands"),
        ("An adventure with card stat blocks", "stats", "card"),
        ("A novel with framed pages", "page", "frame"),
        ("A novel with a field opening", "opener", "field"),
    ],
)
def test_a_brief_can_name_a_form(brief, part, form):
    assert getattr(draft(BOOK, brief).template.parts, part) == form
    assert ignored(brief) == []


def test_a_title_decides_the_drawing():
    assert choose("The Lantern Keeper") == choose("THE  LANTERN\nKEEPER") == "lantern"
    assert choose("The Ship and the Tower") == "ship"
    assert choose("The Tower and the Ship") == "tower"
    # "Die" is an article in German, and "keep" is seldom a castle.
    for other in ("Die Vermessung der Stille", "Keep Her Awake Until Dawn"):
        assert choose(other) in ORNAMENTS
    assert set(FORMS) == {*SUBJECTS, *ORNAMENTS} and len(FORMS) == 32


@pytest.mark.parametrize("name", FORMS)
def test_a_drawing_stays_in_its_panel(name):
    seen = set()
    for shape in ("rect", "round", "arch"):
        for light in (True, False):
            panel = (40, 60, 220, 310)
            shapes = draw(name, "The same title", panel, light, shape, "back")
            assert shapes == draw(name, "The same title", panel, light, shape, "back")
            assert 5 < len(shapes) < 700
            for s in shapes:
                assert s["x"] >= 39.99 and s["x"] + s["w"] <= 260.01
                assert s["y"] >= 59.99 and s["y"] + s["h"] <= 370.01
                assert 3 <= len(s["points"]) <= 200
            seen.add(digest(shapes))
    assert len(seen) >= 3


def test_imprints_keep_one_arrangement_for_a_series():
    plain = Sheet(title="One", credit="A")
    found = {name: arrangement(plain, brand) for name, brand in BRANDS.items()}
    assert set(found.values()) == {"framed", "full", "medallion", "band", "label", "arch"}
    assert (found["lamplight"], found["undertow"]) == ("arch", "full")
    assert found["atelier"] == "full"  # By its name.
    assert arrangement(Sheet(title="Two", credit="B"), BRANDS["starfall"]) == "band"
    assert (
        arrangement(Sheet(title="Two", credit="B", arrangement="arch"), BRANDS["starfall"])
        == "arch"
    )


@pytest.mark.parametrize("brand", BRANDS)
@pytest.mark.parametrize("title", ["Tide", "The Extraordinary Account of the Woman Who Walked"])
def test_words_on_a_cover_can_be_read(brand, title):
    """No drawing stands behind words, and all words stand out from what is behind them."""
    names = cycle(FORMS[list(BRANDS).index(brand) :: 5])
    others = [k for k, t in library().items() if not t.parts and k != "front-cover"]
    for key, look in [("front-cover", c) for c in COVERS] + [(k, "auto") for k in others]:
        chosen = dict(arrangement=look) if key == "front-cover" else {}
        made, report = sheet(key, brand, title=title, drawing=next(names), **chosen)
        assert not made.issues and not report["warnings"]
        doc = made.doc
        items = doc.pages[0].items
        for frame in (i for i in items if i.kind == "frame"):
            style = doc.styles[frame.story]
            for x0, y0, x1, y1 in (line.ink for line in made.lines[1, frame.id]):
                back, behind = None, set()
                for s in items:
                    if s.kind == "image" or not getattr(s, "fill", None):
                        continue
                    points = [(s.x + u * s.w, s.y + v * s.h) for u, v in s.points or ()]
                    corners = {(round(u), round(v)) for u, v in points}
                    whole = s.x <= x0 and s.y <= y0 and s.x + s.w >= x1 and s.y + s.h >= y1
                    if whole and (s.kind == "rect" or len(corners) == 4 and len(points) == 4):
                        back, behind = doc.colors[s.fill], set()
                    elif any(x0 <= u <= x1 and y0 <= v <= y1 for u, v in points):
                        behind.add(s.fill)
                need = 3 if style.size >= 18 else 4.5
                assert back and contrast(doc.colors[style.color], back) >= need, (key, look)
                assert not behind, (key, look, frame.story)


def test_a_long_title_fits_every_arrangement():
    title = "An Entirely Reliable History of the Lighthouse Keepers of Saint Brannoc and Their Many Regrettable Quarrels"
    for look in COVERS:
        made, _ = sheet(title=title, arrangement=look)
        frame = next(i for i in made.doc.pages[0].items if i.id == "area-title")
        lines = made.lines[1, "area-title"]
        assert len(lines) >= 3 and lines[-1].ink[3] <= frame.y + frame.h + 1


def test_a_picture_at_the_edge_runs_into_the_bleed():
    made, _ = sheet(brand="undertow")
    page = made.doc.pages[0]
    bleed = made.doc.bleed
    assert bleed > 0
    left = min(i.x for i in page.items)
    right = max(i.x + i.w for i in page.items)
    assert left <= -bleed + 0.01 and right >= made.doc.width + bleed - 0.01


@pytest.mark.parametrize(
    "key,values,message",
    [
        ("front-cover@1", dict(drawing="ship"), "drawing"),
        ("front-cover@1", dict(arrangement="arch"), "arrangement"),
        ("player", dict(arrangement="arch"), "arrangement"),
        ("front-cover", dict(drawing="ship", art="art/quay.png", alt="Quay"), "drawing"),
    ],
)
def test_choices_without_an_effect_are_refused(key, values, message):
    recipe = plan(key)
    with pytest.raises(LayoutError, match=message):
        build(recipe, {**sample(recipe.template), **values}, BOOK)


def test_unknown_drawings_are_refused():
    with pytest.raises(ValidationError):
        Sheet(title="T", credit="A", drawing="dragon")


def test_the_editor_can_tell_a_moved_frame_from_one_that_follows():
    recipe = plan("front-cover", BRANDS["lamplight"])
    values = sample(recipe.template)
    fresh = sheet_frames(recipe, values, BOOK)
    assert fresh["auto"] == fresh["frames"]
    moved = json.loads(json.dumps(fresh["frames"]["area-credit"]))
    moved["y"] -= 6
    own = recipe.model_dump()
    own["builder"] = dict(name="Moved", frames={"area-credit": moved})
    later = sheet_frames(Plan.model_validate(own), values, BOOK)
    assert later["frames"]["area-credit"]["y"] == moved["y"]
    assert later["auto"] == fresh["auto"]
    assert later["frames"]["area-title"] == later["auto"]["area-title"]


def test_the_library_offers_the_drawings():
    info = data()
    assert info["choices"]["drawing"]["enum"] == ["auto", *FORMS]
    assert info["choices"]["arrangement"]["enum"] == ["auto", *COVERS, *POSTERS]
    row = next(i for i in info["items"] if i["template"]["key"] == "front-cover")
    assert row["sample"]["drawing"] == row["sample"]["arrangement"] == "auto"


def test_publishing_covers_take_a_drawing_without_changing_old_settings():
    assert list(Binding().model_dump()) == list(Binding.model_fields)
    assert Binding().motif == "plate" and MOTIFS[:4] == ("plate", "orbit", "type", "drawing")
    e, _ = compose_edition(BOOK, plan("hearth", BRANDS["ravenwood"]).patch())
    made = {}
    for motif in ("orbit", "drawing", "tide", "skull"):
        b = Binding(motif=motif)
        size = b.dimensions("collector", e.d.trim_mm, len(e.pages))
        made[motif] = cover(e, "collector", size, b, None)[0]
    # The Quiet Estuary is a title about water.
    assert made["drawing"] == made["tide"]
    assert len(set(made.values())) == 3


def test_page_color_in_indesign_is_under_the_page_number(tmp_path):
    root = manuscript(tmp_path, 2)
    raw, _ = export_book(root, plan("hearth", BRANDS["lamplight"]).patch())
    z = zipfile.ZipFile(io.BytesIO(raw))
    parents = [ElementTree.fromstring(z.read(n)) for n in z.namelist() if "MasterSpread_" in n]
    names = {}
    for tree in parents:
        spread = next(tree.iter("MasterSpread"))
        names[spread.get("Self")] = [child.tag for child in spread if child.get("Self")]
    assert set(names) == {"mA", "mB"}
    # The colors of the two pages come first, so that the numbers stand on them.
    text = names["mA"]
    assert text.index("Rectangle") < text.index("TextFrame")
    assert "TextFrame" not in names["mB"] and "Rectangle" in names["mB"]
    pages = [ElementTree.fromstring(z.read(n)) for n in z.namelist() if n.startswith("Spreads/")]
    used = {p.get("AppliedMaster") for tree in pages for p in tree.iter("Page")}
    assert used <= {"mA", "mB"} and "mA" in used


def test_public_layout_schemas():
    schemas = BOOK.parents[1] / "schemas"
    for name, kind in dict(binding=Binding, sheet=Sheet, template=Plan).items():
        saved = json.loads((schemas / f"{name}.json").read_text(encoding="utf-8"))
        assert saved == kind.model_json_schema(), name


def test_a_table_with_a_style_of_its_own_keeps_it(tmp_path):
    root = manuscript(tmp_path, 1)
    page = root / "manuscript/02_marks.md"
    text = page.read_text(encoding="utf-8")
    title = "Table: What the tide brings"
    page.write_text(text.replace(title, title + ' {style="plain"}'), encoding="utf-8")
    system = json.loads((root / "system.json").read_text(encoding="utf-8"))
    system["table_styles"] = {"plain": {"header": "caps", "rule_weight": 0.5}}
    (root / "system.json").write_text(json.dumps(system), encoding="utf-8")
    seen = set()
    for form in part_choices()["tables"]["enum"]:
        e, _ = compose_edition(
            root, plan("rules", BRANDS["ravenwood"], parts={"tables": form}).patch()
        )
        seen.add(drawn(e))
    assert len(seen) == 1
