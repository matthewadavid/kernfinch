"""Wide pictures turned a quarter to fill a page of their own."""

import json
import re
import shutil
from pathlib import Path

import pypdfium2
import pytest
from PIL import Image
from pypdf import PdfReader
from test_book_idml import parts

from kernfinch.edition.idml import export_book
from kernfinch.edition.printpdf import compose_edition, position, produce
from kernfinch.edition.reading import reading_pdf
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
MAP = ':::art {#chart slot="chart" layout="turned"}\n:::\n'
HIDDEN = (
    '# The Chart {#the-chart}\n\n:::art {#chart slot="chart" layout="turned" heading="hide"}\n:::\n'
)


def book(tmp_path, text):
    """The example book with a chapter before the others. The chart is 3 by 2, with a red
    top left corner and a blue top right corner."""
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (root / "art").mkdir(exist_ok=True)
    chart = Image.new("RGB", (1800, 1200), "white")
    chart.paste("red", (0, 0, 300, 300))
    chart.paste("blue", (1500, 0, 1800, 300))
    chart.save(root / "art/chart.png")
    meta = json.loads((root / "manuscript/book.json").read_text())
    first = next(iter(meta["chapters"]))
    chapters = {}
    for key, value in meta["chapters"].items():
        chapters[key] = value
        if key == first:
            chapters["chart"] = {"running": "The Chart"}
    (root / "manuscript/book.json").write_text(json.dumps({**meta, "chapters": chapters}))
    (root / "manuscript/chart.md").write_text(text)
    return root


def corner(pdf, number, box, part):
    """The colour near a corner of the picture: part is (across, down), from 0 to 1."""
    page = pypdfium2.PdfDocument(pdf)[number - 1]
    image = page.render(scale=1).to_pil().convert("RGB")
    x, y, w, h = box
    return image.getpixel((round(x + w * part[0]), round(y + h * part[1])))


def test_the_top_of_the_picture_is_at_the_left(tmp_path):
    root = book(tmp_path, HIDDEN)
    e, report = compose_edition(root)
    assert not report["issues"]
    (page,) = [p for p in e.pages if p.kind == "turned"]
    (op,) = page.box.ops  # No heading, running head or page number.
    (x, y, w, h), _ = position(e, op)
    assert h / w == pytest.approx(1.5) and h > 1.3 * e.w
    spine = x if page.number % 2 else e.W - x - w
    assert spine >= 45 and min(x, y, e.W - x - w, e.H - y - h) >= 27.9
    produce(root, tmp_path / "out")
    box = (x + e.b, y + e.b, w, h)
    pdf = tmp_path / "out/interior.pdf"
    red, blue = (
        corner(pdf, page.number, box, (0.05, 0.95)),
        corner(pdf, page.number, box, (0.05, 0.05)),
    )
    assert red[0] > 200 > 90 > red[2] and blue[2] > 200 > 90 > blue[0]


def test_the_contents_and_references_find_a_hidden_heading(tmp_path):
    root = book(tmp_path, HIDDEN)
    chapter = (
        next((root / "manuscript").glob("*ebb*"), None)
        or sorted(p for p in (root / "manuscript").glob("*.md") if "chart" not in p.name)[-1]
    )
    chapter.write_text(chapter.read_text() + "\nSee page {{page:chart}}.\n")
    e, _ = compose_edition(root)
    page = next(p.number for p in e.pages if p.kind == "turned")
    assert e.anchors["the-chart"] == e.anchors["chart"] == page
    assert e.outline["the-chart"] == "The Chart"


def test_a_full_page_picture_takes_an_id(tmp_path):
    text = "# The Chart {#the-chart}\n\nSee page {{page:chart}}.\n\n" + MAP.replace(
        "turned", "plate"
    )
    e, _ = compose_edition(book(tmp_path, text))
    assert e.anchors["chart"] == next(p.number for p in e.pages if p.kind == "plate")


def test_the_reading_pdf_shows_the_page_upright(tmp_path):
    root = book(tmp_path, HIDDEN)
    made = reading_pdf(root, tmp_path / "book.pdf")
    (number,) = made["turned_pages"]
    turns = [p.rotation for p in PdfReader(tmp_path / "book.pdf").pages]
    assert turns[number - 1] == 90 and sum(turns) == 90
    image = pypdfium2.PdfDocument(tmp_path / "book.pdf")[number - 1].render(scale=1).to_pil()
    assert image.width > image.height
    # Red is at the top left again.
    red = image.convert("RGB").getpixel((60, 60))
    assert red[0] > 200 and red[2] < 90


def test_indesign_gets_the_picture_turned(tmp_path):
    root = book(tmp_path, HIDDEN)
    e, _ = compose_edition(root)
    op = next(p.box.ops[0] for p in e.pages if p.kind == "turned")
    (x, y, w, h), _ = position(e, op)
    _, trees = parts(export_book(root)[0])
    (image,) = [i for t in trees.values() for i in t.iter("Image")]
    a, b, c, d, tx, ty = map(float, image.get("ItemTransform").split())

    def place(u, v):
        return a * u + c * v + tx, b * u + d * v + ty

    # The picture's top left lands at the bottom left, and its bottom right at the top right.
    assert place(0, 0) == pytest.approx((x, y + h), abs=0.3)
    assert place(1800, 1200) == pytest.approx((x + w, y), abs=0.3)


@pytest.mark.parametrize(
    "text, code",
    [
        (HIDDEN.replace('"}\n:::', '"}\nA caption.\n:::'), "caption"),
        ("# The Chart {#the-chart}\n\nText first.\n\n" + HIDDEN.split("\n\n")[1], "art"),
        (HIDDEN.replace('"turned"', '"plate"'), "art"),
    ],
)
def test_what_a_turned_picture_cannot_do_is_refused(tmp_path, text, code):
    with pytest.raises(LayoutError) as failed:
        compose_edition(book(tmp_path, text))
    assert failed.value.detail["code"] == code
    assert re.search(r"picture", str(failed.value))
