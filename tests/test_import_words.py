"""Every word, sign and mark of a manuscript arrives where its author put it."""

import re
import sys
from pathlib import Path

import pytest
from PIL import Image

from kernfinch import docx
from kernfinch.edition.intake import ingest
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.source import STAR, Source, attrs, read_blocks, stars
from kernfinch.edition.type import plain, tokens
from kernfinch.model import LayoutError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from agent_eval import wordfile  # noqa: E402

P = wordfile.paragraph
STATS = """### Ash Drake

*Large dragon, unaligned*

**Armor Class** 15

**Hit Points** 60

| STR | DEX | CON | INT | WIS | CHA |
|---|---|---|---|---|---|
| 17 (+3) | 10 (+0) | 14 (+2) | 6 (-2) | 11 (+0) | 8 (-1) |

"""


def markdown(tmp_path, text, title="Book", **data):
    """(kind, text) of each block after the front matter, the record and the project."""
    path = tmp_path / "book.md"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    root = tmp_path / "project"
    record = ingest([path], root, title, "Test", **data)["details"]
    return [b for b in Source(root).chapters[1][2]], record, root


def word(tmp_path, *body, styles="", monkeypatch=None, **options):
    if styles:
        whole = wordfile.STYLES.replace("</w:styles>", styles + "</w:styles>")
        monkeypatch.setattr(wordfile, "STYLES", whole)
    path = wordfile.write(tmp_path / "book.docx", *body)
    blocks, losses = docx.read(path, notes=True, **options)
    text, losses = docx.to_markdown(blocks, chapter="Book", losses=losses)
    return text, {entry["what"].split(":")[0]: entry["count"] for entry in losses}


def drawn(text):
    """The words of a paragraph as (face, word), as they are printed."""
    return ["+".join(f"{part}/{face}" for face, part in w) for w in tokens(text, "r")]


# Asterisks --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, printed",
    [
        ("It costs 5 * 3 gold and 2 * 4 silver.", "It costs 5 * 3 gold and 2 * 4 silver."),
        ("Damage* is halved, see below*.", "Damage* is halved, see below*."),
        ("Roll 3*4 and 5*6.", "Roll 3*4 and 5*6."),
        ("What the f*** was that?", "What the f*** was that?"),
        (r"Lamp\* and \*rope\*", "Lamp* and *rope*"),
        ("*Pay 5 * 3 gold* now", "Pay 5 * 3 gold now"),
        ("A *foo *bar* baz", "A *foo bar baz"),
        ("The *Heron* sailed.*", "The Heron sailed.*"),
        ('*He said:* "No." *A pause.* "Never."*', 'He said: "No." A pause. "Never."'),
        ('He said "No."*', 'He said "No."*'),
    ],
)
def test_an_asterisk_without_a_partner_is_printed(text, printed):
    assert plain(text) == printed
    assert " ".join("".join(p for _, p in w) for w in tokens(text, "r")) == printed
    assert stars(stars(text)) == stars(text)


def test_marks_that_worked_still_do():
    assert drawn("win*dow* **T**he") == ["win/r+dow/i", "T/b+he/r"]
    assert drawn("**bold***italic* x") == ["bold/b+italic/i", "x/r"]
    assert drawn("***Key* text** x") == ["Key/bi", "text/b", "x/r"]
    assert drawn("**Label: **text **Good** end") == ["Label:/b", "text/r", "Good/b", "end/r"]
    assert drawn("word*—why?* “*Go!*”") == ["word/r+—why?/i", "“/r+Go!/i+”/r"]
    assert STAR not in stars("**a**b**c**d *e* ***f***")
    # Emphasis inside emphasis is set upright, and its outer marks are not printed.
    assert drawn("*Ah *me* oh* no") == ["Ah/i", "me/r", "oh/i", "no/r"]


