"""Words divided for the page are whole again for a screen reader and in the reading copy."""

import json
import re
import shutil
from io import BytesIO
from types import SimpleNamespace as NS

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader
from test_page_text import book

from kernfinch import comparison
from kernfinch.edition.printpdf import compose_edition, draw, produce
from kernfinch.edition.proofreview import export
from kernfinch.edition.tagged import Tags
from kernfinch.edition.type import Cut, Origin, Runs, Type, tokens

SOFT = b"/Span <</ActualText <FEFF00AD>>> BDC"
STORY = [
    "The harbourmaster remembered every circumstance surrounding the disappearance, although "
    "neighbouring householders considered his extraordinary recollections questionable.",
    "Understandably, the well-known boat-builders and their hard-working apprentices were "
    "uncomfortable whenever unfamiliar travellers mentioned the abandoned observatory.",
    "Nevertheless, correspondence between the lighthouse-keeper and the superintendent "
    "demonstrated considerable disagreement about responsibility for the arrangements.",
]
TEXT = (
    "# Quay {#quay family=literary}\n\n"
    + "\n\n".join([STORY[0]] + [" ".join(STORY[n % 3 :] + STORY[: n % 6 + 1]) for n in range(30)])
    + "\n\n- "
    + "\n- ".join(STORY)
    + "\n\n# Notes {#notes family=reference}\n\n"
    + "\n\n".join(STORY)
    + "\n\n| Person | Undertaking | Circumstances | Recommendations |\n| --- | --- | --- | --- |\n"
    + "| Harbourmaster | Correspondence | Extraordinarily uncomfortable | Reconsideration |\n" * 3
)


def strings(node):
    for part in node["parts"]:
        if isinstance(part, str):
            yield part
        else:
            yield from strings(part)


def spoken(page):
    """The lines of a page that are read out."""
    return [
        op[6]
        for op in page.box.ops
        if op[0] == "line"
        and isinstance(getattr(op[6], "origin", None), Origin)
        and op[6].origin.role not in ("running head", "folio", "ornament")
    ]


def lines(e):
    return [runs for page in e.pages for runs in spoken(page)]


def written(origin):
    return " ".join("".join(part for _, part in word) for word in tokens(origin.text, origin.face))


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    folder = tmp_path_factory.mktemp("reading")
    root = book(folder / "book", TEXT)
    produce(root, folder / "proof")
    return NS(root=root, proof=folder / "proof", edition=compose_edition(root)[0])


def test_the_reading_order_holds_whole_words(made):
    pages = json.loads((made.proof / "reading-order.json").read_text())
    ends = [runs[-1][2] for runs in lines(made.edition)]
    assert sum(isinstance(w, Cut) and w.added for w in ends) > 20
    read = " ".join(s for page in pages for node in page for s in strings(node)).casefold()
    for origin in dict.fromkeys(runs.origin for runs in lines(made.edition)):
        assert written(origin).casefold() in read, written(origin)
    assert not re.search(r"\w- \w", read)


def test_a_word_divided_by_a_page_turn_is_whole_on_the_first_page(made):
    turns = []
    pages = [(page.number, spoken(page)) for page in made.edition.pages]
    for (number, rows), (_, after) in zip(pages, pages[1:]):
        if rows and isinstance(rows[-1][-1][2], Cut):
            turns.append((number, rows[-1][-1][2][:-1] + after[0][0][2]))
    assert turns
    pages = json.loads((made.proof / "reading-order.json").read_text())
    for number, word in turns:
        before, after = (
            [s for node in pages[n] for s in strings(node)] for n in (number - 1, number)
        )
        assert before[-1].endswith(word) and not after[0].startswith(word[-4:])


def test_a_large_first_letter_belongs_to_its_word_and_paragraph(made):
    pages = json.loads((made.proof / "reading-order.json").read_text())
    first = next(node for page in pages for node in page if node["role"] == "P")
    text = " ".join(strings(first))
    assert text.casefold().startswith("the harbourmaster remembered every circumstance")


