"""Build one text in several page sizes and in several styles, for the page docs/formats."""

import json
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from pypdf import PdfReader
from style_samples import page, smaller, text

from kernfinch.edition.brands import FILE
from kernfinch.edition.quick import make

ROOT = Path(__file__).resolve().parents[1]
STORY = ROOT / "examples/one-text/lighthouse.md"
SHOWN = ROOT / "docs/formats"
STYLE = "saltwind"
# The name of a size, its millimetres, and what it is for.
SIZES = [
    ("Pocket", (127, 177.8), "5 × 7 in", "Gift books and poetry"),
    ("Novel", (139.7, 215.9), "5.5 × 8.5 in", "Fiction and memoir"),
    ("Trade", (152.4, 228.6), "6 × 9 in", "Most paperbacks"),
    ("Square", (210, 210), "8.3 × 8.3 in", "Children's and photo books"),
    ("Letter", (215.9, 279.4), "8.5 × 11 in", "Manuals and game books"),
]
STYLES = ["lamplight", "jellybean", "emberkeep", "blueprint", "ravenwood", "broadsheet"]
STYLES += ["riot", "greenhouse"]
BACK, INK, GREY = "#ECE8E0", "#2A2A2A", "#6A665E"


def build(job):
    name, style, size = job
    with TemporaryDirectory() as tmp:
        result = make([STORY], style, Path(tmp) / "book", trim_mm=size)
        pdf = Path(result["book"]).read_bytes()
    (SHOWN / f"{name}.pdf").write_bytes(smaller(pdf))
    return name, pdf


def key(row):
    return "size-" + row[0].lower()


def pages(pdf, height):
    """The cover and the first page of the text. Cover, title and contents come before it."""
    return page(pdf, 1, height), page(pdf, 4, height)


def show(out, im, x, y):
    out.paste("#C9C6BF", (x - 1, y - 1, x + im.width + 1, y + im.height + 1))
    out.paste(im, (x, y))


def sizes(books):
    """Covers above and pages below, all at one scale."""
    scale, gap, top = 1.9, 40, 80
    tall = round(max(row[1][1] for row in SIZES) * scale)
    shots = [pages(books[key(row)], round(row[1][1] * scale)) for row in SIZES]
    wide = sum(a.width for a, _ in shots) + gap * (len(shots) + 1)
    out = Image.new("RGB", (wide, top + 2 * tall + 3 * gap), BACK)
    pen = ImageDraw.Draw(out)
    x = gap
    for row, (front, inside) in zip(SIZES, shots):
        text(pen, (x, 22), row[0], "InstrumentSans-Bold", 25, INK)
        text(pen, (x, 53), row[2], "InstrumentSans-Regular", 19, GREY)
        show(out, front, x, top + 12 + tall - front.height)
        show(out, inside, x, top + 12 + tall + gap)
        x += front.width + gap
    out.save(SHOWN / "sizes.webp", quality=86, method=6)


def styles(books, said):
    """Two rows of four styles, each with its cover and a page."""
    high, gap, top, across = 440, 26, 62, 4
    shots = [pages(books[f"style-{k}"], high) for k in STYLES]
    cell = max(a.width + b.width + 8 for a, b in shots)
    rows = -(-len(STYLES) // across)
    size = (across * (cell + gap) + gap, rows * (high + top + gap))
    out = Image.new("RGB", size, BACK)
    pen = ImageDraw.Draw(out)
    for n, (name, (front, inside)) in enumerate(zip(STYLES, shots)):
        x, y = gap + n % across * (cell + gap), n // across * (high + top + gap)
        text(pen, (x, y + 24), said[name]["style"]["name"], "InstrumentSans-Bold", 25, INK)
        show(out, front, x, y + top)
        show(out, inside, x + front.width + 8, y + top)
    if out.width > 2400:
        high = round(out.height * 2400 / out.width)
        out = out.resize((2400, high), Image.Resampling.LANCZOS)
    out.save(SHOWN / "styles.webp", quality=86, method=6)


def guide(books, said):
    def count(pdf):
        return len(PdfReader(BytesIO(pdf)).pages)

    mm = {row[0]: "x".join(f"{v:g}" for v in row[1]) for row in SIZES}
    out = [
        "# One text, many books",
        "",
        "Every book on this page has the same words. They come from one file, "
        "[lighthouse.md](../../examples/one-text/lighthouse.md), and nobody touched it between "
        "one book and the next.",
        "",
        "## One book in five sizes",
        "",
        f"The style stays the same, here *{said[STYLE]['style']['name']}*. Only `--size` "
        "changes. The pictures share one scale.",
        "",
        "![The same book in five page sizes, with its cover above and a page below](sizes.webp)",
        "",
        "Kernfinch does not shrink or stretch a page. It sets the book again: the type stays "
        "easy to read, the margins follow the page, and a page that is wide enough gets two "
        "columns.",
        "",
        "| Size | Inches | Often used for | Add | Sample |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in SIZES:
        name = key(row)
        out.append(
            f"| {row[0]} | {row[2]} | {row[3]} | `--size {mm[row[0]]}` | "
            f"[{count(books[name])} pages]({name}.pdf) |"
        )
    out += [
        "",
        "```sh",
        f"kernfinch make lighthouse.md --style {STYLE} --size {mm['Pocket']} --out pocket",
        f"kernfinch make lighthouse.md --style {STYLE} --size {mm['Letter']} --out letter",
        "```",
        "",
        "Any size from 127 × 178 mm to 216 × 305 mm works, as long as the page is not wider than "
        "it is high. Ask your printer which sizes it offers before you choose.",
        "",
        "## One text in eight styles",
        "",
        "Now only `--style` changes. A lighthouse keeper's guide becomes a novel, a picture book, "
        "a rulebook, a manual, a ghost story, a newspaper, a zine and a gentle handbook.",
        "",
        "![The same text in eight styles, each with its cover and a page](styles.webp)",
        "",
        "| Style | Made for | Add | Sample |",
        "| --- | --- | --- | --- |",
    ]
    for k in STYLES:
        out.append(
            f"| {said[k]['style']['name']} | {said[k]['suits']} | `--style {k}` | "
            f"[PDF](style-{k}.pdf) |"
        )
    out += [
        "",
        "To see your own text in every style, run this in the folder with your story:",
        "",
        "```sh",
        "for style in lamplight jellybean emberkeep blueprint; do",
        '  kernfinch make story.md --style $style --author "Your Name" --out try-$style',
        "done",
        "```",
        "",
        "The [gallery](../styles/README.md) has all 25 styles.",
        "",
    ]
    (SHOWN / "README.md").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    SHOWN.mkdir(parents=True, exist_ok=True)
    said = json.loads(FILE.read_text(encoding="utf-8"))
    jobs = [(key(row), STYLE, row[1]) for row in SIZES]
    jobs += [(f"style-{k}", k, None) for k in STYLES]
    with ProcessPoolExecutor() as pool:
        books = dict(pool.map(build, jobs))
    sizes(books)
    styles(books, said)
    guide(books, said)


if __name__ == "__main__":
    main()
