"""An imprint is set in its own typefaces when a project has them, and says so when not."""

import json
import shutil
from pathlib import Path

import pytest
from fontTools.ttLib import TTCollection, TTFont

import kernfinch.server as agent
from kernfinch.cli import main
from kernfinch.edition import brandfonts
from kernfinch.edition.brandbook import evaluate, kit
from kernfinch.edition.brandfonts import body_faces, display_face, family, fetch, inventory
from kernfinch.edition.brands import Brand, Selection, catalog
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.sheets import build, sample
from kernfinch.edition.source import Design
from kernfinch.edition.templates import find, plan
from kernfinch.fonts import BUNDLED, FaceFile, face_files, installed_files
from kernfinch.handoff import export_edition
from kernfinch.model import LayoutError

BOOK = Path("examples/edition")
ATELIER = catalog()["atelier"]
STYLES = {  # Each style with a bundled face to draw it, its weight and its slant.
    "Regular": ("Spectral-Regular.ttf", 400, False),
    "Italic": ("Spectral-Italic.ttf", 400, True),
    "Bold": ("Spectral-SemiBold.ttf", 700, False),
}


def face(folder, name, style="Regular", drawing=None, embeds=True):
    """A bundled face under another name, in place of a typeface that is bought."""
    drawn, weight, italic = STYLES[style]
    font = TTFont(BUNDLED / (drawing or drawn))
    table = font["name"]
    table.names = [row for row in table.names if row.nameID not in (1, 2, 4, 6, 16, 17)]
    whole = f"{name}-{style}".replace(" ", "")
    for key, text in {1: name, 2: style, 4: f"{name} {style}", 6: whole}.items():
        table.setName(text, key, 3, 1, 0x409)
    font["OS/2"].usWeightClass = weight
    font["OS/2"].fsSelection = 1 if italic else 64
    font["OS/2"].fsType = 0 if embeds else 2
    folder.mkdir(exist_ok=True)
    font.save(folder / f"{whole}.ttf")
    return folder / f"{whole}.ttf"


@pytest.fixture
def book(tmp_path):
    return shutil.copytree(BOOK, tmp_path / "book")


@pytest.fixture
def full(book):
    """A project with every typeface that the sample imprint asks for."""
    for style in STYLES:
        face(book / "fonts", "Georgia", style)
    face(book / "fonts", "Bookman Old Style", drawing="IBMPlexMono-Medium.ttf")
    return book


def names(e):
    return {role: info["name"] for role, info in e.t.face_info.items()}


def test_pages_are_set_in_the_imprints_own_fonts(full):
    e, r, impact = evaluate(full, Selection(brand=ATELIER))
    assert names(e) == dict(
        r="Georgia-Regular",
        b="Georgia-Bold",
        i="Georgia-Italic",
        bi="Georgia-Italic",
        display="BookmanOldStyle-Regular",
    )
    assert all(row["matched"] and "note" not in row for row in r["brand"]["fonts"].values())
    assert impact["audit"]["ok"] and impact["audit"]["fonts"] == []
    assert r["style_check"]["body"] == r["style_check"]["display"] == "project"
    # A changed file makes another revision, as a changed picture does.
    assert "fonts/Georgia-Regular.ttf" in r["inputs"]


def test_a_missing_font_is_named_and_the_pages_stay_the_same(book):
    e, r, impact = evaluate(book, Selection(brand=ATELIER))
    assert names(e)["r"] == "Spectral-Regular"
    assert names(e)["display"] == "DMSerifDisplay-Regular"
    assert impact["audit"]["ok"]  # The build goes on.
    assert impact["audit"]["fonts"] == [
        "Body text is in Spectral. This imprint asks for Georgia, which is not in the "
        "project's fonts folder.",
        "Headings are in DM Serif Display. This imprint asks for Bookman Old Style, which is "
        "not in the project's fonts folder.",
    ]
    assert str(book) not in json.dumps(r["brand"])


def test_an_incomplete_family_says_what_it_lacks(book):
    face(book / "fonts", "Georgia")
    e, r, _ = evaluate(book, Selection(brand=ATELIER))
    assert names(e)["r"] == "Spectral-Regular"
    assert r["brand"]["fonts"]["body"]["note"].endswith(
        "The project's fonts folder has no italic or bold file for it."
    )
    assert inventory(ATELIER, book)["body"]["lacking"] == ["italic", "bold"]


def test_only_the_colors_of_an_imprint_leave_the_fonts_alone(full):
    e, r, _ = evaluate(full, Selection(brand=ATELIER, mode="palette"))
    assert names(e)["r"] == "Spectral-Regular"
    assert "fonts" not in r["brand"]


