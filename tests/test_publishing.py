"""Publishing workflows from a real manuscript, including failure and recovery."""

import json
import shutil
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader

import kernfinch.server as agent
from kernfinch.edition import publishing as desk
from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft, share
from kernfinch.edition.editor import server
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.production import Binding
from kernfinch.edition.reading import marks
from kernfinch.edition.templates import Plan
from kernfinch.model import LayoutError, digest

ROOT = Path(__file__).resolve().parents[1] / "examples/edition"


def recipe():
    return draft(ROOT, "A classic literary book", catalog()["lamplight"], "hearth")


def updated(**kwargs):
    return Plan.model_validate({**recipe().model_dump(), "edits": kwargs})


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "book"
    shutil.copytree(ROOT, root)
    config = tmp_path / "library.json"
    desk.write(
        config,
        {
            "books": [
                dict(
                    id="estuary", project="book", brand="lamplight", brief="A classic literary book"
                )
            ]
        },
    )
    folder = tmp_path / "desk"
    desk.create(config, folder)
    return folder


def action(folder, method, **settings):
    b = desk.state(folder)["books"][0]
    return dict(action=method, id=b["id"], current=b["current"], checksum=b["checksum"], **settings)


def request(folder, body):
    return desk.live(folder, (folder / "revision.txt").read_text(), body)


def test_rules_rank_and_preserve_imprint(monkeypatch):
    monkeypatch.setattr(agent, "edition_root", ROOT)
    data = agent.layout_art_direct(recipe().patch(), "A gothic novel in one column")["options"]
    assert len(data) == 3 and sum(bool(row.get("recommended")) for row in data) == 1
    for row in data:
        d = Plan.model_validate(row["design"])
        assert row["ok"] and d.brand == recipe().brand and d.template.key == "gothic"
    refusal = agent.layout_editions(recipe().patch(), "../outside")
    assert refusal.isError and refusal.structuredContent["error"]["code"] == "name"


def test_margins_and_lock():
    old = recipe()
    _, base = compose_edition(ROOT, old.patch())
    added = {"3": {"bar": dict(kind="rule", x=121, y=10, w=140, h=2)}}
    d = updated(pages=added)
    _, r = compose_edition(ROOT, d.patch())
    assert base["spread_fingerprints"]["2"] != r["spread_fingerprints"]["2"]
    assert "edits" not in share(d).patch()
    locked = updated(pages=added, locks=base["spread_fingerprints"])
    with pytest.raises(LayoutError, match="Approved spreads"):
        compose_edition(ROOT, locked.patch())
    with pytest.raises(LayoutError, match="margin"):
        compose_edition(
            ROOT, updated(pages={"3": {"bad": dict(kind="rule", x=0, y=200, w=80, h=1)}}).patch()
        )
    with pytest.raises(LayoutError, match="eligible"):
        compose_edition(ROOT, updated(pages={"1": added["3"]}).patch())


def test_relink_pins_art_and_leaves_original(tmp_path):
    root = tmp_path / "book"
    shutil.copytree(ROOT, root)
    source = root / "manuscript/02_marks.md"
    source.write_text(
        source.read_text() + '\n\n:::art {slot="water" layout="spread"}\nHarbour\n:::\n'
    )
    (root / "art").mkdir()
    for stem, color in [("water", "navy"), ("harbor", "red")]:
        Image.new("RGB", (420, 230), color).save(root / f"art/{stem}.png")
    path = root / "art/harbor.png"
    d = updated(links={"water": dict(asset="harbor", sha256=digest(path.read_bytes()))})
    e, r = compose_edition(root, d.patch())
    assert e.s.asset("water") == path and len(r["art"]) == 2
    assert Image.open(root / "art/water.png").getpixel((1, 1)) == (0, 0, 128)
    Image.new("RGB", (420, 230), "black").save(path)
    with pytest.raises(LayoutError, match="Replacement art changed"):
        compose_edition(root, d.patch())


