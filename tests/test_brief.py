"""The brand advisor uses the colors and typefaces that a brief names, or says why not."""

import base64
import json
import threading
from io import BytesIO
from urllib.request import Request, urlopen

import pytest
from PIL import Image

import kernfinch.edition.brands as brands
import kernfinch.server as agent
from kernfinch.cli import main
from kernfinch.edition import brandfonts
from kernfinch.edition.brands import Brand, Mark, propose
from kernfinch.edition.brandstudio import gallery
from kernfinch.edition.brief import COLORS, read
from kernfinch.edition.editor import server
from kernfinch.edition.styles import contrast
from kernfinch.fonts import FaceFile

BRIEF = (
    "A gothic horror imprint with deep crimson #7A1020 headings on cream paper #FBF3E4, "
    "set in Garamond with Cinzel titles"
)


@pytest.fixture(autouse=True)
def bare_computer(monkeypatch):
    """No typefaces installed, so that the answers are the same on every computer."""
    monkeypatch.setattr(brandfonts, "installed_files", lambda: ())


def first(brief, **options):
    return propose(brief, **options)["directions"][0]


@pytest.mark.parametrize(
    "brief, colors, fonts",
    [
        (
            BRIEF,
            dict(headings="#7A1020", ground="#FBF3E4"),
            dict(body="Garamond", display="Cinzel"),
        ),
        ("headings #A01010 paper #FFFFEE", dict(headings="#A01010", ground="#FFFFEE"), {}),
        ("#A01010 headings, #ffe pages", dict(headings="#A01010", ground="#FFFFEE"), {}),
        ("rules rgb(20, 60, 90)", dict(rule="#143C5A"), {}),
        ("navy headings and a gold frame", dict(headings="navy", frame="gold"), {}),
        ("Use navy and gold", dict(headings="navy", rule="gold"), {}),
        (
            "palette of oxblood, bone and black",
            dict(headings="oxblood", ground="bone", ink="black"),
            {},
        ),
        ("headings gold, rules gold", dict(headings="gold", rule="gold"), {}),
        ("#7A1020", dict(headings="#7A1020"), {}),
        ("navy body text and teal rules", dict(ink="navy", rule="teal"), {}),
        (
            "body Spectral, headings IBM Plex Mono",
            {},
            dict(body="Spectral", display="IBM Plex Mono"),
        ),
        ("headings in Georgia and text in Charter", {}, dict(body="Charter", display="Georgia")),
        ("titles in Fraunces, body in Lora", {}, dict(body="Lora", display="Fraunces")),
        ("headings and text in Georgia", {}, dict(body="Georgia", display="Georgia")),
        ("navy headings and text in Georgia", dict(headings="navy"), dict(body="Georgia")),
        ("headings and rules in gold", dict(headings="gold", rule="gold"), {}),
        ("fonts: Cinzel, EB Garamond", {}, dict(body="EB Garamond", display="Cinzel")),
    ],
)
def test_colors_and_typefaces_go_where_the_brief_says(brief, colors, fonts):
    found = read(brief)
    assert found["colors"] == {role: COLORS.get(name, name) for role, name in colors.items()}
    assert found["fonts"] == fonts and not found["notes"]


@pytest.mark.parametrize(
    "brief",
    [
        "A silver dragon hoards gold under a black mountain",
        "Black Sails titles, a pirate adventure",
        "red riding hood fairy tale",
        "text in English and German",
        "a high impact action game with high impact headings",
        "a Victorian font",
        "set in Venice, 1720, with titles in Latin",
        "an elegant literary novel",
        "",
    ],
)
def test_a_story_is_not_read_as_a_design(brief):
    assert read(brief) == dict(colors={}, fonts={}, notes=[])


@pytest.mark.parametrize(
    "brief, note",
    [
        ("lines in Pantone 202 C", "Pantone 202 C is not used. Give the color as a code"),
        ("headings #12345", "#12345 is not used. A color code has six digits"),
        ("no red, headings teal", "“No red” is not checked."),
        ("An alternate history set in Georgia, 1864", "Write “text in Georgia”."),
        ("Cinzel, Garamond and Didot fonts", "Didot is not used."),
    ],
)
def test_what_is_left_out_is_said(brief, note):
    assert any(note in text for text in read(brief)["notes"])


