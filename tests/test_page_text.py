"""Every written word is on a page, and inside the column of that page."""

import json

import pytest
from PIL import Image

from kernfinch.edition import flow
from kernfinch.edition.printpdf import compose_edition
from kernfinch.model import LayoutError

LINE = "The keeper walked along the quay and counted every lantern in the harbour before dawn. "
STATS = ":::statblock\nname: Ogre\ntype: Giant\nArmor Class: 11\n***Club.*** It hits things.\n:::\n"
ROWS = "| Name | Notes |\n| --- | --- |\n" + f"| Lamp | {LINE}|\n" * 40


def book(root, text, **design):
    (root / "manuscript").mkdir(parents=True, exist_ok=True)
    (root / "manuscript/c.md").write_text(text)
    meta = dict(title="T", author="A", chapters={"c": {}}, parts=[])
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    (root / "system.json").write_text(json.dumps(dict(version="1.1", **design)))
    return root


def drawn(e):
    return " ".join(
        word for page in e.pages for op in page.box.ops if op[0] == "line" for _, _, word in op[6]
    )


def overshoot(e):
    """How far the widest line goes past its own page's column, in points."""
    return max(
        op[1] + op[7] - page.x - page.story_width
        for page in e.pages
        for op in page.box.ops
        if op[0] == "line" and op[2] < e.limit
    )


@pytest.mark.parametrize("family", ["title", "half-title", "toc"])
def test_text_a_front_page_cannot_show_is_refused(tmp_path, family):
    text = f"# A {{#a family={family}}}\n\nZebra one.\n\n# B {{#b}}\n\nBody.\n"
    with pytest.raises(LayoutError) as fail:
        compose_edition(book(tmp_path, text))
    detail = fail.value.detail
    assert (detail["code"], detail["source"], detail["family"]) == ("front", "c:3", family)
    # The page itself, and the contents directive, are as before.
    empty = text.replace("Zebra one.", ":::toc\n:::" if family == "toc" else "")
    assert compose_edition(book(tmp_path, empty))[1]["issues"] == []


def test_epigraph_page_shows_every_line(tmp_path):
    text = (
        "# A {#a family=epigraph}\n\n:::epigraph\nThe sea lends.\n:::\n\nZebra one.\n\n"
        "# C {#c family=copyright}\n\n3. Zebra three\n- Zebra four\n\n# B {#b}\n\nBody.\n"
    )
    words = drawn(compose_edition(book(tmp_path, text))[0])
    assert "The sea lends." in words and "Zebra one." in words
    assert "3. Zebra three" in words and "• Zebra four" in words
    table = text.replace("- Zebra four\n", "- Zebra four\n\n| a |\n| --- |\n| b |\n")
    with pytest.raises(LayoutError) as fail:
        compose_edition(book(tmp_path, table))
    assert fail.value.detail["kind"] == "table"


def test_saving_throws_without_ability_scores(tmp_path):
    text = "# A {#a}\n\n" + STATS.replace("Armor Class", "saves: +1 +2 +3 +4 +5 +6\nArmor Class")
    assert "+1 +2 +3 +4 +5 +6" in drawn(compose_edition(book(tmp_path, text))[0])


@pytest.mark.parametrize(
    "after",
    [LINE * 45, ROWS, f"1. {LINE * 12}\n" * 6, "\n\n".join([f"> {LINE * 9}"] * 8)],
    ids=["paragraph", "table", "list", "quotation"],
)
def test_text_after_a_stat_block_keeps_to_the_column(tmp_path, after):
    text = f"# A {{#a family=literary}}\n\nIntro.\n\n{STATS}\n{after}\n"
    e, report = compose_edition(book(tmp_path, text))
    assert len(e.pages) > 3 and report["issues"] == []
    assert overshoot(e) < 5


def test_a_long_stat_block_keeps_to_the_column(tmp_path):
    traits = "".join(f"***Trait {n}.*** {LINE * 5}\n" for n in range(16))
    text = f"# A {{#a family=literary}}\n\nIntro.\n\n{STATS.removesuffix(':::' + chr(10))}{traits}:::\n"
    e, report = compose_edition(book(tmp_path, text))
    assert report["issues"] == [] and overshoot(e) < 5


def test_a_literary_section_that_starts_on_another_page(tmp_path):
    (tmp_path / "art").mkdir()
    Image.new("RGB", (900, 1350), "teal").save(tmp_path / "art/plate.png")
    story = f"# Two {{#two family=literary{{}}}}\n\n{LINE * 60}\n"
    portrait = '# One {#one}\n\nIntro.\n\n:::art {slot="plate" layout="portrait"}\n:::\n\n'
    for text in (
        portrait + story.replace("{}", ""),
        f"# One {{#one}}\n\n{LINE * 4}\n\n" + story.replace("{}", " flow=yes"),
    ):
        e, report = compose_edition(book(tmp_path, text))
        assert report["issues"] == [], report["issues"][:2]
        assert overshoot(e) < 5


def test_text_past_the_column_is_an_issue(tmp_path, monkeypatch):
    # The earlier behaviour: a stat block's page has a wider column than the pages after it.
    monkeypatch.setattr(flow, "TEXT_PAGES", ("chapter", "continuation"))
    text = f"# A {{#a family=literary}}\n\nIntro.\n\n{STATS}\n{LINE * 45}\n"
    report = compose_edition(book(tmp_path, text))[1]
    [found] = [v for v in report["issues"] if v["code"] == "column"]
    assert found["source"] == "c:12" and found["points"] > 20
