"""Every brief's checker must fail on the untouched project and pass on its oracle."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/agent_eval"))

from briefs import BRIEFS, commit, tip  # noqa: E402


@pytest.mark.parametrize("brief", BRIEFS, ids=[b.name for b in BRIEFS])
def test_brief_checker(brief, tmp_path):
    brief.setup(tmp_path)
    doc = tip(tmp_path) if brief.kind == "document" else None
    assert brief.check(tmp_path, doc), "checker passes before any work"
    brief.oracle(tmp_path)
    doc = tip(tmp_path) if brief.kind == "document" else None
    assert brief.check(tmp_path, doc) == []


def named(name, folder):
    brief = next(b for b in BRIEFS if b.name == name)
    brief.setup(folder)
    return brief


def test_long_words_can_be_fitted_with_the_paragraph_composer(tmp_path):
    brief = named("long-words", tmp_path)
    commit(
        tmp_path,
        dict(kind="document", set={"language": "en_GB"}),
        dict(kind="style", id="body", set={"hyphenate": True, "composer": "paragraph"}),
    )
    assert brief.check(tmp_path, tip(tmp_path)) == []


def test_text_can_run_round_a_picture_that_lies_on_its_frame(tmp_path):
    brief = named("picture-wrap", tmp_path)
    photo = dict(kind="rect", fill="grey", x=230, y=170, w=160, h=120, wrap=12)
    label = dict(kind="label", style="folio", x=230, y=294, w=160, h=14, text="Harbour wall, 1921")
    beside = dict(kind="frame", story="main", order=2, x=42, y=288, w=176, h=51)
    below = dict(kind="frame", story="main", order=3, x=42, y=347, w=348, h=244)
    commit(
        tmp_path,
        dict(op="add", kind="color", id="grey", value="#D9D9D9"),
        dict(op="add", kind="item", id="photo", into="opening", value=photo),
        dict(op="add", kind="item", id="caption", into="opening", value=label),
        dict(kind="item", id="body", set={"h": 118}),
        dict(op="add", kind="item", id="beside", into="opening", after="body", value=beside),
        dict(op="add", kind="item", id="below", into="opening", after="beside", value=below),
    )
    assert brief.check(tmp_path, tip(tmp_path)) == []
    commit(tmp_path, dict(kind="item", id="photo", set={"wrap": None}))
    assert "text in frame body overlaps photo" in brief.check(tmp_path, tip(tmp_path))


def test_transcript_summary():
    import json

    from run import summarize

    rev = "a" * 64
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "mcp__kernfinch__layout_edit",
                        "input": {},
                    },
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "is_error": True,
                        "content": [
                            {
                                "type": "text",
                                "text": '{"ok": false, "error": {"code": "superseded"}}',
                            }
                        ],
                    },
                ]
            },
        },
        {
            "type": "result",
            "subtype": "success",
            "num_turns": 3,
            "total_cost_usd": 0.12,
            "result": f"Done.\nFINAL: {rev}",
        },
    ]
    summary = summarize("\n".join(map(json.dumps, events)) + "\nnot json", "", 1.0)
    assert summary["tool_errors"] == {"layout_edit:superseded": 1}
    assert summary["final_revision"] == rev and summary["finished"] and summary["tool_calls"] == 1
