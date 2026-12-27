"""Common Markdown read by ingest: front matter, code, underscores and wrapped lines."""

import json
import textwrap

import pytest

from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Source

KEEPER = (
    "The keeper walked along the quay and counted every lantern in the harbour before dawn "
    "came, and then he went back up the hill to the house where the lamp was lit. Nobody saw "
    "him go. The boats knocked together in the dark, and the tide turned under them."
)
SMITH = (
    "The smith had a well-known temper, and two- and three-year-old horses knew it best of "
    "all. She shod them anyway. In the spring of a bad year she shod forty in one week, and "
    "slept where she sat down."
)


def read(tmp_path, text, name="book.md"):
    """The blocks of the imported chapter as (kind, text), and the details of its record."""
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    root = tmp_path / "project"
    record = ingest([path], root, "Book", "Test")
    assert (root / "originals/001.md").read_text(encoding="utf-8") == text
    blocks = Source(root).chapters[1][2]
    return [(b.kind, b.text) for b in blocks], record["details"]


def kinds(details):
    return {t["kind"]: t for t in details["transformations"]}


def said(details):
    return {w["what"].split(":")[0]: w for w in details["warnings"]}


@pytest.mark.parametrize("width", [64, 72, 80, 100])
def test_wrapped_paragraphs_are_whole_again(tmp_path, width):
    def wrap(text, first="", rest=""):
        return textwrap.fill(text, width, initial_indent=first, subsequent_indent=rest)

    source = "\n\n".join(
        [
            "# Quay",
            wrap(KEEPER),
            wrap(KEEPER, "- ", "  ") + "\n- Short.",
            wrap(SMITH, "1. ", "   ") + "\n" + wrap(KEEPER, "2. ", "   "),
            wrap(SMITH, "> ", "> ") + "\n>\n" + wrap(KEEPER, "> ", "> "),
        ]
    )
    blocks, details = read(tmp_path, source + "\n")
    assert blocks == [
        ("section", "Quay"),
        ("body", KEEPER),
        ("bullet", KEEPER),
        ("bullet", "Short."),
        ("number", SMITH),
        ("number", KEEPER),
        ("quote", SMITH),
        ("quote", KEEPER),
    ]
    log = kinds(details)["wrapped_lines"]
    assert log["count"] == len([v for v in source.split("\n") if v]) - 9
    assert log["lines"][0] == 4 and not details["warnings"]


def test_one_break_in_the_middle_of_a_sentence_is_joined(tmp_path):
    # A credits page among paragraphs that each have a line: only the wrapped ones join.
    blocks, details = read(
        tmp_path,
        "# Tale\n\nWritten by A. Reader\nDesigned by B. Writer\n\n"
        "Copyright 2026 The Harbour Press. All rights reserved. No part of this book\n"
        f"may be reproduced without permission.\n\n{KEEPER}\n{SMITH}\n",
    )
    assert [text for _, text in blocks[1:]] == [
        "Written by A. Reader",
        "Designed by B. Writer",
        "Copyright 2026 The Harbour Press. All rights reserved. No part of this book may be "
        "reproduced without permission.",
        KEEPER,
        SMITH,
    ]
    assert kinds(details)["wrapped_lines"]["lines"] == [7]
    assert said(details)["Lines directly below another are paragraphs of their own"]["lines"] == [
        4,
        10,
    ]


def test_lines_that_stand_alone_stay_apart(tmp_path):
    lines = [
        "**Manner.** Dry and patient, and slow to laugh even after the third mug of cider.",
        "**Trade.** Ropes, tar and second-hand sails, sold by weight from a green barge.",
        "**Worry.** The barge leaks, and the only carpenter in town is owed for last year.",
        "**Favour.** One free crossing for whoever finds the cat that sleeps on the tiller.",
        "**Habit.** Counts the coins twice, then counts them again when nobody is looking.",
    ]
    verse = ["The kettle is singing,\\", "the cat wants in;\\", "the rain keeps the time"]
    broken = ["**Armor Class** 14  ", "**Hit Points** 45  ", "**Speed** 30 ft."]
    blocks, details = read(
        tmp_path, "# Barge\n\n" + "\n\n".join("\n".join(v) for v in (lines, verse, broken))
    )
    assert len(blocks) == 1 + 5 + 3 + 3 and "wrapped_lines" not in kinds(details)


