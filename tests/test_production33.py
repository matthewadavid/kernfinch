"""Production review, source integrity and accessible PDF regressions."""

import json

import pytest
from PIL import Image
from pypdf import PdfReader
from test_production27 import book
from test_production31 import illustrations

from kernfinch import server
from kernfinch.cli import dispatch, parse
from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.printpdf import produce
from kernfinch.edition.proofreview import review_form
from kernfinch.edition.readiness import accessibility
from kernfinch.edition.reproof import revise
from kernfinch.edition.source import Source
from kernfinch.model import LayoutError, digest


def read(path):
    return json.loads(path.read_bytes())


def illustrated(tmp):
    root, _ = illustrations(tmp, "# Crossing\n\nWind on the river.\n\nThe end.", ["Wind"])
    proof = tmp / "proof"
    produce(root, proof)
    form = review_form(read(proof / "report.json"))
    form["notes"]["0"] = dict(
        decision="keep", approved=True, comment="", alt='A sailboat called "North" in the wind.'
    )
    return root, proof, form


def test_apply_description(tmp_path):
    root, proof, form = illustrated(tmp_path)
    f = tmp_path / "review.json"
    f.write_text(json.dumps(form))
    out = tmp_path / "next"
    old = digest((proof / "interior.pdf").read_bytes())
    result = dispatch(
        parse(["revise-proof", str(root), str(proof), "--answers", str(f), "--out", str(out)])
    )
    assert old == result["before"] == digest((proof / "interior.pdf").read_bytes())
    assert verify_intake(out / "project")["status"] == verify_intake(root)["status"] == "Verified"
    assert result["changes"][0]["after"]["alt"] == form["notes"]["0"]["alt"]
    assert not Source(root).art[0].attr.get("alt")
    assert "North" in (out / "proof/reading-order.json").read_text()
    assert "data:image/jpeg" in (out / "Changes.html").read_text()


def test_replace_across_formats(tmp_path):
    root, proof, form = illustrated(tmp_path)
    image = tmp_path / "Wind.png"
    Image.new("RGB", (480, 310), "green").save(image)
    form["notes"]["0"].update(
        decision="replace", replacement=image.name, sha256=digest(image.read_bytes())
    )
    out = tmp_path / "next"
    result = revise(root, proof, out, answers=form, assets=tmp_path)
    change = result["changes"][0]
    assert change["after"]["sha256"] == digest(image.read_bytes()) != change["before"]["sha256"]
    assert change["after"]["ppi"] != change["before"]["ppi"]
    assert not list((out / "project/art").glob("*.jpg"))
    assert list((root / "art").glob("*.jpg"))


@pytest.mark.parametrize(
    "problem", ["pending", "digest", "source", "escape", "markup", "move", "inventory", "blank"]
)
def test_failure_is_atomic(tmp_path, problem):
    root, proof, form = illustrated(tmp_path)
    note = form["notes"]["0"]
    if problem == "pending":
        note.pop("approved")
    elif problem == "source":
        (root / "manuscript/chapter1.md").write_text("Edited")
    elif problem == "inventory":
        form["inventory"] = "x"
    elif problem == "markup":
        note["alt"] = "A\n# chapter"
    elif problem == "blank":
        note["alt"] = " "
    elif problem == "move":
        note["decision"] = "move"
    else:
        note.update(
            decision="replace",
            sha256="c" * 64,
            replacement="Wind.jpg" if problem == "digest" else "../Wind.jpg",
        )
    out = tmp_path / "next"
    with pytest.raises(LayoutError):
        revise(root, proof, out, answers=form, assets=tmp_path / "plates")
    assert not out.exists()


def test_map_placement_and_writing_lines(tmp_path):
    root = book(
        tmp_path,
        "First watch.\n\n# Strait {#strait}\n\n# Crew {#crew}\n\n- Aboard\n- Ashore\n- On watch",
    )
    proof = tmp_path / "proof"
    first = produce(root, proof)
    maps = []
    for i, color in enumerate(["red", "blue"]):
        f = tmp_path / f"panel{i}.png"
        Image.new("RGB", (950, 700), color).save(f)
        maps.append(dict(file=f.name, sha256=digest(f.read_bytes()), alt=color + " panel"))
    kit = dict(revision=first["revision"], maps={"strait": maps}, worksheets=["crew"])
    out = tmp_path / "kit"
    result = revise(root, proof, out, kit=kit, assets=tmp_path)
    r = read(out / "proof/report.json")
    assert [v["after"]["alt"] for v in result["changes"]] == ["red panel", "blue panel"]
    assert all(v["after"]["fit"] == "contain" for v in result["changes"])
    assert sum(e["kind"] == "writing_space" for e in r["events"]) == 3
    assert not r["page_intent"]["counts"].get("missing_art")
    assert "empty_heading" not in r["critique"]["editorial"]["counts"]
    assert not r["issues"]


@pytest.mark.parametrize("key", ["unknown", "stale", "empty", "conflict"])
def test_reject_invalid_kit(tmp_path, key):
    root = book(tmp_path, "# Strait {#strait}")
    proof = tmp_path / "proof"
    first = produce(root, proof)
    kit = dict(revision=first["revision"], maps={"strait": []})
    if key == "unknown":
        kit.update(worksheets=["lost"])
    if key == "stale":
        kit.update(revision="prior")
    if key == "conflict":
        kit.update(worksheets=["strait"])
    with pytest.raises(LayoutError):
        revise(root, proof, tmp_path / "new", kit=kit)


def test_accessible_destinations(tmp_path):
    md = tmp_path / "01.md"
    md.write_text(
        "**Harbour.** At night.\n\n## Bells {#ring}\n\nHear them.\n\n# Routes\n\nSee {{page:ring}}."
    )
    root = tmp_path / "root"
    ingest([md], root, "Guide")
    proof = tmp_path / "proof"
    produce(root, proof)
    pdf = proof / "interior.pdf"
    assert not accessibility(pdf)["link_review"]["weak"]
    labels = [
        str(a.get_object()["/Contents"]) for p in PdfReader(pdf).pages for a in p.get("/Annots", [])
    ]
    assert any("Harbour" in label for label in labels)
    assert any("Bells" in label for label in labels)


def test_emoji_variation_selector(tmp_path):
    root = book(tmp_path, "## ⚠️ Storm\n\nWatch the coast.")
    assert "[!] Storm" in (root / "manuscript/chapter1.md").read_text()
    assert produce(root)["ok"]


def test_agent_review_directory_is_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "edition_root", tmp_path)
    result = server.layout_edition_revise_proof("x", "../next")
    assert result.structuredContent["error"]["code"] == "name"
