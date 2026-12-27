"""Requests in plain words get a style that suits them, with reasons and warnings."""

import json
from pathlib import Path

import pytest

from kernfinch.cli import main
from kernfinch.edition import advice, brands
from kernfinch.edition.pieces import KINDS

REQUESTS = json.loads(Path(__file__).with_name("style_requests.json").read_bytes())


@pytest.fixture(autouse=True)
def only_bundled_styles(monkeypatch, tmp_path):
    monkeypatch.setenv("KERNFINCH_STYLES", str(tmp_path / "none"))


def keys(brief):
    return [row["direction"] for row in brands.propose(brief)["directions"]]


def test_everyday_requests_get_a_style_that_suits_them():
    """The list may grow. A change to the words must not make the advice worse on the whole."""
    answers = [(row, brands.propose(row["brief"])) for row in REQUESTS]
    missed = [
        (row["brief"], answer["directions"][0]["direction"])
        for row, answer in answers
        if answer["directions"][0]["direction"] not in row["best"]
    ]
    assert len(missed) <= len(REQUESTS) * 0.05, missed
    wrong = [(row["brief"], a["piece"]) for row, a in answers if a["piece"] != row["piece"]]
    assert len(wrong) <= len(REQUESTS) * 0.05, wrong
    assert {key for row in REQUESTS for key in row["best"]} == set(brands.catalog())


@pytest.mark.parametrize(
    "brief, best",
    [
        ("a ghost story for young children", "paper-boat"),
        ("a ghost story for 8 year olds", "paper-boat"),
        ("not a children's book, a horror novel", "ravenwood"),
        ("a memoir about my years as a detective", "lamplight"),
        ("a romance with navy and gold headings", "foxglove"),
        ("Poesie: a book of poems", "stillwater"),
    ],
)
def test_readers_denials_and_subjects_count(brief, best):
    assert keys(brief)[0] == best


def test_a_denied_word_does_not_count():
    assert "scary" not in advice.terms("not too scary, with a bear")
    assert "bear" in advice.terms("not too scary, with a bear")


@pytest.mark.parametrize(
    "brief, kind",
    [
        ("a poster for a jazz night", "poster"),
        ("a novel about a magazine editor", None),
        ("something for our church, a newsletter", "newsletter"),
        ("a cookbook", None),
    ],
)
def test_a_print_piece_is_told_from_a_book(brief, kind):
    answer = brands.propose(brief)
    assert answer["piece"] == kind
    made = answer["directions"][0]["make"]
    if kind:
        assert made["size_mm"] == list(KINDS[kind][0])
        assert made["commands"][0].startswith(f"kernfinch start {kind}")
    else:
        assert made["size_mm"] == brands.about(answer["directions"][0]["direction"])["trim_mm"]


def test_advice_says_when_nothing_points_to_a_style(capsys):
    assert brands.propose("zebra crossing")["clear"] is False
    assert brands.propose("a pirate novel")["clear"] is True
    assert main(["style-list", "zebra crossing"]) == 0
    assert "Nothing in the description points clearly" in capsys.readouterr().out


def test_the_short_answer_has_reasons_warnings_and_a_command(capsys):
    assert main(["style-list", "a", "haunted", "house"]) == 0
    shown = capsys.readouterr().out
    assert shown.index("ravenwood") < shown.index("Brief matches haunted")
    assert "Not for: young children" in shown
    assert "kernfinch make story.docx --style ravenwood" in shown


def test_every_style_says_what_it_is_not_for():
    for key, row in brands.about().items():
        assert row["avoid"] and row["words"] and row["against"], key
        clash = advice.forms(row["words"]) & advice.forms(row["against"])
        assert not clash, (key, clash)


def test_a_style_of_your_own_needs_no_word_lists(monkeypatch, tmp_path):
    own = brands.records()["lamplight"]
    own = {k: v for k, v in own.items() if k not in ("avoid", "hints", "against")}
    (tmp_path / "my-press.json").write_text(json.dumps(own | {"words": "zebra"}), encoding="utf-8")
    monkeypatch.setenv("KERNFINCH_STYLES", str(tmp_path))
    first = brands.propose("a zebra book")["directions"][0]
    assert first["direction"] == "my-press" and first["avoid"] == ""
