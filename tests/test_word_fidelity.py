"""Word content arrives as written, or the import says what it left out."""

import io
import sys
from pathlib import Path

import pytest
from PIL import Image

from kernfinch import docx
from kernfinch.edition.intake import ingest, word_inventory
from kernfinch.edition.manuscript import split_parts
from kernfinch.edition.quality import flow_review
from kernfinch.edition.source import Source, read_blocks

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from agent_eval import wordfile  # noqa: E402

P = wordfile.paragraph
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'


def raw(text, props=""):
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def raised(text, kind="superscript"):
    return raw(text, f'<w:vertAlign w:val="{kind}"/>')


def textbox(*paragraphs):
    """A text box the way Word saves it: the shape, then the same words for old programs."""
    inner = "<w:txbxContent>" + "".join(paragraphs) + "</w:txbxContent>"
    return (
        f"<w:r><mc:AlternateContent {MC}><mc:Choice><w:drawing>{inner}</w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{inner}</w:pict></mc:Fallback></mc:AlternateContent></w:r>"
    )


def load(tmp_path, *body, numbering=None, styles=None, monkeypatch=None, **options):
    if numbering:
        monkeypatch.setattr(
            wordfile, "NUMBERING", f"<w:numbering {wordfile.NS}>{numbering}</w:numbering>"
        )
    if styles:
        monkeypatch.setattr(
            wordfile, "STYLES", wordfile.STYLES.replace("</w:styles>", styles + "</w:styles>")
        )
    path = wordfile.write(tmp_path / "book.docx", P("Keys", style="Heading1"), *body)
    blocks, losses = docx.read(path, **options)
    text, losses = docx.to_markdown(blocks, losses=losses)
    return path, text, {entry["what"]: entry for entry in losses}


def printed(text):
    """What the book prints for each paragraph: a list label, and the text."""
    return [
        (b.attr.get("label", "-" if b.kind == "bullet" else ""), b.text)
        for b in read_blocks(text, "c")
        if b.kind != "section"
    ]


@pytest.mark.parametrize(
    "line",
    [
        "3) Third room",
        "12. Twelfth room",
        "- a dash",
        "> an arrow",
        "# 4 in the list",
        "::: three colons",
        "| a bar",
        "Table: laid for two",
        "[^1]: a typed note",
        "\\# a typed backslash",
        "Keep <!-- these words --> and the end.",
    ],
)
def test_typed_marks_stay_text(tmp_path, line):
    _, text, _ = load(tmp_path, P("Rooms are numbered as on the map."), P(line), P("After it."))
    assert printed(text)[1:] == [("", line), ("", "After it.")]


def test_typed_numbers_reach_the_page(tmp_path):
    lines = ["3) Third room", "7) Seventh room", "12. Twelfth room"]
    path = wordfile.write(tmp_path / "keys.docx", P("Keys", style="Heading1"), *map(P, lines))
    result = ingest([path], tmp_path / "book", "Keys", "A Writer")
    assert result["details"]["coverage"]["ordered_match"]
    blocks = Source(tmp_path / "book").chapters[-1][2]
    assert [b.text for b in blocks if b.kind == "body"] == lines


def test_a_typed_sequence_becomes_a_list_with_its_own_numbers(tmp_path):
    said = ("the ferry", {"italic": True})
    _, text, _ = load(
        tmp_path,
        *[P("4. Take ", said), P("5. Pay the toll."), P("7. Walk.")],
        P("9) Alone."),
        P("Word numbers this", numbered=2),
    )
    assert printed(text) == [
        ("4.", "Take *the ferry*"),
        ("5.", "Pay the toll."),
        ("", "7. Walk."),
        ("", "9) Alone."),
        ("1.", "Word numbers this"),
    ]


def test_table_too_narrow_keeps_typed_marks(tmp_path):
    _, text, _ = load(tmp_path, wordfile.table([["3) One cell"], ["# 4"]]))
    assert [t for _, t in printed(text)] == ["3) One cell # 4"] or [
        t for _, t in printed(text)
    ] == ["3) One cell", "# 4"]


DECIMAL = (
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{}"/><w:lvlText w:val="{}"/></w:lvl>'
)


