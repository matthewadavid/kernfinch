"""The styles that come with Kernfinch, their samples, and the one command that makes a book."""

import json
import re
import shutil
from pathlib import Path

import pypdfium2
import pytest
from PIL import Image

from kernfinch import cli
from kernfinch.edition import brands
from kernfinch.edition.brandfonts import shipped
from kernfinch.edition.styles import contrast
from kernfinch.fonts import BUNDLED

ROOT = Path(__file__).resolve().parents[1]
STYLES = brands.records()
OWN = {"atelier"}
KEYS = [key for key in STYLES if key not in OWN]
TEXT = "# Low water\n\nThe ferry crossed at noon and the bell rang twice.\n"


def run(capsys, *args):
    code = cli.main([str(a) for a in args])
    return code, json.loads(capsys.readouterr().out)


def test_there_are_25_styles_and_each_has_its_sample():
    assert len(KEYS) == 25
    gallery = (ROOT / "docs/styles/README.md").read_text(encoding="utf-8")
    front = (ROOT / "README.md").read_text(encoding="utf-8")
    for key in KEYS:
        for name in (f"{key}.pdf", f"{key}.webp", f"covers/{key}.webp"):
            assert (ROOT / "docs/styles" / name).is_file(), name
        text = (ROOT / f"examples/styles/{key}.md").read_text(encoding="utf-8")
        assert re.search(rf"^style: {key}$", text, re.M)
        assert f"`--style {key}`" in gallery and f"<code>{key}</code>" in front


@pytest.mark.parametrize("key", KEYS)
def test_a_style_brings_its_typefaces_and_can_be_read(key):
    brand = brands.catalog()[key]
    for name in (brand.preferred_body, brand.preferred_display):
        assert shipped(name), name
    for back in (brand.ground, brand.style.paper, "#FFFFFF"):
        for front in (brand.style.ink, brand.style.headings, brand.style.accent):
            assert contrast(front, back) >= 4.5, (front, back)


def test_every_typeface_has_its_notice():
    credits = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    for font in BUNDLED.glob("[!.]*.ttf"):
        notice = f"{font.name.split('-')[0].lower()}-OFL.txt"
        assert (BUNDLED / notice).is_file() and notice in credits


def test_make_turns_a_text_into_a_book(tmp_path, capsys):
    story = tmp_path / "story.md"
    story.write_text(TEXT, encoding="utf-8")
    before = story.read_bytes()
    out = tmp_path / "book"
    code, result = run(
        capsys, "make", story, "--style", "undertow", "--title", "Low Water", "--author", "Iris",
        "--out", out,
    )  # fmt: skip
    assert code == 0, result
    with pypdfium2.PdfDocument(out / "book.pdf") as pdf:
        assert "Low Water" in pdf[0].get_textpage().get_text_bounded()
        words = " ".join(page.get_textpage().get_text_bounded() for page in pdf)
    assert "bell rang twice" in " ".join(words.split())
    assert story.read_bytes() == before
    for name in ("print/interior.pdf", "cover.json", "design.json", "project/manuscript"):
        assert (out / name).exists(), name
    code, result = run(capsys, "make", story, "--out", out)  # It writes over nothing.
    assert code == 2 and not result["ok"]


def test_the_text_can_name_its_own_title_author_and_style(tmp_path, capsys):
    shutil.copytree(ROOT / "examples/styles", tmp_path / "styles")
    code, result = run(capsys, "make", tmp_path / "styles/stillwater.md", "--out", tmp_path / "b")
    assert code == 0, result
    design = (tmp_path / "b/design.json").read_text(encoding="utf-8")
    assert STYLES["stillwater"]["style"]["ink"].lower() in design.lower()


def test_a_wrong_style_says_what_there_is(tmp_path, capsys):
    story = tmp_path / "story.md"
    story.write_text(TEXT, encoding="utf-8")
    code, result = run(capsys, "make", story, "--style", "lampligt", "--out", tmp_path / "b")
    assert code == 2 and "lamplight" in json.dumps(result)
    assert not (tmp_path / "b").exists()