def test_a_number_that_starts_a_wrapped_line_is_no_list(tmp_path):
    text = (
        "They rebuilt the lighthouse after the storm that took the first one, in the autumn of "
        "1987. It has stood since, and the keepers who served there wrote their names on the "
        "stair, one above the other, from the door up to the lamp."
    )
    lines = [
        "They rebuilt the lighthouse after the storm that took the first one, in the autumn of",
        "1987. It has stood since, and the keepers who served there wrote their names on the",
        "stair, one above the other, from the door up to the lamp.",
    ]
    assert " ".join(lines) == text
    blocks, _ = read(tmp_path, "# Light\n\n" + "\n".join(lines) + "\n")
    assert blocks[1:] == [("body", text)]


@pytest.mark.parametrize("fence", ["```", "```python", "````", "~~~sh"])
def test_code_keeps_its_hash_marks(tmp_path, fence):
    end = fence.rstrip("pythonsh")
    blocks, details = read(
        tmp_path,
        f"# One\n\n{fence}\n# a comment\n#### and <!-- another -->\nx_y = _z_\n{end}\n\n"
        f"Between.\n\n{fence}\n# more\n{end}\n\nAfter.\n",
    )
    assert blocks == [
        ("section", "One"),
        ("verse", "# a comment\n#### and <!-- another -->\nx_y = _z_"),
        ("body", "Between."),
        ("verse", "# more"),
        ("body", "After."),
    ]
    assert not details["warnings"]


def test_tildes_alone_are_still_a_scene_break(tmp_path):
    blocks, _ = read(tmp_path, "# One\n\nBefore.\n\n~~~\n\nBetween.\n\n~~~\n\nAfter.\n")
    assert [kind for kind, _ in blocks] == ["section", "body", "scene", "body", "scene", "body"]


def test_front_matter_is_left_out_and_reported(tmp_path):
    fields = 'title: "The Wall"\nauthor: A. Reader\ntags:\n  - stone\n  - salt\n# draft: yes'
    blocks, details = read(tmp_path, f"---\n{fields}\n---\n\nText.\n")
    # The file has no heading of its own, so its title names the chapter.
    assert blocks == [("section", "The Wall"), ("body", "Text.")]
    assert kinds(details)["front_matter"]["original"] == fields
    assert details["warnings"][0]["what"] == "Front matter left out: title, author, tags"
    assert verify_intake(tmp_path / "project")["warnings"] == details["warnings"]


@pytest.mark.parametrize("gap", ["", "\n"])
def test_a_rule_at_the_top_is_not_front_matter(tmp_path, gap):
    text = f"---\n{gap}The night was long: longer than most.\n\n---\n\nMorning.\n"
    blocks, details = read(tmp_path, text, "night.md")
    assert [kind for kind, _ in blocks] == ["section", "scene", "body", "scene", "body"]
    assert "front_matter" not in kinds(details)


def test_underscores_mean_emphasis_only_around_words(tmp_path):
    blocks, details = read(
        tmp_path,
        "# The _Wall_ {#the_wall}\n\n"
        "He read _The Wall_, __never__ stopped, and “_Who goes?_” was **what _she_ said**.\n\n"
        "The snake_case_name and _a snake_case name_ on {{page:the_wall}}, [there](#the_wall).\n\n"
        "Name: ____________ at stage ___, or ___; score (+__) or (-__) and \\_\\_\\_.\n\n"
        ":::aside\nA _quiet_ word.\n:::\n",
    )
    assert [text for _, text in blocks] == [
        "The *Wall*",
        "He read *The Wall*, **never** stopped, and “*Who goes?*” was **what *she* said**.",
        "The snake_case_name and *a snake_case name* on {{page:the_wall}}, [there](#the_wall).",
        "Name: ____________ at stage ___, or ___; score (+__) or (-__) and ___.",
        "A *quiet* word.",
    ]
    assert kinds(details)["underscore_emphasis"]["lines"] == [1, 3, 5, 7, 10]
    assert not details["warnings"]


