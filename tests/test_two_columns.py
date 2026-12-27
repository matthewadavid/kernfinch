"""Books set in two columns: columns that end together, lines and headings that are not left
alone, blocks across the page between columns, the last page on a baseline grid, and the time
a paragraph takes."""

import json
import random
import shutil
from pathlib import Path

import pytest
from PIL import Image

from kernfinch.edition import paragraph
from kernfinch.edition.idml import export_book
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.templates import plan
from kernfinch.idml import check_package

ROOT = Path(__file__).resolve().parents[1]
WORDS = """harbour lantern tide gull slipway rope keeper bell causeway mooring shingle quay
lamp boat a the and of to by it was over under when low high salt iron grey slow late""".split()


def prose(r, count):
    words = [r.choice(WORDS) for _ in range(count)]
    return " ".join(words).capitalize() + "."


def book(tmp_path, seed, **design):
    """The example book with one chapter of paragraphs, lists, quotations and headings."""
    r = random.Random(seed)
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    rows, kind = ["# The wall {#marks}"], ""
    for _ in range(r.randint(8, 20)):
        kinds = ["body", "list", "quote"] + ([] if kind == "heading" else ["heading"])
        kind = r.choices(kinds, [8, 2, 1, 3][: len(kinds)])[0]
        mark = {"list": "- ", "quote": "> ", "heading": r.choice(["## ", "### "])}.get(kind, "")
        text = prose(r, r.randint(2, 5) if kind == "heading" else r.randint(15, 90))
        rows.append(mark + (text[:-1] if kind == "heading" else text))
    rows.append(prose(r, 40))
    (root / "manuscript/02_marks.md").write_text("\n\n".join(rows) + "\n")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **design}))
    return root


def columns(e):
    """Each page in two columns with the text lines of its left and right columns, in order."""
    for p in e.pages:
        if hasattr(p, "columns"):
            left, width, top = p.columns
            lines = [
                o for o in p.box.ops if o[0] == "line" and top <= o[2] <= e.limit and o[6].origin
            ]
            middle = left + width / 2
            yield (
                p,
                sorted((o for o in lines if o[1] < middle - 1), key=lambda o: o[2]),
                sorted((o for o in lines if o[1] >= middle - 1), key=lambda o: o[2]),
            )


def heads(line):
    return (line[6].origin.flow or "").startswith("Heading")


@pytest.mark.parametrize("seed", [5, 7, 10, 16, 33, 39, 44])
def test_facing_pages_are_not_evened_by_cutting_a_column_short(tmp_path, seed):
    e, report = compose_edition(book(tmp_path, seed), plan("expedition").patch())
    assert not report["issues"]
    pages = list(columns(e))
    assert len(pages) > 1
    runs = [(p, run) for p, *both in pages for run in both]
    assert not any(run and heads(run[-1]) for _, run in runs)
    # Only a heading that needs the room for its first lines may leave a gap before the end.
    last = pages[-1][0]
    for (p, run), (_, following) in zip(runs, runs[1:]):
        if p is not last:
            assert e.limit - run[-1][2] < 45 or heads(following[0])


@pytest.mark.parametrize("seed", [2, 5, 9, 10, 16, 20])
@pytest.mark.parametrize("step, tolerance", [(14, 0.6), (13.7, 1.25)])
def test_the_last_page_is_evened_on_a_baseline_grid(tmp_path, seed, step, tolerance):
    root = book(tmp_path, seed, baseline_step=step, baseline_tolerance=tolerance)
    e, report = compose_edition(root, plan("expedition").patch())
    assert not report["issues"]
    page, left, right = list(columns(e))[-1]
    assert abs(left[-1][2] - right[-1][2]) < 50
    # The report gives each line's place on the page, wherever the line was moved to.
    places = {round(o[2], 2) for o in left + right}
    rows = [r for r in e.typography if r["page"] == page.number]
    assert all(any(abs(r["baseline"] - y) < 0.02 for y in places) for r in rows)
    # Every paragraph within reach of the grid is on it, and none is set over another.
    scale = e.used_scale["marks"]
    for run in (left, right):
        for above, line in zip([None, *run], run):
            origin = line[6].origin
            if above:
                assert line[2] - above[2] > 0.95 * min(origin.lead, above[6].origin.lead)
            if not heads(line) and (not above or above[6].origin is not origin):
                first = e.d.top + origin.lead / 2 + 0.291 * e.d.body * scale
                short = (first - line[2]) % step
                assert short < 0.02 or short > tolerance - 0.02


