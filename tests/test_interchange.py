"""Word manuscripts in, IDML out."""

import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from kernfinch import docx
from kernfinch.compose import compose
from kernfinch.idml import export, story_text
from kernfinch.model import Document, LayoutError
from kernfinch.operations import Batch, edit, starter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/agent_eval"))

import wordfile  # noqa: E402


@pytest.fixture
def manuscript(tmp_path):
    return wordfile.sample(tmp_path / "chapter.docx")


def test_docx_blocks_and_losses(manuscript):
    blocks, losses = docx.read(manuscript)
    roles = [b["role"] for b in blocks]
    assert roles == [
        "title",
        "body",
        "body",
        "heading2",
        "quote",
        "bullet",
        "bullet",
        "number",
        "body",
        "table",
    ]
    assert blocks[1]["italic"] == [[15, 26]] and blocks[1]["text"][15:26] == "second town"
    # Tabs become spaces; tracked deletions disappear.
    assert blocks[2]["text"] == "Its streets run out to sea, past the iron rings."
    mixed = blocks[8]
    assert mixed["text"][slice(*mixed["bold"][0])] == "bold claim"
    assert mixed["text"][slice(*mixed["italic"][0])] == "an aside"
    left = {entry["what"] for entry in losses}
    assert left == {
        "footnotes left out",
        "images and drawings left out",
        "tracked deletions left out",
    }
    markdown, _ = docx.to_markdown(blocks)
    assert markdown.startswith("# The Turning Tide {#the-turning-tide}\n")
    assert "*second town*" in markdown and "**bold claim**" in markdown
    assert "| Point | At dawn |" in markdown and "> We keep" in markdown
    with pytest.raises(LayoutError):
        docx.read(manuscript.with_suffix(".txt"))


def test_overlapping_italic_and_bold_become_toggles():
    block = {"role": "body", "text": "a b c", "italic": [[0, 3]], "bold": [[2, 5]]}
    assert docx.marked(block, __import__("collections").Counter()) == "*a **b* c**"


def test_docx_becomes_a_book_chapter(tmp_path, manuscript):
    from kernfinch.edition.manuscript import history, import_docx

    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (book / "incoming").mkdir()
    shutil.copy(manuscript, book / "incoming/turning.docx")
    before = history(book)["revision"]
    result = import_docx(book, "incoming/turning.docx", "03_turning", after="01_tide")
    assert result["ok"] and result["pages"] > 4
    assert result["project"]["previous"] == before
    chapters = list(json.loads((book / "manuscript/book.json").read_text())["chapters"])
    assert chapters == ["01_tide", "03_turning", "02_marks"]
    assert {e["what"] for e in result["imported"]["left_out"]} >= {
        "footnotes with no text left out"
    }
    with pytest.raises(LayoutError) as err:
        import_docx(book, "incoming/turning.docx", "03_turning")
    assert err.value.detail["code"] == "exists"
    with pytest.raises(LayoutError) as err:
        import_docx(book, "../chapter.docx", "04_x")
    assert err.value.detail["code"] == "path"


def test_unlisted_chapters_are_reported(tmp_path):
    from kernfinch.edition.manuscript import write

    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    result = write(book, [dict(path="manuscript/09_loose.md", text="# Loose {#loose}\n\nText.\n")])
    assert result["unlisted_chapters"]["files"] == ["09_loose"]


def test_docx_into_a_core_story(tmp_path, manuscript):
    doc = edit(
        Document.model_validate(starter()),
        Batch(edits=[dict(op="add", kind="char_style", id="strong", value={"font": "semibold"})]),
    )
    batch, losses = docx.into_story(doc, tmp_path, "chapter.docx", "main", bold="strong")
    new = edit(doc, Batch.model_validate(batch))
    paragraphs = new.stories["main"].paragraphs
    assert paragraphs[0].style == "title" and paragraphs[1].emphasis == [[15, 26]]
    assert paragraphs[8].spans[0].style == "strong"
    assert {e["what"] for e in losses} >= {"tables left out: add a table item for them"}
    with pytest.raises(LayoutError):
        docx.into_story(doc, tmp_path, "chapter.docx", "main", roles={"body": "nope"})
    with pytest.raises(LayoutError):
        docx.into_story(doc, tmp_path, "../x.docx", "main")


