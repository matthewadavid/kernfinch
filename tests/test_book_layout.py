"""Pages that need care: first letters, front pages, pictures beside text, IDs on every kind of
block, automatic styles, handouts, and settings that a style or a brief replaces."""

import json
import re
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft
from kernfinch.edition.fit import fit
from kernfinch.edition.incremental import Session
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.tablekit import impose
from kernfinch.edition.templates import plan
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
WORDS = "the harbour lamp was lit at the turn of the tide and the keeper wrote it down".split()


def prose(n):
    return " ".join(WORDS[i % len(WORDS)] for i in range(n)).capitalize() + "."


def book(tmp_path, chapters, art=(), design=None, meta=None, name="book"):
    """A small book. chapters is a text or {name: text}; art gives {slot: size}."""
    root = tmp_path / name
    (root / "manuscript").mkdir(parents=True)
    (root / "art").mkdir()
    chapters = chapters if isinstance(chapters, dict) else {"one": chapters}
    for key, text in chapters.items():
        (root / f"manuscript/{key}.md").write_text(text, encoding="utf-8")
    info = dict(title="Tides", author="K", parts=[], chapters={k: {} for k in chapters})
    (root / "manuscript/book.json").write_text(json.dumps({**info, **(meta or {})}))
    (root / "system.json").write_text(json.dumps({"version": "1.1", **(design or {})}))
    for slot, size in dict(art).items():
        Image.new("RGB", size, "#a08c78").save(root / f"art/{slot}.png")
    return root


def lines(page):
    """The text of each line drawn on a page, with its place: (x, y, text)."""
    return [
        (op[1], op[2], " ".join(w for *_, w in op[6])) for op in page.box.ops if op[0] == "line"
    ]


def written(pages):
    return " ".join(text for page in pages for *_, text in lines(page))


def refused(root, code=None, **design):
    with pytest.raises(LayoutError) as caught:
        compose_edition(root, design or None)
    if code:
        assert caught.value.detail["code"] == code
    return json.dumps(caught.value.detail, default=str)


# First letters and front pages ---------------------------------------------------------------


@pytest.mark.parametrize("start", ["[The keeper](#two)", "The keeper sailed."])
def test_a_large_first_letter_comes_from_the_text_as_read(tmp_path, start):
    text = {
        "a": f'# One {{#one family="literary"}}\n\n{start} {prose(60)}\n',
        "b": f'# Two {{#two family="literary"}}\n\n{prose(60)}\n',
    }
    page = compose_edition(book(tmp_path, text))[0].pages[0]
    letters = [op for op in page.box.ops if op[0] == "line" and op[3] > 30]
    assert ["".join(w for *_, w in op[6]) for op in letters] == ["T"]
    assert "[" not in written([page]) and "he keeper" in written([page])


def test_a_narrow_first_letter_fits_with_wide_lines(tmp_path):
    root = book(tmp_path, f'# One {{#one family="literary"}}\n\nz{prose(90)}\n')
    assert compose_edition(root, dict(literary_leading=17))[1]["issues"] == []


def test_verse_on_a_dedication_page_keeps_its_lines(tmp_path):
    text = {
        "a": '# For {#ded family="dedication"}\n\n:::verse\nThe wind has no word\n'
        "It enters as if returning\n:::\n",
        "b": "# One {#one}\n\nText.\n",
    }
    page = compose_edition(book(tmp_path, text))[0].pages[0]
    rows = {text: y for _, y, text in lines(page)}
    assert rows["The wind has no word"] < rows["It enters as if returning"]


def test_captions_and_bookmarks_show_no_marks(tmp_path):
    text = (
        '# The *Grey Heron* {#one}\n\n:::art {slot="quay" layout="half"}\n'
        f"**The *Heron* at low tide.** Two boats.\n:::\n\n{prose(20)}\n"
    )
    out = tmp_path / "out"
    assert produce(book(tmp_path, text, {"quay": (900, 600)}), out)["ok"]
    pdf = PdfReader(out / "interior.pdf")
    assert "*" not in pdf.pages[0].extract_text()
    assert [item.title for item in pdf.outline] == ["The Grey Heron"]


def test_titles_taken_from_captions_show_no_marks(tmp_path):
    chart = (
        '# One {#one}\n\n:::art {slot="chart" layout="mapspread" kicker="Chart" cartouche="78 18 34"}\n'
        "**Hollin *Old* Bay.** From the sea wall to the bar.\n- The bar | 70 62 | one\n:::\n\n"
        f'{prose(30)}\n\n# Illustrations {{#plates family="back"}}\n\n:::illustrations\n:::\n'
    )
    e, _ = compose_edition(book(tmp_path, chart, {"chart": (1800, 1200)}))
    assert written(e.pages).count("Hollin Old Bay") == 2
    assert "*" not in written(e.pages)


