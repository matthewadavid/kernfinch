"""Page preservation, manuscript diagnostics and offline inspection on synthetic books."""

import json
from collections import Counter
from types import SimpleNamespace as NS
from zipfile import ZipFile

import pytest
from test_book_idml import LONG, copy, first_chapter, frames, parts
from test_production24 import grid, para, word

from kernfinch import docx, server
from kernfinch.cli import dispatch, parse
from kernfinch.edition import bound, completion, publishing, remedy
from kernfinch.edition.idml import export_book
from kernfinch.edition.intake import ingest
from kernfinch.edition.paragraph import repair_cache
from kernfinch.edition.qualification import qualify
from kernfinch.edition.samples import records
from kernfinch.edition.source import Source
from kernfinch.edition.spreadedit import Edits
from kernfinch.edition.templates import plan
from kernfinch.model import LayoutError, digest


def test_editable_story_per_proof_page(tmp_path):
    book = copy(tmp_path)
    chapter = first_chapter(book)
    chapter.write_text(chapter.read_text() + "\n\n" + LONG * 125)
    data, report = export_book(book, preserve_pages=True)
    assert report["pagination"] == "page-local" and report["facing_pages"]
    _, trees = parts(data)
    threads = Counter(
        f.get("ParentStory") for f in frames(trees).values() if f.get("Self").startswith("th")
    )
    assert len(threads) >= 3 and max(threads.values()) == 1
    assert (
        sum((s.text or "").count("driver") for t in trees.values() for s in t.iter("Content"))
        == 125
    )
    continuation = [
        r
        for t in trees.values()
        for r in t.iter("ParagraphStyleRange")
        if r.get("BulletsAndNumberingListType") == "NoList" and r.get("DropCapCharacters") == "0"
    ]
    assert continuation and all(r.get("FirstLineIndent") == "0" for r in continuation)
    assert export_book(book)[1]["pagination"] == "threaded"


def test_preserved_pages_cli_is_independent_of_spreads(tmp_path):
    args = parse(
        [
            "export-idml",
            str(copy(tmp_path)),
            "--preserve-pages",
            "--out",
            str(tmp_path / "book.idml"),
        ]
    )
    assert args.preserve_pages and not args.single_pages
    assert dispatch(args)["pagination"] == "page-local"


def test_word_marks_are_accounted_for(tmp_path):
    f = word(tmp_path, para("Letter ███ ✂ ⚠ 32"))
    original = f.read_bytes()
    found = ingest([f], tmp_path / "project", "A letter", "Author")
    assert found["details"]["coverage"]["ordered_match"] and f.read_bytes() == original
    assert sorted(
        r["count"] for r in found["details"]["left_out"] if "Word symbol" in r["what"]
    ) == [1, 1, 3]


@pytest.mark.parametrize("mixed", [True, False])
def test_word_table_picture(tmp_path, mixed):
    picture = f'<w:p><w:r><w:drawing><a:blip xmlns:a="urn:test" xmlns:r="{docx.R[1:-1]}" r:embed="r1"/></w:drawing></w:r></w:p>'
    f = word(tmp_path, para("Open") + grid(picture, para("Cell" if mixed else "")) + para("Close"))
    with ZipFile(f, "a") as z:
        z.writestr(
            "word/_rels/document.xml.rels",
            '<Relationships><Relationship Id="r1" Target="media/image.png"/></Relationships>',
        )
        z.writestr("word/media/image.png", b"sample")
    rows, losses = docx.read(f, images=True)
    assert [r["role"] for r in rows] == ["body", "table" if mixed else "image", "body"]
    if mixed:
        assert rows[1]["rows"][0][1] == "Cell" and any(
            "left out" in item["what"] for item in losses
        )
    else:
        assert rows[1]["data"] == b"sample" and not any(
            "left out" in item["what"] for item in losses
        )


def sample(*rows, author="Test"):
    return NS(
        meta={"author": author},
        chapters=[
            (
                "chapter",
                "Title",
                [NS(kind=kind, text=text, src=f"c:{i}") for i, (kind, text) in enumerate(rows)],
            )
        ],
    )


def test_completion_location_and_byline():
    s = sample(
        ("h2", "Maps"),
        ("h2", "Credits"),
        ("body", "Illustrator TBD"),
        ("body", "[Artwork pending]"),
    )
    result = completion.scan(
        s, dict(brand=dict(imprint="Test"), sources={"c:2": [11, 12], "c:3": [15]})
    )
    assert result["counts"] == dict(
        imprint_byline=1, empty_section=1, unfinished_credit=1, pending_art=1
    )
    assert result["pages"] == [11, 12, 15]


def test_staff_credits_in_draft():
    s = sample(("body", "Folklore editor: Commissioning pending"), ("body", "Consultant: TBD"))
    assert completion.scan(s)["counts"] == {"unfinished_credit": 2}


def test_readiness_text_does_not_edit_narrative():
    s = sample(
        ("body", "He expected the coded map to come by post."),
        ("h2", "Maps"),
        ("body", "Inside the keep."),
    )
    assert not completion.scan(s)["findings"]


