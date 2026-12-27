"""Synthetic production fixtures for the tagged reading edition and page finishing."""

import json
import re

import pytest
from PIL import Image
from pypdf import PdfReader
from pypdf.generic import NameObject, NumberObject
from test_production27 import book

from kernfinch import server
from kernfinch.edition import brands, builder, readiness
from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Source
from kernfinch.edition.tagged import verify_structure
from kernfinch.model import LayoutError


def test_source_takes_precedence(tmp_path):
    root = book(
        tmp_path,
        "# Lists {#contents}\n\nText\n\n# A title {#title}\n\n# Records {#kf-title}\n\nSee {{page:contents}}",
    )
    report = compose_edition(root)[1]
    assert report["anchor_pages"]["contents"] != report["anchor_pages"]["kf-contents"]
    assert {"title", "kf-title", "kf-kf-title"} <= set(report["anchor_pages"])
    assert (
        "contents" in report["reference_targets"]
        and "kf-contents" not in report["reference_targets"]
    )


def test_duplicate_still_fails(tmp_path):
    with pytest.raises(LayoutError, match="unique"):
        book(tmp_path, "# First {#contents}\n\n# Again {#contents}")


def test_form_and_line_separators(tmp_path):
    root = book(tmp_path, "| Record |\n|---|\n| morning\u2028evening |\n| \u200b |\n| \u200b |")
    table = next(b for _, _, seq in Source(root).chapters for b in seq if b.kind == "table")
    assert table.body == [["Record"], ["morning evening"], [""], [""]]
    assert list(compose_edition(root)[0].tables.values())[0]["rows"] == 3
    assert verify_intake(root)["status"] == "Verified"


def test_still_rejects_missing_cells(tmp_path):
    with pytest.raises(LayoutError, match="Malformed table"):
        book(tmp_path, "| Record | Value |\n|---|---|\n| morning |")


def test_ornaments_are_disclosed(tmp_path):
    root = book(tmp_path, "❧   ⁂   ❧\n\n▌   FIRST WATCH")
    d = json.loads((root / "intake.json").read_text())
    assert {c["original"] for c in d["details"]["transformations"] if c["kind"] == "symbol"} == set(
        "❧⁂▌"
    )
    assert not compose_edition(root)[1]["issues"]


def illustrations(tmp_path, body, names, cues=None):
    pool = tmp_path / "plates"
    pool.mkdir()
    for name in names:
        Image.new("RGB", (192, 256), "brown").save(pool / (name + ".jpg"))
    if cues:
        (pool / "cues.json").write_text(json.dumps(cues))
    f = tmp_path / "source.md"
    f.write_text(body)
    root = tmp_path / "book"
    result = ingest([f], root, "Night", illustrations=pool)
    assert verify_intake(root)["status"] == "Verified"
    return root, {v["file"]: v for v in result["details"]["narrative_art"]}


def test_unique_subheading_and_production_names(tmp_path):
    root, rows = illustrations(
        tmp_path,
        "# Occupants\n\n## The White Hare\n\nShe starts the race.\n\n# Tools\n\nA white hare is painted on the gate.",
        ["I06 - White Hare-v2", "04-cover-v1"],
    )
    row = rows["I06 - White Hare-v2.jpg"]
    assert row["status"] == "placed" and row["evidence"] == "subheading"
    assert row["alt_pending"] and rows["04-cover-v1.jpg"]["status"] == "review"
    assert len(Source(root).art) == 1


def test_explicit_cue_and_ambiguous_labels(tmp_path):
    _, rows = illustrations(
        tmp_path,
        "# City {#city}\n\nA small boat.\n\n# Port {#port}\n\nA small boat.",
        ["04-Small Boat-v2", "Mooring"],
        {"Mooring.jpg": {"section": "port", "phrase": "small boat"}},
    )
    assert rows["Mooring.jpg"]["section"] == "port"
    assert rows["04-Small Boat-v2.jpg"]["reason"] == "Ambiguous section"