def test_lists_side_by_side_restart_as_in_word(tmp_path, monkeypatch):
    numbering = (
        f'<w:abstractNum w:abstractNumId="0">{DECIMAL.format("decimal", "%1.")}</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0">'
        '<w:startOverride w:val="1"/></w:lvlOverride></w:num>'
        '<w:num w:numId="3"><w:abstractNumId w:val="0"/></w:num>'
    )
    _, text, losses = load(
        tmp_path,
        *[P(t, numbered=1) for t in ("a", "b", "c")],
        *[P(t, numbered=2) for t in ("d", "e")],
        # A third list with the same definition and no override counts on.
        P("f", numbered=3),
        numbering=numbering,
        monkeypatch=monkeypatch,
    )
    assert printed(text) == [
        ("1.", "a"),
        ("2.", "b"),
        ("3.", "c"),
        ("1.", "d"),
        ("2.", "e"),
        ("3.", "f"),
    ]
    assert not losses


def test_number_styles_the_book_does_not_have_are_reported(tmp_path, monkeypatch):
    numbering = "".join(
        f'<w:abstractNum w:abstractNumId="{n}">{DECIMAL.format(*level)}</w:abstractNum>'
        f'<w:num w:numId="{n}"><w:abstractNumId w:val="{n}"/></w:num>'
        for n, level in enumerate(
            [("decimal", "%1)"), ("upperLetter", "%1."), ("decimal", "Room %1:")], 1
        )
    )
    _, _, losses = load(
        tmp_path,
        *[P("item", numbered=n) for n in (1, 2, 3)],
        numbering=numbering,
        monkeypatch=monkeypatch,
    )
    assert losses["list numbers set in the book's style, not Word's"]["count"] == 2


def test_numbers_from_a_paragraph_style(tmp_path, monkeypatch):
    numbering = (
        f'<w:abstractNum w:abstractNumId="0">{DECIMAL.format("decimal", "%1.")}</w:abstractNum>'
        '<w:num w:numId="7"><w:abstractNumId w:val="0"/></w:num>'
    )
    styles = (
        '<w:style w:type="paragraph" w:styleId="Step"><w:name w:val="Step"/>'
        '<w:pPr><w:numPr><w:numId w:val="7"/></w:numPr></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading9"><w:name w:val="heading 2"/>'
        '<w:basedOn w:val="Step"/></w:style>'
    )
    off = '<w:p><w:pPr><w:pStyle w:val="Step"/><w:numPr><w:numId w:val="0"/></w:numPr></w:pPr>'
    _, text, losses = load(
        tmp_path,
        P("Fill it", style="Step"),
        P("While it heats, wait."),
        P("Light it", style="Step"),
        off + wordfile.run("No number here") + "</w:p>",
        P("Numbered heading", style="Heading9"),
        numbering=numbering,
        styles=styles,
        monkeypatch=monkeypatch,
    )
    assert printed(text) == [
        ("1.", "Fill it"),
        ("", "While it heats, wait."),
        ("2.", "Light it"),
        ("", "No number here"),
        ("", "Numbered heading"),
    ]
    assert losses["automatic numbers on headings and other styles left out"]["count"] == 1


def test_a_list_that_starts_again_is_marked_or_reported():
    listed = "1. a\n2. b\n3. c\n{}1. d\n2. e"
    joined, parted = listed.format(""), listed.format("<!-- new list -->\n")
    assert [label for label, _ in printed(joined)] == ["1.", "2.", "3.", "4.", "5."]
    assert [label for label, _ in printed(parted)] == ["1.", "2.", "3.", "1.", "2."]

    def findings(text):
        blocks = read_blocks("# Keys {#keys}\n\n" + text, "c")
        source = type("Book", (), {"chapters": [("c", {}, blocks)]})
        report = dict(sources={b.src: [1] for b in blocks}, page_count=1)
        found = flow_review(source, report, [])["findings"]
        return [f["source"] for f in found if f["code"] == "list_sequence"]

    # Reported once where the numbers part, and not for each item after it.
    assert findings(joined) == ["c:6"]
    assert findings(parted) == [] == findings("1. a\n1. b\n1. c")


def test_raised_and_lowered_digits(tmp_path):
    body = (
        "<w:p>"
        + raw("The tower is 10")
        + raised("3")
        + raw(" feet, H")
        + raised("2", "subscript")
        + raw("O, 10")
        + raised("-3")
        + raw(", the 5")
        + raised("th")
        + raw(" day")
        + raised("note")
        + "</w:p>"
    )
    path, text, losses = load(tmp_path, body)
    assert printed(text) == [("", "The tower is 10³ feet, H₂O, 10^-3, the 5th daynote")]
    assert losses["raised or lowered text set on the line"]["text"] == ["note"]
    assert word_inventory(path)["ordered_match"]


