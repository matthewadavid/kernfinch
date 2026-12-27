"""Approving a spread keeps it as it is, and leaves the rest of the book as it was."""

import json
import random

import pytest

from kernfinch.edition import brands
from kernfinch.edition.builder import draft, revise
from kernfinch.edition.incremental import Session
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.spreadedit import Edits
from kernfinch.edition.templates import Plan
from kernfinch.model import LayoutError

LINE = (
    "The keeper walked along the quay and counted every lantern in the harbour before dawn came. "
)


def chapter(seed):
    """Paragraphs, lists and a long table that page finishing has work to do on."""
    r = random.Random(seed)
    parts = []
    for _ in range(4):
        parts.append("## Heading")
        for _ in range(r.randint(1, 4)):
            parts.append(LINE * r.randint(1, 5) + "It ended" + " there" * r.randint(1, 9) + ".")
        parts.append("These are the things to carry:")
        parts.append("\n".join([f"- {LINE}Item."] * r.randint(3, 6)))
    rows = [f"|Row {i}|The keeper walked along the quay.|" for i in range(r.randint(20, 60))]
    parts.append("\n".join(["|Name|Notes|", "|---|---|", *rows]))
    return "\n\n".join(parts) + "\n"


def project(root, *seeds):
    (root / "manuscript").mkdir(parents=True)
    names = [f"c{i}" for i in range(len(seeds))]
    for name, seed in zip(names, seeds):
        (root / f"manuscript/{name}.md").write_text(
            f"# Part {name} {{#{name} family=reference}}\n\n{chapter(seed)}"
        )
    meta = dict(title="T", author="A", chapters={n: {} for n in names}, parts=[])
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    settings = dict(version="1.1", finish_pages=True, composer="quality")
    (root / "system.json").write_text(json.dumps(settings))
    plan = draft(root, "A field manual", brands.load("lamplight"), "field-manual")
    return root, plan.patch()


def locked(patch, prints):
    plan = Plan.model_validate(patch)
    changed = plan.model_copy(deep=True)
    changed.edits = changed.edits or Edits()
    changed.edits.locks = prints
    return revise(plan, changed).patch()


@pytest.mark.parametrize("seed", [0, 1, 6, 10])
def test_every_spread_can_be_locked_as_built(tmp_path, seed):
    root, patch = project(tmp_path / "book", seed)
    _, before = compose_edition(root, patch)
    prints = before["spread_fingerprints"]
    _, after = compose_edition(root, locked(patch, prints))
    assert after["spread_fingerprints"] == prints
    assert after["finishing"] == before["finishing"]
    assert after["design"]["locks"] == prints
    session = Session()
    session.compose(root, patch)
    assert session.compose(root, locked(patch, prints))["spread_fingerprints"] == prints


def test_a_live_session_builds_the_same_pages(tmp_path):
    # Finishing splits this table at another row. The session must not reuse the first split.
    root, patch = project(tmp_path / "book", 1)
    _, fresh = compose_edition(root, patch)
    assert [v["kind"] for v in fresh["finishing"]["selected"]] == ["table_balance"]
    session = Session()
    for _ in range(2):
        live = session.compose(root, patch)
        assert live["tables"] == fresh["tables"]
        assert live["spread_fingerprints"] == fresh["spread_fingerprints"]


def test_a_change_elsewhere_keeps_a_locked_spread(tmp_path):
    root, patch = project(tmp_path / "book", 1, 0)
    _, before = compose_edition(root, patch)
    prints = {"2": before["spread_fingerprints"]["2"]}
    last = root / "manuscript/c1.md"
    last.write_text(last.read_text().replace("It ended", "At last it ended", 1))
    _, after = compose_edition(root, locked(patch, prints))
    assert after["spread_fingerprints"]["2"] == prints["2"]
    # Other pages are still finished.
    assert any(v["page"] > 3 for v in after["finishing"]["selected"])
    first = root / "manuscript/c0.md"
    first.write_text(first.read_text().replace("It ended", "At last it ended"))
    with pytest.raises(LayoutError) as fail:
        compose_edition(root, locked(patch, prints))
    assert fail.value.detail["code"] == "spread_lock" and fail.value.detail["pages"] == [2]


def test_spreads_approved_without_finishing_are_kept(tmp_path):
    # Up to 3.4 a lock turned finishing off, so older approvals show unfinished pages.
    root, patch = project(tmp_path / "book", 1)
    settings = json.loads((root / "system.json").read_text())
    _, finished = compose_edition(root, patch)
    (root / "system.json").write_text(json.dumps({**settings, "finish_pages": False}))
    _, plain = compose_edition(root, patch)
    (root / "system.json").write_text(json.dumps(settings))
    prints = {"2": plain["spread_fingerprints"]["2"]}
    assert prints["2"] != finished["spread_fingerprints"]["2"]
    _, report = compose_edition(root, locked(patch, prints))
    assert report["spread_fingerprints"]["2"] == prints["2"]
    assert report["finishing"]["held"] == ["2"] and report["design"]["finish_pages"]