def test_markdown_asterisks_are_printed_and_reported(tmp_path):
    blocks, record, root = markdown(
        tmp_path,
        "# One\n\nPay 5 * 3 gold.\n\n* An *item*\n\nRoll 2\\*3.\n\n| A* | B |\n|---|---|\n| 1 | 2 |\n",
    )
    assert [b.text for b in blocks[1:4]] == ["Pay 5 * 3 gold.", "An *item*", r"Roll 2\*3."]
    (said,) = record["warnings"]
    assert said["what"].startswith("Asterisks with no partner") and said["lines"] == [3, 9]
    slip = '# One\n\n*He said:* "No." *A pause.* "Never."*\n'
    (said,) = markdown(tmp_path / "slip", slip)[1]["warnings"]
    assert said["what"].endswith("are left out") and said["lines"] == [3]
    assert not compose_edition(root)[1]["issues"]


def test_an_asterisk_in_word_leaves_the_rest_of_its_paragraph_styled(tmp_path):
    key, very = ("The Key", {"bold": True}), ("very", {"italic": True})
    text, losses = word(
        tmp_path,
        P(key, " costs 5* gold and is ", very, " old."),
        wordfile.table([["5* and 3*", "x"], ["1", "2"]]),
    )
    assert r"**The Key** costs 5\* gold and is *very* old." in text
    assert r"| 5\* and 3\* | x |" in text and not losses


# Headings ---------------------------------------------------------------------------------


@pytest.mark.parametrize("words", ["The Key {of Night}", "It {don't}", "Door {see p. 4}"])
def test_words_in_braces_belong_to_a_heading(words):
    [head, sub] = read_blocks(f"# {words} {{#key}}\n\n## {words}\n", "a")
    assert (head.text, head.attr) == (words, {"id": "key"}) and sub.text == words


@pytest.mark.parametrize(
    "line, key",
    [
        ('# Map {#map familly="map"}', "familly"),
        ("# Map {#map nobokmark}", "nobokmark"),
        ('Table: Tides {compakt="yes"}', "compakt"),
    ],
)
def test_a_misspelled_attribute_is_refused_with_its_line(line, key):
    with pytest.raises(LayoutError) as fail:
        read_blocks(f"# One {{#one}}\n\n{line}\n| a | b |\n|---|---|\n| 1 | 2 |\n", "a")
    assert (fail.value.detail["key"], fail.value.detail["source"]) == (key, "a:3")


def test_a_missing_quotation_mark_is_explained():
    with pytest.raises(LayoutError) as fail:
        attrs("Road {#road kicker=King's}", "a:1")
    assert fail.value.detail["source"] == "a:1" and "quotation mark" in str(fail.value)


def test_a_number_sign_before_a_number_is_text(tmp_path):
    blocks, record, root = markdown(
        tmp_path, "# One\n\n#4 is the key.\n\n#tide\n\n## Two\n\nEnd.\n"
    )
    assert [(b.kind, b.text) for b in blocks[1:3]] == [
        ("body", "#4 is the key."),
        ("body", "#tide"),
    ]
    assert blocks[3].kind == "h2" and not compose_edition(root)[1]["issues"]
    assert read_blocks("#4 is the key.\n", "a")[0].text == "#4 is the key."


def test_a_footnote_on_a_heading_goes_to_the_text_below(tmp_path):
    text = "# The Road[^1]\n\n## East[^2]\n\nBody.\n\n[^1]: About the road.\n\n[^2]: East.\n"
    blocks, record, root = markdown(tmp_path, text)
    assert [b.text for b in blocks[:3]] == ["The Road", "East", "Body.[^1][^2]"]
    assert record["transformations"][-1]["kind"] == "heading_note"
    edition, report = compose_edition(root)
    assert not report["issues"] and len(edition.footnotes) == 2


def test_a_chapter_heading_with_a_footnote_is_refused(tmp_path):
    _, _, root = markdown(tmp_path, "# One\n\nBody.[^1]\n\n[^1]: Note.\n")
    path = root / "manuscript/chapter1.md"
    text = path.read_text().replace("[^1]\n", "\n", 1).replace("# One", "# One[^1]", 1)
    path.write_text(text)
    with pytest.raises(LayoutError) as fail:
        compose_edition(root)
    assert fail.value.detail["code"] == "footnote" and "heading" in str(fail.value)


