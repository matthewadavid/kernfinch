"""Pages in one column: a heading or a bold label goes to the next page with the block below."""

import json
import re
import shutil
from itertools import pairwise
from pathlib import Path

import pytest
from PIL import Image

from kernfinch.edition.incremental import Session
from kernfinch.edition.printpdf import compose_edition

ROOT = Path(__file__).resolve().parents[1]
LINE = "The keeper counts the boats that pass the wall. "
TABLE = "| Hour | Mark |\n|---|---|\n" + "| Bell | Stone |\n" * 6
STATS = """name: The Warden
type: Small beast
Hit Points: 9
abilities: 10 (+0) 14 (+2) 12 (+1) 6 (−2) 12 (+1) 16 (+3)
*Patient.* It waits.
"""


def diagram(lines):
    return ":::verse {diagram=1}\n" + "| stone |\n" * lines + ":::"


# {n} is the number of lines above, so that pictures and notes have names of their own.
BLOCKS = {
    "table with a footnote": TABLE.replace("Stone", "Stone[^mark{n}]", 1),
    "heading and table": f"### Below\n\n{TABLE}",
    "heading and text": f"### Below\n\n{LINE * 6}",
    "heading, introduction and table": f"### Below\n\nThe hours:\n\n{TABLE}",
    "diagram": diagram(18),
    "note": f":::dm\n{LINE * 8}\n:::",
    "box": f":::read-aloud\n{LINE * 8}\n:::",
    "statblock": f":::statblock {{page=flow}}\n{STATS}:::",
    "statblock on a page of its own": f":::statblock\n{STATS}:::",
    "picture": ':::art {slot="wall{n}" layout="half"}\nThe wall.\n:::',
    "inset picture": ':::art {slot="wall{n}" layout="inset"}\nThe wall.\n:::',
}
FILLS = range(16, 29)
LABEL = "**Above:**"
LABELLED = {
    **{k: v for k, v in BLOCKS.items() if not k.startswith("heading")},
    "text": LINE * 6,
    "list": "\n".join([f"- {LINE}"] * 4),
    "numbered list": "\n".join([f"1. {LINE}"] * 4),
    "quotation": f"> {LINE * 5}",
    "table": TABLE,
    "verse": f":::verse\n{diagram(6)[21:]}",
}


def book(tmp_path, text, **design):
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (root / "art").mkdir(exist_ok=True)
    for name in set(re.findall(r'slot="([^"]+)"', text)):
        Image.new("RGB", (480, 300), "#345").save(root / f"art/{name}.png")
    (root / "manuscript/02_marks.md").write_text(text)
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **design}))
    return root


def sections(block, title="## Above {n} {{#above-{n}}}"):
    """Sections that each start a page, with more and more lines above a title and block."""
    parts = []
    for n in FILLS:
        key = "marks" if n == FILLS[0] else f"part-{n}"
        lines = "\n\n".join([LINE] * n)
        below = block.replace("{n}", str(n))
        above = title.format(n=n)
        parts.append(f"# The wall {{#{key}}}\n\n{lines}\n\n{above}\n\n{below}")
        if "[^" in below:
            parts.append(f"[^mark{n}]: {LINE * 5}")
    return "\n\n".join(parts) + f"\n\n{LINE}\n"


def parted(e):
    """Headings and labels that end a page while the block below them starts the next."""
    return [
        (a.kind, b.kind, e.sources[a.src][-1])
        for _, _, blocks in e.s.chapters
        for a, b in pairwise(blocks)
        if a.kind in ("section", "h2", "h3") or a.text.startswith("**Above")
        if b.kind != "section"
        if e.sources[a.src][-1] != e.sources[b.src][0]
    ]


def moves(e):
    return [v for v in e.events if v["kind"] == "keep_heading"]


@pytest.mark.parametrize("name", BLOCKS)
def test_a_heading_goes_with_the_block_below_it(tmp_path, name):
    e, report = compose_edition(book(tmp_path, sections(BLOCKS[name])))
    assert not report["issues"]
    assert not parted(e)
    assert moves(e)


