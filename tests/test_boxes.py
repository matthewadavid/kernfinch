"""Boxes with a title, lists and tables, the boxes of other tools, stat blocks in a column
and typed quotation marks."""

import json
import random
import re

import pytest
from test_two_columns import book, prose

from kernfinch.edition.boxes import passages, rich
from kernfinch.edition.intake import ingest
from kernfinch.edition.portable import boxes, curl, curled
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Block, Source, read_blocks
from kernfinch.edition.templates import plan
from kernfinch.edition.words import extract, trace
from kernfinch.model import LayoutError

TIDES = """| Hour | Water |
| --- | --- |
| 3 | The causeway is dry. |
| 7 | The bell rings alone. |"""
SIDEBAR = f"""::: {{title}}
The keeper sells three things.

- Rope, by the fathom.
- Lamp oil.

{TIDES}
:::"""
STAT = """### Quay Rat

*Small Beast, Unaligned*

**AC** 12 **Initiative** +2 (12)

**HP** 9 (2d6 + 2)

**Speed** 30 ft.

| | | MOD | SAVE | | | MOD | SAVE | | | MOD | SAVE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Str | 7 | −2 | −2 | Dex | 15 | +2 | +2 | Con | 12 | +1 | +1 |
| Int | 2 | −4 | −4 | Wis | 10 | +0 | +0 | Cha | 4 | −3 | −3 |

**Senses** Passive Perception 10

#### On the Quay

***Rope Walker.*** The rat runs along any rope.

#### Actions

***Bite.*** *Melee Attack Roll:* +4, reach 5 ft. *Hit:* 4 (1d4 + 2) Piercing damage."""


def words_of(e):
    lines = [o for p in e.pages for o in p.box.ops if o[0] == "line"]
    return " ".join(" ".join(str(run[2]) for run in o[6]) for o in lines)


def chapter(root, text):
    (root / "manuscript/02_marks.md").write_text("# The wall {#marks}\n\n" + text + "\n")
    return root


def design(**parts):
    return plan("dispatch" if parts.get("columns") == 2 else "gothic", parts=parts).patch()


def test_a_box_of_plain_paragraphs_is_not_rich():
    assert not rich(Block("dm", body=["Keep the lamp lit.", "Say nothing."]))
    assert not rich(Block("aside", attr={"title": "x"}, body=["- a"]))
    assert rich(Block("dm", body=["Keep:", "- the lamp"]))
    assert rich(Block("sidebar", body=["Keep the lamp lit."]))


def test_passages_of_a_box_leave_out_its_marks():
    b = Block("sidebar", attr={"title": "Tides"}, body=["## High", "1. Rope", *TIDES.split("\n")])
    assert passages(b) == [
        *("Tides", "High", "Rope", "Hour", "Water", "3", "The causeway is dry.", "7"),
        "The bell rings alone.",
    ]


@pytest.mark.parametrize("columns", [1, 2])
@pytest.mark.parametrize("form", ["solid", "frame", "side", "tint"])
@pytest.mark.parametrize("kind", ["sidebar", "dm", "read-aloud", "alert"])
def test_boxes_hold_titles_lists_and_tables(tmp_path, columns, form, kind):
    name = "sidebar" if kind == "alert" else kind
    tone = ' tone="alert"' if kind == "alert" else ""
    box = SIDEBAR.replace("::: {title}", f':::{name} {{title="The Rope Shop"{tone}}}')
    r = random.Random(4)
    root = chapter(book(tmp_path, 3), "\n\n".join([prose(r, 90), box, prose(r, 90)]))
    e, report = compose_edition(root, design=design(columns=columns, boxes=form))
    assert not report["issues"]
    text = words_of(e)
    assert "|" not in text and "---" not in text
    assert re.search("the rope shop", text, re.I) and "fathom" in text and "causeway" in text