def test_standalone_label_above_description(tmp_path):
    root, rows = illustrations(
        tmp_path,
        "# A\n\nHe knew Jean Durand.\n\n# Cast\n\nJean Durand\n\nThe captain.\n\nAnother paragraph.",
        ["I11 - Jean Durand"],
    )
    assert rows["I11 - Jean Durand.jpg"]["evidence"] == "standalone label"
    s = (root / "manuscript/chapter1.md").read_text()
    assert s.index("The captain.") < s.index(":::art") < s.index("Another paragraph.")


def test_reading_structure_and_parent_mapping(tmp_path):
    root = book(
        tmp_path, "## Boats\n\n- A ferry\n- A barge\n\n| Name | Value |\n|---|---|\n| Dawn | 3 |"
    )
    out = tmp_path / "proof"
    produce(root, out)
    pdf = out / "interior.pdf"
    check = readiness.accessibility(pdf)
    counts = check["counts"]
    assert check["marked"] and counts["H1"] and counts["H2"]
    assert counts["TH"] == 2 and counts["TD"] == 2 and counts["LI"] == 2
    reader = PdfReader(pdf)
    assert verify_structure(reader)["tagged_links"] > 0
    reader.pages[0][NameObject("/StructParents")] = NumberObject(999)
    with pytest.raises(LayoutError, match="page key"):
        verify_structure(reader)


@pytest.mark.parametrize("described", [False, True])
def test_figure_description_required(tmp_path, described):
    root, _ = illustrations(
        tmp_path,
        "# Crossing\n\nA young fox jumps.",
        ["Fox portrait"],
        {
            "Fox portrait.jpg": {
                "phrase": "young fox",
                **({"alt": "A fox leaping across a stream."} if described else {}),
            }
        },
    )
    dest = tmp_path / "result"
    produce(root, dest)
    review = readiness.accessibility(dest / "interior.pdf")
    assert review["counts"]["Figure"] == 1
    assert review["counts"].get("missing_alt", 0) == int(not described)


def test_file_breaks_preserve_copy(tmp_path):
    token = "an-illustrated-field-guide-to-the-vallée-and-the-whistling-pines.png"
    root = book(tmp_path, "The farmyard " + token + " is here. " * 14)
    e, r = compose_edition(root)
    assert not r["issues"]
    compact = re.sub(r"\s", "", "".join(v["text"] for v in e.typography))
    assert token in compact


def test_edition_screen_and_guard(tmp_path, monkeypatch):
    root = book(tmp_path, "There was always a boat.")
    monkeypatch.setattr(server, "edition_root", root)
    server.layout_edition_build(name="proof")
    assert server.layout_edition_accessibility("proof")["marked"]
    assert (
        server.layout_edition_accessibility("../proof").structuredContent["error"]["code"] == "name"
    )
    (root / "builds/proof/interior.pdf").write_bytes(b"changed")
    assert (
        server.layout_edition_accessibility("proof").structuredContent["error"]["code"] == "proof"
    )


def test_finishing_keeps_content_and_navigation(tmp_path):
    text = "The last train came over the hill as darkness fell. " * 4
    root = book(tmp_path, "\n\n".join([text] * 14) + "\n\n# A second chapter\n\nFinal page.")
    plan = builder.draft(root, "A quiet literary story", brands.load("lamplight"), "hearth").patch()
    _, after = compose_edition(root, plan)
    settings = root / "system.json"
    settings.write_text(json.dumps(dict(json.loads(settings.read_bytes()), finish_pages=False)))
    _, before = compose_edition(root, plan)
    assert not after["issues"] and set(after["sources"]) == set(before["sources"])
    assert (
        after["page_count"] == before["page_count"]
        and after["anchor_pages"] == before["anchor_pages"]
    )
    assert before["finishing"]["trials"] == 0
