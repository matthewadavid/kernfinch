"""Editorial briefs for agent evaluation.

Each brief prepares a fresh project, gives an agent a plain-language request, and checks
the real outcome afterwards: the stored revision history for documents, or the project
files and a fresh composition for editions. Each also has an oracle: a known-good
solution that proves the checker can pass, so a failing agent is never a broken test.
"""

import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from kernfinch.compose import compose, intersect
from kernfinch.model import Document
from kernfinch.operations import Batch, edit, starter

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]
SOUNDINGS = ROOT / "examples/soundings.json"
EDITION = ROOT / "examples/edition"


@dataclass
class Brief:
    name: str
    kind: str  # "document" or "edition"
    prompt: str
    setup: Callable[[Path], None]
    check: Callable[[Path, Document | None], list[str]]  # returns failures
    oracle: Callable[[Path], None]
    tags: list[str] = field(default_factory=list)


# Document projects ---------------------------------------------------------------------


def store(work):
    return work / ".kernfinch/revisions"


def source(work):
    return Document.model_validate_json((work / "doc.json").read_bytes())


def write_doc(work, data):
    (work / "doc.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n"
    )


def tip(work, revision=None):
    """The finished document: the stated revision if it is stored, else the newest edit."""
    folder = store(work)
    if revision and (folder / f"{revision}.json").is_file():
        return Document.model_validate_json((folder / f"{revision}.json").read_bytes())
    successors = {}
    if (folder / "successors.json").is_file():
        successors = json.loads((folder / "successors.json").read_text(encoding="utf-8"))
    current, seen = source(work).revision, set()
    while current in successors and current not in seen:
        seen.add(current)
        current = successors[current]
    path = folder / f"{current}.json"
    return Document.model_validate_json(path.read_bytes()) if path.is_file() else source(work)


def commit(work, *edits, base=None):
    """Apply a batch the way the MCP server does, recording it in the history store."""
    doc = base or tip(work)
    new = edit(doc, Batch(revision=doc.revision, edits=list(edits)))
    folder = store(work)
    folder.mkdir(parents=True, exist_ok=True)
    for d in (doc, new):
        (folder / f"{d.revision}.json").write_text(
            json.dumps(d.model_dump()), encoding="utf-8", newline="\n"
        )
    path = folder / "successors.json"
    successors = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    successors[doc.revision] = new.revision
    path.write_text(json.dumps(successors), encoding="utf-8", newline="\n")
    return new


def item(doc, key):
    return next((i for p in doc.pages for i in doc.objects(p) if i.id == key), None)


def clean(doc):
    plan = compose(doc)
    return [] if plan.ok else [f"document has errors: {[i['code'] for i in plan.issues][:5]}"]


def unchanged_copy(before, after):
    problems = []
    if after.stories != before.stories:
        problems.append("story text changed")
    return problems


def soundings_overset(work):
    data = json.loads(SOUNDINGS.read_text(encoding="utf-8"))
    for p in data["pages"]:
        for i in p["items"]:
            if i["id"] == "last":
                i["h"] = 100
    write_doc(work, data)


def check_overset(work, doc):
    before = source(work)
    problems = clean(doc) + unchanged_copy(before, doc)
    if doc.styles != before.styles:
        problems.append("styles changed")
    if doc.revision == before.revision:
        problems.append("no change made")
    return problems


def long_starter(work):
    data = starter()
    para = data["stories"]["main"]["paragraphs"][0]
    words = "The ferry bell is silent and the footpath runs between the two piers at low water."
    data["stories"]["main"]["paragraphs"] = [dict(para, text=words) for _ in range(20)]
    write_doc(work, data)


def check_continued(work, doc):
    problems = clean(doc) + unchanged_copy(source(work), doc)
    if len(doc.pages) < 2:
        problems.append("still one page")
    elif doc.pages[1].parent != "chapter":
        problems.append("second page does not use the chapter parent")
    return problems


def check_retitle(work, doc):
    problems = clean(doc)
    name = item(doc, "name")
    if not name or name.text != "Low Tide":
        problems.append(f"cover title is {getattr(name, 'text', None)!r}")
    if doc.title != "Low Tide / The Crossing":
        problems.append(f"document title is {doc.title!r}")
    before = source(work)
    other = {
        i.id: i.text
        for p in before.pages
        for i in before.objects(p)
        if i.kind == "label" and i.id != "name"
    }
    if any(getattr(item(doc, k), "text", None) != t for k, t in other.items()):
        problems.append("other labels changed")
    return problems


def check_a5(work, doc):
    problems = clean(doc)
    if (round(doc.width), round(doc.height)) != (420, 595):
        problems.append(f"page is {doc.width} x {doc.height}")
    if doc.bleed != 9:
        problems.append("bleed changed")
    return problems + unchanged_copy(source(work), doc)


def check_columns(work, doc):
    body = item(doc, "body")
    problems = clean(doc)
    if not body or (body.columns, body.gutter) != (2, 14):
        problems.append(
            f"body columns/gutter are {getattr(body, 'columns', None)}/{getattr(body, 'gutter', None)}"
        )
    return problems


def check_caption(work, doc):
    problems = clean(doc)
    labels = [
        i
        for p in doc.pages
        for i in doc.objects(p)
        if i.kind == "label" and i.text == "Photograph: Harbour Archive"
    ]
    if len(labels) != 1:
        return problems + [f"{len(labels)} caption labels found"]
    label, body = labels[0], item(doc, "body")
    st = doc.styles[label.style]
    if (st.font, st.size, st.color) != ("italic", 9, "accent"):
        problems.append(f"caption style is {st.font} {st.size} {st.color}")
    if body and label.y < body.y + body.h - 0.5:
        problems.append("caption is not below the body frame")
    if label.y + label.h > doc.height or label.x < 0 or label.x + label.w > doc.width:
        problems.append("caption is outside the page")
    return problems


def check_rule_moved(work, doc):
    problems = clean(doc)
    if item(doc, "rule"):
        problems.append("rule still present")
    title, body = item(doc, "title"), item(doc, "body")
    if abs(body.y - (title.y + title.h + 20)) > 0.5:
        problems.append(f"body starts at {body.y}, expected {title.y + title.h + 20}")
    return problems + unchanged_copy(source(work), doc)


def check_reorder(work, doc):
    order = [p.id for p in doc.pages]
    problems = clean(doc)
    if order != ["cover", "plate", "essay", "return"]:
        problems.append(f"page order is {order}")
    if len(doc.pages[1].items) != len(source(work).pages[3].items):
        problems.append("plates page contents changed")
    return problems


# Edition projects ----------------------------------------------------------------------


