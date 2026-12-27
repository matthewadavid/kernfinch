import copy
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfReader

from kernfinch.compose import compose
from kernfinch.model import Document, LayoutError, strict_load
from kernfinch.operations import Batch, edit, fit, starter
from kernfinch.output import proof, publish, raster, verify
from kernfinch.typography import measure, shape

ROOT = Path(__file__).resolve().parents[1]


def layout(data):
    return compose(Document.model_validate(data))


def changed(doc, **props):
    return edit(doc, Batch(revision=doc.revision, edits=[dict(kind="item", id="body", set=props)]))


def manuscript(text):
    data = starter()
    data["stories"]["main"]["paragraphs"][0]["text"] = text
    return data


def codes(plan):
    return [i["code"] for i in plan.issues]


def test_starter_and_schema_match_checkout():
    assert json.loads((ROOT / "examples/starter.json").read_text()) == starter()
    for name, typ in [("document", Document), ("batch", Batch)]:
        assert json.loads((ROOT / f"schemas/{name}.json").read_text()) == typ.model_json_schema()


def test_schema_failures():
    for key, value in [("version", "0.2"), ("bleed", float("nan")), ("width", 0), ("foo", 1)]:
        with pytest.raises(ValidationError):
            Document.model_validate({**starter(), key: value})
    with pytest.raises(LayoutError, match="Repeated"):
        strict_load(b'{"name":0,"name":1}')
    with pytest.raises(LayoutError):
        strict_load(b'{"bleed":NaN}')


@pytest.mark.parametrize(
    "defect",
    [
        "parent",
        "style",
        "color",
        "story",
        "frame_order",
        "duplicate",
        "page",
        "columns",
        "empty_thread",
    ],
)
def test_references(defect):
    d = starter()
    page = d["pages"][0]
    items = page["items"]
    if defect == "parent":
        page["parent"] = "absent"
    if defect == "style":
        items[0]["style"] = "absent"
    if defect == "color":
        items[1]["fill"] = "absent"
    if defect == "story":
        items[2]["story"] = "absent"
    if defect == "frame_order":
        items[-1]["order"] = 2
    if defect == "duplicate":
        items[1]["id"] = "folio"
    if defect == "page":
        d["pages"].append(dict(id="opening", items=[]))
    if defect == "columns":
        items[-1].update(columns=4, gutter=120)
    if defect == "empty_thread":
        items.pop()
    with pytest.raises(ValidationError):
        layout(d)


@pytest.mark.parametrize(
    "text",
    [
        "東京",
        "hello\tworld",
        "مرحبا",
        "wide  space",
        "separate\nline",
        "emoji 🦊",
        "e\u0301",
        "\u202eleft",
        " bad",
    ],
)
def test_unsupported_input_fails_closed(text):
    with pytest.raises(LayoutError):
        layout(manuscript(text))


def test_missing_glyph_is_reported_where_it_occurs():
    from kernfinch.output import proof

    data = manuscript("A sign for \u024f and the rest of the line.")
    data["pages"][0]["items"][0]["text"] = "Title \u0108"
    plan = layout(data)
    missing = [i for i in plan.issues if i["code"] == "missing_glyph"]
    assert {(i["page"], i["item"], i["scalar"]) for i in missing} == {
        (1, "body", "U+024F"),
        (1, "title", "U+0108"),
    }
    assert plan.doc.revision == Document.model_validate(data).revision
    assert plan.stories["main"]["unplaced"] == 0 and not plan.ok
    assert proof(plan, draft=True)[0].startswith(b"%PDF-")


def test_manuscript_whitespace_is_normalized():
    from kernfinch.flow import flow

    doc = flow("First\tline  here \r\nSecond\u00a0line\rThird ", "Title")
    texts = [p.text for s in doc.stories.values() for p in s.paragraphs]
    assert texts[1:] == ["First line here", "Second\u00a0line", "Third"]
    assert compose(doc).ok


def test_kern_and_tracking():
    def w(text):
        return shape(text, "display", 46, 0).width

    assert w("AV") < w("A") + w("V")
    assert shape("ABC", "display", 46, 2).width == pytest.approx(w("ABC") + 4)


