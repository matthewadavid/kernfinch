"""Build the cut-down Lantern Tide book and check every page.

The fixture uses every special layout the edition engine has, so this is the
regression test for the pages the smaller examples never reach.
"""

import json
from pathlib import Path

import pypdfium2 as pdfium

from kernfinch.edition.cover import covers
from kernfinch.edition.printpdf import produce

ROOT = Path(__file__).parent / "fixtures/lantern-tide"

# One word per physical page, in order. Update after checking a deliberate change by eye.
PAGES = (
    "half-title frontispiece title copyright dedication blank epigraph toc blank opener "
    "chapter continuation continuation chapter continuation vignette chapter spread spread "
    "continuation vignette portrait continuation continuation continuation plate continuation "
    "continuation continuation spread spread map chapter continuation chapter statblock chapter "
    "statblock chapter panels handout handout chapter handout handout cast cast clock clock "
    "chapter chapter chapter"
).split()

ANCHORS = {
    "chart-notes": 29,
    "art-chart": 30,
    "survey": 32,
    "choir-stats": 36,
    "warden-stats": 38,
    "night-panels": 40,
}


def test_stress_book_paginates_and_exports(tmp_path):
    out = tmp_path / "book"
    result = produce(ROOT, out)
    report = json.loads((out / "report.json").read_text())
    assert result["ok"] and report["issues"] == []
    assert [p["kind"] for p in report["pages"]] == PAGES
    assert {k: report["anchor_pages"][k] for k in ANCHORS} == ANCHORS
    assert report["sparse_pages"] == []
    assert len(report["captions"]) == 11
    with pdfium.PdfDocument(out / "interior.pdf") as pdf:
        assert len(pdf) == len(PAGES)
        text = pdf[45].get_textpage().get_text_bounded()
        assert "Portraits of the folk of the Reach, drawn from life by the keepers." in " ".join(
            text.split()
        )
    critique = json.loads((out / "critique.json").read_text())
    assert critique["page_count"] == len(PAGES)
    assert "sparse_page" not in critique["counts"]


def test_stress_book_covers(tmp_path):
    proof = covers(ROOT, tmp_path / "covers")
    assert set(proof["wraps"]) == {"paperback", "hardcover"}
    report = json.loads((tmp_path / "covers/report.json").read_text())["editions"]
    assert report["paperback"]["spine_text"] and report["hardcover"]["spine_text"]