def test_a_box_that_is_too_much_for_a_box_says_so(tmp_path):
    root = chapter(book(tmp_path, 3), ":::sidebar\n:::verse {diagram}\n:::")
    with pytest.raises(LayoutError):
        compose_edition(root)
    sheet = SIDEBAR.replace("::: {title}", ':::sidebar {title="The Rope Shop"}')
    (root / "manuscript/02_marks.md").write_text(
        f'# The wall {{#marks family="handout" bg="estuary" inset="1 1 1 1"}}\n\n{sheet}\n'
    )
    with pytest.raises(LayoutError) as failure:
        compose_edition(root)
    assert "no place for a table" in str(failure.value)


def test_an_unknown_box_names_the_ones_there_are():
    with pytest.raises(LayoutError) as failure:
        read_blocks(":::lanternbox\nText\n:::", "one")
    assert "sidebar" in failure.value.detail["accepted"]
    with pytest.raises(LayoutError) as failure:
        read_blocks("::: sidebar THE TIDE\nText\n:::", "one")
    assert ':::sidebar {title="THE TIDE"}' in str(failure.value)
    with pytest.raises(LayoutError):
        read_blocks(':::dm {tone="alert"}\nText\n:::', "one")


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("::: sidebar THE TIDE", ':::sidebar {title="THE TIDE"}'),
        ("::: readaloud", ":::read-aloud"),
        ("::: gm GM NOTE: Wait", ':::dm {title="GM NOTE: Wait"}'),
        (":::note[Mind the step]", ':::sidebar {title="Mind the step"}'),
        ('::: {.warning title="Deep"}', ':::sidebar {title="Deep" tone="alert"}'),
        ("::::: tip", ":::sidebar"),
        (":::dm", ":::dm"),
        (':::sidebar {title="Tide"}', ':::sidebar {title="Tide"}'),
        (':::bargain {title="Tide"}', ':::bargain {title="Tide"}'),
        ("::: ropework Knots", ':::sidebar {title="Knots"}'),
    ],
)
def test_the_names_other_tools_use(typed, read):
    log = []
    text, unknown = boxes(typed + "\nText\n:::\n\nMore", "a.md", log)
    assert text == read + "\nText\n:::\n\nMore"
    assert list(unknown) == (["ropework"] if "ropework" in typed else [])


def test_import_of_boxes_wrappers_and_stat_blocks(tmp_path):
    text = "\n\n".join(
        [
            "# The Quay",
            SIDEBAR.replace("{title}", "ropework THE ROPE SHOP"),
            '<div class="wide">\n\nInside&nbsp;the wrapper.\n\n</div>\n\n<div></div>',
            f"::: statblock\n{STAT}\n:::",
            "After it.",
        ]
    )
    path = tmp_path / "quay.md"
    path.write_text(text)
    record = ingest([path], tmp_path / "project", "Book")
    blocks = Source(tmp_path / "project").chapters[1][2]
    kinds = [b.kind for b in blocks]
    assert kinds == ["section", "sidebar", "body", "statblock", "body"]
    assert blocks[1].attr["title"] == "THE ROPE SHOP"
    stat = blocks[3].body
    assert stat[0] == "name: Quay Rat"
    assert "abilities: 7 (−2) 15 (+2) 12 (+1) 2 (−4) 10 (+0) 4 (−3)" in stat
    assert "saves: −2 +2 +1 −4 +0 −3" in stat and "### On the Quay" in stat
    assert "Initiative: +2 (12)" in stat
    assert any("ropework" in w["what"] for w in record["details"]["warnings"])


def test_an_error_names_the_file_of_the_author(tmp_path):
    path = tmp_path / "quay.md"
    path.write_text("# The Quay\n\n::: art lamp half\nA lamp.\n:::\n")
    with pytest.raises(LayoutError) as failure:
        ingest([path], tmp_path / "project", "Book")
    assert failure.value.detail["file"] == "quay.md"


