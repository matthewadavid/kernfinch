"""Whole books as IDML packages: stories, styles, tables, pictures and page numbers."""

import io
import json
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest
from PIL import Image

from kernfinch.cli import main
from kernfinch.edition.idml import LANGUAGES, BookWriter, Letters, export_book, offset
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.type import Origin
from kernfinch.idml import story_text
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
LONG = "The coach driver would not take me to the house, and he was perfectly pleasant about it. "


def parts(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    trees = {n: ElementTree.fromstring(z.read(n)) for n in z.namelist() if n.endswith(".xml")}
    return z, trees


def copy(tmp_path, chapters=None, **design):
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    if chapters:
        for name, text in chapters.items():
            (book / f"manuscript/{name}").write_text(text)
    if design:
        system = json.loads((book / "system.json").read_text())
        system.update(design)
        (book / "system.json").write_text(json.dumps(system))
    return book


def first_chapter(book):
    return next(
        p for p in sorted((book / "manuscript").glob("*.md")) if "last of the tide" in p.read_text()
    )


def frames(trees):
    out = {}
    for name, tree in trees.items():
        if name.startswith("Spreads/"):
            for frame in tree.iter("TextFrame"):
                out[frame.get("Self")] = frame
    return out


def test_the_sample_book_becomes_stories_styles_and_a_table(tmp_path):
    data, manifest = export_book(copy(tmp_path), installed=frozenset())
    z, trees = parts(data)
    assert z.namelist()[0] == "mimetype"
    assert manifest["pages"] == 4 and manifest["checks"]["text_readback"] == "ok"
    texts = [story_text(t) for n, t in trees.items() if n.startswith("Stories/")]
    # The body is the manuscript's paragraphs, with no line breaks or line-end hyphens.
    body = next(t for t in texts if t.startswith("At low water"))
    assert body.count("\n") == 1 and "then vanish into channels of black mud.\n" in body
    names = {s.get("Name") for s in trees["Resources/Styles.xml"].iter("ParagraphStyle")}
    assert {"Body", "Body first", "Chapter title", "Heading 2"} <= names
    first = next(
        s
        for s in trees["Resources/Styles.xml"].iter("ParagraphStyle")
        if s.get("Name") == "Body first"
    )
    assert first.get("DropCapLines") == "3" and first.get("DropCapCharacters") == "1"
    table = next(t for tree in trees.values() for t in tree.iter("Table"))
    assert (table.get("HeaderRowCount"), table.get("BodyRowCount")) == ("1", "3")
    assert table.get("ColumnCount") == "3"
    cells = list(table.iter("Cell"))
    assert any(c.get("FillColor") != "Swatch/None" for c in cells)
    assert any(float(c.get("BottomEdgeStrokeWeight")) > 0 for c in cells)
    assert {w["code"] for w in manifest["warnings"]} == {"font_not_installed"}


def test_pages_face_each_other_and_numbers_are_live(tmp_path):
    _, trees = parts(export_book(copy(tmp_path))[0])
    spreads = [
        [p.get("Name") for p in trees[f"Spreads/Spread_sp{n}.xml"].iter("Page")] for n in (1, 2, 3)
    ]
    assert spreads == [["1"], ["2", "3"], ["4"]]
    prefs = trees["Resources/Preferences.xml"].find("DocumentPreference")
    assert prefs.get("FacingPages") == "true" and prefs.get("PagesPerDocument") == "1"
    z, _ = parts(export_book(tmp_path / "book")[0])
    markers = [n for n in z.namelist() if b"<?ACE 18?>" in z.read(n)]
    master = z.read("MasterSpreads/MasterSpread_mA.xml").decode()
    assert len(markers) == 2 and all(Path(m).stem.removeprefix("Story_") in master for m in markers)


def test_a_long_chapter_is_one_story_threaded_over_its_pages(tmp_path):
    book = copy(tmp_path)
    path = first_chapter(book)
    path.write_text(path.read_text() + "".join(f"\n\n{n} {LONG * 6}" for n in range(1, 25)))
    data, manifest = export_book(book)
    _, trees = parts(data)
    story = next(
        t.find("Story").get("Self")
        for n, t in trees.items()
        if n.startswith("Stories/") and story_text(t).startswith("At low water")
    )
    chain = [f for f in frames(trees).values() if f.get("ParentStory") == story]
    assert len(chain) >= 3
    assert sum(f.get("PreviousTextFrame") == "n" for f in chain) == 1
    assert sum(f.get("NextTextFrame") == "n" for f in chain) == 1
    # Only the last frame has room to spare: the others hold the lines of their page.
    chain.sort(key=lambda f: int(f.get("Self").removeprefix("th")))
    e, _ = compose_edition(book)
    for frame in chain[:-1]:
        bottom = max(float(p.get("Anchor").split()[1]) for p in frame.iter("PathPointType"))
        number = next(
            int(p.get("Name"))
            for n, t in trees.items()
            if n.startswith("Spreads/") and frame in list(t.iter("TextFrame"))
            for p in t.iter("Page")
            if p.get("ItemTransform") == frame.get("ItemTransform")
        )
        lines = [op[2] for op in e.pages[number - 1].box.ops if op[0] == "line" and op[6].origin]
        body = [y for y in lines if y < e.limit]
        assert 0 < bottom - max(body) < e.d.leading
    text = story_text(trees[f"Stories/Story_{story}.xml"])
    # Paragraphs broken over pages and hyphenated at line ends come back whole.
    assert all(f"\n{n} {LONG * 6}".rstrip() in text for n in range(1, 25))


def test_scene_breaks_and_lists_stay_in_the_running_text(tmp_path):
    book = copy(tmp_path)
    path = first_chapter(book)
    path.write_text(
        path.read_text()
        + "\n\n::: scene\n:::\n\nLater.\n\n- A rope\n- A lamp\n\n1. Ring\n2. Wait\n"
    )
    _, trees = parts(export_book(book)[0])
    tree = next(
        t for n, t in trees.items() if n.startswith("Stories/") and "Later." in story_text(t)
    )
    assert "• • •\nLater.\nA rope\nA lamp\n\t1.\tRing\n\t2.\tWait" in story_text(tree)
    styles = {s.get("Name"): s for s in trees["Resources/Styles.xml"].iter("ParagraphStyle")}
    assert styles["Bullet"].get("BulletsAndNumberingListType") == "BulletList"
    assert float(styles["Number"].get("FirstLineIndent")) < 0
    assert styles["Scene break"].get("Justification") == "CenterAlign"


def test_overrides_are_set_on_characters_and_titles_stay_on_one_line(tmp_path):
    """InDesign ignores a size or leading set on a paragraph range."""
    _, trees = parts(export_book(copy(tmp_path))[0])
    sizes = []
    for name, tree in trees.items():
        if name.startswith("Stories/"):
            for block in tree.iter("ParagraphStyleRange"):
                assert block.get("PointSize") is None and block.find("Properties/Leading") is None
                sizes += [r.get("PointSize") for r in block.findall("CharacterStyleRange")]
    assert any(sizes)
    grown = [f.find("TextFramePreference").get("AutoSizingType") for f in frames(trees).values()]
    assert "HeightAndWidth" in grown
    contents = next(
        t for t in trees.values() if t.tag.endswith("Story") and "Contents\n" in story_text(t)
    )
    title = contents.find(".//ParagraphStyleRange")
    assert title.find("Properties/TabList") is None and "\t" not in story_text(title)


def test_bleed_stops_at_the_spine(tmp_path):
    book = copy(tmp_path)
    (book / "art").mkdir(exist_ok=True)
    Image.new("RGB", (1800, 1200), "#88aaaa").save(book / "art/quay.png")
    path = first_chapter(book)
    path.write_text(
        ':::art {slot="quay" layout="opener"}\n**The quay.**\n:::\n\n' + path.read_text()
    )
    _, trees = parts(export_book(book)[0])
    spread = next(
        t for n, t in trees.items() if n.startswith("Spreads/") and t.find(".//Image") is not None
    )
    pages = {p.get("ItemTransform"): int(p.get("Name")) for p in spread.iter("Page")}
    frame = next(r for r in spread.iter("Rectangle") if r.find("Image") is not None)
    xs = [float(p.get("Anchor").split()[0]) for p in frame.iter("PathPointType")]
    e, _ = compose_edition(book)
    if pages[frame.get("ItemTransform")] % 2:
        assert min(xs) >= 0 and max(xs) > e.W
    else:
        assert max(xs) <= e.W + 0.01 and min(xs) < 0


def test_a_picture_is_linked_and_placed_inside_its_frame(tmp_path):
    book = copy(tmp_path)
    (book / "art").mkdir(exist_ok=True)
    Image.new("RGB", (1800, 1200), "#88aaaa").save(book / "art/quay.png")
    path = first_chapter(book)
    path.write_text(
        path.read_text() + '\n\n:::art {slot="quay" layout="plate"}\n**The quay.** At dawn.\n:::\n'
    )
    _, trees = parts(export_book(book)[0])
    frame = next(
        r
        for n, t in trees.items()
        if n.startswith("Spreads/")
        for r in t.iter("Rectangle")
        if r.find("Image") is not None
    )
    points = [tuple(map(float, p.get("Anchor").split())) for p in frame.iter("PathPointType")]
    left, top = map(min, zip(*points))
    right, bottom = map(max, zip(*points))
    sx, _, _, sy, dx, dy = map(float, frame.find("Image").get("ItemTransform").split())
    # The picture covers the frame, in the frame's own coordinates.
    assert dx <= left + 0.01 and dy <= top + 0.01
    assert dx + 1800 * sx >= right - 0.01 and dy + 1200 * sy >= bottom - 0.01
    assert dy > top - 400
    assert frame.find("Image/Link").get("LinkResourceURI").endswith("art/quay.png")


def test_the_book_language_reaches_indesign(tmp_path):
    _, trees = parts(export_book(copy(tmp_path, hyphen_language="de"))[0])
    styles = list(trees["Resources/Styles.xml"].iter("ParagraphStyle"))
    assert {s.get("AppliedLanguage") for s in styles[1:]} == {"$ID/de_DE_2006"}


def test_letters_drop_only_the_typesetters_hyphens():
    text = Letters.of(Origin("A well-known harbour *wall*", 100, 10, 14))
    assert text.advance(0, "Awell-") == 6  # The paragraph's own hyphen is kept.
    assert text.advance(6, "knownhar-") == 14  # This one was added at a line end.
    assert text.advance(14, "bourwall") == len(text.solid)
    assert text.advance(0, "Another") is None
    assert text.pairs[-1] == ("i", "l")


def test_export_leaves_the_pdf_layout_alone(tmp_path):
    book = copy(tmp_path)
    before = [p.box.ops for p in compose_edition(book)[0].pages]
    export_book(book)
    assert [p.box.ops for p in compose_edition(book)[0].pages] == before


def test_the_command_takes_a_book_folder(tmp_path, capsys):
    book, out = copy(tmp_path), tmp_path / "book.idml"
    main(["export-idml", str(book), "--out", str(out)])
    manifest = json.loads(capsys.readouterr().out)
    assert zipfile.is_zipfile(out) and manifest["path"] == str(out)


def test_a_book_with_issues_is_refused(tmp_path, monkeypatch):
    import kernfinch.edition.printpdf as printpdf

    e, report = compose_edition(copy(tmp_path))
    monkeypatch.setattr(
        printpdf, "compose_edition", lambda *_: (e, {**report, "issues": [{"code": "x"}]})
    )
    with pytest.raises(LayoutError, match="preflight"):
        export_book(tmp_path / "book")


def test_speech_balloons_become_shapes_with_their_words(tmp_path):
    book = copy(tmp_path)
    (book / "art").mkdir(exist_ok=True)
    Image.new("RGB", (600, 420), "teal").save(book / "art/sea.png")
    with (book / "manuscript/02_marks.md").open("a") as f:
        f.write('\n::: panels {title="Harbour"}\nsea | Hello there.\n:::\n')
    design = dict(lettering=True, voices={"sea": ["bal"]}, speakers={"sea": [0.45, 0.64]})
    data, manifest = export_book(book, design)
    _, trees = parts(data)
    assert any(
        story_text(t) == "Hello there." for n, t in trees.items() if n.startswith("Stories/")
    )
    assert any(t.find(".//Polygon") is not None for n, t in trees.items() if "Spreads/" in n)
    assert any("balloons" in item["what"] for item in manifest["left_out"])


# What InDesign showed when it opened a whole book, compared with Kernfinch's own pages.


@pytest.fixture(scope="module")
def big():
    """The 52-page test book: its parts, its composed pages and its groups of fixed text."""
    groups, plain = [], BookWriter.fixed_frame

    def noted(self, p, pieces):
        out = plain(self, p, pieces)
        groups.append((ElementTree.fromstring(f"<r>{out}</r>")[0].get("ParentStory"), [*pieces]))
        return out

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(BookWriter, "fixed_frame", noted)
        data, _ = export_book(ROOT / "tests/fixtures/lantern-tide")
    _, trees = parts(data)
    e, _ = compose_edition(ROOT / "tests/fixtures/lantern-tide")
    return SimpleNamespace(trees=trees, e=e, groups=groups)


def styles(trees, kind="ParagraphStyle"):
    return {s.get("Self"): s for s in trees["Resources/Styles.xml"].iter(kind)}


def setting(trees, block, run, name):
    """A setting InDesign gives some text: the text's own, or else its paragraph style's."""
    return float(run.get(name) or styles(trees)[block.get("AppliedParagraphStyle")].get(name))


def runs(trees, text):
    """Every (paragraph, character range) that holds text."""
    return [
        (block, run)
        for name, tree in trees.items()
        if name.startswith("Stories/")
        for block in tree.iter("ParagraphStyleRange")
        for run in block.findall("CharacterStyleRange")
        if text in "".join(c.text or "" for c in run.findall("Content"))
    ]


def test_both_cells_beside_a_table_line_name_it(big):
    """InDesign keeps one line between two rows. A row that sets none hides the one above."""
    lines = 0
    for table in (t for tree in big.trees.values() for t in tree.iter("Table")):
        cells = {tuple(map(int, c.get("Name").split(":"))): c for c in table.iter("Cell")}
        for (c, r), cell in cells.items():
            if r:
                above = cells[c, r - 1]
                for name in ("StrokeWeight", "StrokeColor"):
                    assert cell.get(f"TopEdge{name}") == above.get(f"BottomEdge{name}")
                lines += r > 1 and float(cell.get("TopEdgeStrokeWeight")) > 0
    assert lines > 100


def test_a_table_and_its_text_start_where_the_page_has_them(big):
    """InDesign adds 4 points over a table and sets a cell's first line at the font's ascent."""
    for table in (t for tree in big.trees.values() for t in tree.iter("Table")):
        assert (table.get("SpaceBefore"), table.get("SpaceAfter")) == ("0", "0")
        for cell in table.iter("Cell"):
            assert cell.get("FirstBaselineOffset") == "FixedHeight"
    _, run = runs(big.trees, "Low water")[0]
    size = float(run.get("PointSize"))
    cell = next(
        c for tree in big.trees.values() for c in tree.iter("Cell") if run in list(c.iter())
    )
    origin = next(
        op[6].origin
        for page in big.e.pages
        for op in page.box.ops
        if op[0] == "line" and getattr(op[6].origin, "text", "") == "Low water"
    )
    first = float(cell.get("MinimumFirstBaselineOffset"))
    assert size == pytest.approx(origin.size, abs=0.01)
    assert first == pytest.approx(offset(origin.size, origin.lead), abs=0.01)


def test_letter_spacing_is_that_of_the_page_and_not_of_a_shared_style(big):
    """Paragraphs that share a style can be spaced differently."""
    drawn = {}
    for page in big.e.pages:
        for op in page.box.ops:
            origin = getattr(op[6], "origin", None) if op[0] == "line" else None
            if isinstance(origin, Origin) and not (origin.caps or origin.lead_in or origin.flow):
                drawn.setdefault(origin.text, set()).add(round(origin.track / origin.size * 1000))
    checked = 0
    for name, tree in big.trees.items():
        if not name.startswith("Stories/"):
            continue
        for block in tree.iter("ParagraphStyleRange"):
            found = block.findall("CharacterStyleRange")
            text = "".join(c.text or "" for r in found for c in r.findall("Content"))
            if len(drawn.get(text, ())) == 1 and block.find(".//Table") is None:
                tracks = {round(setting(big.trees, block, r, "Tracking")) for r in found}
                (wanted,) = drawn[text]
                assert all(abs(track - wanted) <= 1 for track in tracks), text
                checked += 1
    assert checked > 300
    assert setting(big.trees, *runs(big.trees, "Low water")[0], "Tracking") == 0
    assert setting(big.trees, *runs(big.trees, "KERNFINCH STRESS-TEST")[0], "Tracking") > 50


def test_an_opening_letter_before_small_capitals_keeps_its_size(big):
    """InDesign enlarges the letter by what the text after it needs to fill three lines."""
    face = big.e.pages[13].types.faces["r"]
    height = face.get_glyph_extents(face.get_nominal_glyph(ord("H"))).y_bearing / face.face.upem
    checked = []
    for page in big.e.pages:
        for op in page.box.ops:
            if op[0] != "line" or getattr(op[6], "origin", None) != "initial":
                continue
            line = next(
                o
                for o in page.box.ops
                if o[0] == "line" and o[6].origin.__class__ is Origin and o[6].origin.initial
            )
            origin = line[6].origin
            block = next(
                b
                for b, _ in runs(big.trees, origin.text[1:9].strip())
                if styles(big.trees)[b.get("AppliedParagraphStyle")].get("DropCapLines")
            )
            letter, after = block.findall("CharacterStyleRange")[:2]
            text = float(after.get("PointSize") or origin.size)
            grown = (2 * origin.lead + height * text) / (height * text)
            assert float(letter.get("PointSize") or origin.size) * grown == pytest.approx(
                op[3], rel=0.02
            )
            checked.append(bool(origin.caps))
    assert sorted(checked) == [False, True, True]


def test_list_markers_have_their_colour_and_place(tmp_path, big):
    style = next(s for s in styles(big.trees).values() if s.get("Name") == "Bullet")
    marker = styles(big.trees, "CharacterStyle")[
        style.find("Properties/BulletsCharacterStyle").text
    ]
    colors = {c.get("Self"): c for c in big.trees["Resources/Graphic.xml"].iter("Color")}
    value = [round(float(v)) for v in colors[marker.get("FillColor")].get("ColorValue").split()]
    assert "#" + "".join(f"{v:02x}" for v in value) == big.e.d.gilt.lower()
    # Numbers line up on their right, 5 points before the text, so 9 and 10 share a full stop.
    style = next(s for s in styles(big.trees).values() if s.get("Name") == "Number")
    stop = style.find("Properties/TabList/ListItem")
    assert stop.find("Alignment").text == "RightAlign"
    assert float(stop.find("Position").text) == float(style.get("LeftIndent")) - 5
    # A second level is marked with a dash.
    book = copy(tmp_path)
    path = first_chapter(book)
    path.write_text(path.read_text() + "\n\n- A rope\n    - Its hook\n\n1. Ring\n2. Wait\n")
    _, trees = parts(export_book(book)[0])
    named = {s.get("Name"): s.find("Properties/BulletChar") for s in styles(trees).values()}
    values = [named[k].get("BulletCharacterValue") for k in ("Bullet", "Bullet 2")]
    assert values == ["8226", "8211"]
    assert any("\t1.\tRing\n\t2.\tWait" in story_text(t) for t in trees.values())


def test_writing_on_a_ruled_handout_keeps_to_the_rules(big):
    ys = [
        op[2]
        for op in big.e.pages[43].box.ops
        if op[0] == "line" and op[6].origin.text.startswith("Bell rang at the low water")
    ]
    block = next(
        b
        for b, _ in runs(big.trees, "Bell rang at the low water. W. Aske went out")
        if len("".join(c.text or "" for c in b.iter("Content"))) < 70
    )
    lead = float(block.findtext("CharacterStyleRange/Properties/Leading"))
    assert len(ys) == 2 and lead == pytest.approx(ys[1] - ys[0], abs=0.01)


def test_a_portrait_has_the_rings_it_has_in_print(big):
    def box(oval):
        points = [p.get("Anchor").split() for p in oval.iter("PathPointType")]
        xs, ys = zip(*(map(float, p) for p in points))
        return [min(xs), min(ys), max(xs), max(ys)], oval.get("ItemTransform")

    ovals = [o for n, t in big.trees.items() if n.startswith("Spreads/") for o in t.iter("Oval")]
    portraits = [o for o in ovals if o.find("Image") is not None]
    assert len(portraits) == 13
    rings = {(tuple(round(v, 1) for v in box(o)[0]), box(o)[1]): o for o in ovals}
    for portrait in portraits:
        assert portrait.get("StrokeWeight") == "0"
        (x, y, u, v), place = box(portrait)
        for out, weight in ((2, "0.65"), (4, "0.35")):
            edge = tuple(round(n, 1) for n in (x - out, y - out, u + out, v + out))
            assert rings[edge, place].get("StrokeWeight") == weight


def test_indesign_may_tighten_a_paragraph_as_much_as_kernfinch_did(big):
    """Without that, a line that just fits here takes a line more there, and the end of the
    text no longer shows. Given to every paragraph, it makes a long chapter pages shorter."""
    space = big.e.pages[13].types.metrics("r", " ")[0]
    used = {}
    for page in big.e.pages:
        for op in page.box.ops:
            origin = getattr(op[6], "origin", None) if op[0] == "line" else None
            if isinstance(origin, Origin) and origin.flow and origin.align == "justify":
                letter, scale = used.get(origin.text, (0, 1))
                used[origin.text] = min(letter, op[4] / op[3]), min(scale, op[6].factor)
    tight = loose = 0
    for name, tree in big.trees.items():
        if not name.startswith("Stories/Story_us"):
            continue
        for block in tree.iter("ParagraphStyleRange"):
            text = "".join(c.text or "" for c in block.iter("Content")).split("\t")[-1]
            letter, scale = used.get(text, (None, None))
            if letter is None:
                continue
            if letter == 0 and scale == 1:
                assert block.get("MinimumLetterSpacing") is None
                loose += 1
                continue
            assert float(block.get("MinimumLetterSpacing")) == pytest.approx(
                100 * letter / space, abs=0.01
            )
            assert float(block.get("MinimumGlyphScaling")) == pytest.approx(100 * scale, abs=0.01)
            tight += 1
    assert tight > 20 and loose > 20


def test_text_beside_a_picture_may_tighten(big):
    """InDesign gives each line there the least width along its height, which is less."""
    stories = [t for n, t in big.trees.items() if n.startswith("Stories/Story_contour")]
    assert stories
    for tree in stories:
        block = tree.find(".//ParagraphStyleRange")
        assert float(block.get("MinimumGlyphScaling")) <= 100 * (1 - big.e.d.expansion)


def test_running_text_hangs_and_divides_as_on_the_page(big):
    for name, tree in big.trees.items():
        if name.startswith(("Stories/Story_us", "Stories/Story_contour")):
            hanging = tree.find("Story/StoryPreference")
            assert hanging.get("OpticalMarginAlignment") == "true"
    by_name = {s.get("Name"): s for s in styles(big.trees).values()}
    body = by_name["Body"]
    assert body.get("HyphenateAfterFirst") == body.get("HyphenateBeforeLast") == "3"
    assert body.get("HyphenateLastWord") == "false"
    assert body.get("HyphenateLadderLimit") == str(big.e.d.hyphen_limit)
    assert by_name["Chapter title"].get("HyphenateAfterFirst") is None


def test_text_in_one_frame_keeps_its_baselines(big):
    """InDesign sets a line its own leading below the line above; Kernfinch centres every
    line in its leading. Paragraphs of different sizes need the difference made up."""
    checked = 0
    for sid, pieces in big.groups:
        blocks = big.trees[f"Stories/Story_{sid}.xml"].findall(".//ParagraphStyleRange")
        assert len(blocks) == len(pieces)
        for n, (block, piece) in enumerate(zip(blocks, pieces)):
            style = styles(big.trees)[block.get("AppliedParagraphStyle")]
            lead = float(
                block.findtext("CharacterStyleRange/Properties/Leading")
                or style.findtext("Properties/Leading")
            )
            if n:
                before = float(block.get("SpaceBefore") or style.get("SpaceBefore"))
                drawn = piece.ops[0][2] - pieces[n - 1].ops[-1][2]
                assert before + lead == pytest.approx(drawn, abs=0.6), piece.origin.text
                checked += 1
    assert checked > 60


# What InDesign 2027 (22.0.1) lists as app.languagesWithVendors[n].untranslatedName. A file
# with any other name opens without a warning, and its text is hyphenated as US English.
KNOWN = {
    *("English: USA", "English: UK", "English: Canadian", "French", "French: Canadian"),
    *("German: Reformed", "German: Traditional", "German: Swiss", "German: Austrian"),
    *("de_DE_2006", "de_CH_2006", "Spanish: Castilian", "Italian", "Dutch", "nl_NL_2005"),
    *("Portuguese", "Portuguese: Brazilian", "Portuguese: Orthographic Agreement"),
}


def test_every_language_is_one_that_indesign_knows():
    assert {name.removeprefix("$ID/") for name in LANGUAGES.values()} <= KNOWN


@pytest.mark.parametrize(
    "code, name",
    [
        ("de_DE", "$ID/de_DE_2006"),
        ("es_ES", "$ID/Spanish: Castilian"),
        ("nl_NL", "$ID/nl_NL_2005"),
        ("pt_BR", "$ID/Portuguese: Brazilian"),
    ],
)
def test_a_book_is_in_its_own_language(tmp_path, code, name):
    data, _ = export_book(copy(tmp_path, hyphen_language=code), installed=frozenset())
    spoken = {
        s.get("AppliedLanguage")
        for s in parts(data)[1]["Resources/Styles.xml"].iter("ParagraphStyle")
        if s.get("Name") != "$ID/[No paragraph style]"
    }
    assert spoken == {name}


def test_a_sharp_s_may_be_drawn_as_two_capitals():
    text = Letters.of(Origin("Die Salzstraße war lang", 100, 10, 14))
    assert text.advance(3, "SALZSTRASSE") == text.advance(3, "Salzstraße") == 13
    assert text.advance(3, "SALZSTRA-") == 11 and text.advance(11, "SSE") == 13
    # Half of the letter is no place to stop, and capitals are not guessed for other words.
    assert text.advance(3, "SALZSTRAS") is None
    assert text.advance(3, "SALZSTRASE") is None
    assert text.advance(13, "WARLANGE") is None


def test_opening_capitals_with_a_sharp_s_are_live_text(tmp_path):
    book = copy(tmp_path, hyphen_language="de_DE", opening_caps=4)
    first = first_chapter(book)
    first.write_text(
        '# Der Zoll {#ebb family="literary"}\n\n'
        + "Niemand hat die Salzstraße gebaut. Sie wurde von Menschen in die Hügel getreten. " * 4
        + "\n",
        encoding="utf-8",
    )
    e, _ = compose_edition(book)
    drawn = [w for p in e.pages for op in p.box.ops if op[0] == "line" for *_, w in op[6]]
    assert "SALZSTRASSE" in drawn
    data, manifest = export_book(book, installed=frozenset())
    trees = parts(data)[1]
    body = next(
        t for n, t in trees.items() if n.startswith("Stories/") and "Niemand" in story_text(t)
    )
    assert story_text(body).startswith("Niemand hat die Salzstraße gebaut. Sie wurde")
    capitals = [
        "".join(c.text or "" for c in span.iter("Content"))
        for span in body.iter("CharacterStyleRange")
        if span.get("Capitalization") == "AllCaps"
    ]
    assert "".join(capitals).split() == ["iemand", "hat", "die", "Salzstraße"]
    assert not [x for x in manifest["left_out"] if "one by one" in x["what"]]