def test_manuscript_check_both_interfaces(tmp_path, monkeypatch):
    book = copy(tmp_path)
    f = first_chapter(book)
    f.write_text(f.read_text() + "\n\nProduction note: obtain permission\n\nTODO here.\n")
    before = f.read_bytes()
    monkeypatch.setattr(server, "edition_root", book)
    result = dispatch(parse(["manuscript-check", str(book)]))
    assert result == server.layout_manuscript_check()
    assert result["counts"]["production_note"] == result["counts"]["placeholder"] == 1
    assert f.read_bytes() == before


def test_polish_only_unlocked_prose(tmp_path):
    src = Source(copy(tmp_path))
    with pytest.raises(LayoutError, match="unlocked"):
        Edits(polish=["gone"]).apply(src)
    key = next(b.src for _, _, seq in src.chapters for b in seq if b.kind == "body")
    src.design.keep_breaks.append(key)
    with pytest.raises(LayoutError, match="unlocked"):
        Edits(polish=[key]).apply(src)


def test_repair_cache_released_on_failure(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        assert repair_cache.get() == {}
        raise ValueError("stop")

    monkeypatch.setattr(remedy, "visual_pass", fail)
    with pytest.raises(ValueError, match="stop"):
        remedy.repair_plan(tmp_path, plan("hearth"))
    assert repair_cache.get() is None


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    base = tmp_path_factory.mktemp("sample")
    f = base / "story.md"
    f.write_text("# Departure\n\nAs the sun set, the bird flew over the hill.")
    ingest([f], base / "book", "A Journey", "Test")
    cfg = base / "catalog.json"
    cfg.write_text(
        json.dumps(
            dict(
                books=[
                    dict(
                        id="book",
                        project="book",
                        brand="lamplight",
                        template="hearth",
                        binding=dict(profiles=["bookvault"]),
                    )
                ]
            )
        )
    )
    library = base / "library"
    publishing.create(cfg, library)
    result = qualify(library, base / "out")
    path = result["books"]["book"]["profiles"]["bookvault"]["packet"]["path"]
    return library, base / "out" / path


def test_empty_form_never_records(kit, tmp_path):
    library, packet = kit
    with ZipFile(packet) as z:
        assert json.loads(z.read("Inspection/review.schema.json"))["title"] == "Review"
        assert json.loads(z.read("Inspection/specs.json"))["wrap_sha256"] == digest(
            z.read("Proof/wrap.pdf")
        )
        path = tmp_path / "review.json"
        path.write_bytes(z.read("Inspection/review.json"))
    r = dispatch(parse(["bound-check", str(library), str(path)]))
    assert not r["recorded"] and r["holds"] and r["assessment"] is None
    with pytest.raises(LayoutError):
        bound.inspect(library, path, True)


@pytest.fixture
def review(kit):
    _, packet = kit
    with ZipFile(packet) as z:
        form = json.loads(z.read("Inspection/review.json"))
        target = json.loads(z.read("Inspection/specs.json"))
    spec = {name: target[name] for name in ("pages", "trim_mm", "spine_mm", "binding")}
    spec.update(
        template_reference="Synthetic", stock="Example", trim_tolerance_mm=1, spine_tolerance_mm=0.5
    )
    form["specification"] = spec
    form["observation"] = dict(
        printer=form["printer"],
        proof_id=form["proof_id"],
        reviewer="Tester",
        sample="Test",
        stock="Example",
        width_mm=spec["trim_mm"][0],
        height_mm=spec["trim_mm"][1],
        spine_mm=spec["spine_mm"],
        trim_tolerance_mm=1,
        spine_tolerance_mm=0.5,
        edge="pass",
        registration="pass",
        color="unchecked",
        sequence="pass",
        binding="pass",
    )
    return form


@pytest.mark.parametrize("field,value", [("trim_mm", [1, 1]), ("spine_mm", 120), ("pages", 988)])
def test_spec_must_match_export(kit, review, tmp_path, field, value):
    review["specification"][field] = value
    f = tmp_path / "form"
    f.write_text(json.dumps(review))
    dry_run = bound.inspect(kit[0], f)
    assert dry_run["holds"] and dry_run["assessment"] is None
    with pytest.raises(LayoutError):
        bound.inspect(kit[0], f, True)


@pytest.mark.parametrize("field", ["revision", "proof_id", "stock", "binding"])
def test_wrong_sample_rejected(kit, review, tmp_path, field):
    if field == "stock":
        review["observation"][field] = "Other"
    elif field == "binding":
        review["specification"][field] = "Hardback"
    else:
        review[field] = "1" * 64
    f = tmp_path / "form"
    f.write_text(json.dumps(review))
    with pytest.raises(ValueError):
        bound.inspect(kit[0], f, True)


def test_measurement_is_local_and_keeps_its_supplier_spec(kit, review, tmp_path):
    library, _ = kit
    f = tmp_path / "form"
    f.write_text(json.dumps(review))
    assert bound.inspect(library, f)["physical"] == "Incomplete"
    review["observation"]["height_mm"] += 3
    f.write_text(json.dumps(review))
    result = bound.inspect(library, f, True)
    assert result["recorded"] and result["physical"] == "Rework"
    assert (
        records(publishing.entries(library, "book")[-1])[0]["specification"]
        == review["specification"]
    )
