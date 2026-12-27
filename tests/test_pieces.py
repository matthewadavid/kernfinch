"""Print pieces: magazines, newsletters, flyers, posters, handouts, brochures, menus, postcards."""

import json
import re
from pathlib import Path

import pytest
from pypdf import PdfReader

from kernfinch import cli
from kernfinch.edition.pieces import KINDS, starter
from kernfinch.fonts import BUNDLED
from kernfinch.typography import shape

ROOT = Path(__file__).resolve().parents[1]
MM = 72 / 25.4
PAGES = dict(magazine=8, newsletter=2, brochure=2, postcard=2)


def run(capsys, *args):
    code = cli.main([str(a) for a in args])
    return code, json.loads(capsys.readouterr().out)


def words(path):
    return " ".join(" ".join(p.extract_text() for p in PdfReader(path).pages).split())


@pytest.mark.parametrize("kind", KINDS)
def test_each_sample_builds_without_a_note(tmp_path, capsys, kind):
    code, said = run(
        capsys, "make", ROOT / f"examples/print/{kind}.md", "--out", tmp_path / "piece"
    )
    assert code == 0 and said["ok"] and said["notes"] == []
    assert said["pages"] == PAGES.get(kind, 1)
    read, printed = PdfReader(said["piece"]).pages[0], PdfReader(said["print"]).pages[0]
    size = [v * MM for v in KINDS[kind][0]]
    assert [float(read.mediabox.width), float(read.mediabox.height)] == pytest.approx(size, abs=0.5)
    # The file for a printer has 3 mm more on every side.
    assert float(printed.mediabox.width) >= size[0] + 6 * MM - 0.5
    assert float(printed.trimbox.width) == pytest.approx(size[0], abs=0.5)
    if kind == "brochure":
        first, second = (f["at_mm"] for f in said["folds"])
        assert first[0] < first[1] - first[0] and second[0] > first[0]


@pytest.mark.parametrize("kind", KINDS)
def test_each_template_builds_as_it_is(tmp_path, capsys, kind):
    text = tmp_path / f"{kind}.md"
    code, said = run(capsys, "start", kind, "--out", text)
    assert code == 0 and text.read_text(encoding="utf-8") == starter(kind)
    assert f"kind: {kind}\n" in starter(kind)
    code, said = run(capsys, "make", text, "--out", tmp_path / "piece")
    assert code == 0, said
    assert re.search(r"^title: (.+)$", starter(kind), re.M)[1].split()[0].lower() in (
        words(said["piece"]).lower()
    )


def test_a_template_is_never_written_over_a_text(tmp_path, capsys):
    text = tmp_path / "news.md"
    text.write_text("mine", encoding="utf-8")
    code, said = run(capsys, "start", "newsletter", "--out", text)
    assert code and not said["ok"] and text.read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize(
    "kind, style, size",
    [
        ("magazine", "gridline", "210x297"),
        ("newsletter", "treehouse", "210x297"),
        ("flyer", "jellybean", "105x210"),
        ("poster", "gallery", "297x420"),
        ("handout", "blueprint", "210x297"),
        ("brochure", "lamplight", "297x210"),
        ("menu", "ravenwood", "140x216"),
        ("postcard", "saltwind", "148x105"),
    ],
)
def test_style_and_size_can_change(tmp_path, capsys, kind, style, size):
    text = ROOT / f"examples/print/{kind}.md"
    out = tmp_path / "piece"
    code, said = run(capsys, "make", text, "--style", style, "--size", size, "--out", out)
    assert code == 0, said
    assert said["style"] == style and said["trim_mm"] == [float(v) for v in size.split("x")]


def test_no_word_of_a_newsletter_is_lost(tmp_path, capsys):
    text = tmp_path / "news.md"
    marks = [f"word{n}x" for n in range(300)]
    body = "\n\n".join(" ".join(marks[n : n + 25]) for n in range(0, 300, 25))
    text.write_text(f"---\nkind: newsletter\ntitle: News\n---\n\n# Lead\n\n{body}\n", "utf-8")
    code, said = run(capsys, "make", text, "--out", tmp_path / "piece")
    assert code == 0, said
    shown = words(said["piece"])
    assert [m for m in marks if m not in shown] == []


@pytest.mark.parametrize(
    "text, code",
    [
        ("---\nkind: leaflet\ntitle: A\n---\n\nWords.\n", "kind"),
        ("---\nkind: flyer\ntitle: A\nsize: 300x200\n---\n\nWords.\n", "size"),
        ("---\nkind: flyer\ntitle: A\n---\n\n" + "Many words stand here. " * 400, "overset"),
        ("---\nkind: poster\ntitle: A\npicture: none.jpg\n---\n", None),
    ],
)
def test_a_text_that_cannot_work_says_why(tmp_path, capsys, text, code):
    path = tmp_path / "piece.md"
    path.write_text(text, encoding="utf-8")
    failed, said = run(capsys, "make", path, "--out", tmp_path / "out")
    assert failed and not said["ok"] and said["error"]["message"]
    assert code in (None, said["error"]["code"])
    assert not (tmp_path / "out").exists()


def test_a_piece_opens_in_indesign(tmp_path, capsys):
    out = tmp_path / "piece"
    run(capsys, "make", ROOT / "examples/print/newsletter.md", "--out", out)
    code, said = run(capsys, "export-idml", out / "layout.json", "--out", tmp_path / "piece.idml")
    assert code == 0 and said["pages"] == 2


def test_a_price_can_be_set_in_every_typeface():
    for font in sorted(BUNDLED.glob("[!.]*.ttf")):
        assert shape("$9", f"@{font}", 12, 0), font.name


def test_the_gallery_shows_every_kind():
    gallery = (ROOT / "docs/print/README.md").read_text(encoding="utf-8")
    for kind in KINDS:
        assert f"]({kind}.pdf)" in gallery and (ROOT / f"docs/print/{kind}.pdf").is_file()
    for page in ("README.md", "docs/print/README.md", "docs/formats/README.md"):
        base = (ROOT / page).parent
        said = re.sub(r"`[^`\n]+`", "", (ROOT / page).read_text(encoding="utf-8"))
        for link in re.findall(r'(?:\]\(|src="|href=")([^)"#:]+)[)"#]', said):
            assert (base / link).exists(), (page, link)


def test_pictures_named_in_the_samples_exist():
    for text in [*ROOT.glob("examples/styles/*.md"), *ROOT.glob("examples/print/*.md")]:
        said = text.read_text(encoding="utf-8")
        named = re.findall(r"^(?:cover|[a-z-]*picture): (\S+)$", said, re.M)
        for name in named + re.findall(r"!\[[^\]]*\]\(([^)]+)\)", said):
            assert (text.parent / name).is_file(), (text.name, name)