def test_other_markdown_that_prints_as_typed_is_reported(tmp_path):
    blocks, details = read(
        tmp_path,
        "Title\n=====\n\n+ An item\n\n"
        "Use `code`, ~~not~~ [this](https://example.org/a_b) or <b>that</b>, 5 \\* 3 and _so.\n\n"
        "A line\n---\n\n> - quoted\n",
    )
    assert [kind for kind, _ in blocks] == ["section", "bullet", "body", "body", "scene", "bullet"]
    assert blocks[0][1] == "Title" and r" 5 \* 3 " in blocks[2][1]
    counts = {what: (w["count"], w["lines"]) for what, w in said(details).items()}
    assert counts == {
        "Code marks (`) print as typed": (1, [6]),
        "Web links print as typed, with their address": (1, [6]),
        "Strikethrough marks (~~) print as typed": (1, [6]),
        "HTML tags print as typed": (2, [6]),
        "Underscores print as typed": (1, [6]),
        "A rule below a line of text is a scene break, not an underlined heading": (1, [9]),
    }


def test_a_kernfinch_manuscript_is_read_as_before(tmp_path):
    text = (
        "# Quay {#quay}\n\nOne line, one paragraph.\nAnother.\n\n"
        ":::verse\nThe long line of the song goes on and on across the water until it is\n"
        "over, and over again\n:::\n\n"
        ':::aside {title="Note"}\nA line of the note that runs on for a while and stops at the\n'
        "margin\n:::\n\nSee {{page:quay}}.\n"
    )
    _, details = read(tmp_path, text)
    root = tmp_path / "project"
    assert (root / "manuscript/chapter1.md").read_text(encoding="utf-8") == text
    assert not details["transformations"] and not compose_edition(root)[1]["issues"]


def test_a_wrapped_footnote_is_whole(tmp_path):
    blocks, _ = read(
        tmp_path,
        "# Quay\n\nThe bell.[^1]\n\n[^1]: Cast in the year of the storm, and never\n"
        "    rung since.\n[^2]: Another.\n\nThe tide.[^2]\n",
    )
    assert [kind for kind, _ in blocks] == ["section", "body", "body"]
    notes = Source(tmp_path / "project").notes["chapter1"]
    assert [n[1] for n in notes.values()] == [
        "Cast in the year of the storm, and never rung since.",
        "Another.",
    ]


STATS = """**Armor Class** 12 (leather armor)

**Hit Points** 22 (4d8 + 4)

**Speed** 35 ft.
___
|STR|DEX|CON|INT|WIS|CHA|
|:---:|:---:|:---:|:---:|:---:|:---:|
|11 (+0)|14 (+2)|12 (+1)|10 (+0)|11 (+0)|10 (+0)|
___
**Senses** passive Perception 12

**Challenge** 1/2 (100 XP)
___
***Patient.*** The warden waits.

### Actions
***Hook.*** *Melee Weapon Attack:* +4 to hit. *Hit:* 4 (1d4 + 2) piercing damage.
"""