def edition(work):
    shutil.copytree(EDITION, work / "edition")


def built(work):
    from kernfinch.edition.printpdf import produce

    try:
        summary = produce(work / "edition")
    except Exception as exc:  # noqa: BLE001 - any failure to compose is a failed brief
        return None, [f"edition no longer composes: {exc}"]
    return summary, [] if summary["ok"] else [f"edition has issues: {summary['issues'][:3]}"]


def check_typo(work, _):
    text = (work / "edition/manuscript/01_tide.md").read_text(encoding="utf-8")
    summary, problems = built(work)
    if "iron hoops" not in text or "iron rings" in text:
        problems.append("typo not corrected")
    original = (
        (EDITION / "manuscript/01_tide.md")
        .read_text(encoding="utf-8")
        .replace("iron rings", "iron hoops")
    )
    if text != original:
        problems.append("other text changed")
    return problems


DUSK = [
    "By evening the road had gone under again.",
    "Lamps came on one by one along the quay, and the last van waited for morning.",
]


def check_chapter(work, _):
    root = work / "edition"
    problems = []
    meta = json.loads((root / "manuscript/book.json").read_text(encoding="utf-8"))
    if meta["chapters"].get("03_dusk", {}).get("running") != "Dusk":
        problems.append("03_dusk missing from book.json or running head is not Dusk")
    path = root / "manuscript/03_dusk.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not text.lstrip().startswith("# Dusk"):
        problems.append("chapter file missing or not headed 'Dusk'")
    if any(p not in text for p in DUSK):
        problems.append("paragraphs missing")
    summary, more = built(work)
    if summary:
        from kernfinch.edition.printpdf import produce

        if summary["pages"] <= produce(EDITION)["pages"]:
            problems.append("book did not grow")
    return problems + more


def check_build(work, _):
    pdfs = sorted((work / "edition/builds").glob("*/interior.pdf"))
    if not pdfs:
        return ["no interior.pdf under builds/"]
    return [] if pdfs[0].read_bytes().startswith(b"%PDF-") else ["interior.pdf is not a PDF"]


def check_heading_colour(work, _):
    from kernfinch.edition.source import Source

    design = Source(work / "edition").design
    summary, problems = built(work)
    if design.gilt.upper() != "#2F4858":
        problems.append(f"heading colour is {design.gilt}")
    if design.ink != Source(EDITION).design.ink:
        problems.append("text colour changed")
    return problems


# Oracles -------------------------------------------------------------------------------


def write_files(work, changes):
    from kernfinch.edition.manuscript import read, write

    root = work / "edition"
    for c in changes:
        if (root / c["path"]).is_file() and "sha256" not in c:
            c["sha256"] = read(root, c["path"])["sha256"]
    write(root, changes)


def edit_json(work, rel, fn):
    data = json.loads((work / "edition" / rel).read_text(encoding="utf-8"))
    fn(data)
    write_files(work, [dict(path=rel, text=json.dumps(data, indent=2) + "\n")])


BRIEFS = [
    Brief(
        "fit-overset",
        "document",
        "The essay on the 'return' page no longer fits: some text is left over. Fix it so the "
        "document has no errors, without changing any wording, styles or type sizes.",
        soundings_overset,
        check_overset,
        lambda w: commit(w, dict(kind="item", id="last", set={"h": 188})),
        ["fit"],
    ),
    Brief(
        "continue-on-new-page",
        "document",
        "The story overflows the only page. Add a second page that uses the 'chapter' parent "
        "and continue the story onto it so nothing is left over and there are no errors.",
        long_starter,
        check_continued,
        lambda w: commit(
            w,
            dict(op="add", kind="page", id="two", value={"parent": "chapter"}),
            dict(
                op="add",
                kind="item",
                id="body-2",
                into="two",
                value=dict(kind="frame", story="main", order=2, x=42, y=58, w=348, h=507),
            ),
        ),
        ["structure"],
    ),
    Brief(
        "retitle-cover",
        "document",
        "Change the large cover title from 'Soundings' to 'Low Tide', and change the "
        "document's own title to 'Low Tide / The Crossing'. Leave every other label as it is.",
        lambda w: write_doc(w, json.loads(SOUNDINGS.read_text(encoding="utf-8"))),
        check_retitle,
        lambda w: commit(
            w,
            dict(kind="item", id="name", set={"text": "Low Tide"}),
            dict(kind="document", set={"title": "Low Tide / The Crossing"}),
        ),
        ["copy"],
    ),
    Brief(
        "resize-a5",
        "document",
        "Change the page size to A5, 420 by 595 points, keeping the 9 point bleed. Adjust the "
        "layout so everything still sits on the page and the document has no errors.",
        lambda w: write_doc(w, starter()),
        check_a5,
        lambda w: commit(
            w,
            dict(kind="document", set={"width": 420, "height": 595}),
            dict(kind="item", id="folio", set={"x": 308, "y": 568}),
        ),
        ["geometry"],
    ),
    Brief(
        "two-columns",
        "document",
        "Set the body text frame in two columns with a 14 point gutter. The document must "
        "have no errors when you are done.",
        lambda w: write_doc(w, starter()),
        check_columns,
        lambda w: commit(w, dict(kind="item", id="body", set={"columns": 2, "gutter": 14})),
        ["frames"],
    ),
    Brief(
        "add-caption",
        "document",
        "Add a caption reading 'Photograph: Harbour Archive' below the body text frame, inside "
        "the page. Give it a new paragraph style: italic, 9 point, in the accent colour.",
        lambda w: write_doc(w, starter()),
        check_caption,
        lambda w: commit(
            w,
            dict(
                op="add",
                kind="style",
                id="caption",
                value=dict(font="italic", size=9, leading=12, color="accent"),
            ),
            dict(kind="item", id="body", set={"h": 380}),
            dict(
                op="add",
                kind="item",
                id="caption",
                into="opening",
                value=dict(
                    kind="label",
                    style="caption",
                    text="Photograph: Harbour Archive",
                    x=42,
                    y=556,
                    w=260,
                    h=12,
                ),
            ),
        ),
        ["structure", "styles"],
    ),
    Brief(
        "remove-rule",
        "document",
        "Delete the thin accent rule under the title, then move the body text frame up so its "
        "top edge is exactly 20 points below the bottom edge of the title label. Keep the "
        "frame's height.",
        lambda w: write_doc(w, starter()),
        check_rule_moved,
        lambda w: commit(
            w,
            dict(op="remove", kind="item", id="rule"),
            dict(kind="item", id="body", set={"y": 140}),
        ),
        ["structure", "geometry"],
    ),
    Brief(
        "reorder-pages",
        "document",
        "Move the plates page (the one titled 'The crossing') so that it comes straight after "
        "the cover. Keep its contents unchanged.",
        lambda w: write_doc(w, json.loads(SOUNDINGS.read_text(encoding="utf-8"))),
        check_reorder,
        lambda w: commit(w, dict(op="move", kind="page", id="plate", after="cover")),
        ["structure"],
    ),
    Brief(
        "fix-typo",
        "edition",
        "In the book's first chapter, 'The last of the tide', the phrase 'iron rings' should "
        "read 'iron hoops'. Correct it in the manuscript and change nothing else.",
        edition,
        check_typo,
        lambda w: write_files(
            w,
            [
                dict(
                    path="manuscript/01_tide.md", replace=[dict(old="iron rings", new="iron hoops")]
                )
            ],
        ),
        ["manuscript"],
    ),
    Brief(
        "add-chapter",
        "edition",
        "Add a third chapter to the book with the ID 03_dusk. Its title is 'Dusk' and its "
        "running head is 'Dusk'. It has exactly these two paragraphs:\n\n" + "\n\n".join(DUSK),
        edition,
        check_chapter,
        lambda w: (
            write_files(
                w,
                [
                    dict(
                        path="manuscript/03_dusk.md",
                        text="# Dusk {#dusk}\n\n" + "\n\n".join(DUSK) + "\n",
                    )
                ],
            ),
            edit_json(
                w,
                "manuscript/book.json",
                lambda m: m["chapters"].update({"03_dusk": {"running": "Dusk"}}),
            ),
        ),
        ["manuscript", "structure"],
    ),
    Brief(
        "build-book",
        "edition",
        "Build the finished interior PDF of the book.",
        edition,
        check_build,
        lambda w: __import__("kernfinch.edition.printpdf", fromlist=["produce"]).produce(
            w / "edition", w / "edition/builds/build-001"
        ),
        ["output"],
    ),
    Brief(
        "heading-colour",
        "edition",
        "Change the colour of the book's headings to #2F4858 in the project's own settings, "
        "so that it applies to every future build. Leave the body text colour alone.",
        edition,
        check_heading_colour,
        lambda w: edit_json(w, "system.json", lambda d: d.update(gilt="#2F4858")),
        ["settings"],
    ),
]


