"""Automatic styles: style every match of a pattern or word list."""

import json
import shutil
from pathlib import Path

import pytest

from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import NOBREAK, SMALL_CAPS, AutoStyle, auto_style
from kernfinch.edition.words import extract, trace

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"


def rule(**kw):
    return AutoStyle.model_validate(kw)


def test_matches_gain_markup_but_not_twice():
    ships = [rule(words=["Grey Heron"], italic=True)]
    assert auto_style("The Grey Heron sailed.", ships, "text") == "The *Grey Heron* sailed."
    # Already italic, or crossing existing markup: left as written.
    assert auto_style("The *Grey Heron* sailed.", ships, "text") == "The *Grey Heron* sailed."
    assert auto_style("The Grey *Heron* sailed.", ships, "text") == "The Grey *Heron* sailed."
    both = [rule(pattern="^Note:", bold=True, italic=True)]
    assert auto_style("Note: wet.", both, "text") == "***Note:*** wet."


def test_places_case_and_rule_order():
    names = [rule(words=["heron"], bold=True, case=False, places=["tables"])]
    assert auto_style("A Heron.", names, "text") == "A Heron."
    assert auto_style("A Heron.", names, "tables") == "A **Heron**."
    # Overlapping matches: the earlier rule wins, and counts say which matched.
    rules = [rule(pattern=r"Grey \w+", bold=True), rule(words=["Heron"], italic=True)]
    counts = {}
    assert auto_style("Grey Heron", rules, "text", counts) == "**Grey Heron**"
    assert counts == {0: 1}


def test_nobreak_joins_words_without_markup():
    units = [rule(pattern=r"\d+ miles", nobreak=True)]
    assert auto_style("about 12 miles out", units, "text") == f"about 12{NOBREAK}miles out"


@pytest.mark.parametrize(
    "kw, message",
    [
        (dict(bold=True), "either a pattern or a list"),
        (dict(pattern="x", words=["x"], bold=True), "either a pattern or a list"),
        (dict(pattern="x"), "bold, italic, small_caps or nobreak"),
        (dict(pattern="(", bold=True), "does not compile"),
        (dict(pattern="x*", bold=True), "must not match empty"),
        (dict(pattern="x", small_caps=True, bold=True), "cannot also be bold"),
    ],
)
def test_bad_rules_are_refused(kw, message):
    with pytest.raises(ValueError, match=message):
        rule(**kw)


@pytest.fixture
def book(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    system = json.loads((root / "system.json").read_text())
    system["auto_styles"] = [
        {"words": ["Grey Heron"], "italic": True},
        {"pattern": "^Note:", "bold": True},
        {"pattern": r"\b\d+ fathoms\b", "nobreak": True},
        {"pattern": "zzzz", "bold": True},
    ]
    (root / "system.json").write_text(json.dumps(system))
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\n## The boats\n\nNote: the Grey Heron lay at anchor in 9 fathoms, well out past"
        " the bar, where the water ran clear and cold.\n\n| Boat | Depth |\n|---|---|\n"
        "| Grey Heron | 9 fathoms |\n| Skiff | 2 fathoms |\n"
    )
    return root


def test_a_book_sets_the_styles_and_reports_each_rule(book, tmp_path):
    e, _ = compose_edition(book)
    runs = [r for p in e.pages for op in p.box.ops if op[0] == "line" for r in op[6]]
    faces = {word: face for _, face, word in runs}
    assert faces["Note:"] == "b" and faces["Grey"] == "i" and faces["Heron"] == "i"
    # The joined words are one word, drawn with a space.
    assert faces["9 fathoms"] == "r" and "fathoms" not in faces
    out = tmp_path / "out"
    assert produce(book, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    assert [r["matches"] for r in report["auto_styles"]] == [2, 1, 3, 0]
    audits = trace(book, report, extract(out / "interior.pdf"))
    # The styled paragraph and table cells are still found word for word in the PDF.
    assert not [a for a in audits if a["status"] == "unresolved"]


def test_a_notes_rule_styles_endnotes_but_not_the_text(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "notes")
    system = json.loads((root / "system.json").read_text())
    system["notes"] = "end"
    system["auto_styles"] = [{"words": ["harbourmaster"], "bold": True, "places": ["notes"]}]
    (root / "system.json").write_text(json.dumps(system))
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text() + "\nThe harbourmaster kept the log.[^hm]\n\n"
        "[^hm]: The harbourmaster signed each page.\n"
    )
    e, _ = compose_edition(root)
    faces = [
        face
        for p in e.pages
        for op in p.box.ops
        if op[0] == "line"
        for _, face, word in op[6]
        if word == "harbourmaster"
    ]
    assert faces == ["r", "b"]


def test_small_caps_mark_each_word_and_skip_emphasis():
    acronyms = [rule(pattern=r"\b[A-Z]{2,}\b", small_caps=True)]
    sc = SMALL_CAPS
    assert (
        auto_style("The RNLI and NATO.", acronyms, "text") == f"The {sc}RNLI{sc} and {sc}NATO{sc}."
    )
    # Inside italic or bold, or already small caps: left alone.
    assert auto_style("*The RNLI*", acronyms, "text") == "*The RNLI*"
    names = [rule(words=["Lantern Tide"], small_caps=True)]
    assert auto_style("Lantern Tide", names, "text") == f"{sc}Lantern{sc} {sc}Tide{sc}"


def test_small_caps_set_in_the_body_font(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "caps")
    system = json.loads((root / "system.json").read_text())
    system["auto_styles"] = [{"pattern": r"\b[A-Z]{3,}\b", "small_caps": True}]
    (root / "system.json").write_text(json.dumps(system))
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + "\nThe RNLI boat came out of the harbour at dusk.\n")
    e, _ = compose_edition(root)
    runs = {w: f for p in e.pages for op in p.box.ops if op[0] == "line" for _, f, w in op[6]}
    assert runs["RNLI"] == "rsc" and runs["boat"] == "r"
    assert e.t.selection["rsc"]["smcp"] and e.t.selection["rsc"]["c2sc"]
    # Capitals in small caps are narrower than in roman.
    small = e.t.width_of(SMALL_CAPS + "RNLI" + SMALL_CAPS, 10)
    assert small < 0.95 * e.t.width_of("RNLI", 10)
    out = tmp_path / "out"
    assert produce(root, out)["ok"]
    report = json.loads((out / "report.json").read_text())
    audits = trace(root, report, extract(out / "interior.pdf"))
    assert not [a for a in audits if a["status"] == "unresolved"]