def test_text_keeps_its_order_when_the_last_page_is_evened(tmp_path):
    root = book(tmp_path, 10, baseline_step=14)
    e, _ = compose_edition(root, plan("expedition").patch())
    drawn = [
        "".join(w for _, _, w in o[6]) for _, left, right in columns(e) for o in (*left, *right)
    ]
    source = (root / "manuscript/02_marks.md").read_text().split("\n\n", 1)[1]
    plain = "".join(c for c in source.lower() if c.isalpha())
    assert "".join(c for c in "".join(drawn).lower() if c.isalpha()) == plain


# Lines and headings left alone ----------------------------------------------------------------


def short_book(tmp_path, seed, **design):
    """Short paragraphs, numbered items and headings that often follow one another."""
    r = random.Random(seed)
    root = book(tmp_path, seed, **design)
    rows, kind = ["# The wall {#marks}"], ""
    for _ in range(r.randint(15, 45)):
        kinds = ["body", "number", "quote", "heading"] + (["scene"] if kind == "body" else [])
        kind = r.choices(kinds, [8, 2, 1, 4, 1][: len(kinds)])[0]
        mark = {"number": "1. ", "quote": "> ", "heading": r.choice(["## ", "### "])}.get(kind, "")
        text = prose(r, r.randint(2, 5) if kind == "heading" else r.choice([16, 20, 24, 28, 60]))
        rows.append(
            ":::scene\n:::" if kind == "scene" else mark + text.rstrip("." * (kind == "heading"))
        )
    rows.append(prose(r, 24))
    (root / "manuscript/02_marks.md").write_text("\n\n".join(rows) + "\n")
    return root


def pieces(e):
    """How many lines of each divided paragraph are in each column it runs through."""
    found = {}
    for p, *runs in columns(e):
        for side, run in enumerate(runs):
            for line in run:
                origin = line[6].origin
                if origin != "label" and not heads(line):
                    places = found.setdefault(id(origin), {})
                    places.setdefault((p.number, side), set()).add(round(line[2], 1))
    return [[len(lines) for lines in v.values()] for v in found.values() if len(v) > 1]


def text_lines(run):
    return [line for line in run if line[6].origin != "label"]


ALONE = (6, 103)
STACKED = (19, 48, 83, 179)


@pytest.mark.parametrize("seed", ALONE)
@pytest.mark.parametrize("design", [{}, {"repair": False}, {"baseline_step": 14}])
def test_no_line_is_left_alone_in_a_column(tmp_path, seed, design):
    e, report = compose_edition(short_book(tmp_path, seed, **design), plan("rules").patch())
    assert not report["issues"]
    assert all(min(lines) > 1 for lines in pieces(e))


def test_bold_labels_go_with_the_text_below(tmp_path):
    left = 0
    for seed in range(12):
        folder = tmp_path / str(seed)
        root = short_book(folder, seed)
        path = root / "manuscript/02_marks.md"
        r = random.Random(seed)
        parts = [
            f"**{prose(r, 2)[:-1]}:**\n\n{part}" if part[0].islower() or part[0].isupper() else part
            for part in path.read_text().split("\n\n")
        ]
        path.write_text("\n\n".join(parts))
        e, report = compose_edition(root, plan("rules").patch())
        assert not report["issues"]
        for _, *runs in columns(e):
            left += sum(text_lines(run)[-1][6].origin.text.startswith("**") for run in runs if run)
    assert not left


@pytest.mark.parametrize("seed", STACKED)
def test_headings_and_ornaments_go_with_the_text_below(tmp_path, seed):
    e, report = compose_edition(short_book(tmp_path, seed), plan("rules").patch())
    assert not report["issues"]
    for p, *runs in columns(e):
        left, width, _ = p.columns
        for side, run in enumerate(runs):
            if not run:
                continue
            assert not heads(text_lines(run)[-1])
            ornaments = [
                o[2]
                for o in p.box.ops
                if o[0] == "dot" and (o[1] >= left + width / 2) == bool(side) and o[2] < e.limit
            ]
            assert all(y < run[-1][2] for y in ornaments)


