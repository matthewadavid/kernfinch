"""Native composition, export and inspection use the same source and metrics."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from kernfinch.comparison import compare_anchors
from kernfinch.edition.book import Edition
from kernfinch.edition.printpdf import agent_view, inspect, produce
from kernfinch.edition.source import Design, Source
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"


@pytest.fixture
def source(tmp_path):
    return shutil.copytree(DEMO, tmp_path / "source")


def append(root, txt):
    with (root / "manuscript/02_marks.md").open("a") as file:
        file.write("\n" + txt + "\n")


def test_verified_native_proof(source, tmp_path):
    out = tmp_path / "book"
    result = produce(source, out)
    data = json.loads((out / "report.json").read_text())
    assert result["ok"] and result["tables"] == 1 and result["rows"] == 3
    assert result["pages"] == 4 and data["anchor_pages"] == {"contents": 1, "ebb": 3, "marks": 4}
    assert data["passes"][-1]["moved"] == 0 and data["verification"]["bookmarks"] == 3
    assert len(data["verification"]["character_inventory"]) == 4
    assert result["revision"] == produce(source)["revision"]
    with pytest.raises(LayoutError):
        produce(source, out)


def test_continuation(source, tmp_path):
    rows = "".join(f"| **{n}** | the long green **stone** | tide |\n" for n in range(97))
    append(
        source, "Table: Landing {#landing}\n| Number | Description | At |\n|---|---|---|\n" + rows
    )
    build = produce(source, tmp_path / "split")
    report = json.loads((tmp_path / "split/report.json").read_text())
    table = list(report["tables"].values())[-1]
    assert len(table["headers"]) >= 3
    assert sorted(set(table["placements"])) == table["headers"]
    assert report["anchor_pages"]["landing"] == table["headers"][0]
    assert table["placements"] == sorted(table["placements"]) and len(table["placements"]) == 97
    assert table["widths"][1] > table["widths"][0] and build["rows"] == 100


def test_spread_reproducible(source, tmp_path):
    (source / "art").mkdir()
    Image.new("RGB", (300, 210), "navy").save(source / "art/water.png")
    append(source, ':::art {slot="water" layout="spread"}\nWater\n:::')
    r = produce(source, tmp_path / "first")
    assert r["art"] == 2 and r["below_300_ppi"] == 2
    assert r["pdf_sha256"] == produce(source, tmp_path / "second")["pdf_sha256"]


def test_measure_twice(source):
    e = Edition(Source(source)).build()
    assert inspect(e) == inspect(e)
    assert agent_view(source, 3, None, True).startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "bad,code",
    [
        ("See {{page:nowhere}}.", "reference"),
        ("# Repeat {#ebb}", "duplicate"),
        (':::art {slot="ghost" layout="plate"}\n:::', "asset"),
        (":::unknown\n:::", "directive"),
        ("| Name | Rank |\n|---|---|\n| Missing |", "table"),
    ],
)
def test_explicit_errors(source, bad, code):
    append(source, bad)
    with pytest.raises(LayoutError) as issue:
        produce(source)
    assert issue.value.detail["code"] == code


def test_design_guards(source):
    for edit in (
        {"leading": 11, "body": 14},
        {"scale": {"ebb": 0.5}},
        {"trim_mm": [100, 240]},
        {"fonts": {"r": "x"}},
    ):
        with pytest.raises(ValidationError):
            Design(**edit)
    with pytest.raises(LayoutError):
        agent_view(None, 1, {}, True)
    with pytest.raises(LayoutError):
        agent_view(source, 0, {}, True)
    with pytest.raises(LayoutError):
        Source(source).path("../source/../../README.md")


def test_anchor_report(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text(json.dumps({"anchor_pages": {"a": 1, "b": 2, "c": 3}}))
    b.write_text(json.dumps({"anchor_pages": {"a": 1, "b": 3, "d": 2}, "pdf_sha256": "digest"}))
    diff = compare_anchors([a, b], ["unknown", "digest"], [3, 3])
    assert diff["same"] == 1 and diff["moved"] == {"b": [2, 3]}
    assert diff["missing"] == ["c"] and diff["added"] == ["d"]
    with pytest.raises(LayoutError):
        compare_anchors([a, b], ["x", "y"], [3, 3])


def test_caption_coverage_independent_of_artwork(source):
    (source / "art").mkdir()
    Image.new("RGB", (100, 70), "ivory").save(source / "art/boat.png")
    append(source, ':::art {slot="boat" layout="spread"}\n**Harbour.** The last boat leaves.\n:::')
    e = Edition(Source(source)).build()
    report = inspect(e)
    assert len(report["captions"]) == 1 and len(report["art"]) == 2
    page = e.pages[next(iter(report["captions"].values())) - 1]
    page.box.ops = [op for op in page.box.ops if op[0] != "line"]
    assert any(i["code"] == "caption" for i in inspect(e)["issues"])


def test_design_variants_and_reflow(source):
    with pytest.raises(ValidationError):
        Design(paper_white={"boat": "#001230"})
    first = agent_view(source, 3, {"opening_caps": 2}, False)
    assert any(w[2] == "T" for row in first["lines"] for w in row["runs"])
    file = source / "manuscript/01_tide.md"
    file.write_text(file.read_text() + "\n" + "Wind on the water. " * 500)
    changed = produce(source)
    assert changed["pages"] > 4 and changed["report"]["anchor_pages"]["marks"] > 4
    assert changed["report"]["passes"][-1]["moved"] == 0


def test_samples_track_page_movement():
    from runpy import run_path

    locations = run_path(str(DEMO.parents[1] / "tools/text_locations.py"))["locations"]
    line = "x" * 48
    other = "z" * 48
    entries = locations([line, other, "a" * 48], [other, line, "b" * 48])
    assert entries["moved"] == 2 and entries["missing"] == 1 and entries["within_one_page"] == 2
    assert locations([line, line], [line])["unique_original"] == 0


def test_case_and_softcover(source, tmp_path):
    from kernfinch.edition.cover import covers

    (source / "art").mkdir()
    Image.new("RGB", (512, 720), "navy").save(source / "art/harbour.png")
    for name in ("paperback", "hardcover"):
        Image.new("RGB", (900, 540), "white").save(source / "art" / (name + ".png"))
    book = source / "cover.json"
    shutil.copyfile(DEMO.parent / "illustrated/cover.json", book)
    out = tmp_path / "covers"
    proof = covers(source, out)
    assert proof["wraps"] == {"paperback": [374, 260], "hardcover": [424, 300]}
    with pytest.raises(LayoutError):
        covers(source, out)
    data = json.loads(book.read_text())
    data["editions"]["paperback"]["isbn"] = "9780000000000"
    book.write_text(json.dumps(data))
    with pytest.raises(LayoutError) as fail:
        covers(source, tmp_path / "invalid")
    assert fail.value.detail["code"] == "isbn"
    assert not (tmp_path / "invalid").exists()


def test_thin_spine_is_left_blank(source, tmp_path):
    from kernfinch.edition.cover import covers

    (source / "art").mkdir()
    Image.new("RGB", (512, 720), "navy").save(source / "art/harbour.png")
    for name in ("paperback", "hardcover"):
        Image.new("RGB", (900, 540), "white").save(source / "art" / (name + ".png"))
    data = json.loads((DEMO.parent / "illustrated/cover.json").read_text())
    data["editions"]["paperback"]["spine_mm"] = 3
    (source / "cover.json").write_text(json.dumps(data))
    covers(source, tmp_path / "covers")
    report = json.loads((tmp_path / "covers/report.json").read_text())["editions"]
    assert report["paperback"]["spine_text"] is False
    assert report["paperback"]["size_mm"][0] == 365
    assert not [t for t in report["paperback"]["type"] if t["role"] in ("spine", "mark")]
    assert report["hardcover"]["spine_text"] is True


def test_full_page_art_floats_to_fill_a_sparse_page(tmp_path):
    root = tmp_path / "illustrated"
    shutil.copytree(DEMO.parent / "illustrated", root)
    report = produce(root)["report"]
    [moved] = report["floats"]
    assert moved["art"] == "mudflats" and moved["fill_before"] < 50 and moved["blocks_moved"] >= 1
    assert report["sparse_pages"] == []
    fixed = produce(root, design={"float_art": False})["report"]
    assert fixed["floats"] == [] and [r["page"] for r in fixed["sparse_pages"]] == [moved["page"]]
    flood = root / "manuscript/02_flood.md"
    flood.write_text(flood.read_text().replace('slot="mudflats"', 'slot="mudflats" float="no"'))
    pinned = produce(root)["report"]
    assert pinned["floats"] == [] and pinned["sparse_pages"]


def test_moved_picture_flags_words_that_point_at_it(tmp_path):
    from kernfinch.edition.critic import critique

    root = tmp_path / "illustrated"
    shutil.copytree(DEMO.parent / "illustrated", root)
    flood = root / "manuscript/02_flood.md"
    flood.write_text(
        flood.read_text().replace(
            "with the light lying on it.", "with the light lying on it, as overleaf."
        )
    )
    [moved] = produce(root)["report"]["floats"]
    assert moved["art"] == "mudflats"
    assert [hit["phrase"] for hit in moved["check"]] == ["overleaf"]
    notes = [n for p in critique(root)["pages"] for n in p["notes"]]
    [note] = [n for n in notes if n["code"] == "moved_picture"]
    assert "mudflats" in note["reason"] and '"overleaf"' in note["reason"]


@pytest.mark.parametrize("layout", ["spread", "plate"])
def test_text_after_full_art_keeps_literary_measure(source, tmp_path, layout):
    (source / "art").mkdir()
    Image.new("RGB", (300, 210), "navy").save(source / "art/water.png")
    tide = source / "manuscript/01_tide.md"
    tide.write_text(
        tide.read_text()
        + f'\n:::art {{slot="water" layout="{layout}"}}\nWater\n:::\n\n'
        + "After the picture the tide went out again and the quay stood dry. " * 6
        + "\n"
    )
    assert produce(source, tmp_path / "book")["ok"]
    e = Edition(Source(source)).build()
    for p in e.pages:
        if p.kind != "continuation" or p.chapter != e.pages[2].chapter:
            continue
        inner, outer = (e.d.literary_inner, e.d.literary_outer)
        left, right = (inner, outer) if p.number % 2 else (outer, inner)
        for k, x, y, *d in p.box.ops:
            if k == "line":
                # Optical margin alignment may hang punctuation about 2pt past the measure.
                assert x >= left - 0.5 and x + d[4] <= e.W - right + 3, (p.number, d[3][0][2])


def test_illustration_index_after_plate(source):
    (source / "art").mkdir()
    Image.new("RGB", (300, 210), "navy").save(source / "art/water.png")
    append(
        source,
        ':::art {slot="water" layout="plate"}\n**Water.** Low tide.\n:::\n\n:::illustrations\n:::',
    )
    assert produce(source)["ok"]


STATBLOCK = """# The Heron {#heron}

