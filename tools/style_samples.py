"""Build every style sample from its Markdown file and its pictures."""

import argparse
import json
import textwrap
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter

from kernfinch.edition.brands import FILE
from kernfinch.edition.quick import make
from kernfinch.fonts import BUNDLED
from kernfinch.output import raster

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "examples/styles"
SHOWN = ROOT / "docs/styles"


def page(pdf, number, height):
    im = Image.open(BytesIO(raster(pdf, number, 2.4))).convert("RGB")
    return im.resize((round(im.width * height / im.height), height), Image.Resampling.LANCZOS)


def spread(pdf, height=900, gap=26):
    """The cover and the first two pages of the text side by side."""
    count = len(PdfReader(BytesIO(pdf)).pages)
    # Cover, title page, contents, then the text.
    pages = [page(pdf, n, height) for n in (1, 4, 5) if n <= count]
    edge = 1
    wide = sum(p.width + 2 * edge for p in pages) + gap * (len(pages) + 1)
    out = Image.new("RGB", (wide, height + 2 * gap), "#E9E7E2")
    x = gap
    for im in pages:
        out.paste("#C9C6BF", (x, gap - edge, x + im.width + 2 * edge, gap + height + edge))
        out.paste(im, (x + edge, gap))
        x += im.width + 2 * edge + gap
    return out


def smaller(pdf, widest=1100):
    """The PDF with pictures for the screen, so that the samples do not fill the project."""
    book = PdfWriter(clone_from=BytesIO(pdf))
    done = set()
    for sheet in book.pages:
        for shown in sheet.images:
            ref = shown.indirect_reference
            if shown.image is None or ref is None or ref.idnum in done:
                continue
            done.add(ref.idnum)
            im = shown.image.convert("RGB")
            if im.width > widest:
                size = (widest, round(im.height * widest / im.width))
                shown.replace(im.resize(size, Image.Resampling.LANCZOS), quality=80)
    out = BytesIO()
    book.write(out)
    return out.getvalue()


def build(key):
    with TemporaryDirectory() as tmp:
        result = make([SAMPLES / f"{key}.md"], None, Path(tmp) / "book")
        pdf = Path(result["book"]).read_bytes()
    (SHOWN / f"{key}.pdf").write_bytes(smaller(pdf))
    page(pdf, 1, 640).save(SHOWN / f"covers/{key}.webp", quality=84, method=6)
    spread(pdf).save(SHOWN / f"{key}.webp", quality=84, method=6)
    return key, result["pages"], result["notes"]


def text(draw_on, at, words, face, size, color):
    font = ImageFont.truetype(str(BUNDLED / f"{face}.ttf"), size)
    draw_on.text(at, words, font=font, fill=color)


def fit(key, height):
    """The cover of a sample at a height."""
    im = Image.open(SHOWN / f"covers/{key}.webp").convert("RGB")
    return im.resize((round(im.width * height / im.height), height), Image.Resampling.LANCZOS)


def shelf():
    """The picture at the top of the front page: covers in two rows."""
    rows = [
        ("lamplight", "jellybean", "emberkeep", "saffron", "riot", "stillwater", "starfall"),
        ("undertow", "stargazer", "gridline", "wildwood", "goldleaf", "saltwind", "foxglove"),
    ]
    wide, high, gap = 1800, 322, 22
    out = Image.new("RGB", (wide, 2 * high + 3 * gap), "#ECE8E0")
    for n, keys in enumerate(rows):
        covers = [fit(k, high) for k in keys]
        x = (wide - sum(c.width for c in covers) - gap * (len(covers) - 1)) // 2
        for c in covers:
            out.paste(c, (x, gap + n * (high + gap)))
            x += c.width + gap
    out.save(SHOWN / "shelf.webp", quality=86, method=6)


def before_and_after(key="saffron"):
    """The Markdown of a sample beside the pages it becomes."""
    after = Image.open(SHOWN / f"{key}.webp").convert("RGB")
    after = after.resize((1240, round(after.height * 1240 / after.width)), Image.Resampling.LANCZOS)
    left = 560
    out = Image.new("RGB", (left + after.width, after.height), "#E9E7E2")
    pen = ImageDraw.Draw(out)
    pen.rounded_rectangle((26, 18, left - 14, after.height - 18), 10, fill="#22262B")
    text(pen, (48, 32), f"{key}.md", "IBMPlexMono-Medium", 15, "#8FA3B0")
    source = (SAMPLES / f"{key}.md").read_text(encoding="utf-8").split("---\n", 2)[2].strip()
    y = 62
    for line in source.split("\n"):
        color = "#F0A202" if line.startswith(("#", ":::")) else "#E8E6E1"
        for part in textwrap.wrap(line, 56, subsequent_indent="  ") or [""]:
            if y > after.height - 44:
                break
            text(pen, (48, y), part, "IBMPlexMono-Medium", 13, color)
            y += 18 if part else 9
    out.paste(after, (left, 0))
    out.save(SHOWN / "before-and-after.webp", quality=88, method=6)


def catalogue(known):
    """The page that shows every style."""
    said = json.loads(FILE.read_text(encoding="utf-8"))
    out = [
        "# The 25 styles",
        "",
        "Each style is a set of colors, typefaces, a page layout, a page size and a cover. "
        "Every sample below was made with one command from a short text in "
        "[examples/styles](../../examples/styles) and its pictures, which were made with AI:",
        "",
        "```sh",
        "kernfinch make examples/styles/saffron.md --out my-cookbook",
        "```",
        "",
        "To use a style for your own book, give its key: `kernfinch make story.docx --style "
        'saffron --author "Your Name" --out MyBook`. The typefaces come with Kernfinch, and '
        "their licenses allow books that are sold.",
        "",
        "Not sure which one? Say what you are making, and Kernfinch names three with its reasons: "
        '`kernfinch style-list "a ghost story set in winter"`.',
        "",
    ]
    group = None
    for key in known:
        row = said[key]
        if row["group"] != group:
            group = row["group"]
            out += [f"## {group}", ""]
        size = " × ".join(f"{v:g}" for v in row["trim_mm"])
        heads = row["preferred_display"]
        faces = row["preferred_body"] + (f" and {heads}" if heads != row["preferred_body"] else "")
        out += [
            f"### {row['style']['name']}",
            "",
            f"**{row['suits']}.** {row['style']['description']} Not for: "
            f"{row['avoid'][0].lower()}{row['avoid'][1:]}.",
            "",
            f"[![Cover and two pages in {row['style']['name']}]({key}.webp)]({key}.pdf)",
            "",
            f"`--style {key}` · {faces} · {size} mm · [Sample PDF]({key}.pdf) · "
            f"[Its text](../../examples/styles/{key}.md)",
            "",
        ]
    (SHOWN / "README.md").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("styles", nargs="*", help="Otherwise every style")
    args = parser.parse_args()
    # The styles that come with Kernfinch, not the ones on this computer.
    known = list(json.loads(FILE.read_text(encoding="utf-8")))
    assert {p.stem for p in SAMPLES.glob("*.md")} == set(known), "Every style needs a sample"
    (SHOWN / "covers").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        for row in pool.map(build, args.styles or known):
            print(*row)
    shelf()
    before_and_after()
    catalogue(known)


if __name__ == "__main__":
    main()
