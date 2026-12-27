"""One step from a manuscript to a finished book in a named style."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from ..model import digest, require
from ..output import proof
from .brands import DEFAULT, about, load
from .coverart import prepare
from .intake import ingest
from .masters import Grid
from .portable import front_matter
from .printpdf import produce
from .reading import join
from .sheets import MM, build
from .templates import plan

# The narrowest text, in points, that is set in two columns.
TWO_COLUMNS = 330
MARKDOWN = (".md", ".markdown")


def margins(trim_mm):
    """Smaller margins for a page that is smaller than those the layouts are drawn for."""
    wide, high = (v * MM for v in trim_mm)
    found = {}
    if wide < 433:
        inner, outer = round(max(50, wide * 0.135), 1), round(max(40, wide * 0.105), 1)
        found |= dict(inner=inner, outer=outer, literary_inner=inner, literary_outer=outer)
    if high < 600:
        found |= dict(top=round(max(50, high * 0.1), 1), bottom=round(max(54, high * 0.1), 1))
    return found


def recipe(style, template=None, trim_mm=None):
    """The brand of a style on the page layout that shows it best. A page that is too narrow for
    two columns has one."""
    said = about(style)
    chosen = template or said.get("template", "hearth")
    # The adjustments of a style belong to its own layout.
    parts = said.get("parts") if chosen == said.get("template") else None
    made = plan(chosen, load(style), parts=parts)
    if trim_mm and made.template.parts and made.template.parts.columns == 2:
        sides = Grid().model_dump() | margins(trim_mm)
        if trim_mm[0] * MM - sides["inner"] - sides["outer"] < TWO_COLUMNS:
            made = plan(chosen, load(style), parts=(parts or {}) | dict(columns=1))
    return made


def cover(style, title, author, trim_mm, root, drawing="auto", picture=None, look=None, alt=None):
    """A front cover in the style. It has your picture, or a drawing that fits the title.
    Gives the composed page and what there is to say about it."""
    front = plan("front-cover", load(style))
    values = dict(title=title, credit=author, width_mm=trim_mm[0], height_mm=trim_mm[1])
    notes = []
    if picture:
        data, filled, ppi = prepare(picture, load(style), trim_mm)
        if look in (None, "poster"):
            values["arrangement"] = filled
        else:
            values["arrangement"], data = look, Path(picture).read_bytes()
        name = "art/cover" + (".jpg" if look in (None, "poster") else Path(picture).suffix.lower())
        (Path(root) / "art").mkdir(exist_ok=True)
        (Path(root) / name).write_bytes(data)
        values |= dict(art=name, alt=alt or f"The cover picture of {title}")
        if ppi < 200:
            notes.append(f"The cover picture has {ppi} dots per inch. A printer needs about 300.")
    else:
        values |= dict(arrangement=look) if look else {}
        values |= dict(drawing=drawing) if drawing != "auto" else {}
    return build(front, values, root)[0], notes


def named(paths):
    """What the top of a Markdown file says about the book: title, author, style, and its
    drawing or cover picture.
    Without a title, a book has the name of its first heading or of its file."""
    first, fields = Path(paths[0]), {}
    if first.suffix.lower() in MARKDOWN and first.is_file():
        text = first.read_text(encoding="utf-8-sig", errors="replace")
        _, fields = front_matter(text.replace("\r\n", "\n"), first.name, [])
        if not fields.get("title"):
            for line in text.splitlines():
                if found := re.match(r"#\s+(.+?)\s*(?:\{[^}]*\})?\s*#*$", line):
                    fields["title"] = re.sub(r"[*_`]", "", found[1])
                    break
    title = fields.get("title") or re.sub(r"[-_ ]+", " ", first.stem).strip().capitalize()
    return fields | dict(title=title or "Untitled")


def write(path, value):
    text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def make(
    paths,
    style,
    out,
    title=None,
    author="",
    trim_mm=None,
    template=None,
    illustrations=None,
    drawing=None,
    picture=None,
    look=None,
):
    """Import a manuscript, or take a book folder, and build it in a style. The new folder has
    the book to read on screen, the pages for a printer, the cover and the project to go on
    with. The manuscript itself is not changed."""
    paths, out = [Path(p) for p in paths], Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new folder for --out")
    for path in paths:
        require(path.exists(), "input", "No such manuscript", path=str(path))
    ready = len(paths) == 1 and paths[0].is_dir()
    found = {} if ready else named(paths)
    style = style or found.get("style") or DEFAULT
    look = look or found.get("cover-look")
    if not picture and not drawing and found.get("cover"):
        picture = paths[0].parent / found["cover"]
    require(not (picture and drawing), "input", "Give a picture or a drawing for the cover")
    drawing = drawing or found.get("drawing") or "auto"
    require(
        look != "poster" or picture, "input", "A cover that is filled needs a picture (--cover)"
    )
    chosen = recipe(style, template, trim_mm)
    out.parent.mkdir(parents=True, exist_ok=True)
    notes = []
    with TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "book"
        dest.mkdir()
        if ready:
            require(
                not (trim_mm or illustrations),
                "input",
                "A book folder keeps its page size and pictures. Change them in the folder",
            )
            root = paths[0].resolve()
            meta = json.loads((root / "manuscript/book.json").read_text(encoding="utf-8"))
            title, author = title or meta.get("title") or root.name, author or meta.get("author")
        else:
            root = dest / "project"
            title, author = title or found["title"], author or found.get("author", "")
            ingest(paths, root, title, author, illustrations=illustrations)
            system = json.loads((root / "system.json").read_text(encoding="utf-8"))
            said = about(style)
            size = trim_mm or said.get("trim_mm")
            system |= dict(soft_edges=False) | said.get("type", {})
            write(
                root / "system.json",
                system | ({"trim_mm": size} | (margins(size) if trim_mm else {}) if size else {}),
            )
        patch = chosen.patch()
        write(dest / "design.json", patch)
        made = produce(root, dest / "print", design=patch)
        from .source import Source

        size = Source(root).design.trim_mm
        interior, front, shows = (dest / "print/interior.pdf").read_bytes(), None, []
        if author:
            page, said = cover(
                style, title, author, size, root, drawing, picture, look, found.get("cover-alt")
            )
            notes += said
            write(dest / "cover.json", page.doc.model_dump())
            front = proof(page)[0]
            (dest / "print/cover.pdf").write_bytes(front)
        else:
            notes.append("Give --author to get a cover.")
        book, _ = join(interior, front, shows=shows)
        (dest / "book.pdf").write_bytes(book)
        dest.rename(out)
    return dict(
        ok=True,
        title=title,
        style=style,
        template=chosen.template.key,
        pages=made["pages"],
        trim_mm=size,
        book=str(out / "book.pdf"),
        print=str(out / "print"),
        project=str(paths[0] if ready else out / "project"),
        design=str(out / "design.json"),
        sha256=digest(book),
        notes=notes + made.get("font_notes", []),
    )
