"""Regression fixtures for complete manuscripts and companion sheets."""

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image
from pypdf import PdfReader
from test_production27 import book

from kernfinch import server
from kernfinch.cli import dispatch, parse
from kernfinch.edition.illustrate import assign
from kernfinch.edition.intake import ingest, verify_intake
from kernfinch.edition.printpdf import produce
from kernfinch.edition.quality import flow_review
from kernfinch.edition.readiness import accessibility
from kernfinch.edition.source import Block, Source
from kernfinch.edition.tablekit import impose
from kernfinch.model import LayoutError, digest


def blocks(root, kind):
    return [b for _, _, seq in Source(root).chapters for b in seq if b.kind == kind]


def test_diagram_keeps_columns(tmp_path):
    root = book(tmp_path, "A scheme.\n\n```\n   A       B\n   |       |\n   └───────┘\n```")
    assert blocks(root, "verse")[0].body == ["   A       B", "   |       |", "   └───────┘"]
    assert verify_intake(root)["status"] == "Verified"
    produce(root, tmp_path / "proof")
    e = json.loads((tmp_path / "proof/report.json").read_bytes())["events"]
    assert any(v["kind"] == "diagram" and v["lines"] == 3 for v in e)


def test_unclosed(tmp_path):
    with pytest.raises(LayoutError, match="Close the fenced"):
        book(tmp_path, "```\nA")


def test_recover_split_check_and_list(tmp_path):
    root = book(
        tmp_path,
        "| Check | DC | Result |\n|---|---|---|\n| Search 14 (at dawn) | Found |\n| Look | 8 | See |\n\n| ☐ | Snow | +1 |\n| ☐ | Night | -2 |",
    )
    assert blocks(root, "table")[0].body[1:] == [
        ["Search", "14 (at dawn)", "Found"],
        ["Look", "8", "See"],
    ]
    assert [b.text for b in blocks(root, "bullet")] == ["☐ Snow — +1", "☐ Night — -2"]


@pytest.mark.parametrize("text", ["Look", "Look two", "Look 12345"])
def test_uncertain_dc_rejected(tmp_path, text):
    with pytest.raises(LayoutError, match="Malformed table"):
        book(tmp_path, f"| Check | DC | Result |\n|---|---|---|\n| {text} | See |")


@pytest.mark.parametrize(
    "name,expected", [("**Read Aloud**", 1), ("Read or paraphrase:", 1), ("Read aloud instead", 0)]
)
def test_cue_detection(name, expected):
    rows = [Block("quote", name, src="x:1"), Block("quote", "At the bridge.", src="x:2")]
    r = flow_review(
        NS(chapters=[("x", {}, rows)]), dict(sources={"x:1": [2], "x:2": [3]}, page_count=3), []
    )
    assert r["counts"].get("detached_cue", 0) == expected


def test_repeated_portrait_requires_target(tmp_path):
    root = book(
        tmp_path, "# Etta Stone, summer\n\n- red\n- blue\n\n# Etta Stone, winter\n\n- snow\n- ice"
    )

    def match(**cue):
        return assign(Source(root), [(Path("Etta Stone.png"), cue)])[0]

    unresolved = match()
    assert len(unresolved["options"]) == 2 and unresolved["status"] == "review"
    choice = unresolved["options"][1]
    assert match(target=choice["target"])["matched_heading"] == "Etta Stone, winter"
    assert match(target="chapter1:999")["status"] == "review"


def test_figure_review(tmp_path):
    f = tmp_path / "book.md"
    f.write_text("# Sea\n\nA fjord at sunset.")
    images = tmp_path / "art"
    images.mkdir()
    Image.new("RGB", (780, 840), "blue").save(images / "fjord.png")
    (images / "cues.json").write_text(json.dumps({"fjord.png": {"alt": "Map of Fjord"}}))
    root = tmp_path / "root"
    ingest([f], root, "Shore", illustrations=images)
    proof = tmp_path / "proof"
    produce(root, proof)
    checker = accessibility(proof / "interior.pdf")
    assert any(i["reason"] == "check spatial detail" for i in checker["figure_review"])
    r = json.loads((proof / "report.json").read_bytes())
    assert r["illustration_review"]["items"][0]["ppi"] >= 299.99