def test_only_added_hyphens_are_soft_in_the_pdf(made):
    pdf = PdfReader(made.proof / "interior.pdf")
    soft = sum(page.get_contents().get_data().count(SOFT) for page in pdf.pages)
    added = [w for runs in lines(made.edition) for *_, w in runs if getattr(w, "added", False)]
    assert soft == len(added) > 20 and all(w.endswith("-") for w in added)
    # The hyphens of "well-known" and the like are the writer's, at a line end or not.
    for runs, after in zip(lines(made.edition), lines(made.edition)[1:]):
        if runs.origin is after.origin and runs[-1][2].endswith("-"):
            whole = runs[-1][2] + after[0][2]
            assert runs[-1][2].added == (whole not in written(runs.origin).split())


def test_the_page_looks_the_same_and_print_is_untouched(made, tmp_path):
    plain = BytesIO()
    draw(made.edition, plain, tmp_path)
    assert SOFT not in b"".join(page.get_contents().get_data() for page in PdfReader(plain).pages)
    tagged = (made.proof / "interior.pdf").read_bytes()
    with pdfium.PdfDocument(tagged) as doc:
        count = len(doc)
    for n in range(count):
        views = []
        for data in (plain.getvalue(), tagged):
            with pdfium.PdfDocument(data) as doc:
                views.append(doc[n].render(scale=2).to_pil().tobytes())
        assert views[0] == views[1], n + 1


@pytest.mark.parametrize("poppler", [True, False])
def test_a_comparison_with_the_print_edition_finds_the_same_text(
    made, tmp_path, monkeypatch, poppler
):
    if not poppler:
        monkeypatch.setattr(comparison.shutil, "which", lambda name: None)
    elif not shutil.which("pdftotext"):
        pytest.skip("Poppler is not installed")
    plain = tmp_path / "plain.pdf"
    draw(made.edition, plain, tmp_path)
    texts = []
    for path in (plain, made.proof / "interior.pdf"):
        with pdfium.PdfDocument(path) as doc:
            texts.append(comparison.read_text(path, doc))
    assert texts[0] == texts[1] and any("-\n" in page for page in texts[0]) == poppler


def test_the_reading_copy_shows_whole_words(made, tmp_path):
    export(made.proof, tmp_path / "copy.html")
    html = (tmp_path / "copy.html").read_text()
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).casefold()
    for paragraph in STORY:
        assert paragraph.casefold() in text
    assert "<p>t</p>" not in html.casefold() and "<p></p>" not in html


def test_long_addresses_and_words_over_three_lines(tmp_path):
    e = compose_edition(book(tmp_path, "# A {#a}\n\nText.\n"))[0]
    tags, painted = Tags(e), []
    canvas = NS(addLiteral=painted.append)

    def read(*rows):
        origin = Origin("", 100, 10, 12, flow="Body")
        ops = [
            ("line", 0, 12 * n, 10, 0, "", Runs([(0, "r", w)], 1, origin), 0)
            for n, w in enumerate(rows)
        ]
        page = NS(box=NS(ops=ops), number=1, types=e.t)
        for _ in tags.operations(canvas, page):
            pass
        return tags.lines[-1]

    def part(text, added):
        word = Cut(text)
        word.added = added
        return word

    assert read(part("https://www.", False), "example.org/a") == ["https://www.example.org/a", None]
    assert read(part("coun-", True), part("ter-", True), "part") == ["counterpart", None, None]
    assert read("well-", "known") == ["well-", "known"]


def test_the_line_breaker_says_which_hyphens_it_added(tmp_path):
    source = compose_edition(book(tmp_path, "# A {#a}\n\nText.\n"))[0].s
    rows = Type(source)._wrap("circumstances", 34, 10, "r", 0, 0, "left", 0, True)
    words = [row[0][0][0][1] for row in rows]
    assert len(words) > 2 and "".join(w.rstrip("-") for w in words) == "circumstances"
    assert all(w.added for w in words[:-1]) and not isinstance(words[-1], Cut)
    rows = Type(source)._wrap("and/or/neither", 34, 10, "r", 0, 0, "left", 0, True)
    words = [row[0][0][0][1] for row in rows]
    assert "".join(words) == "and/or/neither" and not any(getattr(w, "added", 0) for w in words)