@pytest.mark.parametrize("seed", (155, 170))
def test_a_paragraph_one_line_short_is_fitted_or_moves_whole(tmp_path, seed):
    """The first column has room for two of its three lines."""

    def moved(e):
        return [v["source"] for v in e.events if v["kind"] == "paragraph_moved"]

    def lines(e, source):
        return [(r["page"], r["baseline"]) for r in e.typography if r["source"] == source]

    # These chapters were chosen for the measures of the layout's first version.
    root = short_book(tmp_path, seed, repair=False)
    e, _ = compose_edition(root, plan("rules@1").patch())
    (source,) = moved(e)
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, "repair": True}))
    # The repair step sets the lines of that page a little closer, to make room for it.
    fitted, report = compose_edition(root, plan("rules@1").patch())
    assert not moved(fitted)
    trial = next(t for t in report["repairs"]["trials"] if t["accepted"])
    assert (trial["source"], trial["reason"]) == (source, "A short paragraph fits its column")
    assert len(fitted.pages) == len(e.pages)
    for book in (e, fitted):
        (page, top), _, (last, bottom) = lines(book, source)
        assert page == last and 0 < bottom - top < 40


# Tables, boxes and pictures --------------------------------------------------------------------


WIDE = "low water"  # Seven columns of these words are too wide for a column of the page.


def chapter(tmp_path, *rows, pictures=(), **design):
    """The example book with these blocks in one chapter."""
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (root / "art").mkdir(exist_ok=True)
    for name in pictures:
        Image.new("RGB", (1500, 800), (90, 120, 130)).save(root / f"art/{name}.png")
    text = "\n\n".join(["# The wall {#marks}", *rows])
    (root / "manuscript/02_marks.md").write_text(text + "\n")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **design}))
    return root


def table(columns, rows, word="tide"):
    line = "| " + " | ".join([word] * columns) + " |"
    return "\n".join([line, "|" + "---|" * columns, *[line] * rows])


def picture(name, layout="inset"):
    return f'::: art {{slot="{name}" layout="{layout}"}}\n**The quay.** At low water.\n:::'


def parts(e):
    return [part for p in e.pages if p.section == "marks" for part in p.paired]


@pytest.mark.parametrize(
    "block",
    [
        table(7, 5, WIDE),
        table(2, 24),
        '::: bargain {title="The price"}\n**Once.** The bell rings.\n:::',
        picture("quay"),
        picture("quay", "half"),
        "::: read-aloud\n" + "The lamp is lit and the water has drawn off. " * 30 + "\n:::",
        """::: statblock {flow="here"}
name: The Choir
type: Large undead
Armour Class: 12
Hit Points: 52 (8d10 + 8)
Speed: 20 ft.
abilities: 10 (+0) 14 (+2) 12 (+1) 6 (-2) 12 (+1) 16 (+3)
*Antiphon.* The choir sings.
:::""",
    ],
    ids=["wide table", "long table", "bargain", "inset", "half", "long box", "stat block"],
)
def test_text_keeps_its_columns_around_a_block_across_the_page(tmp_path, block):
    r = random.Random(4)
    above, below = [prose(r, 90) for _ in range(2)], [prose(r, 90) for _ in range(2)]
    root = chapter(tmp_path, *above, block, *below, pictures=["quay"])
    e, report = compose_edition(root, plan("expedition").patch())
    assert not report["issues"]
    first, *_, last = parts(e)
    assert first is not last
    pages = [p.number for p in e.pages if p.section == "marks" and p.paired]
    assert set(pages) <= set(report["template"]["two_column_pages"])
    assert "marks" not in report["template"]["wide_sections"]
    # Nothing drawn across the page is level with the columns.
    for p in e.pages:
        for part in p.paired:
            for op in p.box.ops:
                if op[0] == "line" and part.top < op[2] < part.bottom and op[1] < part.middle:
                    assert op[1] + op[7] < part.middle + 1
                if op[0] == "art" and op[1] >= 0:
                    assert op[2] + op[5] <= part.top + 1 or op[2] >= part.bottom - 1


