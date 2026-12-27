"""Footnotes at the foot of the page and endnotes at the end of each chapter."""

import json
import shutil
from pathlib import Path

import pytest

from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"
WORDS = "The wall keeps a record of every tide that reached it, in salt and in green. " * 6


@pytest.fixture
def source(tmp_path):
    return shutil.copytree(DEMO, tmp_path / "source")


def add(root, text):
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + "\n" + text + "\n")


def cited(count):
    body = "\n\n".join(f"{WORDS}Mark {i}.[^n{i}]" for i in range(1, count + 1))
    notes = "\n\n".join(
        f"[^n{i}]: Note {i}, from the keeper's book, copied in the hand of the time."
        for i in range(1, count + 1)
    )
    return body + "\n\n" + notes


def page_text(page):
    return "".join(w for op in page.box.ops if op[0] == "line" for _, _, w in op[6])


def test_footnotes_sit_on_the_page_of_their_marker(source):
    add(source, cited(9))
    result = produce(source)
    assert result["ok"]
    report = result["report"]
    notes = report["footnotes"]
    assert [n["id"] for n in notes] == [f"n{i}" for i in range(1, 10)]
    assert {n["mode"] for n in notes} == {"foot"}
    e, _ = compose_edition(source)
    for i, n in enumerate(notes, 1):
        text = page_text(e.pages[n["page"] - 1])
        assert f"Note{i}," in text and f"Mark{i}." in text
    # Reserved space is respected: no body line enters the note area.
    for p in e.pages:
        if p.notes:
            size = max(op[3] for _, box in p.notes for op in box.ops if op[0] == "line")
            body = [
                op for op in p.box.ops if op[0] == "line" and size < op[3] < 12 and op[2] < e.limit
            ]
            assert body and max(op[2] for op in body) < e.limit - p.foot


def test_endnotes_follow_the_chapter(source):
    add(source, cited(3))
    report = produce(source, design={"notes": "end"})["report"]
    assert [n["mode"] for n in report["footnotes"]] == ["end"] * 3
    e, _ = compose_edition(source, {"notes": "end"})
    last = page_text(e.pages[report["footnotes"][-1]["page"] - 1])
    assert "NOTES" in last.upper() and "3.Note3," in last
    assert not any(p.notes for p in e.pages)


@pytest.mark.parametrize(
    "text, message",
    [
        ("Unknown.[^x]", "no definition"),
        ("Plain.\n\n[^x]: Never cited.", "never cited"),
        ("Twice.[^x] Again.[^x]\n\n[^x]: Once.", "once"),
        ("[^x]: One.\n\n[^x]: Two.\n\nText.[^x]", "Duplicate"),
        ("Text.[^x]\n\n[^x]: Inner.[^y]\n\n[^y]: Deep.", "cannot cite"),
    ],
)
def test_footnote_errors(source, text, message):
    add(source, text)
    with pytest.raises(LayoutError) as fail:
        produce(source)
    assert fail.value.detail["code"] == "footnote" and message in str(fail.value)


def body_lines(e, p):
    """Body and table lines on a page, leaving out the notes and the folio."""
    size = max(op[3] for _, box in p.notes for op in box.ops if op[0] == "line")
    return [op for op in p.box.ops if op[0] == "line" and size < op[3] < 12 and op[2] < e.limit]


TABLE = (
    "Table: Marks on the wall[^cap]\n"
    "| Mark | Height[^head] |\n|---|---|\n"
    + "".join(
        f"| Mark {i}{'[^r' + str(i) + ']' if i in (3, 38) else ''} | {i}.5 m |\n"
        for i in range(1, 46)
    )
    + "\n"
    + "\n\n".join(f"[^{k}]: Note{k}, from the harbour book." for k in ("cap", "head", "r3", "r38"))
)


def test_table_footnotes_go_on_the_page_of_their_row(source):
    add(source, TABLE)
    result = produce(source)
    assert result["ok"]
    report = result["report"]
    notes = {n["id"]: n["page"] for n in report["footnotes"]}
    assert {n["mode"] for n in report["footnotes"]} == {"foot"}
    rows = report["tables"]
    [table] = [t for t in rows.values() if t["rows"] == 45]
    first, last = table["placements"][0], table["placements"][-1]
    assert first != last, "the table should run onto a second page"
    # Caption and header notes go with the first part; row notes with their rows.
    assert notes["cap"] == notes["head"] == notes["r3"] == first
    assert notes["r38"] == table["placements"][37] == last
    e, _ = compose_edition(source)
    for key, page in notes.items():
        p = e.pages[page - 1]
        text = "".join(
            w for _, box in p.notes for op in box.ops if op[0] == "line" for _, _, w in op[6]
        )
        assert f"Note{key}," in text
        assert max(op[2] for op in body_lines(e, p)) < e.limit - p.foot
    ends = produce(source, design={"notes": "end"})["report"]["footnotes"]
    assert [n["id"] for n in ends] == ["cap", "head", "r3", "r38"]


BOXES = """The keeper wrote it down every night.[^body]

:::dm
The ring is iron and older than the wall.[^dm]
:::

:::aside
Nobody now alive has seen the lowest mark dry.[^aside]
:::

[^body]: Notebody, in pencil.
[^dm]: Notedm, from the survey.
[^aside]: Noteaside, by the harbour master."""