@pytest.mark.parametrize(
    "name",
    [
        "**The Warden**\n*Medium humanoid, neutral*\n___",
        "#### The Warden\n\n*Medium humanoid, neutral*\n",
    ],
)
def test_a_statblock_written_out_in_markdown_is_set_as_one(tmp_path, name):
    source = f"# Quay\n\nThe bell.\n\n### Stat Block\n\n{name}\n\n{STATS}\n### Lore\n\nThe tide.\n"
    blocks, details = read(tmp_path, source)
    assert [kind for kind, _ in blocks] == ["section", "body", "h3", "statblock", "h3", "body"]
    (block,) = [b for b in Source(tmp_path / "project").chapters[1][2] if b.kind == "statblock"]
    assert block.attr["page"] == "flow"
    assert block.body == [
        "name: The Warden",
        "type: Medium humanoid, neutral",
        "Armor Class: 12 (leather armor)",
        "Hit Points: 22 (4d8 + 4)",
        "Speed: 35 ft.",
        "abilities: 11 (+0) 14 (+2) 12 (+1) 10 (+0) 11 (+0) 10 (+0)",
        "Senses: passive Perception 12",
        "Challenge: 1/2 (100 XP)",
        "***Patient.*** The warden waits.",
        "### Actions",
        "***Hook.*** *Melee Weapon Attack:* +4 to hit. *Hit:* 4 (1d4 + 2) piercing damage.",
    ]
    made = kinds(details)["statblock"]
    lines = source.split("\n")
    assert lines[made["line"] - 1] in ("**The Warden**", "#### The Warden")
    assert lines[made["line"] + made["count"] - 2].startswith("***Hook.***")
    assert not compose_edition(tmp_path / "project")[1]["issues"]


@pytest.mark.parametrize(
    "change",
    [
        ("**Hit Points** 22 (4d8 + 4)", ""),
        ("|11 (+0)|", "|eleven|"),
        ("*Medium humanoid, neutral*", ":::note\nA note.\n:::"),
    ],
)
def test_an_incomplete_statblock_stays_as_written(tmp_path, change):
    name = "### The Warden\n\n*Medium humanoid, neutral*\n\n"
    source = (f"# Quay\n\n{name}{STATS}").replace(*change).replace(":::note", ":::dm")
    blocks, details = read(tmp_path, source)
    assert "statblock" not in [kind for kind, _ in blocks]
    assert "statblock" not in kinds(details)
    # Every word is there, and the rules between the parts are scene breaks.
    text = (tmp_path / "project/manuscript/chapter1.md").read_text(encoding="utf-8")
    assert "Patient." in text and "passive Perception 12" in text and "___" not in text


def test_a_name_with_an_id_keeps_its_heading(tmp_path):
    name = "### The Warden {#warden}\n\n*Medium humanoid, neutral*\n\n"
    blocks, _ = read(tmp_path, f"# Quay\n\nSee {{{{page:warden}}}}.\n\n{name}{STATS}")
    assert "h3" in [kind for kind, _ in blocks]


def test_rules_are_scene_breaks_and_lines_to_write_on_are_kept(tmp_path):
    long = "_" * 30
    source = "\n\n".join(["# Quay", "One.", "---", "Two.", "***", "Three.", "___", "Four.", long])
    blocks, details = read(tmp_path, source + "\n")
    assert [kind for kind, _ in blocks] == ["section", *["body", "scene"] * 3, "body", "body"]
    assert blocks[-1][1] == long
    assert said(details)["Long rows of underscores print as typed"]["lines"] == [17]


def test_lists_and_tables_in_a_quotation_stand_on_their_own(tmp_path):
    source = (
        "# Quay\n\n> **Names** in short:\n>\n> - **The Bell** = the buoy, which was cast in the\n"
        ">   year of the storm\n> - The Boat\n>\n> 1. First\n>\n> | Tide | Hour |\n> |---|---|\n"
        "> | High | 6 |\n>\n> The end.\n\n> | Not | a table |\n"
    )
    blocks, details = read(tmp_path, source)
    assert blocks == [
        ("section", "Quay"),
        ("quote", "**Names** in short:"),
        ("bullet", "**The Bell** = the buoy, which was cast in the year of the storm"),
        ("bullet", "The Boat"),
        ("number", "First"),
        ("table", ""),
        ("quote", "The end."),
        ("quote", "| Not | a table |"),
    ]
    assert {"quoted_list", "quoted_table"} <= set(kinds(details))


