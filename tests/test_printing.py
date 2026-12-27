"""What reaches the printer: the direction and colours of pictures, bands at the edge of the
page, jackets, approval, and the check that compares two proofs word by word."""

import json
import shutil
import struct
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageCms, ImageDraw
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader

from kernfinch import pictures
from kernfinch.edition import pressprofile as press
from kernfinch.edition import publishing, reproof
from kernfinch.edition.idml import export_book
from kernfinch.edition.intake import ingest
from kernfinch.edition.masters import furniture
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.production import Binding, cover
from kernfinch.edition.proofreview import review_form
from kernfinch.edition.readiness import accessibility
from kernfinch.edition.source import Source
from kernfinch.edition.words import Word, align, compare_words, extract, trace

ROOT = Path(__file__).resolve().parents[1]
TEXT = "Some words about the quay at low water, and the boats that lie there on the sand. "


def book(tmp_path, text, name="book", **design):
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / name)
    (root / "art").mkdir(exist_ok=True)
    (root / "manuscript/02_marks.md").write_text(f"# The quay {{#marks}}\n\n{text}\n")
    system = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**system, **design}))
    return root


def art(slot, layout="half", alt="Boats on the sand below a wall."):
    return f'\n\n:::art {{slot="{slot}" layout="{layout}" alt="{alt}"}}\n:::\n\n'


def camera(path, turn=6):
    """A photograph saved on its side, as phones do: its red edge is the real top."""
    im = Image.new("RGB", (1600, 1000), (200, 200, 200))
    edge = {3: (0, 800, 1600, 1000), 6: (0, 0, 320, 1000), 8: (1280, 0, 1600, 1000)}[turn]
    ImageDraw.Draw(im).rectangle(edge, fill=(255, 0, 0))
    exif = Image.Exif()
    exif[274] = turn
    im.save(path, exif=exif)
    return path


def swapped():
    """An RGB colour profile in which red and green have changed places."""
    data = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    count = struct.unpack(">I", data[128:132])[0]
    at = {bytes(data[k : k + 4]): k for k in range(132, 132 + 12 * count, 12)}
    red, green = at[b"rXYZ"] + 4, at[b"gXYZ"] + 4
    data[red : red + 8], data[green : green + 8] = data[green : green + 8], data[red : red + 8]
    # Its own name, so that nothing takes it for sRGB.
    return bytes(data).replace("sRGB".encode("utf-16-be"), "Swap".encode("utf-16-be"))


def greys():
    """A small colour profile for grey pictures, with a gamma of 1.0."""
    name = b"Test grey\0"
    tags = {
        b"desc": b"desc" + bytes(4) + struct.pack(">I", len(name)) + name + bytes(78),
        b"wtpt": b"XYZ " + bytes(4) + struct.pack(">3i", 63190, 65536, 54061),
        b"kTRC": b"curv" + bytes(4) + struct.pack(">IH", 1, 256) + bytes(2),
        b"cprt": b"text" + bytes(4) + b"None\0\0\0\0",
    }
    table, body, start = b"", b"", 128 + 4 + 12 * len(tags)
    for key, data in tags.items():
        data += bytes(-len(data) % 4)
        table += key + struct.pack(">II", start + len(body), len(data))
        body += data
    header = struct.pack(
        ">I4sI4s4s4s", start + len(body), b"", 0x02400000, b"mntr", b"GRAY", b"XYZ "
    )
    header += struct.pack(">6H", 2026, 1, 1, 0, 0, 0) + b"acsp" + bytes(28)
    header += struct.pack(">3i", 63190, 65536, 54061)
    return header.ljust(128, b"\0") + struct.pack(">I", len(tags)) + table + body


def colours(folder, key):
    """The colour of the middle and near the top of a picture on its page."""
    report = json.loads((folder / "report.json").read_text())
    (row,) = [a for a in report["art"] if a["key"] == key]
    x, y, w, h = row["frame"]
    bleed = report["design"]["bleed_mm"] * 72 / 25.4
    with pdfium.PdfDocument(folder / "interior.pdf") as pdf:
        im = pdf[row["page"] - 1].render(scale=1).to_pil().convert("RGB")
    across = int(x + w / 2 + bleed)
    return [im.getpixel((across, int(bleed + v))) for v in (y + h / 2, y + h * 0.06)]


