"""What people are told: live pages answer in plain words, errors name the right picture and
file, a brief says what it did not understand, and new parts in the builder have room."""

import json
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image
from pydantic import ValidationError

import kernfinch
from kernfinch.branding import branded
from kernfinch.cli import main
from kernfinch.edition import builder, workbench
from kernfinch.edition.artdirector import propose
from kernfinch.edition.brands import Brand, catalog
from kernfinch.edition.brands import propose as directions
from kernfinch.edition.editor import server
from kernfinch.edition.masters import Grid, Layout, Part
from kernfinch.edition.printpdf import compose_edition
from kernfinch.edition.templates import Plan, library
from kernfinch.failures import unfit
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "examples/edition"
LAMP = catalog()["lamplight"]
PAGES = ROOT / "src/kernfinch/edition"
PROSE = "The ferry crossed at noon and the bell rang twice for the last of the boats. " * 10


# Live pages ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ask(tmp_path_factory):
    """Send one request to a live builder. Returns the status and the answer."""
    folder = tmp_path_factory.mktemp("live") / "builder"
    revision = workbench.workspace(BOOK, folder)["revision"]
    with server(BOOK, folder) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()

        def send(body, path="builder"):
            if isinstance(body, dict):
                body = {"revision": revision, **body}
            headers = {"Content-Type": "application/json", "Origin": "http://" + http.address}
            request = Request(http.url + path, json.dumps(body).encode(), headers)
            try:
                with urlopen(request, timeout=30) as answer:
                    return answer.status, json.loads(answer.read())
            except HTTPError as error:
                return error.code, json.loads(error.read())

        yield send
        http.shutdown()


def changed(design, path, value):
    design = json.loads(json.dumps(design))
    *steps, last = path.split(".")
    part = design
    for step in steps:
        part = part[step]
    part[last] = value
    return design


@pytest.mark.parametrize(
    "path, value, message",
    [
        ("builder.grid.inner", 5, "inner must be 20 or more (in builder.grid)"),
        ("template.parts.gutter", 50, "gutter must be 32 or less (in template.parts)"),
        ("builder.components.number.size", None, "size must be a number (in builder.compo"),
        ("builder.name", "", "name must not be empty (in builder)"),
        ("builder.components.number.h", 2, "Increase text frame size (in builder.components"),
        ("brand.style.ink", "blue", "ink must be a color such as #1A2B3C (in brand.style)"),
        ("zap", 1, "zap is not a setting here"),
    ],
)
def test_a_setting_that_does_not_fit_is_named_in_plain_words(ask, path, value, message):
    design = builder.draft(BOOK, "A classic literary book", LAMP).patch()
    body = dict(action="proof", design=changed(design, path, value), page=4, sheet=None)
    status, answer = ask(body)
    assert status == 422
    assert answer["message"].startswith(message)
    assert "\n" not in answer["message"] and "type=" not in answer["message"]


@pytest.mark.parametrize(
    "body, message",
    [
        ([1, 2], "Send a JSON object"),
        ("text", "Send a JSON object"),
        ({}, "The request has no action"),
        ({"action": "proof"}, "The request has no design"),
    ],
)
def test_a_request_of_the_wrong_shape_is_not_an_internal_error(ask, body, message):
    status, answer = ask(body)
    assert (status, answer["code"], answer["message"]) == (422, "request", message)


def test_the_first_of_several_faults_is_told_with_their_number():
    with pytest.raises(ValidationError) as caught:
        Grid(inner=5, outer=500, guides=2.5)
    assert unfit(caught.value) == "inner must be 20 or more, and 2 more"


def test_a_brand_with_a_fault_is_described_in_the_studio():
    with pytest.raises(ValidationError) as caught:
        Brand.model_validate(changed(LAMP.model_dump(), "imprint", ""))
    assert unfit(caught.value) == "imprint must not be empty"


# Earlier reports -----------------------------------------------------------------------------