The heron fishes the sluice. Its statistics are on page {{page:heron-stats}}.

:::statblock
name: Heron
type: Medium beast, unaligned
Armour Class: 12
abilities: 8 (-1) 14 (+2) 10 (+0) 2 (-4) 12 (+1) 5 (-3)
*Patient.* The heron waits.
:::"""


def test_statblock_anchors_can_be_cross_referenced(source):
    append(source, STATBLOCK + "\n\nSee [the heron](#heron-stats-end).")
    result = produce(source)
    pages = result["report"]["anchor_pages"]
    assert result["ok"] and pages["heron-stats"] == pages["heron-stats-end"]


def test_statblock_reference_needs_a_statblock(source):
    append(source, "# The Heron {#heron}\n\nSee page {{page:heron-stats}}.")
    with pytest.raises(LayoutError) as err:
        produce(source)
    assert err.value.detail["ids"] == ["heron-stats"]


def test_declared_id_cannot_shadow_statblock_anchor(source):
    append(source, STATBLOCK + "\n\n# Notes {#heron-stats}\n\nMore.")
    with pytest.raises(LayoutError) as err:
        produce(source)
    assert err.value.detail["code"] == "duplicate"


def sparse(result, section):
    return [r for r in result["report"]["sparse_pages"] if r["section"] == section]


def test_sparse_page_before_a_forced_page_is_reported(source, tmp_path):
    append(source, STATBLOCK)
    result = produce(source)
    [row] = sparse(result, "heron")
    assert result["ok"] and row["next_kind"] == "statblock" and row["fill_pct"] < 50
    assert row["page"] in result["sparse_pages"]
    out = tmp_path / "book"
    produce(source, out)
    notes = json.loads((out / "critique.json").read_text())["pages"][row["page"] - 1]
    assert [n["code"] for n in notes["notes"]].count("sparse_page") == 1


def test_full_page_before_a_forced_page_is_not_sparse(source):
    words = "The heron waits in the shallows of the sluice for the tide to turn. " * 9
    filler = "\n\n".join([words] * 4)
    append(source, STATBLOCK.replace("The heron fishes", filler + "\n\nThe heron fishes"))
    assert sparse(produce(source), "heron") == []


def test_back_matter_sections_are_not_sparse(source):
    append(
        source,
        '# Notes {#notes family="back"}\n\nOne line.\n\n# More {#more family="back"}\n\nAnother.',
    )
    assert sparse(produce(source), "notes") == []


def test_mapspread_without_cartouche_names_the_problem(source):
    (source / "art").mkdir()
    Image.new("RGB", (600, 210), "navy").save(source / "art/chart.png")
    append(source, ':::art {slot="chart" layout="mapspread"}\n**Chart.** The bay.\n:::')
    with pytest.raises(LayoutError, match="cartouche") as err:
        produce(source)
    assert err.value.detail["code"] == "mapspread" and "02_marks" in err.value.detail["src"]


@pytest.mark.parametrize("layout", ["half", "plate"])
def test_sixteen_bit_art_builds(source, tmp_path, layout):
    # Large enough that Pillow's thumbnail takes its reducing path, which rejects 16-bit.
    (source / "art").mkdir()
    Image.new("I;16", (2400, 1800), 30000).save(source / "art/water.png")
    append(source, f':::art {{slot="water" layout="{layout}"}}\n**Water.** Low tide.\n:::')
    assert produce(source, tmp_path / "book")["ok"]
    project = Source(source)
    with Image.open(project.asset("water")) as im:
        assert im.mode == "L" and abs(im.getpixel((0, 0)) - 30000 / 257) <= 1


def test_manuscript_edits_are_guarded_and_atomic(source):
    from kernfinch.edition.manuscript import files, read, write

    listed = {f["path"]: f["sha256"] for f in files(source)}
    assert {"system.json", "manuscript/01_tide.md", "manuscript/book.json"} <= set(listed)
    tide = read(source, "manuscript/01_tide.md")
    first = "At low water a second town appears"
    result = write(
        source,
        [
            dict(
                path="manuscript/01_tide.md",
                sha256=tide["sha256"],
                replace=[dict(old=first, new=first + " At dusk")],
            ),
            dict(
                path="manuscript/03_dusk.md", text="# Dusk\n\nThe lamps came on along the quay.\n"
            ),
        ],
    )
    assert (
        result["ok"]
        and read(source, "manuscript/01_tide.md")["sha256"]
        == result["files"]["manuscript/01_tide.md"]
    )
    # The hash read before the change is now stale.
    with pytest.raises(LayoutError) as err:
        write(source, [dict(path="manuscript/01_tide.md", sha256=tide["sha256"], text="x")])
    assert err.value.detail["code"] == "stale_file"
    # A change that breaks the book is rolled back, with every file as it was.
    book = read(source, "manuscript/book.json")
    meta = json.loads(book["text"])
    meta["chapters"]["99_missing"] = {"running": "Missing"}
    before = files(source)
    with pytest.raises(LayoutError):
        write(
            source,
            [
                dict(path="manuscript/book.json", sha256=book["sha256"], text=json.dumps(meta)),
                dict(path="manuscript/04_new.md", text="# New\n\nText.\n"),
            ],
        )
    assert files(source) == before
    for bad in ("../outside.md", "art/water.png", "manuscript/../system.json"):
        with pytest.raises(LayoutError) as err:
            read(source, bad)
        assert err.value.detail["code"] == "path"
    system = read(source, "system.json")
    changed = json.loads(system["text"]) | {"fonts": {"r": "x.ttf"}}
    with pytest.raises(LayoutError, match="Font sources"):
        write(source, [dict(path="system.json", sha256=system["sha256"], text=json.dumps(changed))])


LONGER = [
    "The river keeps its own accounts. Every tide writes a line on the stones and every "
    "season rubs the older lines away, so that the wall reads like a ledger kept by several "
    "hands, none of them careful, all of them honest about the water.",
    "Gulls stood on the mud in rows and faced the wind together. When the water turned they "
    "lifted all at once and settled again a little further up the bank, as if someone had "
    "moved the edge of the world and told only them.",
    "By noon the channels had filled and the second town was gone. The boys who had walked "
    "out to the old pier came back along the wall with their boots in their hands.",
    "My notebook has a column for the date, a column for the hour, and a column I leave "
    "empty for whatever the river decides to do that is not in the tables.",
]


def lengthen(root, count=36):
    with (root / "manuscript/01_tide.md").open("a") as file:
        for n in range(count):
            file.write("\n\n" + LONGER[n % len(LONGER)])
        file.write("\n")


def test_book_fit_ranks_smallest_change_and_writes_nothing(source):
    from kernfinch.edition.fit import fit
    from kernfinch.edition.manuscript import files

    lengthen(source)
    before = files(source)
    found = fit(
        source,
        {"max_pages": 6, "clean": True},
        {"literary": [9.5, 10, 10.5, 11], "literary_leading": [13, 14, 15.2]},
    )
    assert not found["current"]["meets"] and found["current"]["pages"] > 6
    best = found["best"]
    assert best["meets"] and best["pages"] <= 6 and best["change"]
    # Smallest first: nothing that meets the goal changes fewer settings by less.
    meeting = [c for c in found["candidates"] if c.get("meets")]
    assert meeting[0] == best and all(
        (len(c["change"]), c["size"]) >= (len(best["change"]), best["size"]) for c in meeting
    )
    assert files(source) == before
    bad = fit(source, {"max_pages": 6}, {"literary": [3]})
    assert bad["best"] is None and "error" in bad["candidates"][0]
    with pytest.raises(LayoutError):
        fit(source, {"max_pages": 6}, {"fonts": [{}]})
    with pytest.raises(LayoutError):
        fit(source, {}, {"literary": [10]})


def test_book_history_undoes_and_redoes_writes(source):
    from kernfinch.edition.manuscript import files, history, read, restore, write

    start = history(source)["revision"]
    system = read(source, "system.json")
    changed = json.loads(system["text"]) | {"literary": 10}
    first = write(
        source, [dict(path="system.json", sha256=system["sha256"], text=json.dumps(changed))]
    )
    assert first["project"]["previous"] == start
    tide = read(source, "manuscript/01_tide.md")
    second = write(
        source,
        [
            dict(
                path="manuscript/01_tide.md", sha256=tide["sha256"], text=tide["text"] + "\nMore.\n"
            )
        ],
    )
    now = history(source)
    assert now["revision"] == second["project"]["revision"]
    assert now["earlier"] == [first["project"]["revision"], start]
    # Undo twice, then redo once.
    restore(source, first["project"]["revision"])
    after = restore(source, start)
    assert history(source)["later"][:2] == [
        first["project"]["revision"],
        second["project"]["revision"],
    ]
    assert {f["path"]: f["sha256"] for f in files(source)}["system.json"] == system["sha256"]
    assert after["project"]["revision"] == start
    restore(source, first["project"]["revision"])
    assert json.loads(read(source, "system.json")["text"])["literary"] == 10
    # Guarded: a stale expectation or an unknown revision is refused.
    with pytest.raises(LayoutError) as err:
        restore(source, start, expect=second["project"]["revision"])
    assert err.value.detail["code"] == "superseded"
    with pytest.raises(LayoutError) as err:
        restore(source, "0" * 64)
    assert err.value.detail["code"] == "unknown_revision"