def test_a_chapter_keeps_the_heading_font_it_sets(full):
    changed = {**ATELIER.model_dump(), "chapters": {"02_marks": {"display_font": "dm-italic"}}}
    r = evaluate(full, Selection(brand=Brand.model_validate(changed)))[1]
    assert r["hierarchy"]["chapters"]["02_marks"]["faces"]["display"]["name"] == (
        "DMSerifDisplay-Italic"
    )


def test_a_bundled_typeface_in_another_style_says_how_to_get_it(book):
    brand = Brand.model_validate({**ATELIER.model_dump(), "preferred_display": "IBM Plex Mono"})
    r = evaluate(book, Selection(brand=brand))[1]
    assert r["brand"]["fonts"]["display"]["note"].endswith(
        "Use display_font plex in the style to get it."
    )


def test_a_project_can_name_a_heading_font_alone(book):
    file = face(book / "fonts", "Harbour").name
    system = json.loads((book / "system.json").read_text(encoding="utf-8"))
    system["fonts"] = {"display": file}
    (book / "system.json").write_text(json.dumps(system), encoding="utf-8")
    e, r = compose_edition(book)
    assert names(e)["display"] == "Harbour-Regular"
    assert names(e)["r"] == "Spectral-Regular" and not r["issues"]
    with pytest.raises(ValueError, match="all four faces"):
        Design(fonts={"r": file, "display": file})


def test_covers_and_handouts_use_the_same_fonts(full):
    recipe = plan("wrap", ATELIER)
    layout, report = build(recipe, sample(find("wrap")), full)
    assert layout.doc.fonts["imprint-display"].file == "BookmanOldStyle-Regular.ttf"
    used = {style.font for style in layout.doc.styles.values()}
    assert "imprint-display" in used and "imprint-r" in used
    assert not used & {"roman", "semibold", "display"}
    assert all(row["matched"] for row in report["fonts"].values())
    # Only colors, or no project to look in: the cover is as it was.
    plain = build(plan("wrap", ATELIER, mode="palette"), sample(find("wrap")), full)[0]
    assert not plain.doc.fonts
    assert not build(recipe, sample(find("wrap")))[0].doc.fonts


def test_a_cover_says_when_the_fonts_are_missing(book):
    _, report = build(plan("wrap", ATELIER), sample(find("wrap")), book)
    assert report["fonts"]["body"]["used"] == "Spectral"
    assert report["fonts"]["display"]["used"] == "DM Serif Display"
    assert all("note" in row for row in report["fonts"].values())


def test_an_indesign_file_names_the_imprints_fonts(full, tmp_path):
    export_edition(full, tmp_path / "InDesign", Selection(brand=ATELIER).patch())
    manifest = json.loads((tmp_path / "InDesign/manifest.json").read_text(encoding="utf-8"))
    families = {row["family"] for row in manifest["fonts"]}
    assert {"Georgia", "Bookman Old Style"} <= families
    # A font that is bought is never put in the package.
    assert not list((tmp_path / "InDesign").rglob("Georgia*"))


def test_a_letter_that_a_font_lacks_is_named_with_the_font(full):
    font = TTFont(full / "fonts/Georgia-Regular.ttf")
    for table in font["cmap"].tables:
        table.cmap.pop(ord("w"), None)
    font.save(full / "fonts/Georgia-Regular.ttf")
    with pytest.raises(LayoutError) as error:
        evaluate(full, Selection(brand=ATELIER))
    assert error.value.detail["font"] == "Georgia-Regular.ttf"
    assert error.value.detail["character"] == "w"


def row(name, style="Regular", weight=400, italic=False, width=5):
    file = Path(f"{name}-{style}.ttf".replace(" ", ""))
    return FaceFile(name, style, weight, width, italic, file)


def test_names_find_their_family():
    faces = [
        row("Cinzel Decorative"),
        row("EB Garamond"),
        row("Open Sans Condensed"),
        row("Open Sans"),
        row("Baskerville"),
        row("Baskerville", "SemiBold", 600),
        row("Baskerville", "Bold", 700),
        row("Libre Baskerville"),
    ]
    found = {name: family(name, faces)[0] for name in ("Garamond", "Open Sans", "baskerville")}
    assert {name: {f.family for f in group} for name, group in found.items()} == {
        "Garamond": {"EB Garamond"},
        "Open Sans": {"Open Sans"},
        "baskerville": {"Baskerville"},
    }
    assert family("Cinzel", faces)[0] == []  # The decorative cut is another typeface.
    assert display_face("Baskerville Semibold", faces).style == "SemiBold"
    assert display_face("Baskerville", faces).style == "Regular"