# Pictures ----------------------------------------------------------------------------------------


def test_a_portrait_in_a_story_keeps_the_text_in_its_column(tmp_path):
    text = (
        f'# One {{#one family="literary"}}\n\n{prose(80)}\n\n'
        f':::art {{slot="face" layout="portrait"}}\n:::\n\n{prose(300)}\n\n{prose(200)}\n'
    )
    e, r = compose_edition(book(tmp_path, text, {"face": (900, 1300)}))
    assert r["issues"] == [] and written(e.pages).split().count("harbour") > 30


def test_a_picture_at_the_end_of_a_chapter_clears_the_page_number(tmp_path):
    for n in range(6, 30, 3):
        root = book(
            tmp_path,
            {"one": "# One {#one}\n\n" + f"{prose(30)}\n\n" * n},
            {"end": (900, 1000)},
            meta={"chapters": {"one": {"tailpiece": "end"}}},
            name=f"b{n}",
        )
        e = compose_edition(root)[0]
        for page in e.pages:
            for op in page.box.ops:
                if op[0] == "art":
                    assert op[2] + op[5] <= e.H - e.d.bottom + 0.01, n


def test_chapters_whose_names_start_alike_can_each_end_with_a_picture(tmp_path):
    names = ["chapter_1", "chapter_2"]
    root = book(
        tmp_path,
        {k: f"# Part {k[-1]} {{#p{k[-1]}}}\n\n{prose(90)}\n" for k in names},
        {"end": (900, 1000)},
        meta={"chapters": {k: {"tailpiece": "end"} for k in names}},
    )
    e, r = compose_edition(root)
    assert r["issues"] == [] and len([k for k in e.anchors if k.startswith("tail")]) == 2


def test_a_section_with_a_picture_in_its_text_keeps_two_columns(tmp_path):
    """The picture takes the full width. The text below it used to do so too."""
    body = f"{prose(130)}\n\n{prose(80)}\n\n"
    inset = ':::art {slot="quay" layout="inset"}\nQuay.\n:::\n\n'
    text = {"a": f"# One {{#one}}\n\n{body}{inset}{body}", "b": f"# Two {{#two}}\n\n{body}"}
    root = book(tmp_path, text, {"quay": (900, 600)})
    e, r = compose_edition(root, plan("expedition").patch())
    assert r["issues"] == []
    widths = {}
    for page in e.pages:
        widths.setdefault(page.section, []).extend(
            op[7] for op in page.box.ops if op[0] == "line" and len(op[6]) > 5
        )
    for key in ("one", "two"):
        assert min(widths[key]) > 0 and max(widths[key]) < e.w * 0.55
    assert sum(len(page.paired) for page in e.pages if page.section == "one") == 2


# IDs ---------------------------------------------------------------------------------------------

BLOCKS = {
    "verse": ":::verse {#here}\nOne line\n\nAnother\n:::",
    "tabs": ':::tabs {stops="right 100%" #here}\nOil\t2\nGlass\t3\n:::',
    "diagram": ":::verse {diagram=1 #here}\n| a |\n| b |\n:::",
    "read-aloud": ":::read-aloud {#here}\nThe tide goes out.\n:::",
    "note": ":::dm {#here}\nThe door is locked.\n:::",
    "statblock": ":::statblock {page=flow #here}\nname: The Warden\ntype: Small beast\n"
    "Hit Points: 9\nabilities: 10 (+0) 14 (+2) 12 (+1) 6 (−2) 12 (+1) 16 (+3)\n:::",
    "beside a picture": ':::art {slot="quay" layout="inset"}\n:::\n\nThe lamp was lit. {#here}',
}


@pytest.mark.parametrize("kind", BLOCKS)
def test_a_reference_finds_every_kind_of_block(tmp_path, kind):
    text = f"# One {{#one}}\n\nSee page {{{{page:here}}}}.\n\n{BLOCKS[kind]}\n\n{prose(200)}\n"
    e, r = compose_edition(book(tmp_path, text, {"quay": (900, 600)}))
    assert r["issues"] == [] and e.anchors["here"] == 1
    assert "See page 1" in written(e.pages)


