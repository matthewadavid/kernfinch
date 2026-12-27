"""Novels and story collections: Word import with --literary, and their openings."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from kernfinch import docx
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.printpdf import compose_edition, produce

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/agent_eval"))

import wordfile  # noqa: E402

P = wordfile.paragraph
BREAK = P("", extra='<w:r><w:br w:type="page"/></w:r>')
LONG = (
    "The coach driver would not take me to the house, and he was perfectly pleasant about it. " * 4
)


def novel(tmp_path, *paragraphs, **meta):
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    for path in (book / "manuscript").glob("*.md"):
        path.unlink()
    data = {"title": "The House", "author": "A. Writer", "parts": [], "chapters": {}, **meta}
    (book / "manuscript/book.json").write_text(json.dumps(data))
    (book / "incoming").mkdir()
    wordfile.write(book / "incoming/novel.docx", *paragraphs)
    return book


def text_of(book, name):
    return (book / f"manuscript/{name}.md").read_text()


def words(page):
    return [w for op in page.box.ops if op[0] == "line" for *_, w in op[6]]


def test_a_novel_is_sorted_into_front_pages_and_chapters(tmp_path):
    book = novel(
        tmp_path,
        P("THE HOUSE"),
        P("• • •"),
        P("A. Writer"),
        P("Small Press"),
        BREAK,
        P("Copyright © 2026 by A. Writer"),
        P("No part of this book may be copied without"),
        P("permission of the publisher."),
        P("ISBN 000"),
        BREAK,
        P("For everyone who stayed,"),
        P("and everyone who meant to."),
        P("“Every house is a kind of promise.”"),
        P("— Old saying"),
        BREAK,
        P("CONTENTS"),
        P("CHAPTER ONE 6", style="TOC1"),
        P("CHAPTER ONE", style="Heading1"),
        P("The Road", style="Heading2"),
        P("• • •"),
        P(LONG),
        P("---"),
        P("Later, it rained."),
        P("Chapter Two: The Rain", style="Heading1"),
        P(LONG),
        P("* * *"),
        BREAK,
        P("ABOUT THE AUTHOR"),
        P("A. Writer lives by the sea."),
    )
    result = import_docx(book, "incoming/novel.docx", "ch", literary=True)
    assert result["ok"] and not result["issues"]
    assert [c["running"] for c in result["imported"]["chapters"]] == [
        "The Road",
        "The Rain",
        "About the Author",
    ]
    front = text_of(book, "front")
    assert front.index('"title"') < front.index('"copyright"') < front.index('"dedication"')
    assert "copied without permission of the publisher." in front
    assert "For everyone who stayed,\\\nand everyone who meant to.\n" in front
    assert ":::epigraph\n“Every house is a kind of promise.”\n— Old saying\n:::" in front
    assert "CONTENTS" not in front
    one = text_of(book, "ch-01")
    assert one.startswith('# The Road {#the-road family="literary" kicker="Chapter One"}')
    # The ornament under the heading divides nothing; the one between passages does.
    assert one.count(":::scene") == 1 and "•" not in one and "---" not in one
    two = text_of(book, "ch-02")
    assert 'kicker="Chapter Two"' in two and ":::scene" not in two
    left = {row["what"]: row["count"] for row in result["imported"]["left_out"]}
    assert left['title page line left out: "Small Press"'] == 1
    assert left["contents list entries left out"] == 1
    assert left["ornaments next to a heading or chapter end left out"] == 2


def test_front_pages_that_fit_no_kind_stay_as_a_chapter(tmp_path):
    book = novel(
        tmp_path,
        P("A note on the maps."),
        P(LONG * 3),
        P("Prologue", style="Heading1"),
        P(LONG),
    )
    result = import_docx(book, "incoming/novel.docx", "ch", literary=True)
    assert [c["running"] for c in result["imported"]["chapters"]] == ["The House", "Prologue"]
    assert "A note on the maps." in text_of(book, "ch-01")
    assert "kicker" not in text_of(book, "ch-02")


def test_word_files_without_the_option_keep_their_chapters(tmp_path):
    book = novel(
        tmp_path, P("Chapter One", style="Heading1"), P("* * *"), P(LONG), P("#"), P("On.")
    )
    import_docx(book, "incoming/novel.docx", "ch", split=True)
    one = text_of(book, "ch-01")
    assert one.startswith("# Chapter One {#chapter-one}") and one.count(":::scene") == 1


@pytest.mark.parametrize("text", ["* * *", "***", "• • •", "---", "#", "⁂"])
def test_ornament_paragraphs_are_scene_breaks(text):
    assert docx.scene_break(dict(role="body", text=text))


@pytest.mark.parametrize("text", ["–", "I", "[ – ]", "No.", "", "____", "# 1"])
def test_other_short_paragraphs_are_not(text):
    assert not docx.scene_break(dict(role="body", text=text))


@pytest.mark.parametrize("letter", "IDOMT")
@pytest.mark.parametrize("length", [1, 4, 12])
def test_chapters_can_open_with_any_letter_and_length(tmp_path, letter, length):
    """One, two and three or more lines: no crash, and the initial touches no text."""
    opening = letter + " had been at the house for days" * length
    book = novel(tmp_path, P("One", style="Heading1"), P(opening.strip()), P(LONG))
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    result = produce(book)
    assert result["issues"] == []
    e, _ = compose_edition(book)
    initials = [t for t in e.typography if "initial" in t]
    assert len(initials) == (length > 1)


def test_the_ornament_can_be_changed_or_removed(tmp_path):
    book = novel(tmp_path, P("One", style="Heading1"), P(LONG), subtitle="A Novel")
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    system = json.loads((book / "system.json").read_text())
    seen = {}
    for ornament in ("&", "•", ""):
        (book / "system.json").write_text(json.dumps({**system, "ornament": ornament}))
        e, _ = compose_edition(book)
        seen[ornament] = [w for p in e.pages for w in words(p)]
    assert seen["&"].count("&") == 2 and "&" not in seen["•"] + seen[""]
    assert seen["•"].count("•") == 2 and "•" not in seen[""]


def test_a_long_epigraph_pushes_its_source_down(tmp_path):
    book = novel(tmp_path, P("One", style="Heading1"), P(LONG))
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    path = book / "manuscript/front.md"
    path.write_text(
        path.read_text()
        + f'\n# E {{#e family="epigraph"}}\n\n:::epigraph\n{LONG}\n— A source\n:::\n'
    )
    e, _ = compose_edition(book)
    page = next(p for p in e.pages if p.kind == "epigraph")
    baselines = [op[2] for op in page.box.ops if op[0] == "line"]
    assert len(baselines) > 4 and baselines == sorted(baselines)
    assert min(b - a for a, b in zip(baselines, baselines[1:])) > 12


def test_verse_keeps_its_lines_and_stanzas(tmp_path):
    br = "<w:r><w:br/></w:r>"

    def lines(*texts):
        return P("", extra=br.join(wordfile.run(t) for t in texts))

    book = novel(
        tmp_path,
        P("One", style="Heading1"),
        P(LONG),
        lines("One for the door", "Two for the street", "Three for the stars"),
        lines("Four for the well", "Five for the wall", LONG[:88]),
        P(LONG),
        lines("An address", "split once"),
    )
    result = import_docx(book, "incoming/novel.docx", "ch", literary=True)
    one = text_of(book, "ch-01")
    assert ":::verse\nOne for the door\nTwo for the" in one
    assert "\nThree for the stars\n\nFour for the well\n" in one and one.count(":::verse") == 1
    # A single break in an ordinary paragraph is a space, and is reported.
    assert "An address split once" in one
    left = {row["what"]: row["count"] for row in result["imported"]["left_out"]}
    assert left["line breaks within a paragraph set as spaces"] == 1
    e, _ = compose_edition(book)
    ops = [op for p in e.pages for op in p.box.ops if op[0] == "line"]
    starts = {op[6][0][2].split()[0]: op for op in ops if op[6]}
    assert {"One", "Three", "Four", "Five"} <= set(starts)
    # Stanzas are set apart by more than a line.
    gap = starts["Four"][2] - starts["Three"][2]
    assert gap > (starts["Five"][2] - starts["Four"][2]) * 1.4


def test_verse_can_cite_a_note_and_is_traced(tmp_path):
    from kernfinch.edition.source import Source

    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\n:::verse\nThe keeper counts the boats.[^v]\nThe boats count her.\n:::\n\n[^v]: Trad.\n"
    )
    result = produce(root)
    assert result["issues"] == []
    verse = next(b for _, _, bs in Source(root).chapters for b in bs if b.kind == "verse")
    assert result["report"]["sources"][verse.src]
    assert "Trad." in json.dumps(result["report"]["footnotes"]) or result["report"]["footnotes"]


def test_a_title_style_opens_the_title_page_not_a_dedication(tmp_path):
    book = novel(
        tmp_path,
        P("The House: A Tale", style="Title"),
        P("Small Press"),
        P("One", style="Heading1"),
        P(LONG),
    )
    result = import_docx(book, "incoming/novel.docx", "ch", literary=True)
    assert "dedication" not in text_of(book, "front")
    left = [row["what"] for row in result["imported"]["left_out"]]
    assert 'title page line left out: "The House: A Tale"' in left


def test_a_custom_style_based_on_normal_can_be_verse():
    import io
    import zipfile

    ns = wordfile.NS
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr(
            "word/styles.xml",
            f'<w:styles {ns}><w:style w:type="paragraph" w:styleId="Normal"><w:name w:val="Normal"/>'
            '</w:style><w:style w:type="paragraph" w:styleId="SV"><w:name w:val="Song Verse"/>'
            '<w:basedOn w:val="Normal"/></w:style><w:style w:type="paragraph" w:styleId="B">'
            '<w:name w:val="Body Two"/><w:basedOn w:val="Normal"/></w:style></w:styles>',
        )
    names = docx.style_names(zipfile.ZipFile(data))
    assert names["SV"] == "song verse" and names["B"] == "normal"


def test_a_short_last_page_before_a_closing_blank_is_not_sparse(tmp_path):
    book = novel(
        tmp_path, P("One", style="Heading1"), P(LONG * 12), P("Two", style="Heading1"), P(LONG)
    )
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    result = produce(book)
    assert result["sparse_pages"] == []


def test_the_contents_page_gives_chapter_numbers_a_column(tmp_path):
    book = novel(
        tmp_path,
        P("Chapter One", style="Heading1"),
        P("The Road", style="Heading2"),
        P(LONG),
        P("Chapter Twelve", style="Heading1"),
        P("The House", style="Heading2"),
        P(LONG),
        P("About the Author"),
        P("A. Writer lives by the sea."),
    )
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    e, _ = compose_edition(book)
    page = next(p for p in e.pages if "Contents" in words(p))
    lines = [
        (op[1], op[2], "".join(w for *_, w in op[6])) for op in page.box.ops if op[0] == "line"
    ]
    at = {text: (x, y) for x, y, text in lines}
    road = next(v for k, v in at.items() if k.startswith("TheRoad") or k == "The Road")
    author = next(v for k, v in at.items() if k.startswith("About"))
    number = next(v for k, v in at.items() if k.replace(" ", "") == "CHAPTERONE")
    # Titles line up, with or without a number, and numbers share their baseline.
    assert road[0] == pytest.approx(author[0]) and number[0] < road[0]
    assert number[1] == pytest.approx(road[1])


@pytest.mark.parametrize("letter", "QJOH")
def test_a_large_initial_ends_on_the_last_line_beside_it(tmp_path, letter):
    from kernfinch.typography import face

    book = novel(tmp_path, P("Chapter One", style="Heading1"), P(letter + "u" + LONG))
    import_docx(book, "incoming/novel.docx", "ch", literary=True)
    e, _ = compose_edition(book)
    ops = [op for p in e.pages for op in p.box.ops if op[0] == "line"]
    start, initial = next(
        (n, op) for n, op in enumerate(ops) if op[3] > 30 and op[6][0][2] == letter
    )
    body = sorted({round(op[2], 2) for op in ops[start + 1 : start + 80] if op[2] > 0})
    font = face("roman")[0]
    bounds = font.get_glyph_extents(font.get_nominal_glyph(ord(letter)))
    bottom = initial[2] - (bounds.y_bearing + bounds.height) * initial[3] / font.face.upem
    top = initial[2] - bounds.y_bearing * initial[3] / font.face.upem
    assert min(abs(bottom - y) for y in body) < 0.3
    assert top < bottom - 25