def test_tight_width_through_next_column_and_exact_fit():
    doc = Document.model_validate(manuscript("coast"))
    width = measure("coast", doc.styles["body"]).width
    assert compose(changed(doc, w=width, h=17)).ok
    assert "overset" in codes(compose(changed(doc, w=width - 0.1, h=17)))
    assert "overset" in codes(compose(changed(doc, w=width, h=16.99)))


def test_reverse_thread_and_source_order():
    d = manuscript("one two three four five six seven eight nine ten")
    frame = d["pages"][0]["items"][-1]
    frame.update(order=2, w=210, h=150)
    early = {**frame, "id": "earlier", "order": 1, "w": 60, "h": 17}
    d["pages"].append(dict(id="second", items=[early]))
    plan = layout(d)
    assert plan.ok
    assert plan.lines[2, "earlier"][0].run.text.startswith("one")
    assert "ten" in plan.lines[1, "body"][-1].run.text
    assert not plan.report(page=2)["pages"][0]["items"][0].get("content")
    assert plan.report(2, True)["pages"][0]["items"][0]["content"][0]["words"][0] == 0
    assert len(proof(plan)[1]) == 2
    with pytest.raises(LayoutError):
        plan.report(0)


def test_narrow_frame_defers_unbreakable_word():
    d = manuscript("Lighthouse")
    frame = d["pages"][0]["items"][-1]
    frame.update(w=3, h=90)
    d["pages"].append(dict(id="second", items=[{**frame, "id": "other", "w": 300, "order": 2}]))
    plan = layout(d)
    assert plan.ok and plan.lines[2, "other"][0].run.text == "Lighthouse"


def test_inspection_versus_export(tmp_path):
    bad = layout(manuscript("word " * 300 + "ENDMARK"))
    assert not bad.ok and "overset" in codes(bad)
    assert bad.stories["main"]["unplaced"] > 0
    with pytest.raises(LayoutError, match="Resolve errors"):
        publish(bad, tmp_path / "blocked")
    assert not (tmp_path / "blocked").exists()
    dest = tmp_path / "output"
    publish(layout(starter()), dest, True)
    assert (dest / "page-01.png").is_file()
    before = (dest / "proof.pdf").read_bytes()
    with pytest.raises(LayoutError, match="new output"):
        publish(layout(starter()), dest)
    assert (dest / "proof.pdf").read_bytes() == before


def test_guarded_atomic_batch_and_fit():
    doc = Document.model_validate(manuscript("word " * 80 + "ENDMARK"))
    orig = doc.model_dump()
    bad = changed(doc, h=15)
    assert bad.stories == doc.stories
    changes = [dict(kind="item", id="body", set={"h": 120})]
    batch = Batch(revision=doc.revision, edits=changes)
    with pytest.raises(LayoutError, match="Inspect"):
        edit(bad, batch)
    with pytest.raises(LayoutError, match="Two edits"):
        edit(doc, Batch(revision=doc.revision, edits=changes + changes))
    with pytest.raises(LayoutError, match="invalid document"):
        edit(
            doc,
            Batch(
                revision=doc.revision,
                edits=changes + [dict(kind="style", id="title", set={"size": -1})],
            ),
        )
    assert doc.model_dump() == orig
    assert fit(bad, "body", [10, 20])["recommendation"] is None
    proposal = fit(bad, "body", [12, 200, 300])
    good = edit(bad, Batch.model_validate(proposal["recommendation"]))
    assert compose(good).ok and good.pages[0].items[-1].h == 200
    assert bad.stories == good.stories and bad.styles == good.styles


def test_geometry_and_opaque_cover():
    doc = Document.model_validate(starter())
    assert "outside_trim" in codes(compose(changed(doc, x=-1)))
    assert "text_collision" in codes(compose(changed(doc, y=55)))
    d = starter()
    d["pages"][0]["items"].append(dict(kind="rect", id="cover", x=0, y=0, w=400, h=240, fill="ink"))
    assert "occluded_type" in codes(layout(d))


