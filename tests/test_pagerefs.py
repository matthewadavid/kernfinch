"""Typed page numbers in a Word file, linked through the labels on its headings."""

from pathlib import Path

import pytest
from test_languages import P, book

from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.pagerefs import link
from kernfinch.edition.printpdf import compose_edition

LABELS = [("Oven", (8, 8)), ("The Yard", (9, 10)), ("The Guest", (11, 11))]


def linked(text, extra=""):
    chapters = [
        ("a", f"# Oven {{#oven}}\n\n{text}\n", "Oven"),
        ("b", f"# The Yard {{#the-yard}}\n\n## The Long Year\n\nText.\n{extra}", "The Yard"),
        ("c", "# The Guest {#the-guest}\n\nText.\n", "The Guest"),
    ]
    made, found, left = link(chapters, LABELS, {"oven", "the-yard", "the-guest"})
    return made[0][1].split("\n")[2], made[1][1], found, left


def test_a_number_leads_to_the_chapter_with_its_label():
    text, _, found, left = linked("See page 10. Then p. 8.")
    assert text == "See page {{page:the-yard}}. Then p. {{page:oven}}."
    assert not left and [(f["page"], f["target"]) for f in found] == [(10, "the-yard"), (8, "oven")]


def test_a_section_named_in_the_sentence_is_the_target():
    text, yard, *_ = linked("Cold. Otherwise play *The Long Year* (S. 9).")
    assert text.endswith("(S. {{page:the-long-year}}).")
    assert "## The Long Year {#the-long-year}" in yard
    # Named in the sentence before, it is not what this number means.
    text, yard, *_ = linked("Play The Long Year. It starts on page 9.")
    assert "{{page:the-yard}}" in text and "## The Long Year\n" in yard


def test_numbers_in_a_list_count_only_after_a_page():
    text, *_ = linked("Tests (S. 8), Glocke (9), Gast (9 und 11), Stufe (99).")
    assert text == (
        "Tests (S. {{page:oven}}), Glocke ({{page:the-yard}}), "
        "Gast ({{page:the-yard}} und {{page:the-guest}}), Stufe (99)."
    )
    plain = "Strength 14 (9) and 12 (11). Then p. 8. Dexterity (9)."
    assert linked(plain)[0] == plain.replace("p. 8", "p. {{page:oven}}")


def test_what_cannot_be_matched_is_listed_and_left_alone():
    plain = "See page 40, and pages 9 and 10 for the map."
    text, _, found, left = linked(plain)
    assert text == plain and not found
    assert [row["pages"] for row in left] == [[40], [9, 10]]


@pytest.mark.parametrize(
    "tail",
    [
        "page 8 and 9 goblins wait",
        "p. 8 & 9 *goblins*",
        "S. 8 und 9 Kobolde",
        "página 8 y 9 duendes",
        "page 8 and 9-foot walls",
        "page 8 – 9 goblins wait",
    ],
)
def test_a_count_after_a_page_number_is_not_a_page(tail):
    text, _, found, left = linked(f"See {tail}.")
    assert text == f"See {tail}.".replace("8", "{{page:oven}}", 1)
    assert [f["page"] for f in found] == [8]
    assert [(row["pages"], row["reason"]) for row in left] == [([9], "ambiguous quantity")]
    assert "9" in left[0]["text"]


@pytest.mark.parametrize(
    "tail", ["page 8 and 9,000 coins", "page 8 and 9.5 miles", "p. 8 and 9:30"]
)
def test_part_of_a_longer_number_is_not_a_page(tail):
    text, _, found, left = linked(f"See {tail}.")
    assert text == f"See {tail}.".replace("8", "{{page:oven}}", 1)
    assert [f["page"] for f in found] == [8] and not left


@pytest.mark.parametrize(
    "tail",
    [
        "pages 8 and 9 for the map",
        "Seiten 8 und 9 zeigen den Hof",
        "page 8 and 9.",
        "(S. 8 und 9) gibt es mehr",
        "**p. 8 & 9**, then",
        "pages 8–9 now",
        "p. 8–9 now",
        "page 8 and 9",
    ],
)
def test_two_pages_are_still_two_pages(tail):
    text, _, found, left = linked(f"See {tail}")
    assert [f["page"] for f in found] == [8, 9] and not left
    assert text.count("{{page:") == 2


def test_directives_and_headings_keep_their_numbers():
    _, yard, found, _ = linked("None.", '\n## On page 8\n\n:::art {slot="x" alt="page 8"}\n:::\n')
    assert "## On page 8\n" in yard and 'alt="page 8"' in yard and not found


def test_an_import_links_and_the_book_builds(tmp_path):
    root = book(
        tmp_path,
        "de_DE",
        P("Das Haus    PDF 02", style="Heading1"),
        P("Der Hof liegt auf S. 4. Mehr auf S. 30."),
        P("Die Gasse    PDF 03", style="Heading1"),
        P("Ein Satz über die Gasse."),
        P("Der Hof    PDF 04", style="Heading1"),
        P("Zurück zum Haus (S. 2)."),
    )
    result = import_docx(root, "incoming/book.docx", "ch", split=True)["imported"]
    assert [(r["page"], r["target"]) for r in result["page_references"]] == [
        (4, "der-hof"),
        (2, "das-haus"),
    ]
    assert result["typed_pages"][0]["pages"] == [30]
    assert next(x["count"] for x in result["left_out"] if x["what"].startswith("page numbers")) == 1
    e, report = compose_edition(Path(root))
    assert not report["issues"] and {"der-hof", "das-haus"} <= e.refs
