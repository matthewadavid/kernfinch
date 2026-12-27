from pathlib import Path

import pytest

from kernfinch.compose import compose
from kernfinch.flow import flow
from kernfinch.model import LayoutError
from kernfinch.output import proof

TEXT = (Path(__file__).resolve().parents[1] / "examples/manuscript.txt").read_text()


@pytest.mark.parametrize("design,pages", [("book", 2), ("journal", 1)])
def test_flow_preserves_copy(design, pages):
    doc = flow(TEXT, "A road under the sea", design)
    assert len(doc.pages) == pages
    assert [p.text for p in doc.stories["copy"].paragraphs] == [p for p in TEXT.splitlines() if p]
    plan = compose(doc)
    assert plan.issues == []
    assert len(proof(plan)[1]) == pages
    if design == "journal":
        space = plan.frames["body-1"]["free_pt"]
        assert abs(space[0] - space[1]) < 20


def test_longer_book():
    doc = flow(TEXT * 8, "The crossing")
    plan = compose(doc)
    assert 8 < len(doc.pages) < 20
    assert plan.ok and plan.stories["copy"]["placed"] == 353 * 8
    assert all(plan.lines[i, f"body-{i}"] for i in range(1, len(doc.pages) + 1))
    assert len(proof(plan)[1]) == len(doc.pages)


@pytest.mark.parametrize(
    "copy,title",
    [("x" * 100, "Test"), ("copy", "W" * 60), ("", "Title"), ("\u6771\u4eac", "Title")],
)
def test_flow_rejections(copy, title):
    with pytest.raises(LayoutError):
        flow(copy, title)