def linked(src):
    d = starter()
    d["pages"][0]["items"].append(
        dict(kind="image", id="picture", x=40, y=300, w=220, h=105, src=src, alt="Test plate")
    )
    return Document.model_validate(d)


@pytest.mark.parametrize("ext", ["PNG", "JPEG"])
def test_image_presence_content_and_ppi(tmp_path, ext):
    pic = tmp_path / f"plate.{ext}"
    Image.new("RGB", (400, 300), "red").save(pic, ext)
    doc = linked(pic.name)
    one = compose(doc, tmp_path)
    assert one.ok and codes(one) == ["low_resolution"]
    assert one.pictures["picture"]["effective_ppi"] == pytest.approx(130.9)
    first = proof(one)[0]
    Image.new("RGB", (400, 300), "blue").save(pic, ext)
    two = compose(doc, tmp_path)
    assert one.report()["build"] != two.report()["build"]
    assert proof(one)[0] == first != proof(two)[0]
    px = Image.open(BytesIO(raster(first, 1, 1))).getpixel((100, 340))
    assert px[0] > 240 and max(px[1:]) < 10


def test_path_and_unsupported_link(tmp_path):
    sub = tmp_path / "project"
    sub.mkdir()
    bad = tmp_path / "secret.png"
    bad.write_bytes(b"invalid")
    (sub / "bad.png").write_bytes(b"invalid")
    (sub / "escape.png").symlink_to(bad)
    for path in (
        "../secret.png",
        str(bad),
        "escape.png",
        "bad.png",
        "absent.png",
        "https://example.com/t.png",
    ):
        with pytest.raises(LayoutError):
            compose(linked(path), sub)
    with pytest.raises(LayoutError):
        compose(linked("local.png"))


def test_readback_and_determinism():
    plan = layout(manuscript("Café. Déjà vu. “Blue water,” she said."))
    data, checks = proof(plan)
    assert checks and data == proof(plan)[0]
    page = PdfReader(BytesIO(data)).pages[0]
    assert "Café" in page.extract_text()
    assert list(page.trimbox) == [9, 9, 441, 657]
    assert list(page.bleedbox) == [0, 0, 450, 666]
    with pytest.raises(LayoutError, match="Extracted"):
        verify(data, plan.doc, ["deliberate mismatch"])
    with pytest.raises(LayoutError, match="MediaBox"):
        verify(data, Document.model_validate({**starter(), "bleed": 2}), [""])
    with pytest.raises(LayoutError):
        raster(data, 2)


def test_editorial_specimen():
    d = json.loads((ROOT / "examples/soundings.json").read_text())
    plan = layout(d)
    assert plan.ok and not plan.issues
    assert plan.stories["essay"] == {"words": 353, "placed": 353, "unplaced": 0}
    assert plan.lines[3, "last"][0].run.text.startswith("One morning")
    assert all(
        {ln.source["column"] for ln in plan.lines[pn, key]} == {1, 2}
        for pn, key in [(2, "first"), (3, "last")]
    )
    assert len(proof(plan)[1]) == 4
    original = copy.deepcopy(d)
    d["pages"][2]["items"][-1]["h"] = 100
    broken = layout(d)
    assert broken.stories["essay"]["unplaced"] == 62
    result = fit(broken.doc, "last", [125, 160, 188, 220, 275])
    assert (
        edit(broken.doc, Batch.model_validate(result["recommendation"])).revision
        == layout(original).doc.revision
    )


def test_fit_scores_impossible_heights_instead_of_failing():
    from kernfinch.operations import fit

    doc = Document.model_validate(starter())
    result = fit(doc, "body", [-5, 395])
    assert result["ok"] and result["recommendation"]["edits"][0]["set"] == {"h": 395}
    bad = next(c for c in result["candidates"] if c["height"] == -5)
    assert not bad["ok"] and bad["issues"][0]["code"] == "schema" and bad["batch"] is None


def test_proof_page_limit_names_pages():
    data = starter()
    data["pages"] = [dict(id=f"p{n}", items=[]) for n in range(65)]
    data["pages"][0] = starter()["pages"][0]
    with pytest.raises(ValidationError, match="at most 64 pages, not 65"):
        Document.model_validate(data)