# Pictures -----------------------------------------------------------------------------------


@pytest.mark.parametrize("turn", [3, 6, 8])
@pytest.mark.parametrize("kind", ["jpg", "png"])
def test_a_photograph_saved_on_its_side_prints_upright(tmp_path, turn, kind):
    root = book(tmp_path, TEXT + art("quay") + TEXT)
    camera(root / f"art/quay.{kind}", turn)
    assert produce(root, tmp_path / "out")["ok"]
    middle, top = colours(tmp_path / "out", "quay")
    assert min(middle) > 180 and top[0] > 230 and max(top[1:]) < 40


def test_an_upright_photograph_is_used_as_it_is(tmp_path):
    root = book(tmp_path, TEXT + art("quay") + TEXT)
    Image.new("RGB", (1600, 1000), "red").save(root / "art/quay.jpg")
    source = compose_edition(root)[0].s
    assert source.asset("quay") == root / "art/quay.jpg"


def test_a_picture_keeps_the_colours_of_its_own_profile(tmp_path):
    root = book(tmp_path, TEXT + art("quay") + TEXT)
    Image.new("RGB", (1600, 1000), (220, 30, 30)).save(root / "art/quay.png", icc_profile=swapped())
    assert produce(root, tmp_path / "out")["ok"]
    middle, _ = colours(tmp_path / "out", "quay")
    assert middle[1] > 200 and middle[0] < 60


def test_pictures_in_srgb_do_not_change():
    im = Image.new("RGBA", (4, 4), (220, 30, 30, 90))
    im.info["icc_profile"] = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert pictures.in_srgb(im) is im and pictures.upright(im) is im
    im.info["icc_profile"] = b"not a profile"
    assert pictures.in_srgb(im) is im
    im.info["icc_profile"] = swapped()
    assert (
        pictures.in_srgb(im).getpixel((0, 0))[1] > 200
        and pictures.in_srgb(im).getpixel((0, 0))[3] == 90
    )


def test_grey_pictures_can_have_a_profile_for_greys():
    from kernfinch.edition.color import PressColor

    data = greys()
    im = Image.new("L", (4, 4), 128)
    im.info["icc_profile"] = data
    # Half the light, which sRGB writes as 188.
    assert pictures.in_srgb(im).getpixel((0, 0)) == pytest.approx((188, 188, 188), abs=2)
    printer = SimpleNamespace(sources={"Test grey": 0}, srgb=ImageCms.createProfile("sRGB"))
    printer.normalize = lambda profile: PressColor._source_transform(printer, profile)
    out = PressColor.working_rgb(printer, im.convert("RGB"), data, "quay", True)
    assert out.getpixel((0, 0)) == pytest.approx((188, 188, 188), abs=2)


# The page and the wrap -------------------------------------------------------------------------


def test_a_diagram_keeps_its_spaces_and_upright_letters_in_indesign(tmp_path):
    root = book(tmp_path, f"{TEXT}\n\n:::verse {{diagram=1}}\n| Bell   | 3 |\n|  Lamp  | 4 |\n:::")
    from zipfile import ZipFile

    data, _ = export_book(root)
    (tmp_path / "book.idml").write_bytes(data)
    with ZipFile(tmp_path / "book.idml") as z:
        stories = [z.read(n).decode() for n in z.namelist() if n.startswith("Stories/")]
    (story,) = [s for s in stories if "Lamp" in s]
    assert "<Content>| Bell   | 3 |</Content>" in story
    assert "<Content>|  Lamp  | 4 |</Content>" in story


# Approval ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, slots",
    [
        (TEXT + art("quay", "spread") + TEXT, ["quay"]),
        (TEXT + "See page {{page:sand}}.\n\n" + TEXT + "{#sand}", []),
    ],
    ids=["a picture across two pages", "a reference to a paragraph"],
)
def test_ordinary_content_does_not_hold_a_book(tmp_path, text, slots):
    root = book(tmp_path, text)
    for slot in slots:
        Image.effect_mandelbrot((2600, 1800), (-2, -1.5, 1, 1.5), 30).save(root / f"art/{slot}.png")
    assert produce(root, tmp_path / "out")["ok"]
    report = json.loads((tmp_path / "out/report.json").read_text())
    empty = {p["number"] for p in report["pages"] if p["kind"] == "blank"}
    result = accessibility(tmp_path / "out/interior.pdf", empty)
    assert result["findings"] == [] and result["uncovered"] == []
    if slots:
        assert result["counts"]["Figure"] == 1