@pytest.mark.parametrize("content", ["[1, 2]", '{"title": "x"}', '{"page_count": "4"}'])
@pytest.mark.parametrize("command", ["brand-kit", "template-impact", "check-brand"])
def test_a_file_that_is_not_a_report_is_refused_by_name(tmp_path, capsys, command, content):
    file = tmp_path / "wrong.json"
    file.write_text(content)
    out = tmp_path / "kit"
    status = main(
        {
            "brand-kit": ["brand-kit", "lamplight", "--root", str(BOOK), "--out", str(out)],
            "template-impact": ["template-impact", "hearth", str(BOOK)],
            "check-brand": ["check-brand", "lamplight"],
        }[command]
        + ["--report" if command == "check-brand" else "--baseline", str(file)]
    )
    error = json.loads(capsys.readouterr().out)["error"]
    assert status == 2 and not out.exists()
    assert error["message"] == "wrong.json is not the report.json of a built edition"


def test_a_comparison_needs_a_project(tmp_path, capsys):
    file = tmp_path / "report.json"
    file.write_text("{}")
    out = tmp_path / "kit"
    assert main(["brand-kit", "lamplight", "--out", str(out), "--baseline", str(file)]) == 2
    assert "--root" in json.loads(capsys.readouterr().out)["error"]["message"]


# Pictures ------------------------------------------------------------------------------------


def book(tmp_path, text):
    root = shutil.copytree(BOOK, tmp_path / "book")
    (root / "manuscript/02_marks.md").write_text("# The wall {#marks}\n\n" + text)
    (root / "art").mkdir(exist_ok=True)
    for name in ("wall", "copy"):
        Image.new("RGB", (900, 1200), (70, 96, 110)).save(root / f"art/{name}.png")
    return root


def picture(slot, layout, attrs=""):
    return f'::: art {{slot="{slot}" layout="{layout}" {attrs}}}\nThe wall.\n:::\n\n'


def refused(root):
    with pytest.raises(LayoutError) as caught:
        compose_edition(root)
    return caught.value.detail


@pytest.mark.parametrize("layouts", [("half", "half"), ("cameo", "cameo"), ("half", "spread")])
def test_a_picture_used_twice_says_so_and_a_copy_works(tmp_path, layouts):
    first, second = layouts
    text = f"{PROSE}\n\n{picture('wall', first)}{PROSE}\n\n## Later\n\n{PROSE}\n\n"
    detail = refused(book(tmp_path / "a", text + picture("wall", second) + PROSE))
    assert 'The picture "wall" is used 2 times: 02_marks:5, 02_marks:15.' in detail["message"]
    assert "under another name" in detail["message"]
    assert detail["source"] == "02_marks:15"
    root = book(tmp_path / "b", text + picture("copy", second) + PROSE)
    assert not compose_edition(root)[1]["issues"]


@pytest.mark.parametrize(
    "attrs, beside, code",
    [('wrap="blob"', PROSE, "wrap"), ('side="top"', PROSE, "wrap"), ("", PROSE * 12, "overset")],
)
def test_an_error_beside_a_wrapped_picture_names_the_picture(tmp_path, attrs, beside, code):
    text = f"{PROSE}\n\n{PROSE}\n\n{picture('wall', 'cameo', attrs)}{beside}\n\n{PROSE}\n"
    root = book(tmp_path, text)
    detail = refused(root)
    assert (detail["code"], detail["source"]) == (code, "02_marks:7")


def test_an_error_in_the_text_beside_a_picture_names_the_text(tmp_path):
    root = book(tmp_path, f"{PROSE}\n\n{picture('wall', 'cameo')}{PROSE} 漢\n\n{PROSE}\n")
    assert refused(root)["source"] == "02_marks:9"


