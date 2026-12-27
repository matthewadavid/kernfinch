"""Stat blocks: read from a Word manuscript, flowing with the text, and over two pages."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from kernfinch import docx
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.type import tokens
from kernfinch.edition.words import extract, trace
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from agent_eval import wordfile  # noqa: E402

DEMO = ROOT / "examples/edition"

WOLF = """## Frost Wolf

*Large beast, unaligned*

**Armor Class** 13 (natural armor)

**Hit Points** 37 (5d10 + 10)

**Speed** 50 ft.

| STR | DEX | CON | INT | WIS | CHA |
| --- | --- | --- | --- | --- | --- |
| 17 (+3) | 13 (+1) | 14 (+2) | 7 (−2) | 12 (+1) | 8 (−1) |

**Senses** passive Perception 13

**Challenge** 2 (450 XP)

***Keen Smell.*** The wolf has advantage on Wisdom (Perception) checks that rely on smell.

**Pack Spell** The wolf knows these spells:

- **At will:** *ray of frost*

### Actions

***Bite.*** *Melee Weapon Attack:* +5 to hit, reach 5 ft., one target.

### Description

The wolf hunts the ridge in winter.
"""


def test_a_written_out_stat_block_becomes_a_statblock():
    markdown = docx.statblocks("# Foes {#foes}\n\n" + WOLF)
    before, _, after = markdown.partition(':::statblock {page="flow"}\n')
    head, _, rest = after.partition("\n:::")
    assert before == "# Foes {#foes}\n\n"
    lines = head.splitlines()
    assert lines[:6] == [
        "name: Frost Wolf",
        "type: Large beast, unaligned",
        "Armor Class: 13 (natural armor)",
        "Hit Points: 37 (5d10 + 10)",
        "Speed: 50 ft.",
        "abilities: 17 (+3) 13 (+1) 14 (+2) 7 (−2) 12 (+1) 8 (−1)",
    ]
    # Traits keep their markup; a list item inside the block becomes a line of its own.
    assert "**Pack Spell** The wolf knows these spells:" in lines
    assert "**At will:** *ray of frost*" in lines
    assert lines[-2:] == [
        "### Actions",
        "***Bite.*** *Melee Weapon Attack:* +5 to hit, reach 5 ft., one target.",
    ]
    # A heading that is not an action list ends the block; the heading for the name goes.
    assert rest.lstrip().startswith("### Description\n\nThe wolf hunts")
    assert "## Frost Wolf" not in markdown


@pytest.mark.parametrize(
    "change",
    [
        (
            "| 17 (+3) | 13 (+1) | 14 (+2) | 7 (−2) | 12 (+1) | 8 (−1) |",
            "| 17 | 13 | 14 | 7 | 12 | 8 |",
        ),
        ("**Hit Points** 37 (5d10 + 10)\n\n", ""),
        ("*Large beast, unaligned*\n\n", ""),
    ],
    ids=["scores without modifiers", "no hit points", "no type line"],
)
def test_text_that_is_not_quite_a_stat_block_is_left_alone(change):
    text = "# Foes {#foes}\n\n" + WOLF.replace(*change)
    assert docx.statblocks(text) == text


def test_plain_text_after_the_traits_ends_the_block():
    text = "# Foes {#foes}\n\n" + WOLF.split("### Actions")[0] + "The wolves came at dusk.\n"
    markdown = docx.statblocks(text)
    assert markdown.rstrip().endswith(":::\n\nThe wolves came at dusk.")


def test_a_spell_list_among_the_traits_stays_in_the_block():
    spells = "Cantrips (at will): *light, mending*\n\n1st level (4 slots): *bless, sanctuary*\n\n"
    text = "# Foes {#foes}\n\n" + WOLF.replace("### Actions", spells + "### Actions")
    markdown = docx.statblocks(text)
    block = markdown.partition(":::statblock")[2].partition("\n:::")[0].splitlines()
    at = block.index("Cantrips (at will): *light, mending*")
    assert block[at + 1 : at + 3] == ["1st level (4 slots): *bless, sanctuary*", "### Actions"]
    # Text that leads on to another creature is not part of the first.
    other = WOLF.split("### Actions")[0] + "The wolves came at dusk.\n\n"
    second = WOLF.partition("\n")[2].replace("*Large beast, unaligned*", "**Elder Wolf**")
    markdown = docx.statblocks("# Foes {#foes}\n\n" + other + second)
    assert ":::\n\nThe wolves came at dusk." in markdown


def test_a_word_stat_block_imports_and_builds(tmp_path):
    from kernfinch.edition.manuscript import import_docx

    paragraph, table = wordfile.paragraph, wordfile.table
    book = shutil.copytree(DEMO, tmp_path / "book")
    (book / "incoming").mkdir()
    wordfile.write(
        book / "incoming/foes.docx",
        paragraph("Foes", style="Heading1"),
        *[
            part
            for name in ("Frost Wolf", "Snow Wolf", "Ice Wolf")
            for part in (
                paragraph(name, style="Heading2"),
                paragraph(("Large beast, unaligned", {"italic": True})),
                paragraph(("Armor Class", {"bold": True}), " 13 (natural armor)"),
                paragraph(("Hit Points", {"bold": True}), " 37 (5d10 + 10)"),
                table(
                    [
                        ["STR", "DEX", "CON", "INT", "WIS", "CHA"],
                        ["17 (+3)", "13 (+1)", "14 (+2)", "7 (-2)", "12 (+1)", "8 (-1)"],
                    ]
                ),
                paragraph(("Keen Smell.", {"bold": True, "italic": True}), " It smells you."),
                paragraph("Actions", style="Heading3"),
                paragraph(("Bite.", {"bold": True, "italic": True}), " +5 to hit."),
                paragraph("Description", style="Heading3"),
                paragraph(f"The {name.lower()} hunts the ridge."),
            )
        ],
    )
    result = import_docx(book, "incoming/foes.docx", "03_foes")
    assert result["ok"]
    text = (book / "manuscript/03_foes.md").read_text()
    assert text.count(":::statblock") == 3
    out = tmp_path / "out"
    assert produce(book, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    anchors = [a for p in report["pages"] for a in p["anchors"] if "-stats" in a]
    # Several statblocks in one section are numbered, and they flow: all three share pages.
    assert anchors == [
        "foes-stats",
        "foes-stats-end",
        "foes-stats-2",
        "foes-stats-2-end",
        "foes-stats-3",
        "foes-stats-3-end",
    ]
    pages = {p["number"] for p in report["pages"] if any("-stats" in a for a in p["anchors"])}
    assert len(pages) < 3
    audits = trace(book, report, extract(out / "interior.pdf"))
    assert {a["status"] for a in audits if a["kind"] != "statblock"} == {"found"}
    # The word check cannot follow the text into the columns of a stat block, and says so.
    assert [a["status"] for a in audits if a["kind"] == "statblock"] == ["not checked"] * 3


def long_block(traits):
    lines = [
        "name: The Long Wolf",
        "type: Gargantuan beast, unaligned",
        "Armor Class: 13",
        "Hit Points: 300 (24d20)",
        "abilities: 17 (+3) 13 (+1) 14 (+2) 7 (−2) 12 (+1) 8 (−1)",
    ]
    for n in range(traits):
        lines.append(
            f"*Trait {n}.* The wolf howls at the moon and every hound in the valley answers "
            f"it, number {n}, until the snow on the ridge begins to slide."
        )
        if n == traits // 2:
            lines.append("### Actions")
    return ":::statblock\n" + "\n".join(lines) + "\n:::\n"


@pytest.mark.parametrize("page", ["new", "flow"])
def test_a_statblock_taller_than_a_page_continues_overleaf(tmp_path, page):
    book = shutil.copytree(DEMO, tmp_path / "book")
    path = book / "manuscript/02_marks.md"
    block = long_block(60).replace(":::statblock", f':::statblock {{page="{page}"}}', 1)
    path.write_text(path.read_text() + "\n" + block + "\nThe valley was quiet after.\n")
    e, _ = compose_edition(book)
    start = next(p for p in e.pages if any(a.endswith("-stats") for a in p.anchors))
    end = next(p for p in e.pages if any(a.endswith("-stats-end") for a in p.anchors))
    assert end.number > start.number
    # Every trait is set once, and no column ends with the Actions label.
    span = [p for p in e.pages if start.number <= p.number <= end.number]
    words = [w for p in span for op in p.box.ops if op[0] == "line" for *_, w in op[6]]
    assert sum(1 for w in words if w == "Trait") == 60
    labels = [
        (op[1], op[2])
        for p in span
        for op in p.box.ops
        if op[0] == "line" and op[6] and op[6][0][2].upper() == "ACTIONS"
    ]
    assert len(labels) == 1


def test_a_statblock_page_must_be_new_or_flow(tmp_path):
    book = shutil.copytree(DEMO, tmp_path / "book")
    path = book / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\n"
        + long_block(2).replace(":::statblock", ':::statblock {page="side"}')
    )
    with pytest.raises(LayoutError) as err:
        compose_edition(book)
    assert err.value.detail["code"] == "directive"


def test_an_action_label_never_ends_a_column(tmp_path):
    # Across many block lengths, some balanced on one page and some over two, the
    # Actions label always has a line below it in its own column.
    for traits in range(4, 40, 3):
        book = shutil.copytree(DEMO, tmp_path / str(traits))
        path = book / "manuscript/02_marks.md"
        path.write_text(path.read_text() + "\n" + long_block(traits))
        e, _ = compose_edition(book)
        for p in e.pages:
            lines = [op for op in p.box.ops if op[0] == "line" and op[6]]
            for op in lines:
                if op[6][0][2].upper() == "ACTIONS":
                    below = [o for o in lines if abs(o[1] - op[1]) < 1 and o[2] > op[2]]
                    assert below, (traits, p.number)


STRAW = """## Loose Straw