# Automatic styles --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "block",
    [
        ':::art {slot="quay" layout="inset"}\n:::\n\nThe Warden waits by the wall at noon.',
        ":::guide\nThe Warden waits by the wall.\n:::",
        ":::aside\nThe Warden waits by the wall.\n:::",
    ],
    ids=["beside a picture", "guide", "aside"],
)
def test_automatic_styles_reach_all_text(tmp_path, block):
    root = book(tmp_path, f"# One {{#one}}\n\n{block}\n\n{prose(60)}\n", {"quay": (900, 600)})
    e, _ = compose_edition(root, dict(auto_styles=[dict(words=["Warden"], bold=True)]))
    faces = {
        face
        for page in e.pages
        for op in page.box.ops
        if op[0] == "line"
        for _, face, word in op[6]
        if "Warden" in word
    }
    assert faces and all("b" in face for face in faces)


def test_an_automatic_style_can_match_a_page_number(tmp_path):
    root = book(tmp_path, "# One {#one}\n\nThe bell rings (see page {{page:one}}).\n")
    out = tmp_path / "out"
    assert produce(root, out, design=dict(auto_styles=[dict(pattern=r"page \d+", bold=True)]))["ok"]
    page = PdfReader(out / "interior.pdf").pages[0]
    assert "(see page 1)" in page.extract_text()
    assert [a.get_object()["/Subtype"] for a in page.get("/Annots", [])] == ["/Link"]


# Text that has no place --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, words",
    [
        ("Before the title.\n\n# One {#one}\n\nText.\n", "heading"),
        ("# One[^a] {#one}\n\nText.\n\n[^a]: Note.\n", "footnote"),
        ("# One {#one}\n\n:::logo\nLost text.\n:::\n", "Move text outside"),
        ("# One {#one}\n\n:::toc\nLost text.\n:::\n", "Move text outside"),
    ],
)
def test_text_that_a_page_would_lose_is_refused(tmp_path, text, words):
    assert words in refused(book(tmp_path, text))


HANDOUT = '# Letter {{#h family="handout" bg="bg"{inset}}}\n\nDear friend.\n\n{more}\n'


@pytest.mark.parametrize(
    "inset, more",
    [
        ("", "More."),
        (' inset="1 1 1 1"', "Table: Tides\n| Day | High |\n| --- | --- |\n| Mon | 4 |"),
        (' inset="1 1"', "More."),
    ],
    ids=["no inset", "a table", "two numbers"],
)
def test_a_handout_says_what_it_cannot_hold(tmp_path, inset, more):
    text = HANDOUT.format(inset=inset, more=more)
    detail = refused(book(tmp_path, text, {"bg": (900, 1300)}))
    assert "handout" in detail.lower() or "inset" in detail


def test_a_handout_keeps_the_numbers_of_a_list(tmp_path):
    text = HANDOUT.format(inset=' inset="1 1 1 1"', more="3. Bring rope\n4. Bring a lamp")
    e, _ = compose_edition(book(tmp_path, text, {"bg": (900, 1300)}))
    assert "3. Bring rope" in written(e.pages) and "4. Bring a lamp" in written(e.pages)


# Settings ----------------------------------------------------------------------------------------


def test_page_numbers_follow_the_measure_of_their_chapter(tmp_path):
    text = {k: f"# {k} {{#{k}}}\n\n" + f"{prose(70)}\n\n" * 9 for k in ("one", "two")}
    edits = dict(hierarchy=dict(publisher="soundings", chapters=dict(two=dict(measure=15))))
    e, _ = compose_edition(book(tmp_path, text), edits)
    checked = 0
    for page in e.pages:
        rows = [op for op in page.box.ops if op[0] == "line"]
        body = [op for op in rows if 70 < op[2] < 640]
        for op in rows:
            if op[2] > 640 and "".join(w for *_, w in op[6]) == str(page.number) and body:
                assert op[1] >= min(o[1] for o in body) - 1
                assert op[1] + op[-1] <= max(o[1] + o[-1] for o in body) + 1
                checked += 1
    assert checked >= 2


def test_page_numbers_take_the_colour_of_the_design(tmp_path):
    root = book(tmp_path, "# One {#one}\n\n" + f"{prose(70)}\n\n" * 12)
    e, _ = compose_edition(root, dict(gilt="#123456"))
    page = e.pages[1]
    colours = [op[5] for op in page.box.ops if op[0] == "line" and op[2] > e.H - e.d.bottom]
    assert colours and all(str(c).lower() == "#123456" for c in colours)


def test_the_style_report_names_settings_that_the_style_replaced(tmp_path):
    root = book(tmp_path, f"# One {{#one}}\n\n{prose(60)}\n", design=dict(style="winter", title=28))
    check = compose_edition(root)[1]["style_check"]
    assert "title" in check["replaced"]