def test_short_boxes_and_narrow_tables_go_in_a_column(tmp_path):
    r = random.Random(2)
    rows = [prose(r, 60), "::: read-aloud\n" + prose(r, 30) + "\n:::", prose(r, 50)]
    rows += [table(3, 6), prose(r, 60), "::: dm\n" + prose(r, 30) + "\n:::", prose(r, 40)]
    e, report = compose_edition(chapter(tmp_path, *rows), plan("expedition").patch())
    assert not report["issues"]
    (part,) = parts(e)
    ((region,),) = [t["regions"] for src, t in e.tables.items() if src.startswith("02_marks")]
    assert region["w"] < 0.5 * e.w and part.top <= region["y"] < part.bottom
    # The place in the report is the place on the page.
    page = e.pages[region["page"] - 1]
    cells = [o for o in page.box.ops if o[0] == "line" and "".join(w for *_, w in o[6]) == "tide"]
    assert len(cells) == 18
    for _, x, y, *_ in cells:
        assert region["x"] <= x <= region["x"] + region["w"]
        assert region["y"] <= y <= region["y"] + region["h"]


@pytest.mark.parametrize("lead", ["## The tides", "**The tides:**", "The tides are these:"])
def test_the_line_above_a_wide_table_goes_across_with_it(tmp_path, lead):
    r = random.Random(5)
    root = chapter(tmp_path, prose(r, 120), lead, table(7, 5, WIDE), prose(r, 120))
    e, report = compose_edition(root, plan("rules").patch())
    assert not report["issues"]
    above, below = parts(e)
    (region,) = next(t["regions"] for src, t in e.tables.items() if src.startswith("02_marks"))
    page = e.pages[region["page"] - 1]
    words = lead.strip("#* :").lower()
    (y,) = [
        o[2]
        for o in page.box.ops
        if o[0] == "line" and " ".join(w for *_, w in o[6]).lower().strip("#* :") == words
    ]
    assert above.bottom < y < region["y"] < below.top


def test_a_box_with_nothing_beside_it_goes_across(tmp_path):
    """The text fills both columns of a page. The box starts the next one, above a picture."""
    r = random.Random(1)
    box = "::: read-aloud\n" + prose(random.Random(3), 60) + "\n:::"
    text = [prose(r, 40) for _ in range(11)] + [prose(r, 25)]
    root = chapter(tmp_path, *text, box, picture("quay"), prose(r, 90), pictures=["quay"])
    e, report = compose_edition(root, plan("rules@1").patch())
    assert not report["issues"]
    first, second = [p for p in e.pages if p.section == "marks" and p.kind != "blank"]
    (part,) = first.paired
    assert e.limit - part.bottom < 10
    rects = [o for o in second.box.ops if o[0] == "rect" and e.d.top <= o[2] < e.d.top + 1]
    assert rects and all(abs(o[3] - e.w) < 1 for o in rects)
    assert len(second.paired) == 1  # Only the text below the picture.


@pytest.mark.parametrize("rows_above", [4, 8])
def test_a_low_part_is_shared_out_when_the_next_block_needs_a_new_page(tmp_path, rows_above):
    """The label goes with the table, and the text above it is set in both columns."""
    r = random.Random(1)
    start = [picture("quay"), prose(r, 40), table(7, rows_above, WIDE)]
    rows = [*start, prose(r, 60), "**The tides:**", table(2, 12), prose(r, 60)]
    e, report = compose_edition(chapter(tmp_path, *rows, pictures=["quay"]), plan("rules").patch())
    assert not report["issues"]
    first, second = [p for p in e.pages if p.section == "marks" and p.kind != "blank"]
    (part,) = first.paired
    level = [o for o in first.box.ops if o[0] == "line" and part.top < o[2] < part.bottom]
    left = [o for o in level if o[1] < part.middle]
    assert abs(len(level) - 2 * len(left)) <= 1
    drawn = [" ".join(w for *_, w in o[6]) for o in second.box.ops if o[0] == "line"]
    assert "The tides:" in drawn


def test_only_the_part_that_cites_a_footnote_goes_across(tmp_path):
    r = random.Random(6)
    noted = prose(r, 90).replace(" ", "[^one] ", 1)
    rows = [prose(r, 120), "## The bell", noted, "## The lamp", prose(r, 130)]
    root = chapter(tmp_path, *rows, "[^one]: Kept in the hut.", notes="foot")
    e, report = compose_edition(root, plan("rules").patch())
    assert not report["issues"]
    assert len(parts(e)) == 2
    e, _ = compose_edition(chapter(tmp_path / "end", *rows, "[^one]: Kept in the hut.",
                                   notes="end"), plan("rules").patch())  # fmt: skip
    assert len(parts(e)) == 1