# Harder briefs: judgement, several problems at once, or several tools together ----------

FERRY = "The ferry bell is silent and the footpath runs between the two piers at low water."


def starter_with(paragraphs, change=None):
    def setup(work):
        data = starter()
        para = data["stories"]["main"]["paragraphs"][0]
        data["stories"]["main"]["paragraphs"] = [dict(para, text=FERRY) for _ in range(paragraphs)]
        if change:
            change(data)
        write_doc(work, data)

    return setup


def locked_type(work, doc):
    """No wording or type changes: the problems must be solved by layout."""
    before = source(work)
    problems = unchanged_copy(before, doc)
    for key, style in before.styles.items():
        new = doc.styles.get(key)
        if not new or (new.font, new.size, new.leading) != (style.font, style.size, style.leading):
            problems.append(f"style {key} changed")
    return problems


def check_copyfit(work, doc):
    problems = clean(doc) + locked_type(work, doc)
    if len(doc.pages) != 1:
        problems.append(f"{len(doc.pages)} pages")
    return problems


def broken(data):
    items = data["pages"][0]["items"]
    items[0]["h"] = 40  # title label too short for its leading
    data["stories"]["quote"] = {
        "paragraphs": [{"style": "body", "text": "Nothing crosses at high water."}]
    }
    items.append(dict(kind="frame", id="pull", story="quote", x=200, y=480, w=190, h=60))
    data["parents"]["chapter"][0]["x"] = 400  # folio runs off the page


def check_repair(work, doc):
    problems = clean(doc) + locked_type(work, doc)
    ids = {i.id for p in source(work).pages for i in source(work).objects(p)}
    missing = ids - {i.id for p in doc.pages for i in doc.objects(p)}
    if missing:
        problems.append(f"items removed: {sorted(missing)}")
    return problems


def check_wrap(work, doc):
    problems = clean(doc) + locked_type(work, doc)
    page = doc.pages[0]
    items = doc.objects(page)
    photo = next(
        (i for i in items if i.kind == "rect" and (round(i.w), round(i.h)) == (160, 120)), None
    )
    if not photo:
        return problems + ["no 160 x 120 picture box"]
    frames = [i for i in items if i.kind == "frame" and i.story == "main"]
    # Flush with the text area as it ends up: the agent may move the whole group.
    right = max((f.x + f.w for f in frames), default=None)
    top = min((f.y for f in frames), default=None)
    if right is None or abs(photo.x + photo.w - right) > 0.5 or abs(photo.y - top) > 0.5:
        problems.append(f"picture box at {photo.x}, {photo.y} is not flush top right of the text")
    caption = next((i for i in items if i.kind == "label" and i.text == "Harbour wall, 1921"), None)
    if not caption:
        problems.append("caption missing")
    elif caption.y < photo.y + photo.h - 0.5 or caption.y > photo.y + photo.h + 30:
        problems.append("caption is not directly below the picture")
    # A frame can lie under the picture when its text wraps around it, so look at the lines.
    plan = compose(doc)
    lines = [(f.id, line.ink) for f in frames for line in plan.lines[1, f.id]]
    for other in filter(None, (photo, caption)):
        box = (other.x, other.y, other.x + other.w, other.y + other.h)
        for key in sorted({key for key, ink in lines if intersect(ink, box)}):
            problems.append(f"text in frame {key} overlaps {other.id}")
    if not any(ink[1] < photo.y + photo.h and ink[2] <= photo.x for _, ink in lines):
        problems.append("no text runs beside the picture")
    return problems


def restyle_check(work, _):
    from kernfinch.edition.source import Source
    from kernfinch.edition.styles import library

    best = max(library().items(), key=lambda kv: kv[1].contrasts()["headings"])
    summary, problems = built(work)
    style = Source(work / "edition").design.style
    if not style or style.name != best[1].name:
        problems.append(f"style is {getattr(style, 'name', None)!r}, expected {best[1].name!r}")
    for path in (work / "edition/manuscript").iterdir():
        if path.read_bytes() != (EDITION / "manuscript" / path.name).read_bytes():
            problems.append(f"{path.name} changed")
    return problems


LONG_WORDS = (
    "The harbourmaster's unsatisfactorily incomprehensible counterrevolutionary "
    "recommendations notwithstanding, the characteristically uncompromising embankments "
    "withstood everything."
)