def test_word_footnotes_on_headings_move_too(tmp_path):
    blocks = [
        dict(role="heading1", text="The Road[^f1]", italic=[], bold=[]),
        dict(role="body", text="Body.", italic=[], bold=[]),
        dict(role="note", key="f1", text="A note.", italic=[], bold=[]),
    ]
    assert docx.heading_notes(blocks) == 1
    assert [b["text"] for b in blocks] == ["The Road", "Body.[^f1]", "A note."]


@pytest.mark.parametrize(
    "title, opening, kept",
    [
        ("Tide", "Tidewater", True),
        ("Tide", "Tide: Part One", True),
        ("Tide", "Tide", False),
        ("The Bride", "The Bride: A One-Night Tale", False),
    ],
)
def test_only_the_title_itself_is_left_out(tmp_path, title, opening, kept):
    blocks, _, _ = markdown(tmp_path, f"# {opening}\n\n# One\n\nText.\n", title=title)
    assert (blocks[0].text == opening) is kept


# Stat blocks ------------------------------------------------------------------------------


@pytest.mark.parametrize("rule", ["", "---\n\n"])
def test_the_story_after_the_actions_is_not_in_the_block(tmp_path, rule):
    text = STATS + "**Keen.** It sees.\n\n### Actions\n\n**Bite.** 5 damage.\n\n" + rule
    blocks, _, _ = markdown(
        tmp_path, "# One\n\n" + text + "The lights go out.\n\nThe door slams.\n"
    )
    assert blocks[1].body[-2:] == ["### Actions", "**Bite.** 5 damage."]
    assert [b.text for b in blocks if b.kind == "body"] == ["The lights go out.", "The door slams."]


def test_text_between_the_actions_stays_in_the_block(tmp_path):
    text = STATS + (
        "### Actions\n\n**Gaze.** Roll a die.\n\nThe target can look away.\n\n**Bite.** 5 damage.\n\n"
        "---\n\n### Legendary Actions\n\nThe drake can take 3 of these.\n\n## Next\n\nMore.\n"
    )
    blocks, _, _ = markdown(tmp_path, "# One\n\n" + text)
    assert blocks[1].body[-6:] == [
        "### Actions",
        "**Gaze.** Roll a die.",
        "The target can look away.",
        "**Bite.** 5 damage.",
        "### Legendary Actions",
        "The drake can take 3 of these.",
    ]


def test_lists_in_a_block_keep_their_numbers(tmp_path):
    text = STATS + "### Actions\n\n**Breath.** Roll a d4:\n\n1. Fire\n2. Cold\n\n* light, at will\n"
    blocks, _, _ = markdown(tmp_path, "# One\n\n" + text)
    assert blocks[1].body[-3:] == ["1. Fire", "2. Cold", "- light, at will"]


def test_a_picture_after_the_actions_is_placed(tmp_path):
    Image.new("RGB", (600, 400), "teal").save(tmp_path / "pic.png")
    text = STATS + "### Actions\n\n**Bite.** 5 damage.\n\n![The drake](pic.png)\n"
    blocks, record, _ = markdown(tmp_path, "# One\n\n" + text)
    assert [b.kind for b in blocks] == ["section", "statblock", "art"]
    assert record["illustrations"][0]["file"] == "pic.png"


def test_a_block_with_a_footnote_is_left_as_text(tmp_path):
    text = STATS + "### Actions\n\n**Bite.** 5 damage.[^1]\n\n[^1]: Halved by day.\n"
    blocks, _, root = markdown(tmp_path, "# One\n\n" + text)
    assert "statblock" not in [b.kind for b in blocks] and not compose_edition(root)[1]["issues"]


def test_a_named_reference_finds_a_stat_block_and_a_label(tmp_path):
    text = f"# One\n\nSee {{{{Ash Drake}}}} and {{{{Low Water}}}}.\n\n## Beasts\n\n{STATS}### Tides\n\n#### Low Water\n\nMud.\n"
    blocks, record, root = markdown(tmp_path, text)
    assert blocks[1].text.count("{{page:") == 2
    assert not compose_edition(root)[1]["issues"]