@pytest.mark.parametrize("trim", [None, [216, 279]])
def test_mixed_chapters_read_in_order_and_open_in_indesign(tmp_path, trim):
    """Random chapters with every kind of block. Letter-size pages have room to enlarge a
    picture, which moves the columns below it."""
    design = plan("expedition").patch()
    for seed in range(6):
        r = random.Random(seed)
        rows, kind = [], ""
        for n in range(r.randint(10, 24)):
            kinds = "body body body list quote table wide box dm half inset".split()
            if kind not in ("h2", "h3"):
                kinds += ["h2", "h3", "h3"]
            kind = r.choice(kinds)
            rows.append(
                {
                    "body": lambda: prose(r, r.randint(8, 100)),
                    "list": lambda: "\n".join("- " + prose(r, 14) for _ in range(3)),
                    "quote": lambda: "> " + prose(r, 25),
                    "table": lambda: table(r.randint(2, 3), r.randint(2, 9)),
                    "wide": lambda: "They are these:\n\n" + table(7, r.randint(2, 9), WIDE),
                    "box": lambda: "::: read-aloud\n" + prose(r, r.randint(15, 80)) + "\n:::",
                    "dm": lambda: "::: dm\n" + prose(r, r.randint(15, 80)) + "\n:::",
                    "h2": lambda: "## " + prose(r, 3)[:-1],
                    "h3": lambda: "### " + prose(r, 3)[:-1],
                    "half": lambda n=n: picture(f"p{n}", "half"),
                    "inset": lambda n=n: picture(f"p{n}"),
                }[kind]()
            )
        rows.append(prose(r, 60))
        folder = tmp_path / str(seed)
        size = {"trim_mm": trim} if trim else {}
        root = chapter(folder, *rows, pictures=[f"p{n}" for n in range(24)], **size)
        e, report = compose_edition(root, design)
        assert not report["issues"]
        for p in e.pages:
            place = []
            for op in p.box.ops:
                if op[0] == "line" and op[6].origin and getattr(op[6].origin, "flow", None):
                    n = sum(part.bottom < op[2] for part in p.paired)
                    part = p.paired[n] if n < len(p.paired) else None
                    inside = part and part.top < op[2]
                    place.append((2 * n + bool(inside), inside and op[1] > part.middle, op[2]))
            assert place == sorted(place)
        for p, *runs in columns(e):
            assert not any(run and heads(text_lines(run)[-1]) for run in runs if text_lines(run))
        check_package(export_book(root, design)[0])


# Speed ---------------------------------------------------------------------------------------


def test_sizes_that_cannot_help_are_skipped_without_changing_the_page(tmp_path, monkeypatch):
    r = random.Random(3)
    root = book(tmp_path, 3)
    text = "\n\n".join(prose(r, 260) for _ in range(4))
    (root / "manuscript/02_marks.md").write_text(f"# The wall {{#marks}}\n\n{text}\n")
    count = [0]
    search = paragraph.search

    def counted(*args, **allowances):
        count[0] += 1
        return search(*args, **allowances)

    monkeypatch.setattr(paragraph, "search", counted)
    e, report = compose_edition(root, plan("expedition").patch())
    quick, count[0] = count[0], 0
    # The same book with every size searched in full, as it was before.
    monkeypatch.setattr(paragraph, "attainable", lambda *args: True)
    full, expected = compose_edition(root, plan("expedition").patch())
    assert quick < count[0] / 2
    assert report["revision"] == expected["revision"]
    assert [p.box.ops for p in e.pages] == [p.box.ops for p in full.pages]


def test_no_clean_setting_is_ruled_out(tmp_path):
    """attainable may say yes in vain, but never no to a setting that compose finds."""
    e, _ = compose_edition(book(tmp_path, 3), plan("expedition").patch())
    r = random.Random(8)
    clean = skipped = 0
    for _ in range(60):
        text, width = prose(r, r.randint(12, 60)), r.uniform(120, 240)
        args = (text, round(width, 4), 10.5, "r", 0, 0, 0)
        lines, reason = e.t.paragraph(*args, False)
        flags = paragraph.quality(paragraph.describe(e.t, lines, width, 10.5, "", reason))[0]
        possible = paragraph.attainable(e.t, args, len(lines))
        if reason == "optimized" and not flags:
            assert possible
            clean += 1
        skipped += not possible
    assert clean > 10 and skipped > 5