# Briefs --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "brief, sizes",
    [
        ("gutter 14 pt", {"gutter": 14}),
        ("gutter: 14 pt", {"gutter": 14}),
        ("a 14-pt gutter", {"gutter": 14}),
        ("top 20 mm bottom 25 mm", {"top": 56.693, "bottom": 70.866}),
        ("20 mm top 25 mm bottom", {"top": 56.693, "bottom": 70.866}),
        ("inner margin of 2 cm, outer 0.75 inches", {"inner": 56.693, "outer": 54}),
        ("columns 2 gutter 14 pt", {"gutter": 14}),
        ("8 guides and step 6", {"guides": 8, "step": 6}),
    ],
)
def test_sizes_are_read_before_and_after_their_names(brief, sizes):
    assert builder.measures(builder.spoken(brief)) == sizes


@pytest.mark.parametrize(
    "brief, left",
    [
        ("A classic literary book", []),
        ("Please make a book with two columns.", []),
        ("Two column adventure with a rail opener, indexed pages and gutter 12.5 pt", []),
        ("A gothic novel with a 14 pt gutter and 3 columns", ["3 columns"]),
        ("Classic novel in three columns", ["three columns"]),
        ("Quiet novel in 12 columns", ["12 columns"]),
        ("1920s historical novel", ["1920s"]),
        ("Gothic, running heads in Red", ["running heads in Red"]),
        ("Black and white pictures, two columns", ["Black and white pictures"]),
        ("A gutter of about 14 pt", ["gutter of about 14 pt"]),
        ("Classic novel in red", ["red"]),
        ("Gothic novel with quiet folios and no running heads", []),
        ("A science-fiction field manual", ["science-fiction"]),
        ("A quiet tale. Two columns; no divider", []),
    ],
)
def test_a_brief_lists_what_it_did_not_understand(brief, left):
    assert builder.ignored(brief) == left
    assert builder.ignored(brief, "apple") == []


def test_twelve_columns_are_not_two():
    assert builder.draft(BOOK, "A classic novel in 12 columns").template.parts.columns == 1


@pytest.mark.parametrize("key", [k for k, t in library().items() if t.parts])
def test_the_brief_the_builder_opens_with_gives_the_same_design(key):
    parts = library()[key].parts
    brief = (
        f"{library()[key].name} with {'two columns' if parts.columns == 2 else 'one column'}, "
        f"{parts.opener} opening, {parts.alignment} aligned headings and gutter {parts.gutter} pt."
    )
    recipe = builder.draft(BOOK, brief)
    assert (recipe.template.key, recipe.template.parts) == (key, parts)
    assert builder.ignored(brief) == []


def test_every_way_to_give_a_brief_says_what_was_left_out(ask, capsys):
    brief = "Gothic novel, 14 pt gutter, 3 columns"
    status, answer = ask(dict(action="draft", brief=brief))
    assert status == 200 and answer["ignored"] == ["3 columns"]
    assert Plan.model_validate(answer["design"]).template.parts.gutter == 14
    assert main(["template-create", str(BOOK), brief]) == 0
    printed = capsys.readouterr()
    assert printed.err == "Not understood in the brief: 3 columns\n"
    assert Plan.model_validate(json.loads(printed.out)).template.key == "gothic"
    current = builder.draft(BOOK, "A classic literary book", LAMP)
    first, *others = propose(BOOK, current, brief)
    assert first["reason"].endswith("Not understood: 3 columns.")
    assert not any("understood" in row["reason"] for row in others)


def test_brand_directions_say_when_the_brief_points_nowhere():
    reasons = [d["reason"][0] for d in directions("zebra crossing")["directions"]]
    assert reasons == ["Nothing in the brief points here"] * 3
    best = directions("a haunted gothic ghost story")["directions"][0]
    assert best["reason"][0] == "Brief matches ghost, gothic, haunted, story"


# Pages ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["builder.html", "templates.html"])
def test_pages_show_the_version_of_the_program(name):
    page = branded(PAGES / name)
    assert kernfinch.__version__ in page
    assert "KERNFINCH_VERSION" not in page
    assert "Kernfinch 1." not in page and "<small>1." not in page


