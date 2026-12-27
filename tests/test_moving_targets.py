"""A page reference still leads to its place after lines are added or taken away above it."""

import json
import re

import pytest
from PIL import Image
from pypdf import PdfReader

from kernfinch.edition import manuscript, semantic
from kernfinch.edition.intake import ingest
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.reproof import revise
from kernfinch.edition.source import Source, read_blocks
from kernfinch.model import LayoutError, digest

LINE = "The tide went out slowly over the flats while the children counted boats. "


def prose(n):
    return "\n\n".join(f"Paragraph {i}. " + LINE * 11 for i in range(n))


def book(tmp_path, body, **options):
    path = tmp_path / "book.md"
    path.write_text("# Start {#start}\n\nSee {{The Ferry}} today.\n\n" + body)
    ingest([path], tmp_path / "project", "Book", "A Writer", **options)
    return tmp_path / "project"


def cited_and_actual(proof, opening="Ferry text"):
    """The page number printed in the reference, and the one on the page it is about."""
    pdf = PdfReader(proof / "interior.pdf")
    pages = [" ".join(p.extract_text().split()) for p in pdf.pages]
    cited = re.search(r"The Ferry \(p\. ?(\d+)\)", " ".join(pages))[1]
    return cited, next(pdf.page_labels[i] for i, t in enumerate(pages) if opening in t)


def test_reference_after_placed_illustrations(tmp_path):
    art = tmp_path / "art"
    art.mkdir()
    cues = ""
    for colour in ("amber", "violet"):
        Image.new("RGB", (900, 600), colour if colour != "amber" else "orange").save(
            art / f"{colour} lighthouse keeper.png"
        )
        cues += f"The {colour} lighthouse keeper waves.\n\nThen goes on.\n\n"
    found = []
    for n in (5, 6, 7):
        folder = tmp_path / str(n)
        folder.mkdir()
        body = f"{cues}{prose(n)}\n\n## The Ferry\n\nFerry text is here.\n\n{prose(2)}"
        root = book(folder, body, illustrations=art)
        assert len(Source(root).art) == 2
        produce(root, folder / "proof")
        found.append(cited_and_actual(folder / "proof"))
    assert all(cited == actual for cited, actual in found), found


def test_line_references_follow_a_map_kit(tmp_path):
    body = (
        f"# Player Maps {{#maps}}\n\n# Next {{#next}}\n\n{prose(5)}\n\n## The Ferry\n\nFerry text."
    )
    root = book(tmp_path, body)
    # A book from an earlier version names the line of the heading instead.
    path = root / "manuscript/chapter1.md"
    text = path.read_text().replace("## The Ferry {#ref-the-ferry}", "## The Ferry")
    line = text.splitlines().index("## The Ferry") + 1
    path.write_text(text)
    meta = json.loads((root / "manuscript/book.json").read_text())
    meta["locators"] = {"ref-the-ferry": f"chapter1:{line}"}
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    record = json.loads((root / "intake.json").read_text())
    record["project"] = Source(root).hashes
    (root / "intake.json").write_text(json.dumps(record))

    produce(root, tmp_path / "proof")
    report = json.loads((tmp_path / "proof/report.json").read_text())
    (tmp_path / "art").mkdir()
    maps = []
    for colour in ("red", "blue"):
        file = tmp_path / "art" / f"{colour}.png"
        Image.new("RGB", (900, 600), colour).save(file)
        maps.append(dict(file=file.name, sha256=digest(file.read_bytes()), alt="A map"))
    kit = dict(revision=report["revision"], maps={"maps": maps})
    out = tmp_path / "revised"
    revise(root, tmp_path / "proof", out, kit=kit, assets=tmp_path / "art")
    moved = json.loads((out / "project/manuscript/book.json").read_text())["locators"]
    assert moved["ref-the-ferry"] != f"chapter1:{line}"
    cited, actual = cited_and_actual(out / "proof", "Ferry text")
    assert cited == actual


def located(tmp_path):
    root = book(
        tmp_path, "One.\n\nTwo {{page:two}}.\n\n## Second\n\nThe end.".replace("{{page:two}}", "")
    )
    path = root / "manuscript/chapter1.md"
    path.write_text(path.read_text().replace("today.", "today, page {{page:two}}."))
    line = path.read_text().splitlines().index("## Second") + 1
    meta = json.loads((root / "manuscript/book.json").read_text())
    meta["locators"] = {"two": f"chapter1:{line}"}
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    return root, line


def change(root, old, new, name="chapter1.md"):
    now = manuscript.read(root, f"manuscript/{name}")
    return dict(path=now["path"], sha256=now["sha256"], replace=[dict(old=old, new=new)])


def test_line_references_follow_a_guarded_edit(tmp_path):
    root, line = located(tmp_path)
    before = manuscript.history(root)["revision"]
    result = manuscript.write(root, [change(root, "One.\n", "One.\n\nAnd a half.\n")])
    # The result names book.json's new hash, so the next edit of it is not stale.
    assert (
        result["files"]["manuscript/book.json"]
        == manuscript.read(root, "manuscript/book.json")["sha256"]
    )
    assert Source(root).meta["locators"] == {"two": f"chapter1:{line + 2}"}
    # The heading itself can be reworded, and an undo restores the earlier line.
    manuscript.write(root, [change(root, "## Second", "New.\n\n## The second")])
    assert Source(root).meta["locators"] == {"two": f"chapter1:{line + 4}"}
    e, _ = compose_edition(root)
    assert e.anchors["two"] == e.sources[f"chapter1:{line + 4}"][0]
    manuscript.restore(root, before)
    assert Source(root).meta["locators"] == {"two": f"chapter1:{line}"}


def test_removing_a_referenced_line_needs_a_decision(tmp_path):
    root, line = located(tmp_path)
    with pytest.raises(LayoutError) as fail:
        manuscript.write(root, [change(root, "## Second\n\n", "")])
    assert fail.value.detail["code"] == "locator" and fail.value.detail["key"] == "two"
    # An edit that also changes the entry says where it leads now.
    edits = [
        change(root, "## Second\n\nThe end.", "Last."),
        change(root, f'"chapter1:{line}"', f'"chapter1:{line - 2}"', "book.json"),
    ]
    manuscript.write(root, edits)
    assert Source(root).meta["locators"] == {"two": f"chapter1:{line - 2}"}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("## The Ferry", "## The Ferry {#x}"),
        ("## The Ferry {cols=2}", "## The Ferry {#x cols=2}"),
        ("# Pay {{page:toll}}", "# Pay {{page:toll}} {#x}"),
        ("***A Day***", "***A Day*** {#x}"),
        ("A line that breaks\\", "A line that breaks {#x}\\"),
    ],
)
def test_ids_in_the_manuscript(before, after):
    from kernfinch.edition.source import anchored

    assert anchored(before, "x") == after
    if not after.startswith("# "):
        [old], [new] = read_blocks(before, "c"), read_blocks(after, "c")
        assert (new.key, new.text, new.kind) == ("x", old.text, old.kind)
        assert new.attr.get("break") == old.attr.get("break")


def test_moved_line():
    text = "a\nb\nc\nd"
    assert semantic.moved_line(text, "a\nx\nb\nc\nd", 3) == 4
    assert semantic.moved_line(text, "a\nc\nd", 2) is None
    assert semantic.moved_line(text, text, 9) is None
