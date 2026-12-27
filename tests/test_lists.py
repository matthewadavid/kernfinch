"""Nested lists, automatic numbering and hanging labels in the book engine."""

import shutil
from pathlib import Path

import pytest

from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import list_label, read_blocks
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"

LIST = """Before you set out, check three things.

1. The tide table, for the hour of low water and how long the flats stay open after it, which is never as long as visitors expect.
1. The weather:
   - wind from the east, which holds the water back and gives you an extra half hour on the flats;
   - wind from the west:
     1. watch the creek mouths first;
     1. then the old street.
1. The lamp.

A paragraph ends the list.

4. Carry on at four.
5. Five."""


def items(text):
    return [
        (b.kind, b.attr["level"], b.attr.get("label"), b.text)
        for b in read_blocks(text, "c")
        if b.kind in ("bullet", "number")
    ]


def test_lists_nest_and_count():
    assert [(k, level, label) for k, level, label, _ in items(LIST)] == [
        ("number", 0, "1."),
        ("number", 0, "2."),
        ("bullet", 1, None),
        ("bullet", 1, None),
        ("number", 2, "i."),
        ("number", 2, "ii."),
        ("number", 0, "3."),
        ("number", 0, "4."),
        ("number", 0, "5."),
    ]
    # The written number is not part of the text.
    assert items(LIST)[0][3].startswith("The tide table")
    # Star bullets and 1) numbers read too.
    assert [x[:3] for x in items("* one\n1) two\n2) three")] == [
        ("bullet", 0, None),
        ("number", 0, "1."),
        ("number", 0, "2."),
    ]
    assert [list_label(n, 1) for n in (1, 26, 27)] == ["a.", "z.", "aa."]
    assert [list_label(n, 2) for n in (4, 9, 14)] == ["iv.", "ix.", "xiv."]


def test_lists_nest_three_levels_at_most():
    with pytest.raises(LayoutError) as fail:
        read_blocks("- a\n  - b\n    - c\n      - d", "c")
    assert fail.value.detail["code"] == "list"


@pytest.fixture
def source(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "source")
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + "\n## Walking the wall\n\n" + LIST + "\n")
    return root


def test_labels_hang_and_wrapped_lines_align(source):
    assert produce(source)["ok"]
    e, _ = compose_edition(source)
    lines = [op for p in e.pages for op in p.box.ops if op[0] == "line"]

    def line(word):
        return next(op for op in lines if any(w == word for _, _, w in op[6]))

    tide, wrapped = line("table,"), line("expect.")
    label = next(op for op in lines if [w for _, _, w in op[6]] == ["1."] and op[2] == tide[2])
    # The label ends before the text on the first line's baseline, and the second line
    # starts where the text does, not under the label.
    assert label[1] + label[7] < tide[1] - 4
    assert abs(wrapped[1] - tide[1]) < 0.01
    # Each level steps in.
    east, creek = line("wind"), line("watch")
    assert tide[1] < east[1] < creek[1]
    roman = next(op for op in lines if [w for _, _, w in op[6]] == ["ii."])
    assert roman[1] + roman[7] < line("then")[1]
    labels = [op[6][0][2] for op in lines if len(op[6]) == 1 and op[6][0][2][:-1].isdigit()]
    assert labels == ["1.", "2.", "3.", "4.", "5."]


def test_a_list_ends_with_the_space_it_starts_with(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\n\nAlpha opens.\n\nBravo follows.\n\n- Charlie item.\n- Delta item.\n\n"
        + "Echo closes.\n\nFoxtrot leads in.\n\n> Golf quoted.\n\nHotel closes.\n"
    )
    e, _ = compose_edition(root)
    y = {
        op[6][0][2]: (p.number, op[2])
        for p in e.pages
        for op in p.box.ops
        if op[0] == "line"
        and op[6]
        and op[6][0][2] in "Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel".split()
    }
    assert len({page for page, _ in y.values()}) == 1
    y = {k: v for k, (_, v) in y.items()}
    paragraph = y["Bravo"] - y["Alpha"]
    # Into and out of a list or quotation are the paragraph step; items sit closer.
    assert y["Charlie"] - y["Bravo"] == pytest.approx(paragraph)
    assert y["Delta"] - y["Charlie"] < paragraph
    assert y["Echo"] - y["Delta"] == pytest.approx(paragraph)
    assert y["Golf"] - y["Foxtrot"] == pytest.approx(paragraph)
    assert y["Hotel"] - y["Golf"] == pytest.approx(paragraph)