def test_binding_dimensions_and_proof_limits():
    settings = Binding(spine_mm=9, case_spine_mm=14)

    def spec(name):
        return settings.dimensions(name, [178, 254], 180)

    assert spec("paperback")["width"] == 2 * 178 + 9 + 6
    assert spec("hardcover")["width"] == 2 * 181 + 14 + 14 + 34
    assert spec("collector")["width"] == 2 * 181 + 14 + 14 + 160 + 6
    assert spec("digital")["width"] == 178
    assert not spec("collector")["estimated"]
    with pytest.raises(ValidationError):
        Binding(artwork="../art")
    with pytest.raises(LayoutError):
        Binding(flap_mm=120).dimensions("collector", [110, 200], 32)


def test_family_and_detection_of_damaged_proof(workspace):
    root = workspace / "books/estuary/000001"
    assert desk.verify_catalog(workspace)["books"] == 1
    assert len(desk.read(root / "production/production.json")["editions"]) == 4
    a = PdfReader(root / "interior.pdf")
    b = PdfReader(root / "production/digital.pdf")
    assert len(b.pages) == len(a.pages) + 1
    assert marks(b)[1] == [(x + 1, y + 1) for x, y in marks(a)[1]]
    for k in ("paperback", "hardcover", "collector"):
        assert len(PdfReader(root / f"production/{k}.pdf").pages) == 1
        assert (root / (k + ".webp")).is_file()
    (root / "production/collector.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError, match="Modified"):
        desk.verify_catalog(workspace)


def test_save_compare_stale_restore(workspace):
    edited = updated(pages={"3": {"line": {"kind": "rule", "x": 30, "y": 12, "w": 120, "h": 3}}})
    proposal = action(workspace, "preview", design=desk.compact(edited), page=3)
    view = request(workspace, proposal)
    assert set(view["images"]) == {2, 3} and view["ok"]
    save = {**proposal, "action": "save"}
    assert request(workspace, save)["current"] == "000002"
    old = workspace / "books/estuary/000001"
    state = desk.state(workspace)["books"][0]
    assert [d["page"] for d in state["review"]["delta"]] == [3]
    with pytest.raises(LayoutError, match="newer"):
        request(workspace, save)
    assert request(workspace, action(workspace, "restore", target="000001"))["current"] == "000003"
    restored = old.parent / "000003"
    assert (restored / "interior.pdf").read_bytes() == (old / "interior.pdf").read_bytes()
    assert len(desk.verify_catalog(workspace)["revisions"]) == 3


def test_input_drift_fails_without_advancing(workspace):
    root = workspace.parent / "book"
    with (root / "manuscript/01_tide.md").open("a") as f:
        f.write("\nChanged\n")
    with pytest.raises(LayoutError, match="inputs changed"):
        request(workspace, action(workspace, "save"))
    assert len(desk.entries(workspace, "estuary")) == 1


def test_no_partial_catalog_or_overwrite(tmp_path):
    config = tmp_path / "catalog.json"
    out = tmp_path / "out"
    desk.write(
        config,
        dict(
            books=[
                dict(project=str(ROOT), brand="lamplight", id="good"),
                dict(project="missing", brand="lamplight", id="bad"),
            ]
        ),
    )
    with pytest.raises((LayoutError, OSError)):
        desk.create(config, out)
    assert not out.exists()
    out.mkdir()
    with pytest.raises(LayoutError, match="new publication"):
        desk.create(config, out)


def test_editor_scope_and_origin(workspace):
    with server(workspace, workspace) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            data = json.dumps(action(workspace, "preview", page=3)).encode()
            headers = {"Content-Type": "application/json"}
            with pytest.raises(HTTPError) as rejected:
                urlopen(Request(http.url + "publishing", data=data, headers=headers))
            assert rejected.value.code == 403
            headers["Origin"] = "http://" + http.address
            assert json.load(urlopen(Request(http.url + "publishing", data=data, headers=headers)))[
                "ok"
            ]
            assert (
                urlopen(http.url + "books/estuary/000001/production/digital.pdf").read(4) == b"%PDF"
            )
            for path in (
                "catalog.json",
                "books/estuary/000001/../design.json",
                "books/estuary/000001/book.json",
            ):
                with pytest.raises(HTTPError) as denied:
                    urlopen(http.url + path)
                assert denied.value.code == 404
        finally:
            http.shutdown()
            thread.join()
