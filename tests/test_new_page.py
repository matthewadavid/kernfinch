"""Headings within a section that start a new page."""

import random

import pytest
from test_two_columns import book, columns, prose

from kernfinch.edition.incremental import Session
from kernfinch.edition.intake import ingest
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.source import read_blocks
from kernfinch.edition.templates import plan
from kernfinch.model import LayoutError

LAYOUTS = ["expedition", "atlas", "gothic"]


def text(count=1, words=60, seed=3):
    r = random.Random(seed)
    return "\n\n".join(prose(r, words) for _ in range(count))


def chapter(tmp_path, *parts, seed=1):
    root = book(tmp_path, seed)
    (root / "manuscript/02_marks.md").write_text("# The wall {#marks}\n\n" + "\n\n".join(parts))
    return root


def lines(e, n):
    """The text on page n within the margins, in the order it was set."""
    page = e.pages[n - 1]
    return [
        "".join(str(run[2]) for run in op[6])
        for op in page.box.ops
        if op[0] == "line" and e.d.top - 1 <= op[2] <= e.limit
    ]


def tops(e, key):
    """The page of a heading, and whether nothing is set above it there."""
    n = e.anchors[key]
    return n, e.pages[n - 1].anchors[0] == key


@pytest.mark.parametrize("level", ["##", "###"])
@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_heading_starts_a_new_page(tmp_path, layout, level):
    parts = [text(4), f'{level} The keeper {{#keeper page="new"}}', text(3, seed=4)]
    parts += [f'{level} The bell {{#bell page="new"}}', text(2, seed=5)]
    root = chapter(tmp_path, *parts)
    e, report = compose_edition(root, plan(layout).patch())
    assert not report["issues"]
    first = e.anchors["marks"]
    assert [tops(e, k) for k in ("keeper", "bell")] == [(first + 1, True), (first + 2, True)]
    # Neither the page the author ended nor the one after it is reported as a fault.
    assert not [r for r in report["sparse_pages"] if r["page"] in (first, first + 1)]
    plain = (root / "manuscript/02_marks.md").read_text().replace(' page="new"', "")
    (root / "manuscript/02_marks.md").write_text(plain)
    e, _ = compose_edition(root, plan(layout).patch())
    assert e.anchors["keeper"] == first


def test_columns_above_and_below_the_new_page_are_evened(tmp_path):
    root = chapter(tmp_path, text(5), '## The keeper {#keeper page="new"}', text(4, seed=4))
    e, _ = compose_edition(root, plan("expedition").patch())
    here = [n for n in (e.anchors["marks"], e.anchors["keeper"])]
    pages = [row for row in columns(e) if row[0].number in here]
    assert len(pages) == 2
    for _, left, right in pages:
        assert left and right
        assert abs(left[-1][2] - right[-1][2]) < 45


@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_heading_directly_above_goes_along(tmp_path, layout):
    parts = [text(3), "## The crew {#crew}", '### The keeper {#keeper page="new"}', text(2)]
    e, _ = compose_edition(chapter(tmp_path, *parts), plan(layout).patch())
    assert tops(e, "crew") == (e.anchors["marks"] + 1, True)
    assert e.anchors["keeper"] == e.anchors["crew"]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_page_that_holds_only_titles_counts_as_new(tmp_path, layout):
    parts = ['## The keeper {#keeper page="new"}', text(3)]
    e, _ = compose_edition(chapter(tmp_path, *parts), plan(layout).patch())
    assert e.anchors["keeper"] == e.anchors["marks"]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_heading_that_would_start_a_page_leaves_no_empty_one(tmp_path, layout):
    for words in range(150, 1150, 50):
        root = tmp_path / str(words)
        root.mkdir()
        parts = [text(words // 50, 50), '## The keeper {#keeper page="new"}', text(2)]
        e, _ = compose_edition(chapter(root, *parts), plan(layout).patch())
        n, first = tops(e, "keeper")
        assert first and lines(e, n - 1)


def test_a_stat_block_and_a_portrait_follow_the_heading(tmp_path):
    stat = ':::statblock {page="flow"}\nname: Quay Rat\ntype: Small Beast\nAC: 12\nHP: 9 (2d6)\n'
    stat += "abilities: 7 (−2) 15 (+2) 12 (+1) 2 (−4) 10 (+0) 4 (−3)\n### Actions\n"
    stat += "***Bite.*** The rat bites.\n:::"
    parts = [text(2)]
    for name in ("one", "two", "three"):
        parts += [f'### Hand {name} {{#{name} page="new"}}', text(2), stat]
    e, report = compose_edition(chapter(tmp_path, *parts), plan("expedition").patch())
    assert not report["issues"]
    first = e.anchors["marks"]
    assert [tops(e, k) for k in ("one", "two", "three")] == [(first + i, True) for i in (1, 2, 3)]


def test_a_rebuild_in_one_session_gives_the_same_pages(tmp_path):
    root = chapter(tmp_path, text(3), '## The keeper {#keeper page="new"}', text(3))
    fresh = compose_edition(root, plan("expedition").patch())[1]
    session = Session()
    for _ in range(2):
        assert session.compose(root, plan("expedition").patch()) == fresh


@pytest.mark.parametrize(
    "typed", ['# One {#one page="new"}', '## Two {page="next"}', "### Three {page=flow}"]
)
def test_other_values_say_what_to_write(typed):
    with pytest.raises(LayoutError, match="page="):
        read_blocks(typed, "file.md")


def test_sections_with_a_fixed_page_say_so(tmp_path):
    root = book(tmp_path, 1)
    path = root / "manuscript/02_marks.md"
    head = '# The makers {#makers family="copyright"}\n\nWords.\n\n'
    path.write_text(path.read_text() + "\n\n" + head + '## Thanks {page="new"}\n\nWords.\n')
    with pytest.raises(LayoutError, match="cannot start a new page here"):
        compose_edition(root, plan("expedition").patch())


def test_import_keeps_the_request(tmp_path):
    path = tmp_path / "book.md"
    path.write_text(f'# The wall\n\n{text(2)}\n\n## The keeper {{page="new"}}\n\n{text(2)}\n')
    root = tmp_path / "project"
    ingest([path], root, title="The Wall", author="A. Keeper")
    found = [v for f in (root / "manuscript").glob("*.md") for v in f.read_text().split("\n")]
    assert any(v.startswith("## The keeper") and 'page="new"' in v for v in found)


def test_a_heading_in_a_box_says_so(tmp_path):
    box = '::: sidebar\n### The keeper {page="new"}\n\nWords.\n:::'
    with pytest.raises(LayoutError, match="in a box cannot start a new page"):
        compose_edition(chapter(tmp_path, text(1), box), plan("expedition").patch())