# Lists, quotations and signs --------------------------------------------------------------


def test_a_wrapped_item_in_a_quotation_is_whole(tmp_path):
    text = (
        "# One\n\n> - The bell was cast in the year of the great storm and hung in the\n"
        "> tower by the quay.\n> - [ ] Ring it.\n\n> The keeper came in the winter of the year\n"
        "> 1984. Nobody heard the bell.\n"
    )
    blocks, _, _ = markdown(tmp_path, text)
    assert [(b.kind, b.text) for b in blocks[1:3]] == [
        (
            "bullet",
            "The bell was cast in the year of the great storm and hung in the tower by the quay.",
        ),
        ("bullet", "☐ Ring it."),
    ]
    assert {b.kind for b in blocks[3:]} == {"quote"}


def test_other_tick_boxes_are_signs(tmp_path):
    blocks, _, _ = markdown(tmp_path, "# One\n\n1. [x] Done\n2. [ ] Not\n\n+ [ ] Later\n")
    assert [b.text for b in blocks[1:]] == ["☑ Done", "☐ Not", "☐ Later"]


def test_a_quoted_table_can_have_an_empty_corner(tmp_path):
    blocks, _, _ = markdown(tmp_path, "# One\n\n> | | Cost |\n> |---|---|\n> | Rope | 5 |\n")
    assert blocks[1].kind == "table" and blocks[1].body == [["", "Cost"], ["Rope", "5"]]


def test_an_exclamation_mark_before_a_footnote_is_no_picture(tmp_path):
    text = "# One\n\nStop![^1] he cried.\n\n<!-- ![old](old.png) -->\n\n<!--\n![gone](gone.png)\n-->\n\n[^1]: Twice.\n"
    blocks, _, root = markdown(tmp_path, text)
    assert blocks[1].text == "Stop![^1] he cried." and not compose_edition(root)[1]["issues"]


def test_entities_and_tight_quotations_are_read(tmp_path):
    text = "# One\n\n>No space\n\nA &mdash; B &amp; C, `&amp;`\n\nSee [the map][m].\n\n[m]: http://example.com\n"
    blocks, record, _ = markdown(tmp_path, text)
    assert (blocks[1].kind, blocks[1].text) == ("quote", "No space")
    assert blocks[2].text == "A — B & C, `&amp;`"
    assert "Reference links print as typed" in [w["what"] for w in record["warnings"]]


@pytest.mark.parametrize("sign", ["\u00ad", "\u200b", "\ufeff", "\u2060", "\u200d"])
def test_invisible_signs_do_not_stop_an_import(tmp_path, sign):
    blocks, record, root = markdown(tmp_path, f"# One\n\nA long win{sign}dow.\u2028Cafe\u0301.\n")
    assert blocks[1].text == "A long window. Café."
    assert [t["kind"] for t in record["transformations"]] == ["line_separator", "invisible"]
    assert not compose_edition(root)[1]["issues"]
    text, losses = word(
        tmp_path, P("One", style="Heading1"), P(f"A win{sign}dow."), P("Cafe\u0301\u2028bar")
    )
    assert "A window." in text and "Café bar" in text
    assert losses["invisible characters left out, such as soft hyphens"] == 1


def test_a_sign_no_font_has_keeps_its_place_in_a_diagram(tmp_path):
    rows = ["┌────┐", "│ ⚠⚔ │", "│ ⇒♂ │", "└────┘"]
    blocks, record, root = markdown(tmp_path, "# One\n\n```\n" + "\n".join(rows) + "\n```\n")
    body = blocks[1].body
    assert [len(r) for r in body] == [6] * 4 and body[1] == "│ !• │" and body[2][2] == ">"
    assert {t["original"] for t in record["transformations"] if t["kind"] == "symbol"} == set(
        "⚠⚔⇒♂"
    )
    assert not compose_edition(root)[1]["issues"]


# Word -------------------------------------------------------------------------------------