def test_justified_lines_with_italics_reach_the_margin():
    from kernfinch.book import Book, compile_book

    raw = json.loads((Path(__file__).resolve().parents[1] / "examples/chapters.json").read_text())
    raw["chapters"][0]["text"] = " ".join(
        ["The keeper wrote *Bell Island* on the slate, then *the tide* and *low water*."] * 12
    )
    doc = compile_book(Book.model_validate(raw))
    plan = compose(doc)
    frames = {i.id: i for p in doc.pages for i in p.items}
    checked = 0
    for (_, fid), lines in plan.lines.items():
        if fid.startswith("c1-f"):
            for line in lines[:-1]:
                ink = line.run.ink
                excess = max(0, -ink[0]) + max(0, ink[2] - line.run.width)
                assert abs(frames[fid].w - excess - line.run.width) < 0.01, str(line.run.text)
                checked += bool(line.run.parts)
    assert checked > 3


def test_structural_edits():
    doc = Document.model_validate(starter())

    def run(base, *edits):
        return edit(base, Batch(revision=base.revision, edits=list(edits)))

    two = run(
        doc,
        dict(op="add", kind="page", id="second", value={"parent": "chapter"}, after="opening"),
        dict(
            op="add",
            kind="item",
            id="more",
            into="second",
            value={
                "kind": "frame",
                "story": "main",
                "order": 2,
                "x": 42,
                "y": 60,
                "w": 348,
                "h": 500,
            },
        ),
        dict(op="add", kind="color", id="sea", value="#205060"),
        dict(
            op="add",
            kind="style",
            id="note",
            value={"font": "italic", "size": 10, "leading": 14, "color": "sea"},
        ),
        dict(op="set", kind="item", id="title", set={"style": "note"}),
        dict(op="remove", kind="item", id="rule"),
        dict(kind="document", set={"title": "Second edition", "height": 660}),
    )
    assert [p.id for p in two.pages] == ["opening", "second"]
    assert two.title == "Second edition" and two.height == 660 and two.colors["sea"] == "#205060"
    assert "rule" not in {i.id for p in two.pages for i in p.items}
    assert compose(two).ok

    moved = run(
        two,
        dict(op="move", kind="page", id="second", before="opening"),
        dict(op="move", kind="item", id="title", into="chapter"),
    )
    assert [p.id for p in moved.pages] == ["second", "opening"]
    assert [i.id for i in moved.parents["chapter"]] == ["folio", "title"]
    added = run(
        moved,
        dict(
            op="add",
            kind="story",
            id="aside",
            value={"paragraphs": [{"style": "body", "text": "Aside."}]},
        ),
        dict(
            op="add",
            kind="item",
            id="aside-frame",
            into="opening",
            before="body",
            value={"kind": "frame", "story": "aside", "x": 42, "y": 570, "w": 200, "h": 20},
        ),
    )
    assert [i.id for i in added.pages[1].items][:2] == ["aside-frame", "body"]
    # The new item's ID may be given inside its value, as agents tend to write it.
    labelled = run(
        doc,
        dict(
            op="add",
            kind="item",
            into="opening",
            value={"id": "note", "kind": "label", "style": "body", "text": "Note."}
            | {"x": 42, "y": 572, "w": 100, "h": 18},
        ),
    )
    assert any(i.id == "note" for i in labelled.pages[0].items)

    def code(base, *edits):
        with pytest.raises(LayoutError) as err:
            run(base, *edits)
        return err.value.detail

    assert code(two, dict(op="remove", kind="story", id="main"))["code"] == "edit_result"
    assert code(two, dict(op="move", kind="page", id="second", after="nowhere")) == {
        "code": "unknown_target",
        "message": "No page 'nowhere' here",
        "target": "nowhere",
        "edit": 0,
    }
    assert code(doc, dict(op="remove", kind="page", id="opening"))["code"] == "last_page"
    assert code(doc, dict(op="add", kind="color", id="ink", value="#000000"))["code"] == "exists"
    with pytest.raises(ValidationError, match="into"):
        Batch.model_validate(
            dict(revision=doc.revision, edits=[dict(op="add", kind="item", id="x", value={})])
        )
    with pytest.raises(ValidationError, match="Document edits"):
        Batch.model_validate(
            dict(revision=doc.revision, edits=[dict(kind="document", set={"pages": []})])
        )