def test_a_proof_made_from_a_draft_can_be_revised(tmp_path):
    (tmp_path / "plates").mkdir()
    Image.new("RGB", (1920, 1560), "brown").save(tmp_path / "plates/Wind.jpg")
    (tmp_path / "s.md").write_text("# Crossing\n\nWind on the river.\n\nThe end.\n")
    root = tmp_path / "book"
    ingest([tmp_path / "s.md"], root, "Night", illustrations=tmp_path / "plates")
    revision = compose_edition(root)[1]["revision"]
    produce(root, tmp_path / "proof", design=dict(base_revision=revision, body=10.8))
    answers = review_form(json.loads((tmp_path / "proof/report.json").read_text()))
    answers["notes"]["0"] = dict(decision="keep", approved=True, comment="", alt="A sailboat.")
    result = reproof.revise(root, tmp_path / "proof", tmp_path / "next", answers=answers)
    assert result["changes"]
    design = json.loads((tmp_path / "next/design.json").read_text())
    assert design["body"] == 10.8 and "base_revision" not in design


# Words ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "before, after",
    [
        ("1.5", "15"),
        ("+5", "-5"),
        ("$1,250", "£12.50"),
        ("½", "12"),
        ("3:15", "31:5"),
        ("-10", "10"),
    ],
)
def test_a_changed_number_is_a_changed_word(before, after):
    left, right = (
        [Word(w, 1, [0, 0, 0, 0]) for w in f"Take the {n} from the old box".split()]
        for n in (before, after)
    )
    assert [k for k, *_ in align(left, right)].count("same") == 6


def test_the_same_number_can_have_other_punctuation_around_it():
    def words(text):
        return [Word(w, 1, [0, 0, 0, 0]) for w in text.split()]

    left = words("Pay “12” now, or 3–5 later (at 12-foot) by 7.")
    right = words('Pay "12", now or 3-5 later at 12foot by 7')
    assert {k for k, *_ in align(left, right)} == {"same"}


def test_the_word_check_lists_what_it_did_not_check(tmp_path):
    note = "The tide[^salt] turns.\n\n:::dm\nKeep the lamp lit.\n\nCount the boats.\n:::\n\n"
    stats = ":::statblock {page=flow}\nname: The Warden\ntype: Small beast\nHit Points: 9\n:::"
    root = book(tmp_path, f"{TEXT}\n\n{note}{stats}\n\n[^salt]: It is salt.")
    out = tmp_path / "out"
    produce(root, out)
    report = json.loads((out / "report.json").read_text())
    rows = trace(root, report, extract(out / "interior.pdf"))
    of = {}
    for row in rows:
        of.setdefault(row["kind"], []).append(row["status"])
    assert of["statblock"] == ["not checked"] and of["footnote"] == ["found"]
    assert of["dm"] == ["found", "found"] and set(of["body"]) == {"found"}
    summary = compare_words(
        out / "interior.pdf", out / "interior.pdf", tmp_path / "words", root, out / "report.json"
    )
    assert summary["trace"]["not checked"] >= 1 and summary["trace"]["found"] >= 6