def test_a_style_of_your_own_is_found(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KERNFINCH_STYLES", str(tmp_path))
    code, profile = run(capsys, "brands", "lamplight")
    (tmp_path / "my-press.json").write_text(json.dumps(profile), encoding="utf-8")
    assert "my-press" in brands.catalog()
    assert cli.main(["style-list"]) == 0
    shown = capsys.readouterr().out
    assert "my-press" in shown and "stillwater" in shown


def test_the_plugin_and_the_program_have_one_version():
    import kernfinch

    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_bytes())
    assert plugin["version"] == kernfinch.__version__


@pytest.mark.parametrize("size", ["127x177.8", "139.7x215.9", "210x210", "215.9x279.4"])
@pytest.mark.parametrize("style", ["saltwind", "jellybean", "stillwater"])
def test_one_text_fits_pages_of_many_sizes(tmp_path, capsys, style, size):
    story, out = ROOT / "examples/one-text/lighthouse.md", tmp_path / "book"
    code, result = run(capsys, "make", story, "--style", style, "--size", size, "--out", out)
    assert code == 0, result
    wide, high = (float(v) * 72 / 25.4 for v in size.split("x"))
    report = json.loads((out / "design.json").read_text(encoding="utf-8"))
    if wide < 450:
        assert report["template"]["parts"]["columns"] == 1
    with pypdfium2.PdfDocument(out / "book.pdf") as pdf:
        for page in pdf:
            assert page.get_size() == pytest.approx((wide, high), abs=0.5)
        words = " ".join(p.get_textpage().get_text_bounded() for p in pdf)
    assert "body will come home" in " ".join(words.split())  # every- may end a line.


@pytest.mark.parametrize("tone", [(250, 246, 235), (20, 24, 30), (128, 128, 128), None])
@pytest.mark.parametrize("key", ["undertow", "jellybean", "stillwater"])
def test_words_on_a_cover_picture_can_be_read(tmp_path, key, tone):
    from io import BytesIO

    from kernfinch.edition.coverart import TITLE, prepare, words, worst

    image = Image.new("RGB", (900, 1300), tone or (0, 0, 0))
    if not tone:  # Black and white bands, the hardest picture there is.
        for y in range(0, 1300, 200):
            image.paste((255, 255, 255), (0, y, 900, y + 100))
    image.save(tmp_path / "art.png")
    brand = brands.catalog()[key]
    data, look, ppi = prepare(tmp_path / "art.png", brand, (152.4, 228.6))
    made = Image.open(BytesIO(data)).convert("RGB")
    title, credit = words(brand, look)
    top = made.crop((0, 0, made.width, round(made.height * TITLE)))
    foot = made.crop((0, round(made.height * 0.91), made.width, made.height))
    assert worst(top, title) >= 4.4 and worst(foot, credit) >= 4.4
    assert 100 < ppi < 200


def test_a_cover_takes_your_picture(tmp_path, capsys):
    story, art = tmp_path / "story.md", tmp_path / "sea.png"
    story.write_text("---\ncover: sea.png\nauthor: Iris\n---\n" + TEXT, encoding="utf-8")
    Image.new("RGB", (2000, 3000), (40, 90, 120)).save(art)
    before = art.read_bytes()
    for n, look in enumerate([None, "poster", "framed", "arch", "label"]):
        extra = ["--cover-look", look] if look else []
        code, result = run(capsys, "make", story, *extra, "--out", tmp_path / f"b{n}")
        assert code == 0 and not result["notes"], result
        page = json.loads((tmp_path / f"b{n}/cover.json").read_text(encoding="utf-8"))
        assert any(i["kind"] == "image" for i in page["pages"][0]["items"])
    assert art.read_bytes() == before
    small = tmp_path / "small.png"
    Image.new("RGB", (300, 450), (40, 90, 120)).save(small)
    code, result = run(capsys, "make", story, "--cover", small, "--out", tmp_path / "s")
    assert code == 0 and "dots per inch" in result["notes"][0]
    plain = tmp_path / "plain.md"
    plain.write_text(TEXT, encoding="utf-8")
    for bad in (["--cover", tmp_path / "gone.png"], ["--cover-look", "poster"],
                ["--cover", art, "--drawing", "ship"]):  # fmt: skip
        code, result = run(
            capsys, "make", plain, "--author", "Iris", *bad, "--out", tmp_path / "bad"
        )
        assert code == 2 and not (tmp_path / "bad").exists()