def test_batch_revision_defaults_to_the_document():
    doc = Document.model_validate(starter())
    updated = edit(doc, Batch(edits=[dict(kind="item", id="body", set={"h": 380})]))
    assert updated.pages[0].items[-1].h == 380


def test_new_frame_continues_its_story():
    doc = Document.model_validate(starter())
    batch = Batch(
        edits=[
            dict(op="add", kind="page", id="two", value={"parent": "chapter"}),
            dict(
                op="add",
                kind="item",
                id="more",
                into="two",
                value=dict(kind="frame", story="main", x=42, y=58, w=348, h=500),
            ),
        ]
    )
    assert edit(doc, batch).pages[1].items[0].order == 2
    # Frames given inside a new page number on from there, in the order listed.
    frame = dict(kind="frame", story="main", x=42, w=348, h=200)
    pages = Batch(
        edits=[
            dict(
                op="add",
                kind="page",
                id=f"p{n}",
                value={
                    "parent": "chapter",
                    "items": [frame | {"id": f"a{n}", "y": 58}, frame | {"id": f"b{n}", "y": 300}],
                },
            )
            for n in (2, 3)
        ]
    )
    orders = [i.order for p in edit(doc, pages).pages[1:] for i in p.items]
    assert orders == [2, 3, 4, 5]


def test_core_hyphenation_is_opt_in_and_shared():
    from kernfinch.hyphenation import hyphenator

    assert hyphenator().pieces("embankments,") == ["embank", "ments,"]
    assert hyphenator().pieces("(tide)") == ["(tide)"]
    long = (
        "The harbourmaster considered the extraordinarily uncompromising embankments, "
        "notwithstanding counterrevolutionary recommendations."
    )
    data = starter()
    data["styles"]["body"]["align"] = "justify"
    data["stories"]["main"]["paragraphs"] = [{"style": "body", "text": long}] * 3
    data["pages"][0]["items"][-1]["w"] = 150
    plain = Document.model_validate(data)
    # Off by default: the setting leaves existing documents and their revisions alone.
    assert "hyphenate" not in json.dumps(plain.model_dump())
    assert compose(plain).stories["main"]["unplaced"] > 0
    data["styles"]["body"]["hyphenate"] = True
    hyphenated = Document.model_validate(data)
    plan = compose(hyphenated)
    assert plan.ok and plan.stories["main"] == {"words": 30, "placed": 30, "unplaced": 0}
    lines = plan.lines[1, "body"]
    broken = [line for line in lines if line.source.get("hyphen")]
    assert broken and all(str(line.run.text).endswith("-") for line in broken)
    assert len(lines) < len(compose(plain).lines[1, "body"]) + 2


def test_paragraph_composer_evens_word_spacing():
    from kernfinch.justify import SPACE_MIN
    from kernfinch.typography import measure

    text = (
        "At low water a second town appears along the quay. Its streets run out to sea, past "
        "the iron rings where boats once tied up, then vanish into channels of black mud. My "
        "father could tell the hour from the green line on the wall. I have to use a notebook, "
        "and the marks I copied that morning are already wrong."
    )

    def spacing(composer):
        data = starter()
        data["styles"]["body"].update(align="justify", hyphenate=True, composer=composer)
        data["stories"]["main"]["paragraphs"] = [{"style": "body", "text": text}] * 2
        doc = Document.model_validate(data)
        plan = compose(doc)
        style, ratios = doc.styles["body"], []
        natural = measure(" ", style).width
        lines = plan.lines[1, "body"]
        for line, after in zip(lines, lines[1:]):
            words = str(line.run.text)
            # A paragraph's last line keeps natural spacing: skip it.
            if line.source["paragraph"] == after.source["paragraph"] and words.count(" "):
                extra = line.run.width - measure(words, style).width
                ratios.append(1 + extra / (words.count(" ") * natural))
        return plan, doc, ratios

    plan, doc, ratios = spacing("line")
    assert "composer" not in json.dumps(doc.model_dump())  # off by default
    composed, _, even = spacing("paragraph")
    assert composed.ok and composed.stories == plan.stories
    assert not [i for i in composed.issues if i["code"] == "line_width"]
    mean = lambda rs: sum(abs(r - 1) for r in rs) / len(rs)  # noqa: E731
    assert mean(even) < mean(ratios) / 2
    assert max(even) < max(ratios) and min(even) >= SPACE_MIN - 0.01