def test_text_takes_plain_cuts_and_a_real_bold_italic():
    faces = [
        row("Hale", "Caption", 400),
        row("Hale", "Condensed", 400, width=3),
        row("Hale", "Book", 400),
        row("Hale", "Italic", 400, True),
        row("Hale", "Black", 900),
        row("Hale", "Bold", 700),
        row("Hale", "Bold Italic", 700, True),
    ]
    found, lacking = body_faces("Hale", faces)
    assert not lacking
    assert {role: f.style for role, f in found.items()} == dict(
        r="Book", i="Italic", b="Bold", bi="Bold Italic"
    )


@pytest.fixture
def computer(tmp_path, monkeypatch):
    """Stand-ins for the typefaces of this computer, with one family in a collection."""
    folder = tmp_path / "computer"
    parts = [face(folder, "Georgia", style) for style in STYLES]
    whole = TTCollection()
    whole.fonts = [TTFont(path) for path in parts]
    whole.save(folder / "Georgia.ttc")
    monkeypatch.setattr(
        brandfonts, "installed_files", lambda: tuple(face_files(folder / "Georgia.ttc"))
    )
    return folder


def test_fonts_are_copied_from_this_computer(book, computer):
    assert inventory(ATELIER, book)["body"]["installed"]
    assert not inventory(ATELIER, book)["display"]["installed"]
    result = fetch(ATELIER, book)
    assert result["copied"] == ["Georgia-Bold.ttf", "Georgia-Italic.ttf", "Georgia-Regular.ttf"]
    assert [f.style for f in face_files(book / "fonts/Georgia-Italic.ttf")] == ["Italic"]
    assert names(evaluate(book, Selection(brand=ATELIER))[0])["i"] == "Georgia-Italic"
    assert fetch(ATELIER, book)["copied"] == []


def test_typefaces_that_come_with_kernfinch_need_no_files(book, tmp_path, monkeypatch):
    files = [face(tmp_path / "computer", "Spectral", style) for style in STYLES]
    here = tuple(f for path in files for f in face_files(path))
    monkeypatch.setattr(brandfonts, "installed_files", lambda: here)
    dark = catalog()["undertow"]
    assert all(row["bundled"] for row in inventory(dark, book).values())
    assert fetch(dark, book)["copied"] == []
    assert not (book / "fonts").exists()


def test_copying_never_replaces_a_file(book, computer):
    (book / "fonts").mkdir()
    (book / "fonts/Georgia-Bold.ttf").write_bytes(b"mine")
    with pytest.raises(LayoutError, match="another file"):
        fetch(ATELIER, book)
    assert [p.name for p in (book / "fonts").iterdir()] == ["Georgia-Bold.ttf"]
    assert (book / "fonts/Georgia-Bold.ttf").read_bytes() == b"mine"


@pytest.mark.parametrize("folder, embeds", [("locked", False), ("CoreSync", True)])
def test_a_font_that_may_not_be_copied_is_left(book, tmp_path, monkeypatch, folder, embeds):
    files = [face(tmp_path / folder, "Georgia", style, embeds=embeds) for style in STYLES]
    here = tuple(f for path in files for f in face_files(path))
    monkeypatch.setattr(brandfonts, "installed_files", lambda: here)
    with pytest.raises(LayoutError) as error:
        fetch(ATELIER, book)
    assert error.value.detail["code"] == "font_licence"
    assert "may not be copied" in brandfonts.supply(dict(body="Georgia"), book)[0]
    assert not (book / "fonts").exists()


def test_commands_kits_and_agents_report_fonts(book, tmp_path, computer, monkeypatch, capsys):
    assert main(["brand-fonts", "atelier", "--root", str(book)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["body"] == dict(
        preferred="Georgia",
        bundled=False,
        files=[],
        lacking=[],
        installed=True,
        installed_lacking=[],
    )
    impact = kit(ATELIER, tmp_path / "kit", book)["impact"]
    assert len(impact["audit"]["fonts"]) == 2
    kept = json.loads((tmp_path / "kit/fonts.json").read_text(encoding="utf-8"))
    assert kept["display"]["preferred"] == "Bookman Old Style"
    monkeypatch.setattr(agent, "edition_root", book)
    assert len(agent.layout_edition_brand("atelier")["audit"]["fonts"]) == 2


def test_the_fonts_of_this_computer_are_read_with_their_collections(tmp_path):
    face(tmp_path / "fonts", "Harbour")
    (tmp_path / "fonts/broken.ttf").write_bytes(b"not a font")
    found = installed_files((tmp_path / "fonts",))
    assert [(f.family, f.style, f.weight, f.italic) for f in found] == [
        ("Harbour", "Regular", 400, False)
    ]