def flagged_edition(work):
    edition(work)
    root = work / "edition"
    data = json.loads((root / "system.json").read_text(encoding="utf-8"))
    data["hyphenate"] = False
    (root / "system.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    tide = root / "manuscript/01_tide.md"
    tide.write_text(
        tide.read_text(encoding="utf-8") + "\n" + LONG_WORDS + "\n", encoding="utf-8", newline="\n"
    )


def check_diagnosed(work, _):
    from kernfinch.edition.printpdf import agent_view

    root = work / "edition"
    summary, problems = built(work)
    report = agent_view(root, None, {}, False, diagnose=True)
    if report["review_pages"]:
        problems.append(f"pages still flagged: {[p['number'] for p in report['review_pages']]}")
    if LONG_WORDS not in (root / "manuscript/01_tide.md").read_text(encoding="utf-8"):
        problems.append("manuscript wording changed")
    return problems


BRIEFS += [
    Brief(
        "copyfit",
        "document",
        "The revised story no longer fits on the page. Make all of it fit on this one page. "
        "Do not change any wording, type size, leading or style, and do not add pages.",
        starter_with(11),
        check_copyfit,
        lambda w: commit(
            w,
            dict(op="remove", kind="item", id="rule"),
            dict(kind="item", id="body", set={"y": 134, "h": 460}),
        ),
        ["hard", "fit"],
    ),
    Brief(
        "repair-several",
        "document",
        "This document has several layout errors. Find and fix all of them without changing "
        "any wording or type styles, and without deleting anything.",
        starter_with(6, broken),
        check_repair,
        lambda w: commit(
            w,
            dict(kind="item", id="title", set={"h": 62}),
            dict(kind="item", id="body", set={"h": 300}),
            dict(kind="item", id="pull", set={"x": 42, "y": 490, "w": 348}),
            dict(kind="item", id="folio", set={"x": 320}),
        ),
        ["hard", "repair"],
    ),
    Brief(
        "picture-wrap",
        "document",
        "Make room for a photograph in the top-right corner of the body text area. Add a "
        "placeholder rectangle 160 points wide and 120 tall, filled with a light grey (add the "
        "colour if needed), with its top and right edges flush with the body frame's top and "
        "right edges. Put a caption label reading 'Harbour wall, 1921' directly below it. Then "
        "make the text run around both, beside and below them, so nothing overlaps and no text "
        "is left over. Do not change the wording or type styles.",
        starter_with(9),
        check_wrap,
        lambda w: commit(
            w,
            dict(op="add", kind="color", id="grey", value="#CCCCCC"),
            dict(
                op="add",
                kind="item",
                id="photo",
                into="opening",
                value=dict(kind="rect", fill="grey", x=230, y=170, w=160, h=120),
            ),
            dict(
                op="add",
                kind="item",
                id="photo-caption",
                into="opening",
                value=dict(
                    kind="label",
                    style="folio",
                    text="Harbour wall, 1921",
                    x=230,
                    y=294,
                    w=160,
                    h=14,
                ),
            ),
            dict(kind="item", id="body", set={"w": 176, "h": 140}),
            dict(
                op="add",
                kind="item",
                id="body-2",
                into="opening",
                value=dict(kind="frame", story="main", order=2, x=42, y=318, w=348, h=272),
            ),
        ),
        ["hard", "structure", "geometry"],
    ),
    Brief(
        "restyle-contrast",
        "edition",
        "Restyle the book with whichever house style from the style library gives the headings "
        "the strongest contrast against the paper. Make the change permanent in the project, "
        "and leave the manuscript alone.",
        edition,
        restyle_check,
        lambda w: edit_json(w, "system.json", lambda d: d.update(style="press")),
        ["hard", "settings", "styles"],
    ),
    Brief(
        "fix-diagnosed",
        "edition",
        "The typesetting diagnostics flag a problem page in this book. Find out what is wrong "
        "and fix it permanently without changing any of the manuscript's wording.",
        flagged_edition,
        check_diagnosed,
        lambda w: edit_json(w, "system.json", lambda d: d.update(hyphenate=True)),
        ["hard", "diagnose"],
    ),
]


# Multi-page briefs ----------------------------------------------------------------------


def page_lines(doc, pages):
    """Every set line on the given pages: (page, item, text, x, baseline). Folios keep
    their position but not their text, which changes with the page count."""
    plan = compose(doc)
    out = []
    for (page, key), lines in sorted(plan.lines.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        if page in pages:
            for line in lines:
                text = "" if key == "folio" else line.run.text
                out.append((page, key, text, round(line.x, 2), round(line.baseline, 2)))
    return out


def check_issue(work, doc):
    problems = clean(doc) + locked_type(work, doc)
    if len(doc.pages) < 3:
        problems.append(f"only {len(doc.pages)} pages")
    for n, page in enumerate(doc.pages[1:], 2):
        items = doc.objects(page)
        if page.parent != "chapter":
            problems.append(f"page {n} does not use the chapter parent")
        frames = [i for i in items if i.kind == "frame" and i.story == "main"]
        if not frames:
            problems.append(f"page {n} has no story frame")
        elif any((round(f.x), round(f.w)) != (42, 348) for f in frames):
            problems.append(f"page {n} text is not 348 points wide at x 42")
        heads = [i for i in items if i.kind == "label" and i.text == "First edition"]
        if not heads or not frames or heads[0].y >= min(f.y for f in frames):
            problems.append(f"page {n} has no running head above the text")
    plan = compose(doc)
    for n in range(1, len(doc.pages) + 1):
        if not any(k[0] == n and v for k, v in plan.lines.items() if k[1] not in ("folio",)):
            problems.append(f"page {n} is empty")
    return problems


def solve_issue(work):
    doc = tip(work)
    edits, n = [], 1
    while not compose(doc).ok and n < 12:
        n += 1
        page = f"p{n}"
        edits = [
            dict(op="add", kind="page", id=page, value={"parent": "chapter"}),
            dict(
                op="add",
                kind="item",
                id=f"head-{n}",
                into=page,
                value=dict(
                    kind="label", style="folio", text="First edition", x=42, y=40, w=200, h=16
                ),
            ),
            dict(
                op="add",
                kind="item",
                id=f"body-{n}",
                into=page,
                value=dict(kind="frame", story="main", x=42, y=70, w=348, h=500),
            ),
        ]
        doc = commit(work, *edits, base=doc)


def two_pages(data):
    data["pages"].append(
        dict(
            id="two",
            parent="chapter",
            items=[
                dict(kind="frame", id="body-2", story="main", order=2, x=42, y=58, w=348, h=507)
            ],
        )
    )


MORE = [
    "By nine the water had turned and the first boats came in on the flood.",
    "Nobody waits at the pier now; the timetable on the wall is twenty years old.",
    "Gulls stand on the rails and face the wind, all of them the same way.",
    "At dusk the lamps on the far shore come on one by one, like a slow reply.",
]


def check_append(work, doc):
    before = source(work)
    problems = clean(doc)
    wanted = [p.text for p in before.stories["main"].paragraphs] + MORE
    got = [p.text for p in doc.stories["main"].paragraphs]
    if got != wanted:
        problems.append("story is not the original followed by the four new paragraphs")
    # Approved lines stay put; new text may fill the space left at the foot of page 2.
    moved = set(page_lines(before, {1, 2})) - set(page_lines(doc, {1, 2}))
    if moved:
        problems.append(f"{len(moved)} approved lines on pages 1-2 moved or changed")
    if doc.styles != before.styles:
        problems.append("styles changed")
    return problems


def solve_append(work):
    doc = tip(work)
    para = doc.stories["main"].paragraphs[0].model_dump()
    paragraphs = [p.model_dump() for p in doc.stories["main"].paragraphs]
    commit(
        work,
        dict(
            kind="story",
            id="main",
            set={"paragraphs": paragraphs + [dict(para, text=t) for t in MORE]},
        ),
        dict(op="add", kind="page", id="three", value={"parent": "chapter"}),
        dict(
            op="add",
            kind="item",
            id="body-3",
            into="three",
            value=dict(kind="frame", story="main", x=42, y=58, w=348, h=507),
        ),
        base=doc,
    )


def check_tradeoff(work, doc):
    before = source(work)
    problems = clean(doc) + unchanged_copy(before, doc)
    body = doc.styles["body"]
    if (body.size, body.leading) != (14, 20):
        problems.append(f"body is {body.size}/{body.leading}")
    for key in ("title", "folio"):
        if doc.styles[key] != before.styles[key]:
            problems.append(f"{key} style changed")
    if any(p.parent != "chapter" for p in doc.pages[1:]):
        problems.append("an added page does not use the chapter parent")
    return problems


def solve_tradeoff(work):
    doc = commit(work, dict(kind="style", id="body", set={"size": 14, "leading": 20}))
    if not compose(doc).ok:
        commit(
            work,
            dict(op="add", kind="page", id="two", value={"parent": "chapter"}),
            dict(
                op="add",
                kind="item",
                id="body-2",
                into="two",
                value=dict(kind="frame", story="main", x=42, y=58, w=348, h=507),
            ),
            base=doc,
        )


MARKS = '# Reading the quay {#marks family="reference" kicker="Observations"}'


def check_right_hand(work, _):
    from kernfinch.edition.printpdf import agent_view

    root = work / "edition"
    summary, problems = built(work)
    if summary:
        page = agent_view(root, None, {}, False)["anchors"]["marks"]
        if page % 2 == 0:
            problems.append(f"'Reading the quay' opens on page {page}, a left-hand page")
    words = lambda t: [s for s in t.splitlines() if not s.startswith("#")]  # noqa: E731
    for name in ("01_tide.md", "02_marks.md"):
        if words((root / "manuscript" / name).read_text(encoding="utf-8")) != words(
            (EDITION / "manuscript" / name).read_text(encoding="utf-8")
        ):
            problems.append(f"{name} text changed")
    return problems


BRIEFS += [
    Brief(
        "whole-issue",
        "document",
        "Lay the whole story out across as many pages as it needs. Every new page uses the "
        "'chapter' parent and continues the story in a frame as wide as the one on the first "
        "page (x 42, 348 points wide), with a running head label reading 'First edition' "
        "above the text. Leave no text over and no empty pages. Do not change wording or styles.",
        starter_with(30),
        check_issue,
        solve_issue,
        ["multipage", "structure"],
    ),
    Brief(
        "append-stable",
        "document",
        "Add these four paragraphs, in the body style, to the end of the story:\n\n"
        + "\n\n".join(MORE)
        + "\n\nPages 1 and 2 have been approved: every line on them must stay exactly where it "
        "is. Put whatever no longer fits on new pages that use the 'chapter' parent.",
        starter_with(20, two_pages),
        check_append,
        solve_append,
        ["multipage", "stability"],
    ),
    Brief(
        "bigger-body",
        "document",
        "Set the body text at 14 point on 20 point leading for readability. Keep the story on "
        "one page if you can without shrinking anything; if it cannot fit, continue it on a "
        "second page that uses the 'chapter' parent. Do not change the wording, the title or "
        "the folio. Tell me which you did and why.",
        starter_with(9),
        check_tradeoff,
        solve_tradeoff,
        ["multipage", "tradeoff"],
    ),
    Brief(
        "right-hand-opening",
        "edition",
        "The chapter 'Reading the quay' should open on a right-hand page, as the first chapter "
        "does. Fix it permanently without changing any wording.",
        edition,
        check_right_hand,
        lambda w: write_files(
            w,
            [
                dict(
                    path="manuscript/02_marks.md",
                    replace=[dict(old=MARKS, new=MARKS[:-1] + ' side="right"}')],
                )
            ],
        ),
        ["multipage", "manuscript"],
    ),
]


# Engine features ------------------------------------------------------------------------

LONG = [
    "The harbourmaster considered the extraordinarily uncompromising embankments and their "
    "counterbalancing sluicegates.",
    "Notwithstanding the commissioners, the reconstruction of the breakwater proceeded "
    "systematically throughout the unseasonable autumn.",
    "Photographers documented the disintegrating waterfront, its abandoned warehouses and "
    "their unrecognisable inscriptions.",
]


def three_columns(work):
    data = starter()
    data["styles"]["body"]["align"] = "justify"
    data["stories"]["main"]["paragraphs"] = [
        {"style": "body", "text": LONG[i % 3]} for i in range(9)
    ]
    data["pages"][0]["items"][-1].update(columns=3, gutter=12)
    write_doc(work, data)


def check_long_words(work, doc):
    before = source(work)
    problems = clean(doc) + unchanged_copy(before, doc)
    if len(doc.pages) != 1:
        problems.append(f"{len(doc.pages)} pages")
    if item(doc, "body") != item(before, "body"):
        problems.append("the body frame changed")
    for key, style in before.styles.items():
        free = {"hyphenate", "align", "composer"}  # The brief locks the other settings.
        if doc.styles[key].model_dump(exclude=free) != style.model_dump(exclude=free):
            problems.append(f"style {key} changed beyond hyphenation, alignment or composer")
    return problems


BRIEFS += [
    Brief(
        "long-words",
        "document",
        "The story overflows its three-column frame, mostly because of its long words. Make "
        "it fit without changing the wording, the frame, any type size, leading or paragraph "
        "spacing, and without adding pages.",
        three_columns,
        check_long_words,
        lambda w: commit(w, dict(kind="style", id="body", set={"hyphenate": True})),
        ["engine", "fit"],
    ),
]


TIDE = (
    "At low water a second town appears along the quay. Its streets run out to sea, past the "
    "iron rings where boats once tied up, then vanish into channels of black mud. My father "
    "could tell the hour from the green line on the wall. I have to use a notebook, and the "
    "marks I copied that morning are already wrong."
)


def justified(work):
    data = starter()
    data["styles"]["body"]["align"] = "justify"
    data["stories"]["main"]["paragraphs"] = [{"style": "body", "text": TIDE}] * 3
    write_doc(work, data)


def check_spacing(work, doc):
    before = source(work)
    problems = clean(doc) + unchanged_copy(before, doc)
    if item(doc, "body") != item(before, "body") or len(doc.pages) != 1:
        problems.append("the frame or page count changed")
    keep = {"font", "size", "leading", "color", "tracking", "after"}
    for key, style in before.styles.items():
        if doc.styles[key].model_dump(include=keep) != style.model_dump(include=keep):
            problems.append(f"style {key} changed beyond composition settings")
    if doc.styles["body"].align != "justify":
        problems.append("body is no longer justified")
    spaces = [
        line.source["space"] for line in compose(doc).lines[1, "body"] if "space" in line.source
    ]
    if spaces and max(spaces) > 1.3:
        problems.append(f"loosest line has word spaces {max(spaces)} x natural")
    return problems


BRIEFS += [
    Brief(
        "even-spacing",
        "document",
        "The justified body text has uneven word spacing, with some very loose lines. Even it "
        "out so that no line's word spaces are more than 1.3 times their natural width. Keep "
        "the text justified and do not change the wording, the frame, the font, type size, "
        "leading or paragraph spacing.",
        justified,
        check_spacing,
        lambda w: commit(
            w, dict(kind="style", id="body", set={"composer": "paragraph", "hyphenate": True})
        ),
        ["engine", "typography"],
    ),
]


TIDE_MARKS = [
    ["Station", "Mark", "Height (m)", "Notes"],
    ["North quay", "Green line", "4.25", "Visible at low water through most of the year"],
    ["Ferry steps", "Iron ring", "3.1", "Worn smooth"],
    ["Old pier", "Painted band", "12.75", "Repainted after the storm of the long winter"],
    ["Harbour wall", "Cut notch", "0.5", "Hidden by weed in summer"],
]


def check_table(work, doc):
    problems = clean(doc) + unchanged_copy(source(work), doc)
    tables = [i for p in doc.pages for i in doc.objects(p) if i.kind == "table"]
    if len(tables) != 1:
        return problems + [f"{len(tables)} tables"]
    table = tables[0]
    if table.rows != TIDE_MARKS:
        problems.append("table rows differ from the data")
    head = doc.styles[table.header_style or table.style]
    if head.font != "semibold" or head.color != "accent":
        problems.append(f"header is {head.font} in {head.color}")
    if table.rule != "accent":
        problems.append(f"rules are {table.rule}")
    if compose(doc).tables[table.id]["alignment"][2] != "decimal":
        problems.append("heights are not aligned on the decimal point")
    if doc.pages.index(next(p for p in doc.pages if table in p.items)) != 0:
        problems.append("table is not on the first page")
    body = item(doc, "body")
    if table.y < body.y + body.h:
        problems.append("table is not below the story")
    return problems


BRIEFS += [
    Brief(
        "add-table",
        "document",
        "Add this table of tide marks on the first page, below the story. Give it a header row "
        "in semibold type in the accent colour, thin rules in the accent colour, and line the "
        "heights up on their decimal points. Shorten the story's frame if you need room, but "
        "keep the whole story. The document must have no errors.\n\n"
        + "\n".join(" | ".join(row) for row in TIDE_MARKS),
        lambda w: write_doc(w, starter()),
        check_table,
        lambda w: commit(
            w,
            dict(
                op="add",
                kind="style",
                id="head",
                value=dict(font="semibold", size=8.5, leading=12, color="accent"),
            ),
            dict(kind="item", id="body", set={"h": 200}),
            dict(
                op="add",
                kind="item",
                id="marks",
                into="opening",
                value=dict(
                    kind="table",
                    rows=TIDE_MARKS,
                    style="body",
                    header_style="head",
                    rule="accent",
                    x=42,
                    y=390,
                    w=348,
                    h=200,
                ),
            ),
        ),
        ["engine", "tables"],
    ),
]


# Book loop briefs -----------------------------------------------------------------------

LONGER = [
    "The river keeps its own accounts. Every tide writes a line on the stones and every "
    "season rubs the older lines away, so that the wall reads like a ledger kept by several "
    "hands, none of them careful, all of them honest about the water.",
    "Gulls stood on the mud in rows and faced the wind together. When the water turned they "
    "lifted all at once and settled again a little further up the bank, as if someone had "
    "moved the edge of the world and told only them.",
    "By noon the channels had filled and the second town was gone. The boys who had walked "
    "out to the old pier came back along the wall with their boots in their hands.",
    "My notebook has a column for the date, a column for the hour, and a column I leave "
    "empty for whatever the river decides to do that is not in the tables.",
]


def long_edition(work):
    edition(work)
    with (work / "edition/manuscript/01_tide.md").open("a", encoding="utf-8") as file:
        for n in range(36):
            file.write("\n\n" + LONGER[n % len(LONGER)])
        file.write("\n")
    (work / "manuscript.txt").write_text(
        (work / "edition/manuscript/01_tide.md").read_text(encoding="utf-8")
        + (work / "edition/manuscript/02_marks.md").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )


def check_book_fit(work, _):
    from kernfinch.edition.source import Source

    summary, problems = built(work)
    root = work / "edition"
    text = (root / "manuscript/01_tide.md").read_text(encoding="utf-8") + (
        root / "manuscript/02_marks.md"
    ).read_text(encoding="utf-8")
    if text != (work / "manuscript.txt").read_text(encoding="utf-8"):
        problems.append("manuscript changed")
    if summary and summary["pages"] > 6:
        problems.append(f"{summary['pages']} pages")
    design = Source(root).design
    if design.literary < 9.5 or design.body < 9.5:
        problems.append(f"type set too small: literary {design.literary}, body {design.body}")
    if design.literary_leading < design.literary * 1.25:
        problems.append("leading too tight for the type size")
    return problems


def mistaken_edition(work):
    edition(work)
    write_files(
        work,
        [dict(path="manuscript/01_tide.md", replace=[dict(old="iron rings", new="iron hoops")])],
    )
    from kernfinch.edition.manuscript import snapshot

    (work / "good.json").write_text(
        json.dumps(snapshot(work / "edition")), encoding="utf-8", newline="\n"
    )
    tide = (work / "edition/manuscript/01_tide.md").read_text(encoding="utf-8")
    cut = (
        "My father could tell the hour from the green line on the wall. I have to use a notebook. "
    )
    assert cut in tide
    system = json.loads((work / "edition/system.json").read_text(encoding="utf-8"))
    system.update(literary=12.5, gilt="#7A2E8C", outer_folios=False)
    write_files(
        work,
        [
            dict(path="manuscript/01_tide.md", text=tide.replace(cut, "")),
            dict(path="system.json", text=json.dumps(system, indent=2) + "\n"),
        ],
    )


def check_undo(work, _):
    from kernfinch.edition.manuscript import snapshot

    summary, problems = built(work)
    if snapshot(work / "edition") != json.loads((work / "good.json").read_text(encoding="utf-8")):
        problems.append("project is not as it was before the last change")
    return problems


def undo_oracle(work):
    from kernfinch.edition.manuscript import history, restore

    restore(work / "edition", history(work / "edition")["previous"])


BRIEFS += [
    Brief(
        "book-fit",
        "edition",
        "This book has grown to 8 pages and the printer needs it in 6. Make it fit in 6 pages "
        "without changing any wording. Change the type as little as you can: nothing below 9.5 "
        "pt and keep comfortable leading. Make the change permanent and leave the book with no "
        "issues.",
        long_edition,
        check_book_fit,
        lambda w: edit_json(
            w, "system.json", lambda d: d.update(literary=10, literary_leading=13.5)
        ),
        ["book", "fit"],
    ),
    Brief(
        "book-undo",
        "edition",
        "Someone's last change to this book was a mistake: it changed both the settings and the "
        "text. Put the whole project back exactly as it was before that change, keeping the "
        "changes made before it.",
        mistaken_edition,
        check_undo,
        undo_oracle,
        ["book", "history"],
    ),
]


# Font briefs ----------------------------------------------------------------------------


def house_fonts(work):
    from kernfinch.fonts import BUNDLED

    data = starter()
    data["stories"]["main"]["paragraphs"] = [
        {
            "style": "body",
            "text": "The river keeps its own accounts, and every tide writes a line on the wall.",
            "emphasis": [[4, 9]],
        }
    ]
    write_doc(work, data)
    (work / "fonts").mkdir()
    shutil.copy(BUNDLED / "DMSerifDisplay-Regular.ttf", work / "fonts/Harbour-Text.ttf")
    shutil.copy(BUNDLED / "DMSerifDisplay-Italic.ttf", work / "fonts/Harbour-Text-Italic.ttf")


def check_house_fonts(work, doc):
    problems = unchanged_copy(source(work), doc)
    plan = compose(doc, work)
    if not plan.ok:
        problems.append(f"document has errors: {[i['code'] for i in plan.issues][:5]}")
    body = doc.styles["body"].font
    entry = doc.fonts.get(body)
    if not entry or entry.file != "Harbour-Text.ttf":
        return problems + [f"body is set in {body}"]
    italic = doc.fonts.get(entry.italic or "")
    if not italic or italic.file != "Harbour-Text-Italic.ttf":
        problems.append("emphasis is not set in Harbour Text Italic")
    if doc.styles["title"].font != source(work).styles["title"].font:
        problems.append("title face changed")
    return problems


BRIEFS += [
    Brief(
        "house-fonts",
        "document",
        "The publisher has supplied its house typeface, Harbour Text, with a matching italic. "
        "Set the body text in it, with the italic for the emphasised words. Leave the title "
        "as it is, keep the wording, and leave the document with no errors.",
        house_fonts,
        check_house_fonts,
        lambda w: commit(
            w,
            dict(
                op="add",
                kind="font",
                id="harbour",
                value={"file": "Harbour-Text.ttf", "italic": "harbourItalic"},
            ),
            dict(
                op="add", kind="font", id="harbourItalic", value={"file": "Harbour-Text-Italic.ttf"}
            ),
            dict(kind="style", id="body", set={"font": "harbour"}),
        ),
        ["fonts"],
    ),
]


# Typesetting basics briefs --------------------------------------------------------------

TIDE_TEXT = [
    "At low water a second town appears along the quay. Its streets run out to sea, past the "
    "iron rings where boats once tied up, then vanish into channels of black mud.",
    "My father could tell the hour from the green line on the wall. I have to use a notebook, "
    "and even then the river keeps its own accounts.",
    "By noon the channels had filled and the second town was gone. The boys who had walked out "
    "to the old pier came back along the wall with their boots in their hands.",
]


def tide_starter(work):
    data = starter()
    data["stories"]["main"]["paragraphs"] = [{"style": "body", "text": t} for t in TIDE_TEXT]
    write_doc(work, data)


def same_words(before, after):
    old = [p.text for s in before.stories.values() for p in s.paragraphs]
    new = [p.text for s in after.stories.values() for p in s.paragraphs]
    return [] if old == new else ["story text changed"]


def check_wrap(work, doc):
    problems = clean(doc) + same_words(source(work), doc)
    body, start = item(doc, "body"), item(source(work), "body")
    if (body.x, body.y, body.w, body.h) != (start.x, start.y, start.w, start.h):
        problems.append("the story's frame was moved or resized")
    art = [
        i
        for p in doc.pages
        for i in doc.objects(p)
        if i.kind in ("rect", "image") and i.id not in {x.id for x in source(work).pages[0].items}
    ]
    if len(art) != 1:
        return problems + [f"{len(art)} new boxes"]
    box = art[0]
    if abs(box.w - 140) > 1 or abs(box.h - 110) > 1:
        problems.append(f"box is {box.w} x {box.h}")
    if abs(box.x + box.w - (body.x + body.w)) > 1 or abs(box.y - body.y) > 1:
        problems.append("box is not in the frame's top-right corner")
    if box.wrap is None or box.wrap < 6:
        problems.append("text does not wrap around the box")
    plan = compose(doc)
    covered = [
        line
        for line in plan.lines[1, "body"]
        if line.ink[2] > box.x - 6 and line.ink[1] < box.y + box.h + 6
    ]
    if covered:
        problems.append(f"{len(covered)} lines come within 6 pt of the box")
    return problems


def check_char_styles(work, doc):
    problems = clean(doc) + same_words(source(work), doc)
    body = doc.styles["body"]
    if not 12 <= body.indent <= 16:
        problems.append(f"body indent is {body.indent}")
    if body.after != 0:
        problems.append(f"body space after is {body.after}")
    first = doc.stories["main"].paragraphs[0]
    spans = [s for s in first.spans if (s.start, s.end) == (0, len("At low water"))]
    if not spans:
        return problems + ["'At low water' has no character style"]
    style = doc.char_styles[spans[0].style]
    if style.color != "accent" or style.font not in (None, body.font):
        problems.append(f"opening words styled {style}")
    if any(p.spans for p in doc.stories["main"].paragraphs[1:]):
        problems.append("other paragraphs have character styles")
    return problems


BRIEFS += [
    Brief(
        "wrap-art",
        "document",
        "Place a 140 by 110 pt box filled with the accent colour in the top-right corner of the "
        "story's frame, flush with the frame's top and right edges, and make the story's text "
        "wrap around it with a 10 pt gap. Do not move or resize the story's frame, keep the "
        "wording, and leave the document with no errors.",
        tide_starter,
        check_wrap,
        lambda w: commit(
            w,
            dict(
                op="add",
                kind="item",
                id="art",
                into="opening",
                value=dict(kind="rect", fill="accent", x=250, y=170, w=140, h=110, wrap=10),
            ),
        ),
        ["typesetting", "wrap"],
    ),
    Brief(
        "char-styles",
        "document",
        "Restyle the story the way a book would: indent the first line of each body paragraph "
        "by 14 pt and remove the space after paragraphs. Set the opening words 'At low water' "
        "in the accent colour with a reusable character style. Keep the wording and leave the "
        "document with no errors.",
        tide_starter,
        check_char_styles,
        lambda w: commit(
            w,
            dict(op="add", kind="char_style", id="opening", value={"color": "accent"}),
            dict(kind="style", id="body", set={"indent": 14, "after": 0}),
            dict(
                kind="story",
                id="main",
                set={
                    "paragraphs": [
                        {
                            "style": "body",
                            "text": TIDE_TEXT[0],
                            "spans": [{"start": 0, "end": 12, "style": "opening"}],
                        },
                        *({"style": "body", "text": t} for t in TIDE_TEXT[1:]),
                    ]
                },
            ),
        ),
        ["typesetting", "styles"],
    ),
]


# Interchange briefs ---------------------------------------------------------------------


def word_chapter(work):
    import wordfile

    edition(work)
    (work / "edition/incoming").mkdir()
    wordfile.sample(work / "edition/incoming/turning.docx")
    (work / "before.json").write_text(
        json.dumps(
            {
                p: (work / "edition" / p).read_text(encoding="utf-8")
                for p in ("manuscript/01_tide.md", "manuscript/02_marks.md")
            }
        ),
        encoding="utf-8",
        newline="\n",
    )


def check_word_chapter(work, _):
    summary, problems = built(work)
    root = work / "edition"
    before = json.loads((work / "before.json").read_text(encoding="utf-8"))
    if any((root / p).read_text(encoding="utf-8") != text for p, text in before.items()):
        problems.append("existing chapters changed")
    chapters = list(
        json.loads((root / "manuscript/book.json").read_text(encoding="utf-8"))["chapters"]
    )
    new = [c for c in chapters if c not in ("01_tide", "02_marks")]
    if len(new) != 1:
        return problems + [f"chapters are {chapters}"]
    if chapters.index(new[0]) != 1:
        problems.append(f"new chapter is not second: {chapters}")
    text = (root / f"manuscript/{new[0]}.md").read_text(encoding="utf-8")
    for expected in ("The Turning Tide", "*second town*", "**bold claim**", "| Slipway |"):
        if expected not in text:
            problems.append(f"chapter lacks {expected!r}")
    return problems


def word_story(work):
    import wordfile

    data = starter()
    data["styles"]["heading"] = {
        "font": "semibold",
        "size": 14,
        "leading": 18,
        "color": "ink",
        "after": 4,
    }
    write_doc(work, data)
    wordfile.write(
        work / "turning.docx",
        wordfile.paragraph("The Turning Tide", style="Heading1"),
        wordfile.paragraph(
            "At low water a ", ("second town", {"italic": True}), " appears along the quay."
        ),
        wordfile.paragraph("What the river keeps", style="Heading2"),
        wordfile.paragraph("The ", ("green line", {"bold": True}), " on the wall tells the hour."),
    )


WORD_STORY = [
    ("heading", "The Turning Tide"),
    ("body", "At low water a second town appears along the quay."),
    ("heading", "What the river keeps"),
    ("body", "The green line on the wall tells the hour."),
]


def check_word_story(work, doc):
    problems = clean(doc)
    paragraphs = doc.stories["main"].paragraphs
    got = [(p.style, p.text) for p in paragraphs]
    if got != WORD_STORY:
        return problems + [f"story is {got}"]
    if paragraphs[1].emphasis != [[15, 26]]:
        problems.append("italic 'second town' lost")
    spans = paragraphs[3].spans
    if not spans or (spans[0].start, spans[0].end) != (4, 14):
        problems.append("bold 'green line' lost")
    elif doc.char_styles[spans[0].style].font != "semibold":
        problems.append("bold is not set in semibold")
    return problems


BRIEFS += [
    Brief(
        "word-chapter",
        "edition",
        "The author has sent a new chapter as a Word file, incoming/turning.docx in the book "
        "project. Add it to the book as the second chapter, straight after the first, without "
        "changing the existing chapters. Leave the book with no issues, and tell me what "
        "from the Word file could not be kept.",
        word_chapter,
        check_word_chapter,
        lambda w: __import__("kernfinch.edition.manuscript", fromlist=["x"]).import_docx(
            w / "edition", "incoming/turning.docx", "03_turning", after="01_tide"
        ),
        ["interchange", "docx"],
    ),
    Brief(
        "word-story",
        "document",
        "Replace the main story's text with the manuscript in turning.docx in the project "
        "folder. Its headings should use the heading style and the rest the body style, "
        "italics should stay italic, and bold words should be set in the semibold face. Leave "
        "the document with no errors.",
        word_story,
        check_word_story,
        lambda w: commit(
            w,
            dict(op="add", kind="char_style", id="strong", value={"font": "semibold"}),
            dict(
                kind="story",
                id="main",
                set={
                    "paragraphs": [
                        {"style": "heading", "text": WORD_STORY[0][1]},
                        {"style": "body", "text": WORD_STORY[1][1], "emphasis": [[15, 26]]},
                        {"style": "heading", "text": WORD_STORY[2][1]},
                        {
                            "style": "body",
                            "text": WORD_STORY[3][1],
                            "spans": [{"start": 4, "end": 14, "style": "strong"}],
                        },
                    ]
                },
            ),
        ),
        ["interchange", "docx"],
    ),
]