def test_core_tables_fit_columns_and_report_overset():
    from kernfinch.output import proof

    rows = [
        ["Station", "Mark", "Height (m)", "Notes"],
        ["North quay", "Green line", "4.25", "Visible at low water through most of the year"],
        ["Ferry steps", "Iron ring", "3.1", "Worn smooth"],
        ["Old pier", "Painted band", "12.75", "Repainted after the storm of the long winter"],
    ]
    table = dict(kind="table", rows=rows, style="body", rule="accent", x=42, y=400, w=348, h=160)
    base = edit(
        Document.model_validate(starter()),
        Batch(edits=[dict(kind="item", id="body", set={"h": 200})]),
    )
    doc = edit(
        base, Batch(edits=[dict(op="add", kind="item", id="t", into="opening", value=table)])
    )
    plan = compose(doc)
    info = plan.tables["t"]
    assert plan.ok and info["placed_rows"] == 4
    # Fitted to content: the long notes column is the widest, numbers line up on the point.
    assert max(info["widths"]) == info["widths"][3] and info["alignment"][2] == "decimal"
    assert abs(sum(info["widths"]) - 348) < 0.01
    cells = {(line.source["row"], line.source["column"]) for line in plan.lines[1, "t"]}
    assert len(cells) == 16  # every cell is set, the header row included
    assert proof(plan)[1]  # renders and reads back
    # Too short: rows are reported, not dropped silently.
    short = edit(doc, Batch(edits=[dict(kind="item", id="t", set={"h": 60})]))
    issue = next(i for i in compose(short).issues if i["code"] == "table_overset")
    assert issue["placed"] < 4 and issue["rows"] == 4
    # Pinned proportions are kept.
    pinned = edit(doc, Batch(edits=[dict(kind="item", id="t", set={"widths": [1, 1, 1, 1]})]))
    assert compose(pinned).tables["t"]["widths"] == [87.0] * 4
    with pytest.raises(LayoutError):
        edit(doc, Batch(edits=[dict(kind="item", id="t", set={"rows": [["a", "b"], ["c"]]})]))


