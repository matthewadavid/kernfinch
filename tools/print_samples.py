"""Build the print pieces in examples/print and the page docs/print that shows them."""

from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from pypdf import PdfReader
from style_samples import page, smaller, text

from kernfinch.edition.pieces import KINDS, make

ROOT = Path(__file__).resolve().parents[1]
TEXTS = ROOT / "examples/print"
SHOWN = ROOT / "docs/print"
BACK, INK = "#ECE8E0", "#2A2A2A"
# The newsletter once more, in other styles.
LOOKS = ["broadsheet", "starfall", "gridline", "treehouse", "goldleaf"]
SAID = {
    "magazine": "The first article gets the cover and the most room. The contents page writes "
    "itself. A tall picture under a title fills a page, and a wide one opens the article.",
    "newsletter": "The first story leads. Boxes above it stand at the side, under a list of "
    "what is in the issue.",
    "flyer": "The date, time, place and price come from the lines at the top of the text.",
    "poster": "The picture fills the sheet, and Kernfinch shades it until the title is easy to "
    "read.",
    "handout": "Steps, tables, boxes and lines to write on, with room for a name and a date.",
    "brochure": "Two sides that fold into three. The panel that folds in is a little narrower, "
    "and the result says where to fold.",
    "menu": "Type `- Dish | what is in it | price`. A small page gets smaller type.",
    "postcard": "A picture side, and a side for your message, a stamp and an address.",
}


def build(job):
    name, kind, style = job
    with TemporaryDirectory() as tmp:
        result = make(TEXTS / f"{kind}.md", Path(tmp) / "piece", style=style)
        assert not result["notes"], (name, result["notes"])
        return name, Path(result["piece"]).read_bytes(), result


def count(pdf):
    return len(PdfReader(BytesIO(pdf)).pages)


def row(shots, gap=22):
    out = Image.new("RGB", (sum(s.width + gap for s in shots) + gap, shots[0].height), BACK)
    x = gap
    for s in shots:
        out.paste("#C9C6BF", (x - 1, 0, x + s.width + 1, s.height))
        out.paste(s, (x, 0))
        x += s.width + gap
    return out


def stack(rows, wide, gap=22):
    """Rows of pictures, each as wide as the others."""
    rows = [
        r.resize((wide, round(r.height * wide / r.width)), Image.Resampling.LANCZOS) for r in rows
    ]
    out = Image.new("RGB", (wide, sum(r.height + gap for r in rows) + gap), BACK)
    y = gap
    for r in rows:
        out.paste(r, (0, y))
        y += r.height + gap
    return out


def together(pdf, first, height):
    """Two pages that face each other."""
    a, b = page(pdf, first, height), page(pdf, first + 1, height)
    out = Image.new("RGB", (a.width + b.width, height), BACK)
    out.paste(a, (0, 0))
    out.paste(b, (a.width, 0))
    return out


def save(im, name):
    im.save(SHOWN / f"{name}.webp", quality=86, method=6)


def overview(pdfs):
    h = 900
    top = [page(pdfs["poster"], 1, h), page(pdfs["magazine"], 1, h)]
    top += [together(pdfs["magazine"], 4, h), page(pdfs["menu"], 1, h)]
    low = [page(pdfs["newsletter"], 1, h), page(pdfs["brochure"], 1, h)]
    low += [page(pdfs["flyer"], 1, h), page(pdfs["handout"], 1, h)]
    save(stack([row(top), row(low)], 2000), "pieces")


def looks(pdfs):
    high, gap, top = 620, 22, 52
    shots = [page(pdfs[f"look-{k}"], 1, high) for k in LOOKS]
    strip = row(shots, gap)
    out = Image.new("RGB", (strip.width, high + top + gap), BACK)
    out.paste(strip, (0, top))
    pen, x = ImageDraw.Draw(out), gap
    for k, s in zip(LOOKS, shots):
        text(pen, (x, 13), k.capitalize(), "InstrumentSans-Bold", 23, INK)
        x += s.width + gap
    save(out, "looks")