PLACE = """
const [layout_, data, wanted] = JSON.parse(require('fs').readFileSync(0));
const layout = () => layout_, items = () => layout_.components;
SCRIPT
const added = [];
for (const q of wanted) {
  const free = clear(q) ? q : room(q);
  if (!free) break;
  const id = 'new' + added.length;
  items()[id] = free; added.push(id);
  layout_.masters.push({name: id, pages: 'all', parts: [id]});
}
console.log(JSON.stringify([layout_, added.length]));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
@pytest.mark.parametrize("theme", ["classic", "indexed", "editorial", "quiet"])
def test_new_parts_in_the_builder_have_room(theme):
    w, h, grid = builder.geometry(BOOK)
    edge = 5 * 72 / 25.4
    layout = builder.parents("Test", w, h, grid, theme)
    kinds = ["label", "running", "rule", "label", "section", "imprint", "rule", "book"] * 3
    wanted = [
        Part(
            kind=k,
            text="New label" if k == "label" else "",
            x=grid.inner,
            y=8,
            w=80 if k == "rule" else 172,
            h=1 if k == "rule" else 16,
        ).model_dump()
        for k in kinds
    ]
    page = (PAGES / "builder.html").read_text()
    script = page[page.index("function clear(") : page.index("function insert(")]
    given = [layout.model_dump(), dict(width=w, height=h, edge=edge), wanted]
    result = subprocess.run(
        ["node", "-e", PLACE.replace("SCRIPT", script)],
        input=json.dumps(given),
        capture_output=True,
        text=True,
        check=True,
    )
    filled, count = json.loads(result.stdout)
    assert 3 <= count < len(wanted)  # It stops when the margins are full.
    filled = Layout.model_validate(filled)
    for number in (3, 4):
        for kind in ("chapter", "continuation"):
            placed = filled.placed(number, kind, w, h, filled.grid)  # Refuses any overlap.
            for key in placed.keys() - layout.components.keys():
                q = placed[key]
                assert q.kind == "rule" or min(q.y, h - q.y - q.h) >= edge


# Options that would do nothing ---------------------------------------------------------------


def told(capsys, *command):
    """Run a command that must fail, and return its error."""
    assert main([str(part) for part in command]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] != "internal", error
    return error


@pytest.mark.parametrize("height", ["nan", "inf"])
def test_a_height_that_is_not_a_number(capsys, height):
    assert told(capsys, "fit", ROOT / "examples/soundings.json", "last", height)["code"]


@pytest.mark.parametrize(
    "options",
    [
        ["--split"],
        ["--literary"],
        ["--no-front"],
        ["--short-page-lists"],
        ["--name", "story"],
        ["--after", "one"],
        ["--expected", "none.json"],
    ],
)
def test_import_options_that_need_a_book(tmp_path, capsys, options):
    error = told(capsys, "import-docx", tmp_path / "none.docx", *options)
    assert "--edition-root" in error["message"]
    assert error["options"] == [options[0].replace("--no-", "--")]


def test_options_for_something_else_are_refused(tmp_path, capsys):
    compare = ["compare", "one.pdf", "two.pdf", "--out", tmp_path / "out"]
    assert "--sample" in told(capsys, *compare, "--first", "3")["message"]
    export = ["export-idml", BOOK, "--out", tmp_path / "book.idml", "--root", tmp_path]
    assert "--root" in told(capsys, *export)["message"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("pages", ["a", "1,,2", "", "-1"])
def test_pages_that_are_not_numbers(tmp_path, capsys, pages):
    for command in ("spreads", "style-studio", "brand-studio"):
        error = told(capsys, command, BOOK, "--out", tmp_path / "out", f"--pages={pages}")
        assert error["code"] == "pages" and error["pages"] == pages


def test_a_template_setting_that_is_not_a_number(capsys):
    template = next(iter(library()))
    error = told(capsys, "template-plan", template, "--part", "columns=x")
    assert "columns" in error["message"] and error["value"] == "x"