def test_struck_words_are_kept_and_named(tmp_path):
    body = "<w:p>" + raw("He is ") + raw("not", "<w:strike/>") + raw(" dead.") + "</w:p>"
    _, text, losses = load(tmp_path, body)
    assert printed(text) == [("", "He is not dead.")]
    [found] = [v for k, v in losses.items() if k.startswith("struck-out")]
    assert found["count"] == 1 and found["text"] == ["not"]


def test_text_box_follows_its_paragraph(tmp_path):
    body = [
        P("Before.", extra=textbox(P("Boxed one."), P("Boxed two."))),
        P("After."),
        wordfile.table([["Room", "Notes"], ["1", "CELL"]]).replace(
            P("CELL"), P("In the cell", extra=textbox(P("boxed")))
        ),
    ]
    path, text, losses = load(tmp_path, *body)
    assert [t for _, t in printed(text)][:4] == ["Before.", "Boxed one.", "Boxed two.", "After."]
    assert "| 1 | In the cell boxed |" in text
    assert text.count("Boxed one.") == 1  # The copy for old programs is not a second box.
    assert losses["text boxes set after the paragraph they belong to"]["count"] == 2
    assert word_inventory(path)["ordered_match"]


def test_pictures_saved_twice_or_inside_a_text_box(tmp_path):
    art = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(art, "PNG")
    new, old = wordfile.picture("rId5"), wordfile.picture("rId5", vml=True)
    both = (
        f"<w:r><mc:AlternateContent {MC}><mc:Choice>{new[5:-6]}</mc:Choice>"
        f"<mc:Fallback>{old[5:-6]}</mc:Fallback></mc:AlternateContent></w:r>"
    )
    path = wordfile.write(
        tmp_path / "art.docx",
        P("Art", style="Heading1"),
        P("One.", extra=both),
        P("Two.", extra=textbox(P(extra=new))),
        media={"rId5": ("i.png", art.getvalue())},
    )
    blocks, _ = docx.read(path, images=True)
    assert [b["role"] for b in blocks] == ["heading1", "body", "image", "body", "image"]
    _, losses = docx.read(path)
    assert {"what": "images and drawings left out", "count": 2} in losses


def test_moves_links_rows_and_the_unknown(tmp_path):
    rows = wordfile.table([["Room", "Key"], ["1", "Iron"]]).replace(
        "</w:tbl>",
        "<w:sdt><w:sdtContent>"
        + wordfile.table([["2", "Brass"]]).removeprefix("<w:tbl>").removesuffix("</w:tbl>")
        + "</w:sdtContent></w:sdt></w:tbl>",
    )
    link = (
        '<w:hyperlink xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'relationships" r:id="rId9">{wordfile.run("our site")}</w:hyperlink>'
    )
    path, text, losses = load(
        tmp_path,
        "<w:p><w:moveFrom>" + raw("moved words") + "</w:moveFrom>" + raw("Left.") + "</w:p>",
        "<w:p><w:moveTo>" + raw("moved words") + "</w:moveTo></w:p>",
        "<w:p>" + raw("See ") + link + "<w:r><w:newThing/></w:r></w:p>",
        '<w:p><m:oMath xmlns:m="urn:math"><m:r><m:t>a+b</m:t></m:r></m:oMath></w:p>',
        "<w:customXml>" + P("Wrapped.") + "</w:customXml>",
        rows,
    )
    assert [t for _, t in printed(text)][:4] == ["Left.", "moved words", "See our site", "Wrapped."]
    assert "| 2 | Brass |" in text
    assert losses["link addresses left out: the linked words are kept"]["text"] == ["our site"]
    assert losses["equations left out"]["text"] == ["a+b"]
    assert losses["unsupported newThing left out"]["count"] == 1
    assert losses["tracked deletions left out"]["count"] == 1
    assert word_inventory(path)["ordered_match"]


def test_a_note_cited_in_a_table_stays_with_its_chapter():
    note = dict(role="note", key="f1", text="Mind the step.")
    blocks = [
        dict(role="heading1", text="One"),
        dict(role="table", rows=[["Room"], ["Cellar[^f1]"]]),
        dict(role="heading1", text="Two"),
        dict(role="body", text="Nothing."),
        note,
    ]
    assert note in split_parts(blocks)[0]
