"""Tables across pages: repeated headers, and rows too tall for one page."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from kernfinch.edition.brands import catalog
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Design, Source
from kernfinch.edition.tables import typeset
from kernfinch.edition.templates import plan
from kernfinch.edition.type import Type, forced
from kernfinch.edition.words import extract, trace
from kernfinch.grid import natural

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"
TALL = "The keeper wrote it all down, every word of it, in the order it happened. " * 70


@pytest.fixture
def source(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "source")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\n## The long record\n\n| Mark | Notes |\n|---|---|\n"
        + f"| Mark 1 | Short. |\n| Mark 2 | {TALL}|\n| Mark 3 | Short. |\n\nAfter the table.\n"
    )
    return root


def page_words(page):
    return [w for op in page.box.ops if op[0] == "line" for _, _, w in op[6]]


def test_a_row_taller_than_half_a_page_breaks_across_pages(source):
    result = produce(source)
    assert result["ok"] and result["report"]["issues"] == []
    [table] = [t for t in result["report"]["tables"].values() if t.get("split_rows")]
    # One placement per manuscript row, though row 2 is in two parts.
    assert len(table["placements"]) == 3
    [split] = table["split_rows"]
    first, second = table["regions"]
    assert split == dict(row=2, page=first["page"])
    assert second["page"] == first["page"] + 1
    assert first["rows"] == [0, 1, 2] and second["rows"] == [0, 2, 3]
    e, _ = compose_edition(source)
    before, after = e.pages[first["page"] - 1], e.pages[second["page"] - 1]
    # The heading stays with the table: the row starts on the same page, under it.
    assert "RECORD" in "".join(page_words(before)).upper()
    # The header repeats, the cut falls between lines and no words are lost or doubled.
    assert page_words(after)[:3] == ["CONTINUED", "MARK", "NOTES"]
    text = " ".join(page_words(before) + page_words(after))
    assert text.count("happened.") == 70 and "After" in page_words(after)
    # Nothing on either page runs past the text area.
    for page in (before, after):
        assert max(op[2] for op in page.box.ops if op[0] == "line") < e.limit + 30


@pytest.mark.parametrize("note", ["", "[^a]"])
def test_a_row_of_almost_a_page_never_stops_the_build(tmp_path, note):
    # Step a row's height past a full page. Where only its spare height overflows, the row
    # gives that up and stays whole; a taller one breaks.
    (tmp_path / "manuscript").mkdir()
    meta = dict(title="T", author="A", chapters={"c": {}}, parts=[])
    (tmp_path / "manuscript/book.json").write_text(json.dumps(meta))
    (tmp_path / "system.json").write_text(json.dumps(dict(version="1.1")))
    words = (
        "The keeper walked along the quay and counted every lantern in the harbour. " * 60
    ).split()
    broken = []
    for count in range(500, 560, 5):
        row = " | ".join(" ".join(words[:n]) for n in (10, 13, count))
        row = f"{row[: row.rindex('|')]}| Note{note} {row[row.rindex('|') + 2 :]}"
        (tmp_path / "manuscript/c.md").write_text(
            f"# A {{#a}}\n\nIntro.\n\n| A | B | C |\n|---|---|---|\n| {row} |\n"
            + ("\n[^a]: Zebra.\n" if note else "")
        )
        e, report = compose_edition(tmp_path)
        assert report["issues"] == []
        [table] = report["tables"].values()
        assert all(r["y"] + r["h"] <= e.limit + 0.01 for r in table["regions"])
        broken.append(bool(table.get("split_rows")))
        assert len(table["regions"]) == 1 + broken[-1]
    assert set(broken) == {False, True}


def test_the_word_audit_reads_a_broken_row_as_one_cell(source, tmp_path):
    out = tmp_path / "out"
    assert produce(source, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    audits = trace(source, report, extract(out / "interior.pdf"))
    [key] = [k for k, t in report["tables"].items() if t.get("split_rows")]
    cells = [a for a in audits if a["source"] == f"{key}/r2c2"]
    assert [c["status"] for c in cells] == ["found"] and len(cells[0]["pages"]) == 2


STYLES = {
    "cell_styles": {
        "label": {"weight": "bold"},
        "total": {"weight": "bold", "fill": "pale"},
        "inverse": {"fill": "ink", "color": "#ffffff", "weight": "bold"},
    },
    "table_styles": {
        "ledger": {
            "header": "plain",
            "header_cells": "inverse",
            "first_column": "label",
            "last_row": "total",
            "rule": "accent",
            "banded": True,
            "band": "#eef3f2",
        },
        "quiet": {"based_on": "ledger", "banded": False, "rule": "none"},
    },
}
LEDGER = (
    '\n## Accounts\n\nTable: Lamp oil {style="STYLE"}\n| Quarter | Gallons |\n|---|---:|\n'
    "| Winter | 14 |\n| Spring | 9 |\n| Summer | 6 |\n| Total | 29 |\n"
)


def styled(tmp_path, style, extra=None):
    root = shutil.copytree(DEMO, tmp_path / style)
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **STYLES, **(extra or {})}))
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + LEDGER.replace("STYLE", style))
    return root


def ledger_rows(root):
    e, _ = compose_edition(root)
    for page in e.pages:
        ops = page.box.ops
        words = [w for op in ops if op[0] == "line" for _, _, w in op[6]]
        if "Lamp" in words:
            return e, page, ops
    raise AssertionError("no ledger page")


def test_a_table_style_sets_cell_faces_fills_and_rules(tmp_path):
    e, page, ops = ledger_rows(styled(tmp_path, "ledger"))
    lines = {op[6][0][2]: op for op in ops if op[0] == "line" and op[6]}
    rects = [op for op in ops if op[0] == "rect"]
    # The header cell is white on ink; the first column and the totals row are bold.
    assert lines["Quarter"][5] == "#ffffff" and lines["Quarter"][6][0][1] == "b"
    assert lines["Winter"][6][0][1] == "b" and lines["14"][6][0][1] == "r"
    assert lines["29"][6][0][1] == "b"
    fills = {r[5] for r in rects}
    assert {e.d.ink, e.d.pale, "#eef3f2", e.d.accent} <= fills


def test_a_style_based_on_another_overrides_only_what_it_sets(tmp_path):
    e, page, ops = ledger_rows(styled(tmp_path, "quiet"))
    rects = [op for op in ops if op[0] == "rect"]
    fills = {r[5] for r in rects}
    # No bands and no rules, but the inherited header and totals fills remain.
    assert "#eef3f2" not in fills and e.d.accent not in fills
    assert {e.d.ink, e.d.pale} <= fills


@pytest.mark.parametrize("style", ["ledger", "quiet"])
def test_a_layout_keeps_what_a_table_style_leaves_out(tmp_path, style):
    root = styled(tmp_path, style)
    before = json.loads(json.dumps(Source(root).design.model_dump()))
    e, r = compose_edition(root, plan("hearth@1", catalog()["ravenwood"]).patch())
    assert not r["issues"]
    kept, own = e.d.table_styles[style], Source(root).design.table_styles[style]
    assert kept.model_fields_set == own.model_fields_set == set(STYLES["table_styles"][style])
    assert Design.model_validate(before).cell_styles["label"].model_fields_set == {"weight"}


def test_the_design_default_table_style_applies_to_every_table(tmp_path):
    root = styled(tmp_path, "ledger", {"table_style": "quiet"})
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text().replace(' {style="ledger"}', ""))
    report = produce(root)["report"]
    assert {t["style"] for t in report["tables"].values()} == {"quiet"}


def test_style_names_must_resolve(tmp_path):
    from kernfinch.model import LayoutError

    with pytest.raises(LayoutError) as caught:
        compose_edition(styled(tmp_path, "missing"))
    assert caught.value.detail["code"] == "table_style"
    # A loop is caught when the design loads, like any other design mistake.
    loop = {"table_styles": {"a": {"based_on": "b"}, "b": {"based_on": "a"}}}
    with pytest.raises(ValueError, match="based on each other in a loop"):
        compose_edition(styled(tmp_path / "loop", "ledger", loop))


def test_a_first_column_style_aligns_only_its_own_cells(tmp_path):
    centred = {"cell_styles": {**STYLES["cell_styles"], "label": {"align": "right"}}}
    e, page, ops = ledger_rows(styled(tmp_path, "ledger", centred))
    lines = {op[6][0][2]: op for op in ops if op[0] == "line" and op[6]}
    # The labels move right inside their column; the header above them stays left.
    assert lines["Winter"][1] > lines["Quarter"][1] + 10


T = "\t"
TABS = (
    '\n## Prices\n\n:::tabs {stops="prices"}\n'
    f"Lamp oil{T}2.80\nWicks, a dozen{T}0.35\nA chimney glass{T}12.50\n:::\n\n"
    ':::tabs {stops="left 30%, right 70% _, center 88%"}\n'
    f"Monday{T}High water{T}06:12{T}Neap\n{T}Low water{T}13:40{T}Spring\n:::\n"
)


def tabbed(tmp_path, text=TABS):
    root = shutil.copytree(DEMO, tmp_path / "tabs")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(
        json.dumps({**system, "tab_sets": {"prices": "decimal 92% ."}})
    )
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + text)
    return root


def line_ops(root, first):
    e, _ = compose_edition(root)
    for page in e.pages:
        ops = page.box.ops
        if any(op[0] == "line" and op[6] and op[6][0][2] == first for op in ops):
            return e, ops, page.x
    raise AssertionError(first)


def test_decimal_stops_line_up_the_decimal_points(tmp_path):
    e, ops, left = line_ops(tabbed(tmp_path), "Lamp")
    prices = [op for op in ops if op[0] == "line" and op[6][0][2] in ("2.80", "0.35", "12.50")]
    assert len(prices) == 3
    # The width before each point differs, but every point lands on the same x.
    points = {round(op[1] + e.t.width_of(op[6][0][2].split(".")[0], op[3]), 2) for op in prices}
    assert len(points) == 1
    assert points.pop() - left == pytest.approx(e.w * 0.92, abs=0.01)


def test_leaders_fill_the_gap_and_fields_land_at_their_stops(tmp_path):
    e, ops, _ = line_ops(tabbed(tmp_path), "Monday")
    dots = [op for op in ops if op[0] == "dot"]
    rules = [op for op in ops if op[0] == "rect" and op[4] == 0.4]
    assert len(dots) > 20 and len(rules) == 2
    lines = {op[6][0][2]: op for op in ops if op[0] == "line" and op[6]}
    # A leading tab leaves the first field empty: "Low" still lands on the 30% stop.
    assert abs(lines["Low"][1] - lines["High"][1]) < 0.01


def test_tab_lines_reach_the_pdf_word_check(tmp_path):
    root = tabbed(tmp_path)
    out = tmp_path / "out"
    assert produce(root, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    audits = trace(root, report, extract(out / "interior.pdf"))
    rows = [a for a in audits if a["kind"] == "tabs"]
    assert len(rows) == 5 and {a["status"] for a in rows} == {"found"}


@pytest.mark.parametrize(
    "text, message",
    [
        (":::tabs\nA\tB\n:::\n", "Give the tab stops"),
        (':::tabs {stops="right 50%"}\nno tab here\n:::\n', "tab characters"),
        (':::tabs {stops="right 60%, left 20%"}\nA\tB\n:::\n', "left to right"),
        (':::tabs {stops="middle 20%"}\nA\tB\n:::\n', "Write each tab stop"),
        (':::tabs {stops="right 50%"}\nA\tB\tC\n:::\n', "more tabs than"),
        (':::tabs {stops="left 5%"}\nA long first field\tB\n:::\n', "runs into"),
    ],
)
def test_tab_mistakes_stop_the_build(tmp_path, text, message):
    from kernfinch.model import LayoutError

    with pytest.raises(LayoutError, match=message):
        compose_edition(tabbed(tmp_path, "\n" + text))


FILLER = "The water came in over the flats, slowly and then all at once, as it always did."
INTRO = {
    "lead-in": "Items for sale:\n\n",
    "heading": "### Items for sale\n\n",
    "both": "### The booth\n\nItems for sale:\n\n",
    "sentence": "### The booth\n\nEvery lamp is brass.\n\n",
}


@pytest.mark.parametrize("kind", sorted(INTRO))
def test_a_heading_or_lead_in_stays_with_its_table(tmp_path, kind):
    """Wherever the table falls, what introduces it starts on the same page."""
    table = "| Item | Price | Note | Use |\n|---|---|---|---|\n" + "".join(
        f"| Lamp {n} | {n}.50 | Brass | Light |\n" for n in range(8)
    )
    for count in range(0, 40, 3):
        root = shutil.copytree(DEMO, tmp_path / f"{kind}{count}")
        path = root / "manuscript/02_marks.md"
        path.write_text(
            path.read_text() + "\n" + f"{FILLER}\n\n" * count + INTRO[kind] + table + "\nAfter.\n"
        )
        report = produce(root)["report"]
        start = [t for t in report["tables"].values() if t["rows"] == 8][0]["placements"][0]
        lines = path.read_text().splitlines()
        intro = [
            report["sources"][f"02_marks:{n}"][-1]
            for n, line in enumerate(lines, 1)
            if line
            in ("Items for sale:", "Every lamp is brass.", "### Items for sale", "### The booth")
        ]
        assert intro and set(intro) == {start}, (count, intro, start)


LONG = (
    "The keeper wrote down every tide, every wind and every boat that passed the light, "
    "and the book grew heavy on its shelf beside the stair. "
) * 3


@pytest.mark.parametrize("count", [14, 15])
def test_balancing_facing_pages_never_strands_a_heading(tmp_path, count):
    from kernfinch.edition.source import Source

    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    sections = "".join(f"{LONG}\n\n### Section {k}\n\n{LONG}\n\n" for k in range(count))
    path.write_text(path.read_text() + "\n" + sections)
    report = produce(root)["report"]
    blocks = [b for _, _, items in Source(root).chapters for b in items]
    sources = report["sources"]
    parted = [
        b.src
        for b, after in zip(blocks, blocks[1:])
        if b.kind in ("h2", "h3") and sources[b.src][-1] != sources[after.src][0]
    ]
    assert parted == []
    # Without the guard, balancing would have moved this paragraph and left its heading.
    reasons = [t.get("reason") for t in report["spreads"]["trials"]]
    assert "A heading would be left at a page foot" in reasons


def test_a_table_style_can_rule_between_columns(tmp_path):
    styles = {**STYLES["table_styles"], "grid": {"based_on": "ledger", "column_rule_weight": 0.5}}
    e, page, ops = ledger_rows(styled(tmp_path, "grid", {"table_styles": styles}))
    upright = [op for op in ops if op[0] == "rect" and op[3] == 0.5 and op[5] == e.d.accent]
    # One rule between the two columns in each of the five rows, each the row's full height.
    assert len(upright) == 5 and len({round(op[1], 2) for op in upright}) == 1
    heights = sorted(op[4] for op in upright)
    assert heights[0] > 10
    _, _, plain = ledger_rows(styled(tmp_path, "ledger"))
    assert not [op for op in plain if op[0] == "rect" and op[3] == 0.5]


def typed(design=None):
    d = Design(version="1.1", composer="quality", finish_pages=True, **(design or {}))
    return Type(SimpleNamespace(design=d))


def ends(t, text, width):
    layout = t.wrap(text, width, 9.2, "r", 0, 0, "left", 0, True)
    return ["".join(w for _, w in words[-1]) for words, *_ in layout], forced(layout)


def test_a_long_word_in_a_cell_breaks_where_a_reader_expects_it():
    t = typed()
    assert ends(t, "Commune/Divination", 62) == (["Commune/", "Divination"], False)
    assert ends(t, "**Commune**/Divination", 62)[0] == ["Commune/", "Divination"]
    assert ends(t, "Arrogant-Diplomatic", 58) == (["Arrogant-", "Diplomatic"], False)
    lines, cut = ends(t, "(consequences).", 48)
    assert lines[0] in ("(con-", "(conse-", "(consequen-") and not cut
    # No syllable fits: any place will do, and the column search looks for a wider column.
    assert ends(t, "Xzqwrtpsdfgk", 30)[1]


def test_a_flowing_table_gives_narrow_columns_what_they_need():
    rows = [["d6", "What the keeper finds"]]
    rows += [
        [str(n), "A bell that has not rung since the winter, with a rope of hair"]
        for n in range(1, 7)
    ]
    width = 370
    for mode, most in (("preserve", 12), ("flow", 6)):
        t = typed(dict(table_mode=mode))
        widths, boxes, extra = typeset(t, rows, width, 9.2, "x:1", ["auto", "auto"])
        assert sum(widths) == pytest.approx(width)
        lines = sum(len([op for op in b.ops if op[0] == "line"]) - 1 for b in boxes[1:])
        assert lines <= most
        if mode == "flow":
            assert widths[0] < 80 and extra["heading"] == "caps"
            assert {round(b.h, 1) for b in boxes[1:]} == {round(9.2 * 1.16 + 5, 1)}


def test_a_flowing_table_starts_from_the_widths_of_its_text():
    rows = [["Roll", "DC", "Ability", "What happens in the hall"]]
    text = "A bell that has not rung since the winter, with a rope of hair"
    rows += [[str(n), "12", "Dexterity", text] for n in range(1, 7)]
    t = typed(dict(table_mode="flow"))
    widths, boxes, _ = typeset(t, rows, 370, 9.2, "x:1", ["auto"] * 4)
    # The three short columns stay narrow, so that the text needs only two lines.
    assert widths[3] > 230 and sum(widths[:3]) < 140
    assert sum(len([op for op in b.ops if op[0] == "line"]) for b in boxes[1:]) == 24


def test_natural_widths():
    assert natural([20, 30, 400], 300) == [20, 30, 250]
    assert natural([20, 300, 400], 320) == [20, 150, 150]
    assert natural([20, 40], 100) == [40, 60]