def parts(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return z, {n: ElementTree.fromstring(z.read(n)) for n in z.namelist() if n.endswith(".xml")}


def test_idml_export_carries_layout_text_and_styles(tmp_path):
    from PIL import Image

    Image.new("RGB", (600, 400), "#88aaaa").save(tmp_path / "harbour.png")
    base = Document.model_validate(starter())
    rows = [["Point", "Height (m)"], ["Slipway", "4.25"], ["Iron ring", "3.1"]]
    doc = edit(
        base,
        Batch(
            edits=[
                dict(op="add", kind="char_style", id="mark", value={"color": "accent"}),
                dict(
                    kind="style",
                    id="body",
                    set={"indent": 12},
                ),
                dict(
                    kind="story",
                    id="main",
                    set={
                        "paragraphs": [
                            {
                                "style": "body",
                                "text": "At low water a second town appears.",
                                "emphasis": [[15, 21]],
                                "spans": [{"start": 0, "end": 12, "style": "mark"}],
                            },
                            {"style": "body", "text": "The boys came back along the wall."},
                        ]
                    },
                ),
                dict(kind="item", id="body", set={"h": 150}),
                dict(
                    op="add",
                    kind="item",
                    id="marks",
                    into="opening",
                    value=dict(
                        kind="table",
                        rows=rows,
                        style="body",
                        rule="accent",
                        x=42,
                        y=340,
                        w=200,
                        h=80,
                    ),
                ),
                dict(
                    op="add",
                    kind="item",
                    id="photo",
                    into="opening",
                    value=dict(
                        kind="image",
                        src="harbour.png",
                        alt="Harbour",
                        x=260,
                        y=340,
                        w=130,
                        h=90,
                        wrap=6,
                    ),
                ),
                dict(
                    op="add",
                    kind="item",
                    id="dot",
                    into="opening",
                    value=dict(kind="ellipse", fill="accent", x=42, y=450, w=40, h=40),
                ),
            ]
        ),
    )
    plan = compose(doc, tmp_path)
    data, manifest = export(doc, tmp_path)
    assert manifest["checks"]["text_readback"] == "ok" and not manifest["issues"]
    z, trees = parts(data)
    assert z.namelist()[0] == "mimetype"
    spread = trees["Spreads/Spread_sp1.xml"].find("Spread")
    frame = next(
        f
        for f in spread.iter("TextFrame")
        if f.find("TextFramePreference[@TextColumnCount]") is not None
    )
    anchors = [p.get("Anchor") for p in frame.iter("PathPointType")]
    body = next(i for i in doc.pages[0].items if i.id == "body")
    assert anchors[0] == f"{body.x:g} {body.y:g}"
    assert frame.get("ItemTransform") == f"1 0 0 1 0 {-doc.height / 2:g}"
    # Table: fitted widths, header row, cell text.
    table = next(t for tree in trees.values() for t in tree.iter("Table"))
    widths = [float(c.get("SingleColumnWidth")) for c in table.iter("Column")]
    assert widths == pytest.approx(plan.tables["marks"]["widths"], abs=0.01)
    assert table.get("HeaderRowCount") == "1" and table.get("BodyRowCount") == "2"
    # Picture: wrap and link.
    picture = next(r for r in spread.iter("Rectangle") if r.find("Image") is not None)
    assert picture.find("TextWrapPreference").get("TextWrapOffset") == "6 6 6 6"
    assert picture.find("Image/Link").get("LinkResourceURI").endswith("harbour.png")
    # The picture's place is relative to its frame, which is drawn in page points.
    sx, _, _, sy, dx, dy = map(float, picture.find("Image").get("ItemTransform").split())
    assert dx <= 260.01 and dx + 600 * sx >= 389.99
    assert dy <= 340.01 and dy + 400 * sy >= 429.99 and dy > 300
    assert spread.find("Oval") is not None
    # Styles: paragraph indent, character style colour, italic override in the story.
    styles = trees["Resources/Styles.xml"]
    body_style = next(s for s in styles.iter("ParagraphStyle") if s.get("Name") == "body")
    assert body_style.get("FirstLineIndent") == "12"
    assert (
        next(s for s in styles.iter("CharacterStyle") if s.get("Name") == "mark").get("FillColor")
        == "Color/accent"
    )
    story = trees[f"Stories/Story_{frame.get('ParentStory')}.xml"]
    ranges = list(story.iter("CharacterStyleRange"))
    assert any(
        r.get("FontStyle") == "Italic" and r.find("Content").text == "second" for r in ranges
    )
    assert any(r.get("AppliedCharacterStyle") == "CharacterStyle/mark" for r in ranges)
    # The starter's folio is on its parent: the page number is InDesign's live marker.
    folio = next(
        z.read(n).decode()
        for n in z.namelist()
        if n.startswith("Stories/Story_ul") and "ACE" in z.read(n).decode()
    )
    assert "<?ACE 18?>" in folio


def test_idml_labels_and_tables_stay_put_beside_a_wrap(tmp_path):
    """In Kernfinch only story frames make room for a wrap. InDesign pushes the text of every
    frame a wrap reaches, and hides what no longer fits, unless the frame ignores wraps."""
    label = dict(kind="label", style="folio")
    rows = [["Point", "Metres"], ["Slipway", "4.25"]]
    # The story ends beside the photo, whose gap reaches all the others.
    items = [
        dict(id="photo", kind="rect", fill="accent", x=230, y=170, w=160, h=120, wrap=20),
        dict(label, id="caption", text="Harbour wall, 1921", x=230, y=294, w=160, h=14),
        dict(label, id="credit", text="A. Reed", turn="clockwise", x=392, y=170, w=14, h=120),
        dict(id="tides", kind="table", style="folio", rows=rows, x=42, y=300, w=180, h=60),
    ]
    running = dict(label, id="running", text="The harbour", x=230, y=152, w=160, h=14)
    add = dict(op="add", kind="item")
    doc = edit(
        Document.model_validate(starter()),
        Batch(
            edits=[
                dict(kind="item", id="body", set={"h": 120}),
                *(dict(add, into="opening", id=i.pop("id"), value=i) for i in items),
                dict(add, into="chapter", id=running.pop("id"), value=running),
            ]
        ),
    )
    data, manifest = export(doc, tmp_path)
    assert manifest["checks"]["text_readback"] == "ok" and not manifest["issues"]
    _, trees = parts(data)
    ignores = {}
    for name, tree in trees.items():
        if name.startswith(("Spreads/", "MasterSpreads/")):
            for frame in tree.iter("TextFrame"):
                text = story_text(trees[f"Stories/Story_{frame.get('ParentStory')}.xml"])
                settings = frame.find("TextFramePreference")
                ignores[text] = settings is not None and settings.get("IgnoreWrap") == "true"
    assert ignores.pop(doc.stories["main"].paragraphs[0].text) is False
    assert ignores.keys() >= {"Harbour wall, 1921", "A. Reed", "The harbour"}
    assert "PointMetresSlipway4.25" in ignores
    assert [text for text, ignored in ignores.items() if not ignored] == []


def test_word_lists_keep_their_levels_and_numbers(tmp_path):
    from kernfinch.edition.source import read_blocks

    p = wordfile.paragraph
    path = wordfile.write(
        tmp_path / "lists.docx",
        p("Before the walk"),
        p("The tide table", numbered=3),
        p("Wind from the east", numbered=3, level=1),
        p("Wind from the west", numbered=3, level=1),
        p("Watch the creeks", numbered=3, level=2),
        p("Then the street", numbered=3, level=2),
        p("The lamp", numbered=3),
        p("A paragraph between items of the same list."),
        p("Come back before the bell", numbered=3),
    )
    blocks, _ = docx.read(path)
    markdown, _ = docx.to_markdown(blocks, chapter="Walking")
    assert markdown.split("\n\n")[2:9] == [
        "1. The tide table",
        "   - Wind from the east",
        "   - Wind from the west",
        "      1. Watch the creeks",
        "      2. Then the street",
        "2. The lamp",
        "A paragraph between items of the same list.",
    ]
    assert "3. Come back before the bell" in markdown
    items = [b for b in read_blocks(markdown, "walking") if b.kind in ("bullet", "number")]
    assert [(b.attr["level"], b.attr.get("label")) for b in items] == [
        (0, "1."),
        (1, None),
        (1, None),
        (2, "i."),
        (2, "ii."),
        (0, "2."),
        (0, "3."),
    ]


def test_idml_manifest_names_fonts_to_install(tmp_path):
    from kernfinch.fonts import BUNDLED, face_names, installed_faces

    doc = Document.model_validate(json.loads((ROOT / "examples/soundings.json").read_text()))
    _, manifest = export(doc, ROOT / "examples", installed=frozenset())
    faces = {(f["family"], f["style"]) for f in manifest["fonts"]}
    assert ("Spectral", "Regular") in faces and ("IBM Plex Mono", "Medium") in faces
    assert all(Path(f["file"]).is_file() and not f["installed"] for f in manifest["fonts"])
    assert [w["code"] for w in manifest["warnings"]] == ["font_not_installed"] * len(faces)
    assert "will substitute" in manifest["warnings"][0]["message"]
    # Installing the listed files clears the warnings: the names inside them match.
    folder = tmp_path / "Fonts"
    folder.mkdir()
    for f in manifest["fonts"]:
        shutil.copy(f["file"], folder)
    have = installed_faces((folder,))
    _, manifest = export(doc, ROOT / "examples", installed=have)
    assert all(f["installed"] for f in manifest["fonts"]) and manifest["warnings"] == []
    assert face_names(BUNDLED / "Spectral-SemiBold.ttf") == [("Spectral", "SemiBold")]
    assert face_names(tmp_path / "missing.ttf") == []


def test_idml_opens_with_only_its_own_pages():
    # InDesign opens IDML as a new document of PagesPerDocument pages and adds
    # the spreads after them: Soundings came out of InDesign Server with three
    # blank pages in front until this was 1.
    doc = Document.model_validate(json.loads((ROOT / "examples/soundings.json").read_text()))
    data, manifest = export(doc, ROOT / "examples")
    assert len(doc.pages) == 4 and not manifest["issues"]
    _, trees = parts(data)
    prefs = trees["Resources/Preferences.xml"].find("DocumentPreference")
    assert prefs.get("PagesPerDocument") == "1"
    assert len([n for n in trees if n.startswith("Spreads/")]) == 4


def test_word_footnotes_become_manuscript_notes(tmp_path, manuscript):
    from kernfinch.edition.manuscript import import_docx

    notes = (
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:footnoteRef/></w:r>'
        '<w:r><w:t xml:space="preserve"> The rings were fitted in </w:t></w:r>'
        "<w:r><w:rPr><w:i/></w:rPr><w:t>1811</w:t></w:r><w:r><w:t>.</w:t></w:r></w:p></w:footnote>"
        "</w:footnotes>"
    )
    with zipfile.ZipFile(manuscript, "a") as z:
        z.writestr("word/footnotes.xml", notes)
    blocks, losses = docx.read(manuscript, notes=True)
    assert "footnotes left out" not in {e["what"] for e in losses}
    assert blocks[-1] == dict(
        role="note", key="f1", text="The rings were fitted in 1811.", italic=[[25, 29]], bold=[]
    )
    markdown, _ = docx.to_markdown(blocks)
    assert "[^f1]" in markdown.split("[^f1]:")[0]
    assert "[^f1]: The rings were fitted in *1811*." in markdown
    # Without notes, a story import still reports the footnote as left out.
    assert "footnotes left out" in {e["what"] for e in docx.read(manuscript)[1]}
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (book / "incoming").mkdir()
    shutil.copy(manuscript, book / "incoming/turning.docx")
    result = import_docx(book, "incoming/turning.docx", "03_turning", after="01_tide")
    assert result["ok"]
    assert "[^f1]: The rings" in (book / "manuscript/03_turning.md").read_text()


def test_a_split_import_makes_a_chapter_per_part(tmp_path):
    from kernfinch.edition.manuscript import import_docx

    notes = (
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:id="1"><w:p><w:r><w:t>The festival note.</w:t></w:r></w:p></w:footnote>'
        "</w:footnotes>"
    )
    lines = []
    for title, words in (("Getting Started", 3), ("Act 1: The Festival", 4), ("Monsters", 3)):
        lines.append(wordfile.paragraph(title, style="Heading1"))
        lines.append(wordfile.paragraph("Rewards", style="Heading2"))
        lines += [
            wordfile.paragraph(f"The water rose over {title}, line {n}.") for n in range(words)
        ]
    lines.insert(4, wordfile.paragraph("A cited line.", extra=wordfile.FOOTNOTE))
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (book / "incoming").mkdir()
    path = wordfile.write(
        book / "incoming/adventure.docx", wordfile.paragraph("Front matter."), *lines
    )
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("word/footnotes.xml", notes)
    result = import_docx(book, "incoming/adventure.docx", "03_quest", after="01_tide", split=True)
    assert result["ok"]
    made = result["imported"]["chapters"]
    # Text before the first heading is a chapter of its own, named after the book entry.
    assert [c["name"] for c in made] == [f"03_quest-0{n}" for n in range(1, 5)]
    assert [c["running"] for c in made[1:]] == [
        "Getting Started",
        "Act 1: The Festival",
        "Monsters",
    ]
    meta = json.loads((book / "manuscript/book.json").read_text())
    assert list(meta["chapters"]) == ["01_tide", *[c["name"] for c in made], "02_marks"]
    texts = [(book / f"manuscript/{c['name']}.md").read_text() for c in made]
    assert texts[0].startswith("# 03_quest {#03-quest}") and "Front matter." in texts[0]
    assert texts[2].startswith("# Act 1: The Festival {#act-1-the-festival}")
    # The note sits in the chapter that cites it, and only there.
    assert [("[^f1]:" in t) for t in texts] == [False, True, False, False]
    # Repeated level 2 headings are fine; level 1 IDs stay unique across chapters.
    ids = [re.findall(r"\{#([\w-]+)\}", t) for t in texts]
    flat = [i for group in ids for i in group]
    assert len(flat) == len(set(flat)) == 4


def test_a_split_import_checks_every_name_before_writing(tmp_path):
    from kernfinch.edition.manuscript import import_docx

    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (book / "incoming").mkdir()
    wordfile.write(
        book / "incoming/two.docx",
        wordfile.paragraph("One", style="Heading1"),
        wordfile.paragraph("First part."),
        wordfile.paragraph("Two", style="Heading1"),
        wordfile.paragraph("Second part."),
    )
    meta = book / "manuscript/book.json"
    data = json.loads(meta.read_text())
    data["chapters"]["x-02"] = {"running": "Taken"}
    meta.write_text(json.dumps(data))
    (book / "manuscript/x-02.md").write_text("# Taken {#taken}\n\nText.\n")
    with pytest.raises(LayoutError) as err:
        import_docx(book, "incoming/two.docx", "x", split=True)
    assert err.value.detail == dict(
        code="exists", message="The book already has this chapter", name="x-02"
    )
    assert not (book / "manuscript/x-01.md").exists()


def test_running_heads_with_numbers_do_not_break_the_word_check(tmp_path):
    from kernfinch.edition.printpdf import produce
    from kernfinch.edition.words import extract, trace

    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    meta = book / "manuscript/book.json"
    data = json.loads(meta.read_text())
    data["chapters"]["02_marks"]["running"] = "Act 2: The Marks"
    meta.write_text(json.dumps(data))
    path = book / "manuscript/02_marks.md"
    long = "The keeper counted the marks on the wall at every tide and wrote them down. " * 12
    path.write_text(
        path.read_text() + "".join(f"\nOn day {n} of the survey: {long}\n" for n in range(14))
    )
    out = tmp_path / "out"
    assert produce(book, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    audits = trace(book, report, extract(out / "interior.pdf"))
    # Paragraphs that run from one page to the next pass under the "ACT 2:" head.
    crossing = [a for a in audits if len(a.get("pages", [])) == 2]
    assert crossing and {a["status"] for a in audits} == {"found"}


def empty_book(tmp_path, **meta):
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    for path in (book / "manuscript").glob("*.md"):
        path.unlink()
    data = {"title": "Winter Roads", "author": "A. Writer", "parts": [], "chapters": {}, **meta}
    (book / "manuscript/book.json").write_text(json.dumps(data))
    (book / "incoming").mkdir()
    wordfile.write(
        book / "incoming/roads.docx",
        wordfile.paragraph("Contents", style="Heading1"),
        wordfile.paragraph("The roads are listed by county."),
        wordfile.paragraph("The North Road", style="Heading1"),
        wordfile.paragraph("It runs to the coast."),
    )
    return book


def test_a_first_import_adds_a_title_page_and_contents(tmp_path):
    from kernfinch.edition.manuscript import import_docx
    from kernfinch.edition.printpdf import compose_edition

    book = empty_book(tmp_path, subtitle="A Gazetteer")
    result = import_docx(book, "incoming/roads.docx", "roads", split=True)
    assert result["ok"] and result["imported"]["front"] == "front"
    assert [c["name"] for c in result["imported"]["chapters"]] == ["roads-01", "roads-02"]
    meta = json.loads((book / "manuscript/book.json").read_text())
    assert list(meta["chapters"]) == ["front", "roads-01", "roads-02"]
    # The Word file's own "Contents" heading keeps its ID; the front pages take others.
    front = (book / "manuscript/front.md").read_text()
    assert '{#front-title family="title"}' not in front
    assert '{#title family="title"}' in front and '{#front-contents family="toc"}' in front
    e, _ = compose_edition(book)
    assert [p.kind for p in e.pages[:2]] == ["title", "toc"]
    words = lambda p: [w for op in p.box.ops if op[0] == "line" for *_, w in op[6]]  # noqa: E731
    assert {"Winter", "Roads", "Gazetteer", "Writer"} <= set(words(e.pages[0]))
    assert {"North", "Road"} <= set(words(e.pages[1]))


def test_the_title_page_is_left_out_on_request_and_for_later_imports(tmp_path):
    from kernfinch.edition.manuscript import import_docx

    book = empty_book(tmp_path)
    result = import_docx(book, "incoming/roads.docx", "roads", front=False)
    assert result["imported"]["front"] is None
    assert not (book / "manuscript/front.md").exists()
    # A second import into a book that already has chapters adds no front pages,
    # and asking for them again when they exist is refused.
    import_docx(book, "incoming/roads.docx", "more", front=True)
    result = import_docx(book, "incoming/roads.docx", "later")
    assert result["imported"]["front"] is None
    # Headings the book already has get new IDs: the same file imported three times.
    later = (book / "manuscript/later.md").read_text()
    assert "{#contents-3}" in later and "{#the-north-road-3}" in later
    meta = json.loads((book / "manuscript/book.json").read_text())
    assert list(meta["chapters"]) == ["front", "roads", "more", "later"]
    with pytest.raises(LayoutError) as err:
        import_docx(book, "incoming/roads.docx", "again", front=True)
    assert err.value.detail["code"] == "exists"


def test_a_title_page_without_an_author(tmp_path):
    from kernfinch.edition.manuscript import import_docx

    book = empty_book(tmp_path)
    data = json.loads((book / "manuscript/book.json").read_text())
    del data["author"]
    (book / "manuscript/book.json").write_text(json.dumps(data))
    assert import_docx(book, "incoming/roads.docx", "roads")["ok"]


@pytest.mark.parametrize(
    "title, line, folded",
    [
        ("Winter Roads", "Gazetteer Series • Book 2", True),
        ("Winter Roads", None, True),
        # Another title, or a long paragraph under it, keeps the Word page as a chapter.
        ("Summer Roads", "Gazetteer Series • Book 2", False),
        ("Winter Roads", "The roads run north. " * 6, False),
    ],
)
def test_a_word_title_page_joins_the_front_title_page(tmp_path, title, line, folded):
    from kernfinch.edition.manuscript import import_docx
    from kernfinch.edition.printpdf import compose_edition

    book = empty_book(tmp_path)
    wordfile.write(
        book / "incoming/titled.docx",
        wordfile.paragraph(title, style="Title"),
        *([wordfile.paragraph(line)] if line else []),
        wordfile.paragraph("The North Road", style="Heading1"),
        wordfile.paragraph("It runs to the coast."),
    )
    result = import_docx(book, "incoming/titled.docx", "roads", split=True)
    names = [c["name"] for c in result["imported"]["chapters"]]
    meta = json.loads((book / "manuscript/book.json").read_text())
    assert names == (["roads-01"] if folded else ["roads-01", "roads-02"])
    assert meta.get("descriptor") == (line if folded and line else None)
    e, _ = compose_edition(book)
    if folded and line:
        words = [w for op in e.pages[0].box.ops if op[0] == "line" for *_, w in op[6]]
        assert "GAZETTEER" in words


TIDES = [["Point", "Metres"], ["Slipway", "4.25"], ["Wall", "12"], ["Steps", "3.1"]]


def export_table(root, body=None, **table):
    """(composed page, exported parts, cells by (row, column), what was left out) of a page
    with one table."""
    value = dict(kind="table", style="folio", rows=TIDES, x=42, y=300, w=180, h=160) | table
    doc = edit(
        Document.model_validate(starter()),
        Batch(
            edits=[
                dict(kind="item", id="body", set={"h": 120}),
                *([dict(kind="style", id="folio", set=body)] if body else []),
                dict(op="add", kind="item", id="tides", into="opening", value=value),
            ]
        ),
    )
    data, manifest = export(doc, root)
    assert manifest["checks"]["text_readback"] == "ok" and not manifest["issues"]
    _, trees = parts(data)
    table = next(t for tree in trees.values() for t in tree.iter("Table"))
    cells = {tuple(map(int, c.get("Name").split(":")))[::-1]: c for c in table.iter("Cell")}
    assert len(cells) == len(value["rows"]) * 2
    left_out = {e["what"]: e["count"] for e in manifest["left_out"] if "table" in e["what"]}
    return compose(doc, root), trees, cells, left_out


def edges(cell, side):
    return cell.get(f"{side}EdgeStrokeWeight"), cell.get(f"{side}EdgeStrokeColor")


def test_idml_table_without_a_rule_has_no_lines(tmp_path):
    """InDesign draws a black line on every edge that does not say otherwise."""
    _, trees, cells, _ = export_table(tmp_path)
    table = next(t for tree in trees.values() for t in tree.iter("Table"))
    for side in ("Top", "Left", "Bottom", "Right"):
        assert {edges(c, side) for c in cells.values()} == {("0", None)}
        assert table.get(f"{side}BorderStrokeWeight") == "0"
    assert {c.get("FillColor") for c in cells.values()} == {None}


def test_idml_table_carries_its_rules_and_bands(tmp_path):
    _, trees, cells, left_out = export_table(
        tmp_path, rule="accent", band="ink", align=["left"] * 2
    )
    table = next(t for tree in trees.values() for t in tree.iter("Table"))
    # The proof draws a line under every row, heavier under the header, and none between columns.
    below = [("0.85", "Color/accent")] + [("0.32", "Color/accent")] * 3
    for (r, _), cell in cells.items():
        assert edges(cell, "Bottom") == below[r]
        # Two rows share an edge, so the row below has to agree about it.
        assert edges(cell, "Top") == (below[r - 1] if r else ("0", None))
        assert edges(cell, "Left") == edges(cell, "Right") == ("0", None)
        assert cell.get("FillColor") == ("Color/ink" if r % 2 else None)
    assert table.get("TopBorderStrokeWeight") == "0"
    assert table.get("BottomBorderStrokeWeight") == "0.32"
    assert table.get("BottomBorderStrokeColor") == "Color/accent"
    assert left_out == {}


@pytest.mark.parametrize(
    "table",
    [
        {},
        dict(align=["right", "left"]),
        dict(align=["left", "right"]),
        dict(padding=8, header_style="body"),
    ],
)
@pytest.mark.parametrize("body", [None, dict(indent=9, left=5, right=4, before=3, after=6)])
def test_idml_table_text_sits_where_kernfinch_sets_it(tmp_path, table, body):
    """Kernfinch sets cells by column, not by the alignment and indents of their style."""
    plan, trees, cells, _ = export_table(tmp_path, body, **table)
    styles = {s.get("Self"): s for s in trees["Resources/Styles.xml"].iter("ParagraphStyle")}
    widths, heights = (plan.tables["tides"][k] for k in ("widths", "row_heights"))
    lines = {
        (line.source["row"] - 1, line.source["column"] - 1): line for line in plan.lines[1, "tides"]
    }
    assert lines.keys() == cells.keys()
    for (r, c), cell in cells.items():
        paragraph = cell.find("ParagraphStyleRange")
        style = styles[paragraph.get("AppliedParagraphStyle")]

        def value(name):
            return paragraph.get(name) or style.get(name)

        assert float(value("SpaceBefore")) == float(value("SpaceAfter")) == 0
        for side in ("Top", "Bottom"):
            assert float(cell.get(f"{side}Inset")) == table.get("padding", 3)
        line = lines[r, c]
        # From the top of the row, whatever the font: InDesign's default follows its ascent.
        assert cell.get("FirstBaselineOffset") == "FixedHeight"
        offset = float(cell.get("TopInset")) + float(cell.get("MinimumFirstBaselineOffset"))
        assert 300 + sum(heights[:r]) + offset == pytest.approx(line.baseline, abs=0.01)
        left = 42 + sum(widths[:c])
        if value("Justification") == "LeftAlign":
            x = left + float(cell.get("LeftInset"))
            x += float(value("LeftIndent")) + float(value("FirstLineIndent"))
        else:
            assert value("Justification") == "RightAlign"
            x = left + widths[c] - float(cell.get("RightInset")) - float(value("RightIndent"))
            x -= line.run.width
        assert x == pytest.approx(line.x, abs=0.05)


def test_idml_table_keeps_its_place_and_row_heights(tmp_path):
    """Both seen in InDesign: a row without a minimum height shrinks to its text, and the
    indents of the paragraph that holds a table move the whole table."""
    plan, trees, *_ = export_table(tmp_path, dict(indent=9, left=5, right=4), padding=8)
    story = next(t for t in trees.values() if next(t.iter("Table"), None) is not None)
    rows = [(float(r.get("MinimumHeight")), r.get("AutoGrow")) for r in story.iter("Row")]
    assert rows == [(h, "true") for h in plan.tables["tides"]["row_heights"]]
    holder = story.find("Story/ParagraphStyleRange")
    assert holder.get("Justification") == "LeftAlign"
    for name in ("FirstLineIndent", "LeftIndent", "RightIndent"):
        assert holder.get(name) == "0"


def test_idml_full_table_has_room_for_its_last_line(tmp_path):
    """InDesign hides the last row of a table whose bottom line reaches past the frame."""

    def frame(h):
        _, trees, *_ = export_table(tmp_path, rule="accent", h=h)
        story = next(n for n, t in trees.items() if next(t.iter("Table"), None) is not None)
        frame = next(
            f
            for f in trees["Spreads/Spread_sp1.xml"].iter("TextFrame")
            if story == f"Stories/Story_{f.get('ParentStory')}.xml"
        )
        ends = [float(p.get("Anchor").split()[1]) for p in frame.iter("PathPointType")]
        return min(ends), max(ends)

    # Four rows of 20 pt.
    assert frame(80) == (300, 380.5)
    assert frame(160) == (300, 460)


def test_idml_manifest_names_decimal_columns(tmp_path):
    """The points line up through indents, which do not follow a value changed in InDesign."""
    loss = "table columns lined up on the decimal point with indents, not a decimal tab"
    assert export_table(tmp_path)[-1] == {loss: 1}
    assert export_table(tmp_path, align=["left", "right"])[-1] == {}