@pytest.mark.parametrize("overscan", [None, 0])
def test_a_job_for_a_jacket_uses_the_pages_of_its_printer(tmp_path, overscan):
    """The pages of a case or jacket are those made for its printer. Without a picture that
    reaches past the cut there are none, and the job has to wait."""
    from test_production29 import paper

    (tmp_path / "s.md").write_text(
        "# Departure\n\nThe bird flew over the hill.\n\n# Arrival\n\nIt came home.\n"
    )
    root = tmp_path / "book"
    ingest([tmp_path / "s.md"], root, "A Journey", "Test")
    Image.effect_mandelbrot((2600, 3600), (-2, -1.5, 1, 1.5), 30).save(root / "art/hill.png")
    path = root / "manuscript/chapter1.md"
    path.write_text(path.read_text() + art("hill", "frontispiece"))
    if overscan is not None:
        system = json.loads((root / "system.json").read_text())
        (root / "system.json").write_text(json.dumps({**system, "overscan_mm": overscan}))
    # The project as it is now is the one that was read in.
    source, record = Source(root), json.loads((root / "intake.json").read_text())
    source.asset("hill")
    record |= dict(project=source.hashes, art=1)
    (root / "intake.json").write_text(json.dumps(record))
    spec = dict(id="book", project="book", brand="lamplight", template="hearth")
    spec["binding"] = dict(profiles=["ingram"])
    (tmp_path / "catalog.json").write_text(json.dumps(dict(books=[spec])))
    library = tmp_path.resolve() / "library"
    publishing.create(tmp_path / "catalog.json", library)
    stock = paper(binding="jacket", printer="ingram", fold_tolerance_mm=0.4)
    (tmp_path / "stock.json").write_text(stock.model_dump_json())
    job = press.prepare(library, "book", "ingram", tmp_path / "job", tmp_path / "stock.json")
    made = library / "books/book/000001/production/printers/ingram/interior.pdf"
    assert made.exists() == (overscan is None)
    if made.exists():
        assert "Missing interior" not in job["holds"]
        assert job["interior"]["sha256"] == publishing.digest(made.read_bytes())
    else:
        assert "Missing interior" in job["holds"] and job["interior"] is None


@pytest.mark.parametrize("treatment", ["poster", "panorama", "celestial"])
def test_the_front_of_a_jacket_ends_at_its_fold(treatment):
    from test_production21 import ROOT as demo
    from test_production21 import recipe

    e, _ = publishing.compose_edition(demo, recipe().patch())
    settings = Binding(treatment=treatment)
    d = settings.dimensions("collector", e.d.trim_mm, len(e.pages))
    front = ImageReader(Image.new("RGB", (1100, 700), "#c02040"))
    data, _ = cover(e, "collector", d, settings, front)
    with pdfium.PdfDocument(data) as pdf:
        im = pdf[0].render(scale=2).to_pil().convert("RGB")
    # Beside the fold the flap has its own colour from top to bottom.
    fold = (d["front_x"] + d["panel_w"]) * 72 / 25.4 * 2
    for y in (12, im.height // 4, im.height // 2, im.height - 12):
        assert im.getpixel((int(fold + 5), y)) == im.getpixel((int(fold + 40), y))
    # The front reaches its edge.
    assert im.getpixel((int(fold - 5), 12)) != im.getpixel((int(fold + 5), 12))


def test_a_band_at_the_edge_of_the_page_reaches_the_bleed():
    from test_production21 import ROOT as demo
    from test_production21 import recipe

    plan = recipe()
    width = compose_edition(demo, plan.patch())[0].W
    band = dict(x=0, y=0, w=width, h=12, kind="rule", color="accent", mirror=False)
    inner = dict(x=60, y=15, w=100, h=1, kind="rule", color="accent", mirror=False)
    values = plan.model_dump()
    values["builder"]["components"] |= dict(band=band, inner=inner)
    for master in values["builder"]["masters"]:
        master["parts"] += ["band", "inner"]
    e, _ = compose_edition(demo, type(plan).model_validate(values).patch())
    page = next(p for p in e.pages if p.kind == "continuation" or p.kind == "chapter")
    marks = [
        tuple(round(v, 2) for v in op[1:5])
        for op in furniture(e, page, e.s.recipe.builder).ops
        if op[0] == "rect"
    ]
    b = round(e.b, 2)
    assert (-b, -b, round(e.W + 2 * e.b, 2), round(12 + e.b, 2)) in marks
    assert (60, 15, 100, 1) in marks


def test_a_ticket_prints_a_title_in_any_letters():
    from io import BytesIO

    from kernfinch.edition.samples import ticket

    row = dict(
        proof_id="a" * 64, trim_mm=[152.4, 228.6], geometry=dict(spine=9.0), inspect_pages=[1]
    )
    row |= dict(name="KDP", pages=24, bleed_mm=3.175, issues=[], wrap_sha256="b" * 64)
    title = "Łódź przy Świetle"
    text = PdfReader(BytesIO(ticket(title, row))).pages[0].extract_text()
    assert title in text