def test_documents_use_project_and_bundled_faces(tmp_path):
    import shutil

    from kernfinch.fonts import BUNDLED, available
    from kernfinch.output import proof

    (tmp_path / "fonts").mkdir()
    shutil.copy(BUNDLED / "IBMPlexMono-Medium.ttf", tmp_path / "fonts/Harbour-Mono.ttf")
    text = "The tide turned at noon and the quay emptied."
    doc = edit(
        Document.model_validate(starter()),
        Batch(
            edits=[
                dict(op="add", kind="font", id="harbour", value={"file": "Harbour-Mono.ttf"}),
                dict(
                    op="add",
                    kind="font",
                    id="serif",
                    value={"file": "DMSerifDisplay-Regular.ttf", "italic": "serifItalic"},
                ),
                dict(
                    op="add",
                    kind="font",
                    id="serifItalic",
                    value={"file": "DMSerifDisplay-Italic.ttf"},
                ),
                dict(kind="style", id="body", set={"font": "serif"}),
                dict(kind="style", id="title", set={"font": "harbour"}),
                dict(
                    kind="story",
                    id="main",
                    set={"paragraphs": [{"style": "body", "text": text, "emphasis": [[4, 8]]}]},
                ),
            ]
        ),
    )
    plan = compose(doc, tmp_path)
    assert plan.ok, plan.issues
    fonts = plan.dependencies["fonts"]
    assert set(fonts) >= {"harbour", "serif", "serifItalic"}
    assert len({fonts["harbour"], fonts["serif"], fonts["serifItalic"]}) == 3
    line = plan.lines[1, "body"][0]
    faces = {key for key, _ in line.run.parts}
    assert len(faces) == 2 and all(k.startswith("@") for k in faces)
    # The plan hands back the document as given, and the PDF embeds the faces.
    assert plan.doc.styles["body"].font == "serif"
    data, checks = proof(plan)
    assert checks and data.count(b"/FontFile2") >= 3
    files = available(tmp_path)
    assert files["Harbour-Mono.ttf"]["origin"] == "project"
    assert files["Spectral-Regular.ttf"]["family"] == "Spectral"
    # Errors: a missing file, a built-in key, a path, emphasis without an italic face.
    missing = edit(doc, Batch(edits=[dict(kind="font", id="harbour", set={"file": "Nope.ttf"})]))
    with pytest.raises(LayoutError) as err:
        compose(missing, tmp_path)
    assert err.value.detail["code"] == "font_missing"
    for bad in (
        dict(op="add", kind="font", id="roman", value={"file": "Harbour-Mono.ttf"}),
        dict(op="add", kind="font", id="up", value={"file": "../secret.ttf"}),
        dict(kind="style", id="body", set={"font": "harbour"}),
        dict(kind="style", id="body", set={"font": "unknown"}),
    ):
        with pytest.raises(LayoutError):
            edit(doc, Batch(edits=[bad]))


def test_spacing_indents_wrap_and_character_styles():
    from kernfinch.output import proof

    text = (
        "At low water a second town appears along the quay. Its streets run out to sea, past "
        "the iron rings where boats once tied up, then vanish into channels of black mud."
    )
    base = Document.model_validate(starter())
    body = next(i for i in base.pages[0].items if i.id == "body")
    doc = edit(
        base,
        Batch(
            edits=[
                dict(op="add", kind="char_style", id="name", value={"font": "semibold"}),
                dict(op="add", kind="char_style", id="mark", value={"color": "accent"}),
                dict(
                    kind="story",
                    id="main",
                    set={
                        "paragraphs": [
                            {
                                "style": "body",
                                "text": text,
                                "spans": [
                                    {"start": 0, "end": 12, "style": "mark"},
                                    {"start": 41, "end": 49, "style": "name"},
                                ],
                                "emphasis": [[15, 21]],
                            },
                            {"style": "body", "text": text},
                        ]
                    },
                ),
                dict(kind="style", id="body", set={"indent": 18, "before": 10, "left": 6}),
            ]
        ),
    )
    plan = compose(doc)
    assert plan.ok, plan.issues
    lines = plan.lines[1, "body"]
    first = [line for line in lines if line.source["paragraph"] == 1]
    second = [line for line in lines if line.source["paragraph"] == 2]
    # First lines indent by left + indent; later lines by left only.
    assert abs(first[0].x - (body.x + 24)) < 2 and abs(first[1].x - (body.x + 6)) < 2
    # Space before adds to the space after: one leading, after (8) and before (10).
    style = doc.styles["body"]
    assert abs(second[0].baseline - first[-1].baseline - style.leading - style.after - 10) < 0.01
    described = first[0].describe()
    assert described["spans"] == [[0, 12, "mark"], [41, 49, "name"]]
    assert described["emphasis"] == [[15, 21]]
    colours = [part[2] for part in first[0].run.parts if len(part) > 2]
    assert colours == [doc.colors["accent"]]
    assert proof(plan)[1]
    # Tighter tracking is allowed now.
    edit(doc, Batch(edits=[dict(kind="style", id="title", set={"tracking": -0.5})]))
    # Wrap: a shape in the frame's corner pushes the first lines aside.
    wrapped = edit(
        doc,
        Batch(
            edits=[
                dict(
                    op="add",
                    kind="item",
                    id="art",
                    into="opening",
                    value=dict(
                        kind="rect",
                        fill="accent",
                        x=body.x + body.w - 120,
                        y=body.y,
                        w=120,
                        h=60,
                        wrap=10,
                    ),
                )
            ]
        ),
    )
    plan = compose(wrapped)
    assert plan.ok, plan.issues
    near = [line for line in plan.lines[1, "body"] if line.baseline < body.y + 70]
    later = [line for line in plan.lines[1, "body"] if line.baseline > body.y + 90]
    assert near and all(line.ink[2] <= body.x + body.w - 130 + 0.01 for line in near)
    assert any(line.ink[2] > body.x + body.w - 60 for line in later)
    # Validation: overlapping spans, unknown character styles, an empty character style.
    for bad in (
        dict(
            kind="story",
            id="main",
            set={
                "paragraphs": [
                    {
                        "style": "body",
                        "text": text,
                        "spans": [
                            {"start": 0, "end": 9, "style": "mark"},
                            {"start": 5, "end": 12, "style": "mark"},
                        ],
                    }
                ]
            },
        ),
        dict(
            kind="story",
            id="main",
            set={
                "paragraphs": [
                    {
                        "style": "body",
                        "text": text,
                        "spans": [{"start": 0, "end": 9, "style": "nope"}],
                    }
                ]
            },
        ),
        dict(op="add", kind="char_style", id="empty", value={"font": None}),
    ):
        with pytest.raises(LayoutError):
            edit(doc, Batch(edits=[bad]))