def test_a_moved_heading_is_set_once_and_references_follow_it(tmp_path):
    links = "\n\n".join(f"[Above](#above-{n})" for n in FILLS)
    e, _ = compose_edition(book(tmp_path, sections(BLOCKS["diagram"]) + f"\n{links}\n"))
    moved = {v["source"]: v["page"] for v in moves(e)}
    assert moved
    heads = {b.src: b for _, _, blocks in e.s.chapters for b in blocks if b.kind == "h2"}
    for src, left in moved.items():
        b = heads[src]
        assert e.sources[src] == [left + 1] and e.anchors[b.key] == left + 1
        old, new = e.pages[left - 1 : left + 1]
        assert b.key in new.anchors and b.key not in old.anchors
        titles = [
            [
                o
                for o in p.box.ops
                if o[0] == "line" and o[6].origin and o[6].origin.flow == "Heading 2"
            ]
            for p in (old, new)
        ]
        assert not titles[0] and len(titles[1]) == 1
        # It starts the page, and the page before ends with the text that was above it.
        assert titles[1][0][2] - e.d.top < 14


def test_a_tall_diagram_leaves_room_for_its_heading(tmp_path):
    text = f"# The wall {{#marks}}\n\n{LINE}\n\n## Map\n\n{diagram(47)}\n\n{LINE}\n"
    e, _ = compose_edition(book(tmp_path, text))
    assert not parted(e)
    (drawn,) = [v for v in e.events if v["kind"] == "diagram"]
    assert drawn["lines"] == 47 and 8.3 < drawn["pt"] < 9.8
    # Taller than a page, it is cut anyway: its first part stays below the heading.
    text = text.replace(diagram(47), diagram(70))
    (tmp_path / "book/manuscript/02_marks.md").write_text(text)
    e, _ = compose_edition(tmp_path / "book")
    assert not parted(e)
    parts = [v for v in e.events if v["kind"] == "diagram"]
    assert sum(v["lines"] for v in parts) == 70 and {v["pt"] for v in parts} == {9.8}


def test_a_statblock_shares_a_new_page_with_its_section_heading(tmp_path):
    text = f"# The Warden {{#marks}}\n\n:::statblock\n{STATS}:::\n\n{LINE}\n"
    e, _ = compose_edition(book(tmp_path, text))
    assert not parted(e)
    assert e.anchors["marks"] == e.anchors["marks-stats"]


def test_a_moved_picture_does_not_part_a_heading_from_its_text(tmp_path):
    lines = "\n\n".join([LINE] * 12)
    plate = ':::art {slot="wall" layout="plate"}\nThe wall.\n:::'
    text = f"# The wall {{#marks}}\n\n{lines}\n\n{plate}\n\n## After\n\n{LINE * 4}\n\n"
    e, _ = compose_edition(book(tmp_path, text + "\n\n".join([LINE * 3] * 12), float_art=True))
    assert e.floated
    assert not parted(e)


def test_a_rebuild_from_the_cache_moves_the_same_headings(tmp_path):
    # A picture is outside the section that ends with its heading.
    text = sections(BLOCKS["inset picture"]) + f"\n# After {{#after}}\n\n{LINE * 9}\n"
    root = book(tmp_path, text)
    session = Session()
    first = session.compose(root)
    again = session.compose(root)
    assert session.metrics["reused"]
    assert first == again == compose_edition(root)[1]
    assert not parted(compose_edition(root)[0])


@pytest.mark.parametrize("name", LABELLED)
def test_a_bold_label_goes_with_the_block_below_it(tmp_path, name):
    e, report = compose_edition(book(tmp_path, sections(LABELLED[name], LABEL)))
    assert not report["issues"]
    assert not parted(e)


def rows(e, src):
    return [(r["page"], r["baseline"]) for r in e.typography if r["source"] == src]


@pytest.mark.parametrize("design", [{}, {"baseline_step": 14, "baseline_tolerance": 1.25}])
def test_a_moved_label_is_set_once_and_its_records_follow_it(tmp_path, design):
    e, _ = compose_edition(book(tmp_path, sections(LINE * 6, LABEL), **design))
    moved = moves(e)
    assert moved and not parted(e)
    for v in moved:
        src, new = v["source"], v["page"] + 1
        assert e.sources[src] == [new]
        ((page, baseline),) = rows(e, src)
        assert page == new and baseline - e.d.top < 14
        text = next(b.text for _, _, x in e.s.chapters for b in x if b.src == src)
        for page, count in ((new - 1, 0), (new, 1)):
            lines = [o for o in e.pages[page - 1].box.ops if o[0] == "line" and o[6].origin]
            drawn = [o for o in lines if getattr(o[6].origin, "text", None) == text]
            assert len(drawn) == count
        # Nothing of it is left behind, on the page or in the records of the baseline grid.
        assert all(fit["page"] == new for fit in e.grid_fits if fit["source"] == src)
        assert max(r["baseline"] for r in e.typography if r["page"] == v["page"]) < e.limit
    order = [r["source"] for r in e.typography]
    assert order == sorted(order, key=lambda s: (s.split(":")[0], int(s.split(":")[1])))


