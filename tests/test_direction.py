"""Regression coverage for native art placement, table fitting and visual patches."""

import json
import runpy
import shutil
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image
from pydantic import ValidationError

from kernfinch.comparison import compare
from kernfinch.edition.direction import choose_focus, decisions
from kernfinch.edition.editor import publish_editor, server
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.source import Design, Source
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"


@pytest.fixture
def source(tmp_path):
    return shutil.copytree(DEMO, tmp_path / "s")


def append(source, text):
    with (source / "manuscript/02_marks.md").open("a") as f:
        f.write("\n" + text + "\n")


def picture(source, layout="auto", size=(640, 900), tone="white", extra=""):
    (source / "art").mkdir(exist_ok=True)
    Image.new("RGB", size, tone).save(source / "art/port.png")
    append(
        source,
        f'::: art {{slot="port" layout="{layout}" {extra}}}\n**Low tide.** The waterfront.\n:::',
    )


def test_defaults_and_validation():
    for version in ["0.3", "0.4"]:
        d = Design(version=version)
        assert d.art_direction == "source" and d.table_mode == "legacy"
    assert Design().art_direction == "adaptive"
    for kw in (
        dict(pictures={"port": dict(zoom=0.5)}),
        dict(pictures={"port": dict(focus=[2, 0])}),
        dict(grids={"a": dict(widths=[0, 1])}),
    ):
        with pytest.raises(ValidationError):
            Design(**kw)


@pytest.mark.parametrize(
    ("aspect", "role"),
    [((600, 820), "plate"), ((900, 550), "half"), ((2300, 1640), "half"), ((3600, 2560), "spread")],
)
def test_auto_art(source, aspect, role):
    picture(source, size=aspect)
    s = Source(source)
    r = decisions(source)
    assert r["summary"]["auto"] == 1 and r["pictures"][0]["layout"] == role
    assert min(r["pictures"][0]["options"], key=r["pictures"][0]["options"].get) == role
    assert s.art[0].attr["layout"] == "auto"


@pytest.mark.parametrize(("tone", "style"), [("white", "ink"), ("black", "reverse")])
def test_facing_and_caption(source, tone, style):
    picture(source, "spread", tone=tone)
    r = decisions(source, design={"pictures": {"port": {"focus": [0.25, 0.75], "zoom": 1.15}}})
    a, b = r["pictures"]
    assert a["page"] % 2 == 0 and a["page"] + 1 == b["page"]
    assert a["image"][0] - b["image"][0] == pytest.approx(178 * 72 / 25.4)
    assert a["focus"] == b["focus"] == [0.25, 0.75]
    assert b["caption"]["style"] == style and b["caption"]["contrast"] > 4.5
    r = decisions(source, design={"pictures": {"port": {"caption": "panel", "corner": "nw"}}})
    assert r["pictures"][-1]["caption"]["style"] == "panel"
    assert r["pictures"][-1]["caption"]["corner"] == "nw"


def test_detail_and_tiny():
    im = Image.new("L", (200, 80), 190)
    for x in range(155, 200, 2):
        for y in range(80):
            im.putpixel((x, y), 0)
    assert choose_focus(im, 80, 80, (0.5, 0.5), 1, False)[0][0] > 0.5
    assert choose_focus(im, 80, 80, (0.25, 0.5), 1, True)[0][0] == 0.25
    assert choose_focus(Image.new("L", (1, 1)), 50, 60, (0.5, 0.5), 1, False)[0] == (0.5, 0.5)


def test_source_guards(source, tmp_path):
    picture(source)
    r = decisions(source)
    key = next(iter(r["tables"]))
    for patch in [
        {"pictures": {"missing": {}}},
        {"grids": {"missing": {}}},
        {"grids": {key: {"widths": [1, 2]}}},
        {"grids": {key: {"widths": [0.01, 2, 2]}}},
        {"fonts": {}},
        {"base_revision": "wrong"},
    ]:
        with pytest.raises(LayoutError):
            compose_edition(source, patch)
    patch = {"base_revision": r["revision"], "pictures": {"port": {"zoom": 1.2}}}
    output = produce(source, tmp_path / "new", design=patch)
    assert output["revision"] != r["revision"]
    assert decisions(source)["revision"] == r["revision"]
    append(source, "New copy.")
    with pytest.raises(LayoutError, match="changed"):
        produce(source, tmp_path / "broken", design=patch)
    assert not (tmp_path / "broken").exists()