def test_signs_that_the_fonts_have_are_kept(tmp_path):
    blocks, details = read(
        tmp_path,
        "# Quay → sea\n\nHigh → low, ☐ yes, 5 ≠ 6 ≤ 7 and ♂.\n\n- [ ] Ask\n- [x] Pay\n\n"
        "| Check | DC | Result |\n|---|---|---|\n| Search 14 | Found → kept | |\n",
    )
    assert [text for _, text in blocks] == [
        "Quay -> sea",
        "High → low, ☐ yes, 5 ≠ 6 ≤ 7 and [Mars].",
        "☐ Ask",
        "☑ Pay",
        "",
    ]
    table = [b for b in Source(tmp_path / "project").chapters[1][2] if b.kind == "table"]
    assert table[0].body[1] == ["Search", "14", "Found → kept"]
    symbols = [t["original"] for t in details["transformations"] if t["kind"] == "symbol"]
    assert sorted(symbols) == ["→", "♂"]
    e, report = compose_edition(tmp_path / "project")
    assert not report["issues"]
    # A box to tick stands in place of the bullet.
    assert sum(op[0] == "dot" for p in e.pages for op in p.box.ops) == 0


def test_signs_in_a_diagram_take_one_place_each(tmp_path):
    drawing = ["╔═══════╗", "║ □ ► ○ ║", "║       ║", "║       ║", "║ A ▼ ★ ║", "╚═══════╝"]
    blocks, _ = read(tmp_path, "# Quay\n\n```\n" + "\n".join(drawing) + "\n```\n")
    assert blocks[1][1].split("\n") == [
        "╔═══════╗",
        "║ ☐ ▶ ○ ║",
        *["║       ║"] * 2,
        "║ A ▼ ◆ ║",
        "╚═══════╝",
    ]
    e, _ = compose_edition(tmp_path / "project")
    lines = [
        op
        for p in e.pages
        for op in p.box.ops
        if op[0] == "line" and any(face == "diagram" for _, face, _ in op[6])
    ]
    assert len(lines) == 6 and len({round(op[7], 3) for op in lines}) == 1
    place = lines[0][7] / 9
    for op in lines:
        at = 0
        for x, face, text in op[6]:
            middle = x + e.t.metrics(face, text)[0] * op[3] / 2
            assert middle == pytest.approx((at + len(text) / 2) * place, abs=0.01)
            at += len(text)
        assert at == 9
    # The check of the finished file reads every sign, on lines that repeat too.
    produce(tmp_path / "project", tmp_path / "proof")


def test_a_fourth_level_under_a_third_is_a_bold_label(tmp_path):
    source = (
        "# Quay\n\n#### Alone\n\nOne.\n\n## Tide\n\n#### Low\n\n### High\n\n#### Spring {#spring}\n\n"
        "Two.\n\n##### Deeper\n\nSee {{page:spring}}.\n"
    )
    blocks, details = read(tmp_path, source)
    assert blocks == [
        ("section", "Quay"),
        ("h3", "Alone"),
        ("body", "One."),
        ("h2", "Tide"),
        ("h3", "Low"),
        ("h3", "High"),
        ("body", "**Spring**"),
        ("body", "Two."),
        ("body", "**Deeper**"),
        ("body", "See {{page:spring}}."),
    ]
    assert kinds(details)["heading_label"]["lines"] == [13, 17]


@pytest.mark.parametrize(
    "opening, sections",
    [
        ("# Book: a tale\n\n# One\n\nText.\n\n---\n\n# Two\n\nText.\n\n***\n", ["One", "Two"]),
        ("# Book\n\nText.\n\n# One\n\nText.\n", ["Book", "One"]),
        ("# Book {#book}\n\n# One\n\nSee {{page:book}}.\n", ["Book", "One"]),
        ("# Preface\n\n# One\n\nText.\n", ["Preface", "One"]),
    ],
)
def test_a_heading_that_repeats_the_title_is_left_out(tmp_path, opening, sections):
    blocks, _ = read(tmp_path, opening)
    assert [text for kind, text in blocks if kind == "section"] == sections
    assert "scene" not in [kind for kind, _ in blocks]
    meta = json.loads((tmp_path / "project/manuscript/book.json").read_text(encoding="utf-8"))
    assert meta["chapters"]["chapter1"]["running"] == ("Book" if "tale" in opening else sections[0])