def test_a_heading_and_the_label_below_it_move_together(tmp_path):
    title = "## Map {n}\n\n" + LABEL
    e, _ = compose_edition(book(tmp_path, sections(diagram(18), title)))
    assert not parted(e)
    assert {v["headings"] for v in moves(e)} >= {2}


def test_a_long_run_of_bold_lines_is_not_moved_whole(tmp_path):
    bold = "\n\n".join([LABEL] * 5)
    e, report = compose_edition(book(tmp_path, sections(LINE * 6, bold)))
    assert not report["issues"]
    assert {v["headings"] for v in moves(e)} <= {1, 2}
    # Text below three or more bold lines leaves them where they are.
    assert parted(e)


def test_a_label_above_a_heading_does_not_go_with_it(tmp_path):
    e, _ = compose_edition(book(tmp_path, sections(f"### Below\n\n{LINE * 6}", LABEL)))
    assert not moves(e)
    assert {(a, b) for a, b, _ in parted(e)} == {("body", "h3")}


def test_a_rebuild_from_the_cache_moves_the_same_labels(tmp_path):
    root = book(
        tmp_path, sections(BLOCKS["inset picture"], LABEL) + f"\n# After {{#after}}\n\n{LINE * 9}\n"
    )
    session = Session()
    first = session.compose(root)
    again = session.compose(root)
    assert session.metrics["reused"]
    assert first == again == compose_edition(root)[1]
    assert not parted(compose_edition(root)[0])


@pytest.mark.parametrize(
    "title",
    [
        "**Above** (if alive):",
        "> **Above:**",
        "The hours above are:",
        "> The hours above are:",
        "### Ring {n}\n\n*Ring, above all rare*",
    ],
)
def test_a_line_that_leads_in_goes_with_the_block_below_it(tmp_path, title):
    e, report = compose_edition(book(tmp_path, sections(diagram(18), title)))
    assert not report["issues"]
    pairs = [(a, b) for _, _, blocks in e.s.chapters for a, b in pairwise(blocks)]
    leads = [(a, b) for a, b in pairs if "bove" in a.text]
    assert len(leads) == len(FILLS)
    assert all(e.sources[a.src][-1] == e.sources[b.src][0] for a, b in leads)


def test_a_diagram_longer_than_a_page_starts_where_there_is_room(tmp_path):
    part = ["╠═══════╣", "║ Bell  ║", "║ ───── ║", "║ _____ ║", "║       ║"]
    drawing = "\n".join(["╔═══════╗", *part[1:], *part * 14, "╚═══════╝"])
    text = f"# The wall {{#marks}}\n\n{LINE * 12}\n\n:::verse {{diagram=1}}\n{drawing}\n:::\n"
    e, _ = compose_edition(book(tmp_path, text))
    first, *rest = [v for v in e.events if v["kind"] == "diagram"]
    assert first["page"] == e.anchors["marks"] and rest
    # Each part ends with an empty row or a whole rule, not below a title in the frame.
    lines, at = drawing.split("\n"), 0
    for v in (first, *rest[:-1]):
        at += v["lines"]
        assert lines[at - 1] in ("║       ║", "╠═══════╣")


def test_list_numbers_line_up_when_an_item_starts_with_a_quotation_mark(tmp_path):
    items = ["Plain words.", "“Quoted words.”", "“Again,” they said."]
    text = "# The wall {#marks}\n\n" + "\n".join(f"{n}. {v}" for n, v in enumerate(items, 1))
    e, _ = compose_edition(book(tmp_path, text + "\n", optical=True))
    page = e.pages[e.anchors["marks"] - 1]
    labels = [op for op in page.box.ops if op[0] == "line" and op[6][0][2] in ("1.", "2.", "3.")]
    assert len(labels) == 3
    ends = {round(op[1] + op[7], 2) for op in labels}
    assert len(ends) == 1