def test_box_footnotes_go_on_the_page_of_the_box(source):
    add(source, BOXES)
    result = produce(source)
    assert result["ok"]
    report = result["report"]
    assert [n["id"] for n in report["footnotes"]] == ["body", "dm", "aside"]
    e, _ = compose_edition(source)
    for n in report["footnotes"]:
        p = e.pages[n["page"] - 1]
        text = "".join(
            w for _, box in p.notes for op in box.ops if op[0] == "line" for _, _, w in op[6]
        )
        body = "".join(w for op in p.box.ops if op[0] == "line" for _, _, w in op[6])
        assert f"Note{n['id']}," in text
        mark = {"body": "night.", "dm": "wall.", "aside": "dry."}[n["id"]]
        assert mark in body
        assert max(op[2] for op in body_lines(e, p)) < e.limit - p.foot


def test_footnotes_in_headings_need_endnotes(source):
    add(source, "## The lowest mark[^h]\n\nText.\n\n[^h]: The heading note.")
    with pytest.raises(LayoutError) as fail:
        produce(source)
    assert fail.value.detail["code"] == "footnote" and "endnotes" in str(fail.value)
    assert produce(source, design={"notes": "end"})["ok"]


def test_footnotes_keep_their_space_beside_a_half_page_picture(tmp_path):
    # Art direction grows a half-page picture into free space; it must not take the notes'.
    root = shutil.copytree(Path(__file__).parent / "fixtures/lantern-tide", tmp_path / "book")
    lamp = root / "manuscript/01_lamp.md"
    text = lamp.read_text()
    text = text.replace("drainage board passed", "drainage board[^board] passed", 1)
    text = text.replace(
        "mostly as eggs.",
        "mostly as eggs.[^eggs]\n\n[^board]: The Hollin Level Drainage Board, constituted 1842, "
        "dissolved in all but name by 1931.\n\n[^eggs]: Six a week in a good year, by the "
        "keeper's own count, and none at all in the winter of the flood.",
        1,
    )
    lamp.write_text(text)
    result = produce(root)
    assert result["ok"] and result["report"]["issues"] == []
    assert [n["page"] for n in result["report"]["footnotes"]] == [12, 12]


NAMES = ("Zebra", "Yak", "Xerus")


def compose(root, text):
    """Compose one chapter, and give each footnote's page and the page of its marker. The
    text cites notes a, b and c after the words mark-a, mark-b and mark-c."""
    (root / "manuscript").mkdir(parents=True, exist_ok=True)
    notes = "\n\n".join(
        f"[^{k}]: {name} note." for k, name in zip("abc", NAMES) if f"[^{k}]" in text
    )
    (root / "manuscript/c.md").write_text(f"# A {{#a}}\n\n{text}\n\n{notes}\n")
    meta = dict(title="T", author="A", chapters={"c": {}}, parts=[])
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    (root / "system.json").write_text(json.dumps(dict(version="1.1")))
    e, report = compose_edition(root)
    assert report["issues"] == []
    marks, drawn = {}, {}
    for page in e.pages:
        words = page_text(page)
        foot = "".join(
            w for _, box in page.notes for op in box.ops if op[0] == "line" for _, _, w in op[6]
        )
        for k, name in zip("abc", NAMES):
            if f"mark{k}" in words:
                marks[k] = page.number
            if name in foot:
                drawn[k] = page.number
        if page.notes:
            assert max(op[2] for op in body_lines(e, page)) < e.limit - page.foot
    assert {n["id"]: n["page"] for n in report["footnotes"]} == drawn
    return drawn, marks


def row(*cells):
    return "| Mark | Notes |\n|---|---|\n| First | Short. |\n| " + " | ".join(cells) + " |\n"


@pytest.mark.parametrize(
    "text,pages",
    [
        # One long cell over three pages, with a note on each.
        (row("x", f"marka[^a] {WORDS * 18}markb[^b] {WORDS * 14}markc[^c] end."), 3),
        # Notes in both cells: the later cell's first note comes before the earlier cell's.
        (row(f"{WORDS * 5}marka[^a]", f"markb[^b] {WORDS * 24}markc[^c]"), 3),
        # The marker is in the last line of the row.
        (row("x", f"{WORDS * 20}marka[^a]"), 1),
    ],
)
def test_a_broken_row_takes_each_note_with_its_marker(tmp_path, text, pages):
    drawn, marks = compose(tmp_path, text)
    assert drawn == marks and len(set(drawn.values())) == pages


def test_a_note_that_does_not_fit_moves_with_its_line(tmp_path):
    # Step the marker's line down past the foot of the first page.
    lead = "The wall keeps a record of every tide that ever reached it. "
    pages = []
    for count in range(54, 66):
        text = row("x", f"{lead * count}marka[^a] {WORDS * 12}")
        drawn, marks = compose(tmp_path / str(count), text)
        assert drawn == marks
        pages.append(marks["a"])
    assert pages == sorted(pages) and set(pages) == {1, 2}


def test_a_typed_raised_digit_is_not_a_marker(tmp_path):
    # The typed digit is on the first page and the marker on a later one.
    typed = f"About 10¹ lamps, or 10¹² in a storm. {WORDS * 8}marka[^a] end."
    drawn, marks = compose(tmp_path / "text", f"{WORDS * 4}\n\n{typed}")
    assert drawn == marks == {"a": 2}
    drawn, marks = compose(tmp_path / "row", row("x", typed.replace(WORDS, WORDS * 2)))
    assert drawn == marks == {"a": 2}
