"""Fixed pages: words divided with their punctuation, columns wide enough for what they hold,
pictures as they were drawn, and headings that stay with their text."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from kernfinch import assets
from kernfinch.book import Book, compile_book
from kernfinch.comparison import compare
from kernfinch.compose import compose, intersect, rect
from kernfinch.hyphenation import hyphenator
from kernfinch.model import Document, LayoutError
from kernfinch.operations import starter
from kernfinch.output import publish
from kernfinch.wording import chapter_number

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "src/kernfinch/fonts"
WORDS = "The municipality published an extraordinary representation of international harbours"


def page(items, text=WORDS, width=300, **style):
    """One page with a story, or with the items given."""
    body = dict(font="roman", size=11, leading=15, color="ink", **style)
    story = not items or any(item["kind"] == "frame" for item in items)
    return dict(
        version="0.1",
        title="Test",
        width=400,
        height=600,
        colors={"ink": "#102030", "red": "#AA2020"},
        styles={"body": body, "head": {**body, "font": "semibold"}},
        stories={"main": {"paragraphs": [dict(style="body", text=text)]}} if story else {},
        pages=[dict(id="p1", items=items or [frame(width)])],
    )


def frame(width=300, **extra):
    return dict(kind="frame", id="body", story="main", x=40, y=60, w=width, h=480, **extra)


def table(rows, width=300, **extra):
    grid = dict(kind="table", id="t", rows=rows, style="body", x=40, y=60, w=width, h=400)
    return page([{**grid, **extra}])


def laid(data, root=None):
    return compose(Document.model_validate(data), root)


def lines(plan, item="body", number=1):
    return [str(line.run.text) for line in plan.lines[number, item]]


def faults(plan):
    return [i["code"] for i in plan.issues if i["severity"] == "error"]


@pytest.mark.parametrize("word", ["“straight”", "(through)", "“brought", "straight,”"])
def test_an_undivided_word_keeps_its_punctuation(word):
    assert "".join(hyphenator("en_US").pieces(word)) == word
    plan = laid(page([], f"They went {word} home.", hyphenate=True))
    assert lines(plan) == [f"They went {word} home."]


@pytest.mark.parametrize("composer", ["line", "paragraph"])
@pytest.mark.parametrize("tracking", [0, 0.4])
def test_every_line_fits_its_column(composer, tracking):
    text = (ROOT / "examples/manuscript.txt").read_text(encoding="utf-8").split("\n\n")[1]
    text = " ".join(text.split())
    look = dict(align="justify", composer=composer, tracking=tracking, hyphenate=True)
    for width in range(150, 300, 3):
        assert "line_width" not in faults(laid(page([], text, width, **look))), width


def test_a_word_alone_on_its_line_can_be_divided():
    plan = laid(page([], "Lighthouse at sea.", 43, hyphenate=True))
    assert lines(plan)[:2] == ["Light-", "house"] and not faults(plan)


def test_lines_count_words_and_not_their_pieces():
    plan = laid(page([], WORDS, 150, hyphenate=True))
    spans = [line.source["words"] for line in plan.lines[1, "body"]]
    assert spans[0][0] == 0 and spans[-1][1] == len(WORDS.split(" "))
    small = page([{**frame(150), "h": 15}], WORDS, hyphenate=True)
    plan = laid(small)
    [issue] = [i for i in plan.issues if i["code"] == "overset"]
    first = lines(plan)[0].rstrip("-").split(" ")
    assert WORDS.split(" ")[issue["word"]].startswith(first[-1]) or issue["word"] == len(first)


@pytest.mark.parametrize("prices", [("1250", "0.75", "12.5"), ("48000", "0.0625", "7")])
def test_a_decimal_column_has_room_for_its_values(prices):
    rows = [["Item", "Price", "Weight", "Notes"]]
    rows += [["Rope of hemp", p, "4", "Kept dry in the loft"] for p in prices]
    for width in range(190, 330, 7):
        assert not faults(laid(table(rows, width))), width


def test_a_long_word_takes_the_room_there_is():
    address = "https://example.org/harbour/office/opening-hours"
    plan = laid(table([["Place", "Address"], ["Harbour", address]], 348))
    assert not faults(plan)
    assert address in lines(plan, "t")


def test_a_header_stands_over_its_numbers():
    rows = [["Name", "Height", "Share"], ["North", "12", "0.5"], ["South", "7", "12.25"]]
    plan = laid(table(rows, 320, align=["left", "right", "decimal"]))
    edges = {}
    for line in plan.lines[1, "t"]:
        edges.setdefault(line.source["column"], []).append(round(line.x + line.run.width, 1))
    assert len(set(edges[2])) == 1
    assert edges[3][0] == max(edges[3])


def test_a_replaced_font_is_measured_again(tmp_path):
    (tmp_path / "fonts").mkdir()
    data = page([], WORDS, 200)
    data["fonts"] = {"house": {"file": "House.ttf"}}
    data["styles"]["body"]["font"] = "house"
    shutil.copy(FONTS / "Spectral-Regular.ttf", tmp_path / "fonts/House.ttf")
    first = [line.run.width for line in laid(data, tmp_path).lines[1, "body"]]
    shutil.copy(FONTS / "IBMPlexMono-Medium.ttf", tmp_path / "fonts/House.ttf")
    os.utime(tmp_path / "fonts/House.ttf", (1, 1))
    plan = laid(data, tmp_path)
    assert [line.run.width for line in plan.lines[1, "body"]] != first
    assert not faults(plan)


def test_grey_pictures_of_sixteen_bits_keep_their_tones(tmp_path):
    ramp = Image.linear_gradient("L")
    deep = Image.new("I;16", ramp.size)
    deep.putdata([v * 257 for v in ramp.tobytes()])
    deep.save(tmp_path / "deep.png")
    shown = assets.load_asset(tmp_path, "deep.png", {}).image.convert("L")
    assert max(abs(a - b) for a, b in zip(shown.tobytes(), ramp.tobytes())) <= 1


def test_a_picture_with_a_changed_byte_is_refused(tmp_path):
    Image.new("RGB", (300, 300), "#336699").save(tmp_path / "flat.png")
    good = (tmp_path / "flat.png").read_bytes()
    start = good.index(b"IDAT") + 4
    for place in range(start, good.index(b"IEND") - 8):
        data = bytearray(good)
        data[place] ^= 1
        (tmp_path / "flat.png").write_bytes(data)
        with pytest.raises(LayoutError) as fail:
            assets.load_asset(tmp_path, "flat.png", {})
        assert fail.value.detail["code"] == "asset_decode"


@pytest.mark.parametrize(
    "shape, hidden",
    [
        (dict(kind="ellipse", x=40, y=50, w=300, h=60), True),
        (dict(kind="ellipse", x=330, y=10, w=60, h=60), False),
        (dict(kind="path", x=30, y=50, w=320, h=80, points=[[0, 0], [1, 0], [0, 1]]), True),
        (dict(kind="path", x=30, y=20, w=360, h=80, points=[[1, 0], [1, 1], [0.95, 0]]), False),
    ],
)
def test_text_under_a_filled_shape_is_reported(shape, hidden):
    if shape["kind"] == "path":
        shape["closed"] = True
    plan = laid(page([frame(300), {**shape, "id": "blot", "fill": "red"}], "A short line of text."))
    assert ("occluded_type" in [i["code"] for i in plan.issues]) is hidden


def photo(x=180, y=146, w=160, h=120, wrap=20, **extra):
    return dict(kind="rect", id="photo", fill="red", x=x, y=y, w=w, h=h, wrap=wrap, **extra)


def caption(x=180, y=270, w=160, h=16, **extra):
    grid = dict(kind="label", id="caption", style="body", text="Harbour wall, 1921")
    return {**grid, "x": x, "y": y, "w": w, "h": h, **extra}


def overlaps(plan):
    return [(i["item"], i["other"]) for i in plan.issues if i["code"] == "text_collision"]


def touching(plan, item="body", other="caption"):
    """The lines of a story that reach into the box of another item."""
    box = next(rect(i) for i in plan.doc.pages[0].items if i.id == other)
    return [str(k.run.text) for k in plan.lines[1, item] if intersect(k.ink, box)]


@pytest.mark.parametrize("words", [WORDS, " ".join([WORDS] * 12)])
def test_a_caption_that_the_story_runs_around_is_not_an_overlap(words):
    data = starter()
    items = data["pages"][0]["items"]
    next(i for i in items if i["id"] == "body")["h"] = 421
    data["stories"]["main"]["paragraphs"] = [dict(style="body", text=words)]
    box = dict(x=230, w=160)
    items.append(dict(kind="rect", id="photo", y=170, h=120, fill="accent", wrap=20, **box))
    items.append(
        dict(kind="label", id="caption", y=294, h=14, style="folio", text="The wall", **box)
    )
    plan = laid(data)
    assert not touching(plan)
    assert plan.ok, plan.issues


@pytest.mark.parametrize(
    "items",
    [
        # The gap ends at 276 and the caption at 286, less than a line lower.
        pytest.param([photo(wrap=10), caption()], id="just past the gap"),
        # The lines take the wider side, on the left. The right stays empty.
        pytest.param(
            [photo(x=160, w=100, wrap=8), caption(x=270, y=180, w=70, text="The wall")],
            id="on the empty side",
        ),
        # Too little room for words on either side of the picture.
        pytest.param([photo(x=60, w=260, wrap=8), caption(x=40, w=300)], id="full width"),
        pytest.param(
            [
                photo(x=40, w=145, wrap=10),
                {**photo(x=195, w=145, wrap=10), "id": "second"},
                caption(x=40, w=300),
            ],
            id="under two pictures",
        ),
        pytest.param(
            [photo(x=200, w=140), caption(x=182, y=150, w=16, h=120, turn="clockwise")],
            id="turned credit",
        ),
        pytest.param(
            [
                photo(h=60),
                dict(kind="table", id="caption", rows=[["Tide", "Feet"], ["High", "21"]])
                | dict(style="body", x=190, y=155, w=140, h=50),
            ],
            id="table on the picture",
        ),
    ],
)
def test_text_may_lie_where_a_wrap_keeps_the_story_away(items):
    plan = laid(page([frame(), *items], " ".join([WORDS] * 12)))
    assert not touching(plan)
    assert not overlaps(plan) and not faults(plan)


def test_a_caption_that_lines_run_into_is_an_overlap():
    # The caption is within a line of the gap, but a full line starts right below the gap.
    items = [frame(), photo(wrap=4), caption(y=268, h=15)]
    assert not overlaps(laid(page(items, "Tide.")))
    plan = laid(page(items, " ".join([WORDS] * 12)))
    assert touching(plan)
    assert overlaps(plan) == [("body", "caption")]


def second(**box):
    return dict(kind="frame", id="caption", story="aside", **box)


@pytest.mark.parametrize(
    "items",
    [
        pytest.param([second(x=40, y=400, w=300, h=100)], id="no wrap"),
        pytest.param([second(x=40, y=535, w=300, h=40)], id="no wrap, less than a line"),
        pytest.param([caption(y=400)], id="label, no wrap"),
        pytest.param([photo(), caption(y=400)], id="wrap elsewhere"),
        pytest.param([photo(), caption(y=310)], id="below the gap"),
        pytest.param([photo(), caption(h=40)], id="more than a line past the gap"),
        pytest.param([photo(), second(x=300, y=60, w=80, h=480)], id="wrap covers a part"),
        pytest.param([photo(), caption(x=130, y=200, w=40)], id="the side with the lines"),
    ],
)
def test_text_boxes_that_a_story_could_grow_into_stay_an_overlap(items):
    # The story is one short line at the top. Nothing touches yet, but more text would.
    data = page([frame(), *items], "Tide.")
    data["stories"]["aside"] = {"paragraphs": [dict(style="body", text="Mud.")]}
    if not any(i.get("story") == "aside" for i in items):
        del data["stories"]["aside"]
    plan = laid(data)
    assert not touching(plan)
    assert overlaps(plan) == [("body", "caption")]


def test_a_wrap_in_one_column_leaves_an_overlap_in_the_other():
    columns = frame(columns=2, gutter=20)
    left = photo(x=40, w=140, wrap=0)
    plan = laid(page([columns, left, caption(x=40, y=200, w=140)], "Tide."))
    assert not overlaps(plan)
    plan = laid(page([columns, left, caption(x=200, y=200, w=140)], "Tide."))
    assert overlaps(plan) == [("body", "caption")]
    # No text runs between the columns, but nothing wraps there either.
    plan = laid(page([columns, left, caption(x=182, y=400, w=16, h=60, turn="clockwise")], "Tide."))
    assert overlaps(plan) == [("body", "caption")]


def test_a_picture_is_not_replaced_by_a_preview(tmp_path):
    Image.new("RGB", (900, 900), "red").save(tmp_path / "page-01.png")
    opener = dict(src="page-01.png", alt="Red")
    chapters = [dict(id="one", title="One", text="Body text.", opener=opener)]
    spec = dict(version="0.2", title="A book", author="Someone", chapters=chapters)
    plan = compose(compile_book(Book.model_validate(spec), tmp_path), tmp_path)
    with pytest.raises(LayoutError) as fail:
        publish(plan, tmp_path / "out", previews=True)
    assert fail.value.detail["src"] == "page-01.png"
    assert publish(plan, tmp_path / "out")["ok"]


def test_a_group_bookmark_matches_itself(tmp_path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    part = writer.add_outline_item("Part", None)
    writer.add_outline_item("One", 0, parent=part)
    writer.write(tmp_path / "one.pdf")
    result = compare(tmp_path / "one.pdf", tmp_path / "one.pdf", tmp_path / "out", lock=True)
    assert result["matching_bookmarks"] and result["ok"]


def test_a_folio_needs_only_the_letters_it_prints(tmp_path):
    from fontTools.subset import main as subset

    (tmp_path / "fonts").mkdir()
    subset(
        [
            str(FONTS / "Spectral-Regular.ttf"),
            "--text=0123456789 of",
            f"--output-file={tmp_path / 'fonts/House.ttf'}",
        ]
    )
    label = dict(kind="label", id="n", style="folio", text="{page} of {pages}")
    data = page([{**label, "x": 40, "y": 560, "w": 100, "h": 20}])
    data["fonts"] = {"house": {"file": "House.ttf"}}
    data["styles"]["folio"] = {**data["styles"]["body"], "font": "house"}
    plan = laid(data, tmp_path)
    assert lines(plan, "n") == ["1 of 1"] and not plan.issues


@pytest.mark.parametrize("below", ["## A second heading\nText. ", "> A quotation. ", "Text. "])
def test_a_heading_is_not_left_at_the_foot_of_a_page(below):
    for count in range(14, 40):
        story = "\n".join(
            ["One line."] * count + ["## The first heading", below + "More text. " * 12]
        )
        spec = dict(
            version="0.2",
            title="A book",
            author="Someone",
            chapters=[dict(id="one", title="One", text=story + "\n" + "\n".join(["End."] * 40))],
        )
        doc = compile_book(Book.model_validate(spec))
        plan = compose(doc)
        for (number, item), found in plan.lines.items():
            if item.startswith("text-") or found and found[0].style in ("body", "heading"):
                assert found[-1].style != "heading", (count, number)


@pytest.mark.parametrize("number", ["dix-sept", "dix-huit", "dix-neuf", "dix"])
def test_french_chapter_numbers_from_ten(number):
    found = chapter_number(f"Chapitre {number}")
    assert found and json.dumps(found, ensure_ascii=False).count(number)
    assert not found[1], found