def sample(count=5):
    return dict(
        format="kernfinch.table-kit/1",
        deck=dict(
            columns=2,
            rows=2,
            cards=[
                dict(id="Card" + str(i), front="Face " + str(i), back="Answer " + str(i))
                for i in range(count)
            ],
        ),
    )


@pytest.mark.parametrize("flip", ["short", "long"])
def test_duplex_incomplete_last_sheet(tmp_path, flip):
    data = sample()
    data["deck"]["flip"] = flip
    report = impose(data, tmp_path, tmp_path / "kit")
    w, h = report["paper_pt"]
    assert report["files"]["Cards.pdf"]["pages"] == 4
    cards = report["cards"]
    for card in data["deck"]["cards"]:
        a, b = [r for r in cards if r["id"] == card["id"]]
        x, y, u, v = a["rect_pt"]
        assert b["rect_pt"] == pytest.approx(
            [w - x - u if flip == "long" else x, h - y - v if flip == "short" else y, u, v]
        )
        assert a["page"] + 1 == b["page"]
    assert "Answer 4" in PdfReader(tmp_path / "kit/Cards.pdf").pages[-1].extract_text()


def board(tmp):
    f = tmp / "ford.png"
    Image.new("RGB", (180, 120), "teal").save(f)
    return dict(
        format="kernfinch.table-kit/1",
        maps=[
            dict(
                id="river",
                title="Blue river",
                columns=18,
                rows=12,
                units="5 feet",
                image=dict(file=f.name, sha256=digest(f.read_bytes())),
                description="A path crosses the middle & bends to the left.",
            )
        ],
    )


def test_physical_grid_and_cli(tmp_path):
    path = tmp_path / "map.json"
    path.write_text(json.dumps(board(tmp_path)))
    r = dispatch(
        parse(["table-kit", str(path), "--assets", str(tmp_path), "--out", str(tmp_path / "kit")])
    )
    tiles = r["maps"][0]["tiles"]
    assert len(tiles) == 4
    cells = []
    for t in tiles:
        x, y, u, v = t["cells"]
        assert t["rect_pt"][2:] == pytest.approx([(u - x) * 72, (v - y) * 72])
        cells.extend((i, j) for i in range(x, u) for j in range(y, v))
    assert len(cells) == len(set(cells)) == 216
    assert "&amp;" in (tmp_path / "kit/Read.html").read_text()


@pytest.mark.parametrize("issue", ["digest", "ratio", "escape", "duplicate", "long", "size"])
def test_bad_sheet_leaves_no_proof(tmp_path, issue):
    data = board(tmp_path)
    m = data["maps"][0]
    if issue == "digest":
        m["image"]["sha256"] = "a" * 64
    elif issue == "ratio":
        m["columns"] = 15
    elif issue == "escape":
        m["image"]["file"] = "../ford.png"
    else:
        data = sample()
        if issue == "duplicate":
            data["deck"]["cards"][1]["id"] = "Card0"
        elif issue == "long":
            data["deck"]["cards"][1]["back"] = "K" * 476
        else:
            data["deck"]["width_mm"] = 150
    with pytest.raises(LayoutError):
        impose(data, tmp_path, tmp_path / "kit")
    assert not (tmp_path / "kit").exists()


def test_agent_kit(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "edition_root", tmp_path)
    assert server.layout_edition_table_kit("../trip", sample()).isError
    r = server.layout_edition_table_kit("cards", sample(1))
    assert r["files"]["Cards.pdf"]["pages"] == 2
    assert server.layout_edition_table_kit("cards", sample(1)).isError
