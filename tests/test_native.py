from pathlib import Path

import pytest

from kernfinch import native
from kernfinch.edition.idml import export_book
from kernfinch.handoff import export_edition
from kernfinch.idml import check_package, story_text
from kernfinch.model import LayoutError

ROOT = Path(__file__).parents[1]
BOOK = ROOT / "tests/fixtures/lantern-tide"


def test_threaded_table_insets_and_frame_clearance():
    data, _ = export_book(BOOK)
    trees, _ = check_package(data)
    cells = [c for t in trees.values() for c in t.iter("Cell")]
    assert cells and all(
        c.get("BottomInset") == "0" and c.get("TopInset") is not None for c in cells
    )
    frames = [
        f
        for t in trees.values()
        for f in t.iter("TextFrame")
        if f.get("ParentStory", "").startswith("ut")
    ]
    assert any(f.get("NextTextFrame") != "n" for f in frames)
    assert all(f.get("Name") == "KF-" + f.get("ParentStory") for f in frames)


def test_targeted_native_pass_keeps_text_and_navigation(monkeypatch):
    probes = []

    def check(data, manifest):
        probes.append((data, manifest))
        return dict(ok=len(probes) == 2, fit=["contour2", "us4"] if len(probes) == 1 else [])

    monkeypatch.setattr(native, "measure", check)
    _, report = export_book(BOOK, native=True)
    assert report["native"]["adjusted"] == ["contour2", "us4"]
    assert probes[0][1] == probes[1][1]
    a, b = [check_package(d)[0] for d, _ in probes]
    changed = set()
    for path, t in b.items():
        if not path.startswith("Stories/"):
            continue
        assert story_text(t) == story_text(a[path])
        if t.find('.//CharacterStyleRange[@HorizontalScale="98"]') is not None:
            changed.add(t.find("Story").get("Self"))
    assert changed == {"contour2", "us4"}


def test_native_gate_does_not_publish_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(native, "measure", lambda *args: dict(ok=False, fit=["us1"]))
    with pytest.raises(LayoutError, match="unresolved"):
        export_edition(ROOT / "examples/edition", tmp_path / "failed", native=True)
    assert not (tmp_path / "failed").exists()


def test_direct_host_program_is_private_and_noninteractive():
    js = native.program(
        dict(pages=1, placements=0, navigation=dict(links=[], bookmarks=[])),
        Path('/tmp/file"q.idml'),
        False,
    )
    assert "confirm(" not in js and "doc.close(SaveOptions.NO)" in js
    assert '\\"q.idml' in js and "app.open(File(path), false)" in js
    assert "finally { app.scriptPreferences.userInteractionLevel = old;" in js
    assert "source.parentStory" in js and "cells[k].overflows" in js


def test_native_report_parser(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(native.sys, "platform", "darwin")
    monkeypatch.setattr(
        native.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0, stdout="KF\t22\tus1 us1\nName\nFindings 1\nOverset story", stderr=""
        ),
    )
    report = native.measure(
        b"dummy", dict(pages=2, placements=0, navigation=dict(links=[], bookmarks=[]))
    )
    assert not report["ok"] and report["fit"] == ["us1"]


def test_native_return_checks_actual_pdf_pages_links_and_bookmarks(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    proof = tmp_path / "return.pdf"
    c = Canvas(str(proof))
    c.linkRect("Jump", "there", (10, 10, 90, 30))
    c.showPage()
    c.bookmarkPage("there")
    c.addOutlineEntry("End", "there")
    c.drawString(10, 20, "End")
    c.save()
    target = dict(source=1, page=2)
    manifest = dict(pages=2, navigation=dict(links=[target], bookmarks=[dict(title="End", page=2)]))
    assert native.navigation(proof, manifest)["ok"]
    target["page"] = 1
    mismatch = native.navigation(proof, manifest)
    assert not mismatch["ok"] and mismatch["missing"] == mismatch["extra"] == 1
    target["page"] = 2
    manifest["navigation"]["bookmarks"][0]["title"] = "Other"
    assert not native.navigation(proof, manifest)["bookmarks_match"]


def test_native_export_restores_user_preferences():
    js = native.program(
        dict(pages=1, placements=0, navigation=dict(links=[], bookmarks=[])),
        Path("/tmp/book.idml"),
        True,
    )
    assert "includeBookmarks:true" in js and "includeHyperlinks:true" in js
    assert "pageRange:PageRange.ALL_PAGES" in js
    assert "finally { prefs.properties = saved; }" in js