def pictures(kind, pdf):
    n = count(pdf)
    if kind == "magazine":
        rows = [[page(pdf, 1, 700), together(pdf, 2, 700)]]
        rows += [[together(pdf, 4, 700), page(pdf, 6, 700)], [page(pdf, i, 700) for i in (7, 8)]]
        # The last row is as high as the others.
        rows = [rows[0], rows[1] + rows[2][:1]]
        save(stack([row(r) for r in rows], 1500), kind)
    else:
        shots = [page(pdf, i + 1, 760) for i in range(n)]
        out = row(shots)
        framed = Image.new("RGB", (out.width, out.height + 44), BACK)
        framed.paste(out, (0, 22))
        save(framed, kind)


def guide(pdfs, made):
    out = [
        "# Magazines, newsletters, flyers and more",
        "",
        "Kernfinch makes more than books. Each piece on this page came from a short text and one "
        "command.",
        "",
        "![A poster, a magazine, a menu, a newsletter, a brochure, a flyer and a handout]"
        "(pieces.webp)",
        "",
        "## Start with a template",
        "",
        "Pick a kind, and Kernfinch writes a text for you to fill in:",
        "",
        "```sh",
        "kernfinch start newsletter --out my-news.md",
        "```",
        "",
        "Open `my-news.md`, put your own words in, then make it:",
        "",
        "```sh",
        "kernfinch make my-news.md --out my-news",
        "```",
        "",
        "The folder `my-news` holds `newsletter.pdf` to read or send, `print.pdf` with 3 mm of "
        "bleed for a printer, and `layout.json` for InDesign.",
        "",
        "| Kind | What you get | Usual size | Text to fill in | Finished text | Sample |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for kind, (size, what) in KINDS.items():
        inches = " × ".join(f"{v / 25.4:g}" for v in size)
        out.append(
            f"| {kind.capitalize()} | {what} | {inches} in | "
            f"[template](../../src/kernfinch/edition/starters/{kind}.md) | "
            f"[text](../../examples/print/{kind}.md) | [PDF]({kind}.pdf) |"
        )
    out += [
        "",
        "Leave `picture:` empty and Kernfinch draws one in the colors of the style.",
        "",
        "## Change the look",
        "",
        "All 25 [styles](../styles/README.md) work with every kind. Here is one newsletter in "
        "five of them. Only `--style` changed.",
        "",
        "![One newsletter in five styles](looks.webp)",
        "",
        "The size changes the same way. `--size 210x297` gives A4, and `--size 420x594` turns "
        "the poster into A2. Kernfinch says so when a picture is too small for that.",
        "",
        "## The samples",
    ]
    for kind in KINDS:
        n = count(pdfs[kind])
        style = made[kind]["style"]
        out += [
            "",
            f"### {kind.capitalize()}: {made[kind]['title']}",
            "",
            f"[![{kind.capitalize()} in the style {style}]({kind}.webp)]({kind}.pdf)",
            "",
            SAID[kind],
            "",
            f"Style `{style}`, {n} page{'s' * (n > 1)}. [Text](../../examples/print/{kind}.md) · "
            f"[PDF]({kind}.pdf)",
        ]
    out += [
        "",
        "## Marks you can use in the text",
        "",
        "| Type | To get |",
        "| --- | --- |",
        "| `# Title` | An article, a story or a section |",
        "| `*A sentence*` under the title | The line below the title |",
        "| `By Name` | The name of the writer |",
        "| `## Heading` | A heading |",
        "| `> Words` | A quote in large type |",
        "| `- Point` or `1. Step` | A list |",
        '| `:::box {title="Title"}` to `:::` | A box |',
        "| `![What it shows](picture.jpg)` | A picture |",
        "| `![What it shows](picture.jpg){top}` | A picture that keeps its top when it is cut |",
        "| `___` | A line to write on |",
        "",
        "## Edit it in InDesign",
        "",
        "```sh",
        "kernfinch export-idml my-news/layout.json --out my-news.idml",
        "```",
        "",
        "The pictures on this page were made with AI. The people, places and events are invented.",
        "",
    ]
    (SHOWN / "README.md").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    SHOWN.mkdir(exist_ok=True)
    jobs = [(k, k, None) for k in KINDS] + [(f"look-{k}", "newsletter", k) for k in LOOKS]
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(build, jobs))
    pdfs = {name: pdf for name, pdf, _ in done}
    for kind in KINDS:
        (SHOWN / f"{kind}.pdf").write_bytes(smaller(pdfs[kind]))
        pictures(kind, pdfs[kind])
    overview(pdfs)
    looks(pdfs)
    guide(pdfs, {name: result for name, _, result in done})


if __name__ == "__main__":
    main()