def test_a_fit_can_change_a_setting_that_has_no_value_yet(tmp_path):
    root = book(tmp_path, f"# One {{#one}}\n\n{prose(60)}\n")
    settings = {"spread_overscan_mm": [2.0, 4.0]}
    assert fit(root, {"pages": 1}, settings)


@pytest.mark.parametrize(
    "brief, found",
    [
        ("inner margin 0.9 in", dict(inner=64.8)),
        ("inner margin 22,5 mm", dict(inner=63.78)),
        ("top and bottom 25 mm", dict(top=70.87, bottom=70.87)),
        ("the top 10 monsters", {}),
    ],
)
def test_a_brief_gives_sizes_as_people_write_them(brief, found):
    root = ROOT / "examples/edition"
    base = draft(root, "An adventure", catalog()["lamplight"]).builder.grid
    grid = draft(root, f"An adventure, {brief}", catalog()["lamplight"]).builder.grid
    for side in ("inner", "top", "bottom"):
        want = found.get(side, getattr(base, side))
        assert getattr(grid, side) == pytest.approx(want, abs=0.05), side


def test_a_deck_of_cards_fits_the_sheet_without_settings(tmp_path):
    kit = dict(format="kernfinch.table-kit/1", deck=dict(cards=[dict(id="a", front="A card")]))
    assert impose(kit, tmp_path, tmp_path / "out")["cards"]
    kit["deck"]["columns"] = 3
    with pytest.raises(LayoutError) as caught:
        impose(kit, tmp_path, tmp_path / "wide")
    assert "2" in str(caught.value.detail)


def test_a_session_gives_the_pages_of_a_full_build(tmp_path):
    text = {k: f"# {k} {{#{k}}}\n\n" + f"{prose(70)}\n\n" * 6 for k in ("one", "two", "three")}
    root = book(tmp_path, text)
    session = Session()
    session.compose(root)
    path = root / "manuscript/two.md"
    path.write_text(path.read_text().replace("harbour", "quay", 1))
    assert session.compose(root)["typography"] == compose_edition(root)[1]["typography"]


# Small faults around tables, labels and boxes ----------------------------------------------------


def test_a_portrait_can_follow_another_picture(tmp_path):
    text = (
        f'# One {{#one}}\n\n{prose(60)}\n\n:::art {{slot="quay" layout="inset"}}\nQuay.\n:::\n\n'
        f'{prose(120)}\n\n:::art {{slot="face" layout="cameo"}}\n:::\n\n{prose(120)}\n'
    )
    e, r = compose_edition(book(tmp_path, text, {"quay": (900, 600), "face": (600, 600)}))
    assert r["issues"] == []
    drawn = [op[3] for page in e.pages for op in page.box.ops if op[0] == "art"]
    assert sorted(drawn) == ["face", "quay"]


@pytest.mark.parametrize("columns", [2, 8, 10])
def test_a_table_of_prices_fits_its_page(tmp_path, columns):
    head = " | ".join(["Item", *("Price in crowns" for _ in range(columns - 1))])
    row = " | ".join(["A coil of tarred rope", *("1,204.75" for _ in range(columns - 1))])
    text = (
        f"# One {{#one}}\n\nTable: Prices\n| {head} |\n|{'---|' * columns}\n| {row} |\n| {row} |\n"
    )
    e, r = compose_edition(book(tmp_path, text, design={"table_mode": "flow"}))
    assert r["issues"] == []
    if columns < 10:
        assert written(e.pages).count("1,204.75") == 2 * (columns - 1)
    else:  # Too narrow for the price: it goes on below, and a hyphen would change it.
        assert not any(re.search(r"\d-$", text) for *_, text in lines(e.pages[0]))


def test_a_line_in_italics_below_a_heading_goes_with_the_text(tmp_path):
    """Also when a paragraph is sent to the next page to even out two facing pages."""
    line = "The keeper counts the boats that pass the wall. "
    text = "\n\n".join(
        f"# The wall {{#part-{n}}}\n\n"
        + "\n\n".join([line] * n)
        + f"\n\n## Above it\n\n> *Ring, above all rare*\n\n{line * 6}"
        for n in range(16, 34)
    )
    root = book(tmp_path, text, design={"finish_pages": True})
    e, _ = compose_edition(root)
    for page in e.pages:
        body = [text for _, y, text in lines(page) if y < e.limit]
        assert body[-1] != "Ring, above all rare"
