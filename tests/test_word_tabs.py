"""Word tab stops: tabbed paragraphs become tabs blocks that line up in the book."""

import shutil
import sys
import zipfile
from pathlib import Path

from kernfinch import docx
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.printpdf import compose_edition

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from agent_eval import wordfile  # noqa: E402

TAB = "<w:r><w:tab/></w:r>"
# A 9360-twip text width: US Letter with one-inch margins.
PRICES = (
    '<w:tabs><w:tab w:val="left" w:pos="1872"/>'
    '<w:tab w:val="decimal" w:leader="dot" w:pos="8611"/></w:tabs>'
)


def tabbed(*parts, tabs=PRICES, style=None):
    runs = TAB.join(
        wordfile.run(p) if isinstance(p, str) else wordfile.run(p[0], **p[1]) for p in parts
    )
    styled = f'<w:pStyle w:val="{style}"/>' if style else ""
    return f"<w:p><w:pPr>{styled}{tabs}</w:pPr>{runs}</w:p>"


def manuscript(path):
    p = wordfile.paragraph
    path = wordfile.write(
        path,
        p("Prices", style="Heading1"),
        tabbed("Lamp oil", ("per gallon", {"italic": True}), "2.80"),
        tabbed("Chimney glass", "each", "12.50"),
        tabbed("", "Carried", "15.30"),
        p("Tide times follow."),
        tabbed("High water", "6.40", style="Tide", tabs=""),
        # A cleared stop leaves the style's other stop.
        tabbed(
            "Low water",
            "12.55",
            style="Tide",
            tabs='<w:tabs><w:tab w:val="clear" w:pos="4680"/></w:tabs>',
        ),
        # More tabs than stops, and a part too long for one line, stay as paragraphs.
        tabbed("a", "b", "c", "d"),
        tabbed("Note", "x" * 70),
        # Tabs without stops are spaces, as before.
        tabbed("Plain", "text", tabs=""),
    )
    styles = (
        '<w:style w:type="paragraph" w:styleId="Tide"><w:name w:val="Tide"/>'
        '<w:basedOn w:val="TideBase"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="TideBase"><w:name w:val="Tide Base"/>'
        '<w:pPr><w:tabs><w:tab w:val="center" w:pos="4680"/>'
        '<w:tab w:val="right" w:leader="underscore" w:pos="9360"/></w:tabs></w:pPr></w:style>'
    )
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["word/styles.xml"] = parts["word/styles.xml"].replace(
        b"</w:styles>", styles.encode() + b"</w:styles>"
    )
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return path


def test_tab_stops_become_tabs_blocks(tmp_path):
    blocks, _ = docx.read(manuscript(tmp_path / "p.docx"))
    markdown, _ = docx.to_markdown(blocks)
    assert (
        ':::tabs {stops="left 20%, decimal 92% ."}\n'
        "Lamp oil\t*per gallon*\t2.80\n"
        "Chimney glass\teach\t12.50\n"
        "\tCarried\t15.30\n"
        ":::"
    ) in markdown
    assert ':::tabs {stops="center 50%, right 100% _"}\nHigh water\t6.40\n:::' in markdown
    assert ':::tabs {stops="right 100% _"}\nLow water\t12.55\n:::' in markdown
    assert "\na b c d\n" in markdown and f"\nNote {'x' * 70}\n" in markdown
    assert "\nPlain text\n" in markdown


def test_word_tab_stops_line_up_in_the_book(tmp_path):
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (book / "incoming").mkdir()
    manuscript(book / "incoming/prices.docx")
    assert import_docx(book, "incoming/prices.docx", "03_prices")["ok"]
    e, _ = compose_edition(book)
    ops = [op for p in e.pages for op in p.box.ops if op[0] == "line" and op[6]]
    prices = [op for op in ops if op[6][0][2] in ("2.80", "12.50", "15.30")]
    assert len(prices) == 3
    # The decimal points line up.
    points = {round(op[1] + e.t.width_of(op[6][0][2].split(".")[0], op[3]), 2) for op in prices}
    assert len(points) == 1