def test_stat_blocks_stand_side_by_side_in_columns(tmp_path):
    """Two that would each take more than half a page across it share a page."""
    more = "\n\n".join(f"***Knot {n}.*** The rat ties the rope to the ring." for n in range(5))
    stat, _ = boxes(f"::: statblock\n{STAT}\n\n{more}\n:::", "a.md", [])
    stat = stat.replace("\0", "").strip()
    pages = {}
    for name in ("flow", "column"):
        one = stat.replace('page="flow"', f'page="{name}"')
        root = chapter(book(tmp_path / name, 3), "\n\n".join([one] * 4))
        e, report = compose_edition(root, design=design(columns=2, stats="card"))
        assert not report["issues"]
        assert "marks-stats-4" in e.anchors
        pages[name] = {e.anchors[f"marks-stats{n}"] for n in ("", "-2", "-3", "-4")}
    assert len(pages["column"]) < len(pages["flow"])
    # In one column it is set as it would be with "flow".
    compose_edition(root, design=design(columns=1, stats="card"))


@pytest.mark.parametrize(
    ("typed", "printed"),
    [
        ('"Go," she said. "It\'s late."', "“Go,” she said. “It’s late.”"),
        ("the '90s and rock 'n' roll", "the ’90s and rock ’n’ roll"),
        ("\"'Go,' he said.\"", "“‘Go,’ he said.”"),
        ('**"Tern"**, 19', "**“Tern”**, 19"),
        ('a 6\'2" man, a 12" pipe', 'a 6\'2" man, a 12" pipe'),
        ("the dogs' bowls", "the dogs’ bowls"),
        ('Table: "One" {#a style="b"}', 'Table: “One” {#a style="b"}'),
        ('`"code"` and "text"', '`"code"` and “text”'),
        ('"Stop"—"now"', "“Stop”—“now”"),
    ],
)
def test_typed_quotation_marks(typed, printed):
    assert curl(typed) == printed


def test_quotation_marks_change_in_english_only():
    log = []
    english = 'The keeper said "the lamp" to a gull and the tide.'
    assert "“the lamp”" in curled(english, "a.md", log) and log[0]["kind"] == "quotation_marks"
    german = 'Der Wärter sagte "die Lampe" zu einer Möwe.'
    assert curled(german, "a.md", []) == german
    braces = ':::sidebar {title="The tide of the bell"}\nThe "lamp" and the bell.\n:::'
    assert curled(braces, "a.md", []).startswith(':::sidebar {title="The tide of the bell"}')


def test_the_words_of_a_box_are_found_on_its_page(tmp_path):
    root = chapter(
        book(tmp_path, 3), SIDEBAR.replace("::: {title}", ':::sidebar {title="The Rope Shop"}')
    )
    produce(root, tmp_path / "out")
    report = json.loads((tmp_path / "out/report.json").read_text())
    audits = trace(root, report, extract(tmp_path / "out/interior.pdf"))
    rows = [row for row in audits if row.get("kind") == "sidebar"]
    assert len(rows) == 10 and all(row["status"] in ("found", "ambiguous") for row in rows)


@pytest.mark.parametrize(("lines", "sentences"), [(12, 1), (11, 2), (10, 3), (7, 7), (5, 10)])
def test_a_label_does_not_end_the_first_column_of_a_divided_block(tmp_path, lines, sentences):
    """The room left on these pages holds the label but not the trait below it."""
    trait = "The rat runs along any rope that is tied to the quay. " * sentences
    more = "\n\n".join(f"***Knot {n}.*** The rat ties the rope to the ring." for n in range(12))
    text = STAT.replace("The rat runs along any rope.", trait)
    stat, _ = boxes(f"::: statblock\n{text}\n\n{more}\n:::", "a.md", [])
    body = ["The tide went out over the wall and the bell rang."] * lines
    root = chapter(book(tmp_path, 3), "\n\n".join([*body, stat.replace("\0", "").strip()]))
    e, _ = compose_edition(root, design=design(columns=1, stats="card"))
    rows = [
        (p.number, *o[1:3], " ".join(str(run[2]) for run in o[6]))
        for p in e.pages
        for o in p.box.ops
        if o[0] == "line"
    ]
    [(page, x, y)] = [r[:3] for r in rows if r[3].upper().replace(" ", "") == "ONTHEQUAY"]
    assert any(n == page and abs(a - x) < 20 and b > y for n, a, b, _ in rows)
