"""Proofing: the spelling report and the list of words broken across lines."""

import json
import re
import shutil
from pathlib import Path

import pytest

from kernfinch.edition.printpdf import produce

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"
LANTERN = Path(__file__).parent / "fixtures/lantern-tide"
TEXT = (
    "\n## Spelling\n\nThe colour of the harbour wall was grey, and teh keeper had organised "
    "the logbook. Elspeth said the oystercatcher's nest was on the LNER embankment. "
    "The NPCs set the DCs. As Ys and Xs go, Ts is odd.\n\n"
    "| Item | Note |\n|---|---|\n| Lamp | recieved |\n"
)


def build(tmp_path, **design):
    root = shutil.copytree(DEMO, tmp_path / "book")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **design}))
    path = root / "manuscript/02_marks.md"
    path.write_text(path.read_text() + TEXT)
    return produce(root)["report"]


def test_unknown_words_are_listed_with_pages_and_suggestions(tmp_path):
    report = build(tmp_path, hyphen_language="en_US")
    spelling = report["spelling"]
    words = {w["word"]: w for w in spelling["words"]}
    assert spelling["language"] == "en"
    # American English: the British spellings are flagged, typos get a suggestion.
    assert {"colour", "harbour", "organised", "teh", "recieved"} <= set(words)
    assert words["teh"]["suggestion"] == "the" and words["teh"]["pages"]
    # Capitalised words are kept apart as possible names; acronyms are skipped, plural
    # ones too. A single capital with an s is not an acronym.
    assert [n["word"] for n in spelling["names"]] == ["Elspeth", "Xs", "Ys"]
    assert "oystercatcher" not in words and "LNER" not in words


def test_british_english_accepts_british_spellings(tmp_path):
    spelling = build(tmp_path, hyphen_language="en_GB")["spelling"]
    assert spelling["language"] == "en_GB"
    assert {w["word"] for w in spelling["words"]} == {"teh", "recieved"}


def test_more_british_spellings():
    from kernfinch.edition.proofing import checker, known

    spell = checker("en")
    for word in ("fibres", "mould", "moulds", "mouldy"):
        assert known(spell, word, True) and not known(spell, word, False)


def test_the_book_word_list_and_switching_off(tmp_path):
    words = build(tmp_path / "a", spelling_words=["teh", "Elspeth", "recieved"])["spelling"]
    assert not [w for w in words["words"] if w["word"] in ("teh", "recieved")]
    assert [n["word"] for n in words["names"]] == ["Xs", "Ys"]
    off = build(tmp_path / "b", spelling_language="off")["spelling"]
    assert off == dict(language=None, words=[], names=[])


def test_every_line_end_break_is_listed(tmp_path):
    root = shutil.copytree(LANTERN, tmp_path / "lantern")
    report = produce(root)["report"]
    breaks = report["hyphenation"]
    assert len(breaks) >= 5
    manuscript = " ".join(p.read_text() for p in (root / "manuscript").glob("*.md"))
    for item in breaks:
        assert re.fullmatch(r"[^\W\d_']+-[^\W\d_']+", item["word"]), item
        joined = item["word"].replace("-", "")
        # A dictionary break joins into a manuscript word; a compound keeps its hyphen.
        assert joined in manuscript or item["word"] in manuscript, item
        assert 1 <= item["page"] <= report["page_count"]


@pytest.mark.parametrize("value", ["english", "en-GB", "", "cy"])
def test_spelling_language_must_be_a_code(tmp_path, value):
    with pytest.raises(ValueError):
        build(tmp_path, spelling_language=value)


def test_picture_captions_are_spellchecked(tmp_path):
    from PIL import Image

    root = shutil.copytree(DEMO, tmp_path / "book")
    (root / "art").mkdir()
    Image.new("RGB", (300, 200), (90, 110, 130)).save(root / "art/lamp.png")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + '\n:::art {slot="lamp" layout="auto"}\n**The lamp.** The keepr trims the wick.\n:::\n'
    )
    words = {w["word"]: w for w in produce(root)["report"]["spelling"]["words"]}
    assert words["keepr"]["suggestion"] and words["keepr"]["pages"]


def test_web_and_email_addresses_are_not_spellchecked(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text() + "\nSee https://www.dndbeyond.com/srd, creativecommons.org/licenses"
        " or write to tidekeepr@harbour.co.uk, said the keepr.\n"
    )
    words = {w["word"] for w in produce(root)["report"]["spelling"]["words"]}
    assert "keepr" in words
    assert not {"https", "www", "dndbeyond", "srd", "creativecommons", "tidekeepr"} & words


def test_contractions_hyphenated_parts_and_mixed_spelling(tmp_path):
    root = shutil.copytree(DEMO, tmp_path / "book")
    path = root / "manuscript/02_marks.md"
    path.write_text(
        path.read_text()
        + "\nShe might’ve said it matter-of-factly, of a pre-existing draught. The colour ran; the "
        "color stayed. They could hear our four shoes. It blurgh’ll not do.\n"
    )
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, "hyphen_language": "en_GB"}))
    spelling = produce(root)["report"]["spelling"]
    assert [w["word"] for w in spelling["words"]] == ["blurgh'll"]
    assert spelling["mixed"] == [
        dict(british="colour", british_count=1, american="color", american_count=1)
    ]