def test_columns_and_decimal(source):
    append(
        source,
        "| Marker | Count | Height |\n| :---: | ---: | --- |\n| A | 10 | 2.30 |\n| B | 3 | 14.2 |",
    )
    e, r = compose_edition(source)
    key = next(reversed(r["tables"]))
    t = r["tables"][key]
    assert t["alignment"] == ["center", "right", "decimal"]
    assert t["regions"][0]["last"] == 2
    coords = [
        op[1] + e.t.width_of(op[6][0][2].split(".")[0], op[3])
        for p in e.pages
        for op in p.box.ops
        if op[0] == "line" and op[6][0][2] in ["2.30", "14.2"]
    ]
    assert len(coords) == 2 and coords[0] == pytest.approx(coords[1], abs=0.03)
    changed = decisions(source, design={"grids": {key: {"widths": [2, 1, 1], "banded": True}}})[
        "tables"
    ][key]
    assert changed["widths"][0] == pytest.approx(changed["widths"][1] * 2, abs=0.02)
    assert changed["banded"]


def test_repeated_balanced_table(source):
    append(
        source,
        "Table: Survey\n| Name | Measurement |\n|---|---|\n"
        + "".join("| Station | the water was still |\n" for _ in range(47)),
    )
    key = next(reversed(Source(source).table_rows))
    t = decisions(source, design={"grids": {key: {"balance": True}}})["tables"][key]
    assert t["headers"] == [r["page"] for r in t["regions"]]
    assert len(t["headers"]) > 1
    assert [j for r in t["regions"] for j in range(r["first"], r["last"] + 1)] == list(range(1, 48))


def test_local_editor_and_proof(source, tmp_path):
    picture(source)
    folder = tmp_path / "proof"
    result = produce(source, folder)
    out = tmp_path / "editor"
    publish_editor(source, folder, out)
    assert (out / "page-4.webp").is_file() and (out / "source-port.webp").is_file()
    assert "/*BOOK*/" not in (out / "index.html").read_text()
    with server(source, out) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(http.url, timeout=5) as r:
                assert b"Visual editor" in r.read()
            req = Request(
                http.url + "preview",
                data=json.dumps(
                    {"page": 3, "design": {"base_revision": result["revision"]}}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            with pytest.raises(HTTPError) as err:
                urlopen(req, timeout=5)
            assert err.value.code == 403 and json.loads(err.value.read())["code"] == "forbidden"
            req.add_header("Origin", "http://" + http.address)
            with urlopen(req, timeout=15) as r:
                assert r.read().startswith(b"\x89PNG")
            # An unexpected failure still answers, as JSON the page can show.
            import kernfinch.edition.editor as editor

            original = editor.agent_view
            editor.agent_view = lambda *a: 1 / 0
            try:
                with pytest.raises(HTTPError) as err:
                    urlopen(req, timeout=5)
            finally:
                editor.agent_view = original
            body = json.loads(err.value.read())
            assert err.value.code == 500 and body["code"] == "internal"
            assert body["type"] == "ZeroDivisionError"
            with pytest.raises(HTTPError) as err:
                urlopen(http.url + "revision.txt", timeout=5)
            assert err.value.code == 404
        finally:
            http.shutdown()
            thread.join()
    append(source, "Another day.")
    with pytest.raises(LayoutError, match="Rebuild"):
        publish_editor(source, folder, tmp_path / "mismatch")


def test_three_view_and_reused_previews(tmp_path):
    three = runpy.run_path(str(DEMO.parents[1] / "tools/three_way.py"))["publish"]
    produce(DEMO, tmp_path / "book")
    pdf = tmp_path / "book/interior.pdf"
    for name in ["review", "previous", "base"]:
        compare(pdf, pdf, tmp_path / name)
    three(tmp_path, tmp_path / "base", "Earlier", "Later", 1)
    html = (tmp_path / "index.html").read_text()
    assert '"reference_match": true' in html
    assert "/*DATA*/" not in html
    meta = tmp_path / "base/comparison.json"
    data = json.loads(meta.read_text())
    data["summary"]["files"][0]["sha256"] = "incorrect"
    meta.write_text(json.dumps(data))
    with pytest.raises(LayoutError, match="Mismatched"):
        three(tmp_path, tmp_path / "base", "Old", "New", 1)


def test_plate_caption_follows_square_image(source):
    picture(source, "plate", size=(1200, 1200))
    e, r = compose_edition(source)
    art = r["direction"][0]
    _, y, _, height = art["frame"]
    items = e.pages[art["page"] - 1].box.ops
    lines = [op for op in items if op[0] == "line" and "waterfront" in str(op)]
    assert len(lines) == 1
    assert 12 <= lines[0][2] - (y + height) < 25