*Small Construct, Unaligned*

**AC** 12 **Initiative** +2 (12)

**HP** 10 (3d6) **Speed** 30 ft.

| Ability | Score | Mod | Save |
| --- | --- | --- | --- |
| Str | 6 | −2 | −2 |
| Dex | 14 | +2 | +4 |
| Con | 10 | +0 | +0 |
| Int | 3 | −4 | −4 |
| Wis | 10 | +0 | +0 |
| Cha | 5 | −3 | −3 |

**Senses** Passive Perception 10

**CR** 1/4 (50 XP) **PB** +2

### Traits

***Soaked.*** A bucket of water makes one bundle fall apart.

### Actions

***Burr.*** Melee Attack Roll +4, reach 5 ft.

### Two rounds only

The straw blows away.
"""


def test_a_2024_stat_block_becomes_a_statblock(tmp_path):
    markdown = docx.statblocks(STRAW)
    head, _, rest = markdown.partition("\n:::")
    assert head.splitlines()[1:] == [
        "name: Loose Straw",
        "type: Small Construct, Unaligned",
        "AC: 12",
        "Initiative: +2 (12)",
        "HP: 10 (3d6)",
        "Speed: 30 ft.",
        "abilities: 6 (−2) 14 (+2) 10 (+0) 3 (−4) 10 (+0) 5 (−3)",
        "saves: −2 +4 +0 −4 +0 −3",
        "Senses: Passive Perception 10",
        "CR: 1/4 (50 XP)",
        "PB: +2",
        "### Traits",
        "***Soaked.*** A bucket of water makes one bundle fall apart.",
        "### Actions",
        "***Burr.*** Melee Attack Roll +4, reach 5 ft.",
    ]
    assert rest == "\n\n### Two rounds only\n\nThe straw blows away.\n"
    # An ability row out of order leaves the text alone.
    assert ":::" not in docx.statblocks(STRAW.replace("| Str |", "| Dex |", 1))
    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + "\n" + markdown)
    e, _ = compose_edition(root)
    words = {w for p in e.pages for op in p.box.ops if op[0] == "line" for _, _, w in op[6]}
    assert {"save", "+4", "−3"} <= words
    out = tmp_path / "out"
    assert produce(root, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    audits = trace(root, report, extract(out / "interior.pdf"))
    assert not [a for a in audits if a["status"] == "unresolved"]


def flowing(tmp_path, body, lines=0):
    book = shutil.copytree(DEMO, tmp_path / "book")
    text = "\n\n".join(["The keeper counts the boats that pass the wall."] * lines)
    block = long_block(0).replace(":::statblock", ':::statblock {page="flow"}', 1)
    block = block.replace("\n:::\n", "\n" + body + "\n:::\n")
    (book / "manuscript/02_marks.md").write_text(
        f"# The wall {{#marks}}\n\n{text}\n\n{block}\n", encoding="utf-8"
    )
    return compose_edition(book)[0]


def drawn(page, word):
    return [op for op in page.box.ops if op[0] == "line" and word in [w for *_, w in op[6]]]


def test_a_flowing_statblock_starts_on_a_page_with_room(tmp_path):
    traits = "\n".join(f"***Trait {n}.*** " + "It waits by the wall. " * 7 for n in range(16))
    e = flowing(tmp_path, traits, lines=14)
    first = e.anchors["marks"]
    assert e.anchors["marks-stats"] == first and e.anchors["marks-stats-end"] == first + 1
    # The rest has the name above it, and no trait is lost.
    line = next(op for op in e.pages[first].box.ops if op[0] == "line" and op[2] > e.d.top)
    assert [w.upper() for *_, w in line[6]][-1] == "CONTINUED"
    assert sum(len(drawn(p, "Trait")) for p in e.pages) == 16


def test_a_list_in_a_statblock_keeps_its_bullets(tmp_path):
    e = flowing(tmp_path, "***Curse.*** It suffers:\n- the salt of the sea\n- the light of day")
    page = e.pages[e.anchors["marks-stats"] - 1]
    dots = [op for op in page.box.ops if op[0] == "dot"]
    for word in ("salt", "light"):
        (line,) = drawn(page, word)
        assert "-" not in [w for *_, w in line[6]]
        assert any(0 < line[1] - dot[1] < 10 and abs(line[2] - dot[2]) < 6 for dot in dots)


def test_a_label_does_not_end_the_first_column(tmp_path):
    for n in range(9):
        traits = "\n".join(f"***Trait {k}.*** " + "It waits. " * 9 for k in range(n))
        reaction = "### Reactions\n***Turn.*** " + "It turns away from the light. " * 14
        (tmp_path / str(n)).mkdir()
        e = flowing(tmp_path / str(n), f"{traits}\n{reaction}")
        for p in e.pages:
            for op in p.box.ops:
                if op[0] == "line" and op[6] and op[6][0][2].upper() == "REACTIONS":
                    lines = [o for o in p.box.ops if o[0] == "line" and abs(o[1] - op[1]) < 1]
                    # The page number, at the foot of the column, is not the text of the part.
                    assert any(0 < o[2] - op[2] < 20 for o in lines), n


def test_bold_within_italics_shows_without_a_bold_italic_face():
    text = "*Hit. **Two** marks* and ***Both.***"
    assert [f for word in tokens(text, "r") for f, _ in word] == ["i", "bi", "i", "r", "bi"]
    faces = [f for word in tokens(text, "r", False) for f, _ in word]
    assert faces == ["i", "b", "i", "r", "b"]
    # In a quotation the text is italic already.
    assert [f for word in tokens("Go **now** or", "i", False) for f, _ in word] == ["i", "b", "i"]
