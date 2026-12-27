"""Proof geometry, intact endings and editable InDesign handoffs."""

import io
import json
import zipfile
from pathlib import Path

import pytest

from kernfinch.edition.idml import export_book
from kernfinch.edition.paragraph import describe, stats, substantial_word
from kernfinch.edition.source import Source
from kernfinch.edition.type import Type
from kernfinch.handoff import export_edition, verify
from kernfinch.idml import check_package, story_text
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/edition"
ILLUSTRATED = ROOT / "tests/fixtures/lantern-tide"


def test_natural_size_and_measurable_endings():
    t = Type(Source(SAMPLE))
    t.d.composer = "quality"
    assert not t.d.whole_word_endings
    t.d.whole_word_endings = True
    text = "A note on folded paper arrived this morning from the old printing-house."
    # Test the actual composition, preserving every source character.
    width = 320
    lines, reason = t.paragraph(text, width, 11, "r", 13, 0, 0, False)
    rows = describe(t, lines, width, 11, "sample", reason)
    assert len(rows) == 2 and not any(row["flags"] for row in rows)
    assert rows[-1]["text"] == "printing-house."
    assert " ".join(row["text"] for row in rows) == text
    assert 0.82 <= rows[0]["space_ratio"] <= 1.6
    assert stats(rows)["intact_word_ends"] == 1
    t.d.whole_word_endings = False
    assert describe(t, lines, width, 11, "sample", reason)[-1]["flags"] == ["single_word_end"]


@pytest.mark.parametrize(
    "text,length,measure,ok",
    [
        ("self-reliance.", 72, 340, True),
        ("disappointment.", 77, 340, True),
        ("A.", 16, 340, False),
        ("well-made.", 59, 278, False),
        ("uninterrupted", 78, 500, False),
        ("incomplete-", 80, 320, False),
        ("https://example.com", 100, 300, False),
        ("123456789012345", 90, 300, False),
    ],
)
def test_whole_word_thresholds(text, length, measure, ok):
    assert substantial_word(text, length, 10, measure) is ok


def test_broken_suffix_stays_flagged():
    t = Type(Source(SAMPLE))
    t.d.composer = "quality"
    t.d.whole_word_endings = True
    lines = [([(("r", part),)], 0, 2.75) for part in ["under-", "representation."]]
    assert "single_word_end" in describe(t, lines, 260, 11, "sample", "optimized")[-1]["flags"]


def test_book_hyperlinks_and_bookmarks_match_actual_pages():
    data, r = export_book(SAMPLE)
    trees, c = check_package(data)
    assert (c["bookmarks"], c["hyperlinks"]) == (3, 4)
    assert [(link["source"], link["page"]) for link in r["navigation"]["links"]] == [
        (1, 3),
        (1, 4),
        (3, 4),
        (4, 3),
    ]
    assert all(link["numeric"] for link in r["navigation"]["links"])
    actual = {
        q.get("Self"): q.findtext("Content")
        for n, t in trees.items()
        if n.startswith("Stories/")
        for q in t.iter("HyperlinkTextSource")
    }
    assert actual == {"kfs1": "3", "kfs2": "4", "kfs3": "4", "kfs4": "3"}


@pytest.mark.parametrize(
    "old,new",
    [
        (b'Source="kfs1"', b'Source="missing"'),
        (b'DestinationPage="sp2p2"', b'DestinationPage="missing"'),
        (b'Destination="sp1p"', b'Destination="missing"'),
        (b'<Destination type="object">kfd1', b'<Destination type="object">bad'),
    ],
)
def test_broken_navigation_refused(old, new):
    data, _ = export_book(SAMPLE)
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w") as dest:
        assert old in src.read("designmap.xml")
        for info in src.infolist():
            payload = src.read(info)
            if info.filename == "designmap.xml":
                payload = payload.replace(old, new, 1)
            dest.writestr(info, payload)
    with pytest.raises(LayoutError, match="hyperlink|bookmark"):
        check_package(buf.getvalue())


def test_hand_off_rechecks_script_and_manifest(tmp_path):
    out = tmp_path / "book"
    export_edition(SAMPLE, out)
    script = out / "Kernfinch Proof.jsx"
    assert b"__KERNFINCH_PROOF__" not in script.read_bytes()
    assert b"overflows" in script.read_bytes()
    manifest = out / "manifest.json"
    r = json.loads(manifest.read_bytes())
    r["navigation"]["links"][0]["page"] = 4
    manifest.write_text(json.dumps(r))
    with pytest.raises(LayoutError, match="Navigation"):
        verify(out, "Local.idml")
    assert not (out / "Local.idml").exists()


def test_contour_and_handout_are_editable_and_table_threads(tmp_path):
    folder = tmp_path / "Lantern"
    result = export_edition(ILLUSTRATED, folder, single_pages=True)
    trees, counts = check_package((folder / "Book.idml").read_bytes())
    assert result["annotation_words"] == 97 and result["contour_lines"] == 21
    assert result["threaded_tables"] == 1
    assert (counts["hyperlinks"], counts["bookmarks"]) == (68, 20)
    stories = [t for n, t in trees.items() if n.startswith("Stories/")]
    frames = [f for n, t in trees.items() if n.startswith("Spreads/") for f in t.iter("TextFrame")]
    assert (
        len(
            [t for t in stories if "Resolved," in story_text(t) and "a meeting of" in story_text(t)]
        )
        == 1
    )
    contours = [f for f in frames if f.get("ParentStory").startswith("contour")]
    assert any(len(list(f.iter("PathPointType"))) > 4 for f in contours)
    tables = [t for t in stories if t.find(".//Table") is not None]
    chain = [
        (s, [f for f in frames if f.get("ParentStory") == s.find("Story").get("Self")])
        for s in tables
    ]
    [(s, parts)] = [pair for pair in chain if len(pair[1]) == 2]
    table = s.find(".//Table")
    assert table.get("BodyRowCount") == "5" and len(table.findall("Row")) == 6
    assert len(table.findall("Cell")) == 6 * int(table.get("ColumnCount"))
    assert parts[0].get("NextTextFrame") == parts[1].get("Self")
    assert result["treatments"]["mirrored_strips"] == 10
    assert result["treatments"]["soft_edges"] == 3 and result["treatments"]["paper_white"] == 5
    assert not result["left_out"]
    assert all(
        len(list(tree.iter("Page"))) == 1 for n, tree in trees.items() if n.startswith("Spreads/")
    )
    flips = [
        f
        for n, t in trees.items()
        if n.startswith("Spreads/")
        for f in t.iter("Image")
        if float(f.get("ItemTransform").split()[0]) < 0
    ]
    assert len(flips) == 10
    assert verify(folder, "Local.idml")["placements"] == 65


def test_profile_must_be_cmyk(tmp_path):
    bad = tmp_path / "not.icc"
    bad.write_bytes(b"bad profile")
    with pytest.raises(LayoutError, match="ICC"):
        export_edition(SAMPLE, tmp_path / "failed", icc=bad)
    assert not (tmp_path / "failed").exists()