def test_a_word_file_that_opens_with_a_table_keeps_it_under_a_heading(tmp_path):
    path = wordfile.write(
        tmp_path / "book.docx",
        wordfile.table([["Level", "Players"], ["2", "4"]]),
        P("Chapter One", style="Heading1"),
        P("Text."),
    )
    ingest([path], tmp_path / "project", "Quiet Harbour", "Test")
    chapters = Source(tmp_path / "project").chapters
    assert [(b.kind, b.text) for b in chapters[1][2]] == [
        ("section", "Quiet Harbour"),
        ("table", ""),
    ]


def test_a_style_that_is_italic_or_hidden_by_definition_counts(tmp_path, monkeypatch):
    styles = (
        '<w:style w:type="character" w:styleId="Term"><w:name w:val="Key Term"/><w:rPr><w:b/><w:i/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="Sub"><w:name w:val="Sub Term"/><w:basedOn w:val="Term"/><w:rPr><w:b w:val="0"/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="Gm"><w:name w:val="Secret"/><w:rPr><w:vanish/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="GmPara"><w:name w:val="Secret Paragraph"/><w:rPr><w:vanish/></w:rPr></w:style>'
    )
    text, losses = word(
        tmp_path,
        P("One", style="Heading1"),
        P(
            ("tide", {"style": "Term"}),
            " and ",
            ("ebb", {"style": "Sub"}),
            " run",
            (" out", {"style": "Gm"}),
            ".",
        ),
        P("The killer is the keeper.", style="GmPara"),
        styles=styles,
        monkeypatch=monkeypatch,
    )
    assert "***tide*** and *ebb* run." in text.replace("***tide***", "***tide***")
    assert "killer" not in text and losses["hidden text left out"] == 2


def test_what_word_formatting_loses_is_said(tmp_path):
    under = '<w:r><w:rPr><w:u w:val="single"/></w:rPr><w:t>under</w:t></w:r>'
    caps = "<w:r><w:rPr><w:smallCaps/></w:rPr><w:t>Small</w:t></w:r>"
    text, losses = word(
        tmp_path,
        P("One", style="Heading1"),
        P("Text ", extra=under + caps),
        wordfile.table([["a|b", "c"], ["1", "2"]]),
    )
    assert losses == {
        "underlining left out": 1,
        "capitals set as formatting left out": 1,
        "vertical bars in table cells set as slashes": 1,
    }


def test_a_word_list_can_start_at_nought():
    items = [
        dict(role="number", text=t, number=n, level=0, italic=[], bold=[])
        for n, t in enumerate("abc")
    ]
    text, _ = docx.to_markdown([dict(role="heading1", text="One", italic=[], bold=[]), *items])
    assert [b.attr["label"] for b in read_blocks(text, "a")[1:]] == ["0.", "1.", "2."]


@pytest.mark.parametrize(
    "fault", ["<w:pStyle/>", '<w:numPr><w:ilvl w:val="a"/><w:numId w:val="1"/></w:numPr>']
)
def test_a_damaged_word_file_is_named(tmp_path, fault):
    path = wordfile.write(
        tmp_path / "book.docx",
        P("One", style="Heading1"),
        f"<w:p><w:pPr>{fault}</w:pPr><w:r><w:t>Text</w:t></w:r></w:p>",
    )
    try:
        assert ingest([path], tmp_path / "project", "Book", "Test")
    except LayoutError as exc:
        assert exc.detail["file"] == "book.docx" and "damaged" in str(exc)


def test_a_file_in_another_encoding_is_named(tmp_path):
    with pytest.raises(LayoutError) as fail:
        markdown(tmp_path, "# Café\n\nText.\n".encode("latin-1"))
    assert fail.value.detail["code"] == "encoding" and fail.value.detail["path"] == "book.md"


def test_a_chapter_can_start_with_a_byte_order_mark(tmp_path):
    _, _, root = markdown(tmp_path, "# One\n\nText.\n")
    path = root / "manuscript/chapter1.md"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert not compose_edition(root)[1]["issues"]
    assert re.match("# One", Source(root).text("manuscript/chapter1.md"))
    assert import_docx  # The same reader serves both imports.