def cff_copy(source, target):
    """Write a CFF-outline OpenType copy of a bundled TrueType face."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    from fontTools.ttLib import TTFont as FontFile

    src = FontFile(source)
    order, glyphs, metrics = src.getGlyphOrder(), src.getGlyphSet(), src["hmtx"].metrics
    builder = FontBuilder(src["head"].unitsPerEm, isTTF=False)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(src.getBestCmap())
    strings = {}
    for name in order:
        pen = T2CharStringPen(metrics[name][0], glyphs)
        glyphs[name].draw(pen)
        strings[name] = pen.getCharString()
    builder.setupCFF("HarbourCFF-Regular", {"FullName": "Harbour CFF"}, strings, {})
    builder.setupHorizontalMetrics(metrics)
    hhea = src["hhea"]
    builder.setupHorizontalHeader(ascent=hhea.ascent, descent=hhea.descent)
    builder.setupNameTable({"familyName": "Harbour CFF", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    for table in ("GPOS", "GSUB", "GDEF"):
        if table in src:
            builder.font[table] = src[table]
    builder.save(target)


def test_cff_opentype_fonts_are_converted(tmp_path):
    from kernfinch.fonts import BUNDLED, file_face, register_face
    from kernfinch.output import proof

    (tmp_path / "fonts").mkdir()
    target = tmp_path / "fonts/Harbour-CFF.otf"
    cff_copy(BUNDLED / "Spectral-Regular.ttf", target)
    assert target.read_bytes()[:4] == b"OTTO"
    font, name, _ = file_face(str(target))
    roman = file_face(str(BUNDLED / "Spectral-Regular.ttf"))[0]
    for char in "Harbour wall, 1921":
        a, b = font.get_nominal_glyph(ord(char)), roman.get_nominal_glyph(ord(char))
        assert font.get_glyph_h_advance(a) == roman.get_glyph_h_advance(b)
    doc = edit(
        Document.model_validate(starter()),
        Batch(
            edits=[
                dict(op="add", kind="font", id="harbour", value={"file": "Harbour-CFF.otf"}),
                dict(kind="style", id="body", set={"font": "harbour"}),
            ]
        ),
    )
    plan = compose(doc, tmp_path)
    assert plan.ok, plan.issues
    assert proof(plan)[1]
    # The edition registers the same file through the same conversion.
    hb_font, pdf_name, _, _ = register_face(target, target.read_bytes(), {"kern": True})
    assert hb_font.get_nominal_glyph(ord("H")) and pdf_name.startswith("Edition")
    (tmp_path / "fonts/Broken.otf").write_bytes(b"OTTO" + b"\0" * 64)
    with pytest.raises(LayoutError) as err:
        file_face(str(tmp_path / "fonts/Broken.otf"))
    assert err.value.detail["code"] == "font"