def test_every_direction_has_the_colors_and_typefaces_of_the_brief():
    answer = propose(BRIEF)
    assert len(answer["directions"]) == 3
    for row in answer["directions"]:
        brand = Brand.model_validate(row["brand"])
        assert (brand.style.headings, brand.ground) == ("#7A1020", "#FBF3E4")
        assert (brand.preferred_body, brand.preferred_display) == ("Garamond", "Cinzel")
        assert "Colors from the brief: pages #FBF3E4, headings #7A1020" in row["reason"]
        assert "Typefaces from the brief: text in Garamond, headings in Cinzel" in row["reason"]
    assert answer["directions"][0]["direction"] == "ravenwood"
    assert answer["evidence"]["brief"]["colors"]["headings"] == "#7A1020"
    assert [note.split(".")[0] for note in answer["notes"]] == [
        "Garamond is not on this computer",  # Cinzel comes with Kernfinch.
    ]


def test_bundled_typefaces_are_chosen_in_the_style():
    answer = propose("body Spectral, headings IBM Plex Mono")
    style = answer["directions"][0]["brand"]["style"]
    assert (style["body_font"], style["display_font"]) == ("spectral", "plex")
    assert answer["notes"] == []
    same = first("headings and text in Spectral")["brand"]["style"]
    assert (same["body_font"], same["display_font"]) == ("spectral", "body")


def test_pale_type_goes_to_the_rules_and_dark_pages_are_refused():
    row = first("science fiction, headings #C9D8FF on black pages")
    style = row["brand"]["style"]
    assert style["rule"] == "#C9D8FF" and style["headings"] != "#C9D8FF"
    assert "#C9D8FF is too pale for the headings, so the rules have it." in row["reason"]
    assert "#1A1A1A is too dark for the pages. Text is printed dark on light." in row["reason"]


@pytest.mark.parametrize("code", ["#D8C49A", "#C0C0C0", "#FFD9A0", "#9FC5E8"])
def test_type_stays_easy_to_read_on_any_page_color(code):
    for row in propose(f"pages {code}")["directions"]:
        brand = Brand.model_validate(row["brand"])  # The brand itself refuses faint type.
        if brand.ground == code:
            assert contrast(brand.style.ink, code) >= 4.5
            assert min(contrast(c, code) for c in (brand.style.headings, brand.style.accent)) >= 3


def test_the_brief_comes_before_the_color_of_the_mark():
    buf = BytesIO()
    Image.new("RGB", (650, 400), "#123456").save(buf, "PNG")
    mark = Mark(png=base64.b64encode(buf.getvalue()).decode())
    assert first("noir", logo=mark)["brand"]["style"]["headings"] == "#123456"
    row = first("noir, headings #7A1020", logo=mark)
    assert row["brand"]["style"]["headings"] == "#7A1020"
    assert "The brief names the heading color, so the mark's is not used" in row["reason"]


def test_a_brief_without_colors_or_fonts_is_answered_as_before():
    answer = propose("urban noir")
    assert answer["evidence"] == {} and answer["notes"] == []
    dark = brands.catalog()["undertow"]
    assert answer["directions"][0]["brand"]["style"] == dark.style.model_dump()
    assert answer["directions"][0]["reason"] == [
        "Brief matches noir",
        dark.style.description,
    ]


def test_an_installed_typeface_says_how_to_bring_it_in(monkeypatch, tmp_path):
    here = tuple(
        FaceFile("Fraunces", style, weight, 5, italic, tmp_path / f"{style}.ttf")
        for style, weight, italic in (
            ("Regular", 400, False),
            ("Italic", 400, True),
            ("Bold", 700, False),
        )
    )
    monkeypatch.setattr(brandfonts, "installed_files", lambda: here)
    # Its name needs no word such as font beside it, since the computer has it.
    answer = propose("body fraunces")
    assert answer["directions"][0]["brand"]["preferred_body"] == "Fraunces"
    assert answer["notes"][0].startswith("Fraunces is on this computer. brand-fonts --copy")


def test_the_command_the_agent_and_the_studio_say_the_same(tmp_path, monkeypatch, capsys):
    assert main(["brand-suggest", BRIEF]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert agent.layout_brands(brief=BRIEF) == printed
    assert gallery("examples/edition", tmp_path / "ideas", [1], suggestions=printed)["notes"]
    gallery("examples/edition", tmp_path / "studio", [1])
    revision = (tmp_path / "studio/revision.txt").read_text(encoding="utf-8")
    with server("examples/edition", tmp_path / "studio") as web:
        threading.Thread(target=web.serve_forever, daemon=True).start()
        body = dict(action="suggest", revision=revision, brief=BRIEF)
        head = {"Content-Type": "application/json", "Origin": "http://" + web.address}
        request = Request(web.url + "brand", json.dumps(body).encode(), head)
        with urlopen(request) as answer:
            assert json.loads(answer.read()) == printed
        web.shutdown()
