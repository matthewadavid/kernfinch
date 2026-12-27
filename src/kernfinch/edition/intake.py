"""Create an editable book from a complete Word story or ordered Markdown files."""

import re
import shutil
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from .. import docx
from ..model import LayoutError, digest, require, strict_load
from ..output import LOCK
from ..pictures import open_picture, whole
from ..wording import chapter_number
from .brandbook import write
from .source import Source, read_blocks

IMAGE = re.compile(r"!\[([^\]\n]*)\]\(([^)\n]+)\)")
CITE = re.compile(r"(?i:\b(?:pages?|pp?\.)\s+)?\{\{page:([\w-]+)\}\}|\[([^\]\n]+)\]\(#([\w-]+)\)")


def resolve_references(chapters, mapping):
    """Only an explicit external title may replace a page outside this edition."""
    require(
        isinstance(mapping, dict)
        and all(
            re.fullmatch(r"[\w-]+", key)
            and isinstance(label, str)
            and label.strip()
            and len(label) <= 180
            and not re.search(r"[\n\r{}*\[\]]", label)
            for key, label in mapping.items()
        ),
        "reference",
        "Use target IDs and plain section names",
    )
    local = {b.key for key, text, _ in chapters for b in read_blocks(text, key) if b.key}
    require(
        not local.intersection(mapping),
        "reference",
        "An external title would hide a local destination",
    )
    log = []
    output = []
    for name, text, running in chapters:

        def replace(m):
            target = m[1] or m[3]
            if target not in mapping:
                return m[0]
            label = mapping[target].strip()
            log.append(dict(chapter=name, target=target, original=m[0], label=label))
            return (m[2] + " (" + label + ")") if m[2] else label

        output.append((name, CITE.sub(replace, text), running))
    require(set(mapping) == {r["target"] for r in log}, "reference", "Unused external reference")
    return output, log


def body_letters(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def titled(text, title, filename, log):
    """Leave out a heading that only repeats the book's title above the first section. The
    title page has it already, and it would have a page and a contents entry of its own."""
    from .portable import GONE

    lines = text.split("\n")
    written = [i for i, line in enumerate(lines) if line.strip() and line != GONE]
    if len(written) < 2 or not all(lines[i].startswith("# ") for i in written[:2]):
        return text
    name = re.fullmatch(r"# (.+?) \{#s1-\d+\}", lines[written[0]].strip())
    # A subtitle can follow the title, but "Tidewater" or "Tide: Part One" is a section.
    rest = re.fullmatch(
        re.escape(title.strip()) + r"(?:\s*[:–—-]\s*(.+))?",
        re.sub(r"[*_]", "", name[1]) if name else "",
        re.I,
    )
    if rest and not (rest[1] and chapter_number(rest[1])):
        log.append(
            dict(file=filename, line=written[0] + 1, original="# " + name[1], kind="title_left_out")
        )
        lines[written[0]] = GONE
    return "\n".join(lines)


def before_section(rows, at):
    """Whether a new section or the end comes next, so that a scene break has no scene."""
    following = next((line for _, line in rows[at:] if line.strip(" \0")), "# ")
    return following.startswith("# ")


def word_inventory(path):
    """Compare the main story in XML order with the reader before styling or pagination."""
    with docx.package(path) as archive:
        root = docx.part(archive, "word/document.xml").find(docx.W + "body")
        xml = docx.story_text(root)
    blocks, _ = docx.read(path, notes=True)
    text = []
    for item in blocks:
        if item["role"] == "note":
            continue
        if item["role"] == "table":
            text.extend(c for row in item["rows"] for c in row)
        elif item["role"] == "tabs":
            text.extend(field[0] for field in item["fields"])
        else:
            text.append(item.get("text", ""))
    a = body_letters(xml)
    b = body_letters(re.sub(r"\[\^[fe]\d+\]", "", "".join(text)))
    return dict(
        source_characters=len(a),
        read_characters=len(b),
        ordered_match=a == b,
        source_digest=digest(a.encode()),
        reader_digest=digest(b.encode()),
        scope="Main story Unicode letters and digits before formatting. Generated contents and separate note stories excluded.",
    )


def copy_image(path, base, folder, slot):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,140}", slot), "asset", "Use a plain artwork ID")
    file = path.resolve()
    require(
        file.is_relative_to(base.resolve()) and file.is_file(),
        "asset",
        "Choose a local image in the specified source tree",
        slot=slot,
    )
    require(
        file.stat().st_size <= docx.LIMIT,
        "asset",
        "Illustration exceeds the input limit",
        slot=slot,
    )
    with open_picture(file, formats=["JPEG", "PNG"]) as im:
        require(
            im.width * im.height < 36000000,
            "asset",
            "Use a picture under 36 megapixels",
            slot=slot,
        )
        ext = ".jpg" if im.format == "JPEG" else ".png"
    whole(file)
    dest = folder / (slot + ext)
    content = file.read_bytes()
    if dest.exists():
        require(content == dest.read_bytes(), "asset", "Conflicting artwork IDs", slot=slot)
    else:
        dest.write_bytes(content)
    return dict(asset=slot, sha256=digest(content), file=file.name)


def anchored_sections(text, prepared, chapter):
    """Give each section heading an ID, and headings below the third level the third. The
    ID holds the heading's place in the prepared original, whatever changed since."""
    out = []
    block = ""
    at = 0
    for line, before in zip(text.split("\n"), prepared.split("\n"), strict=True):
        value = line.strip()
        if not re.search(r"\bdiagram\b", block):
            line = re.sub(r"^#{4,} ", "### ", line)
        if block:
            block = "" if value == ":::" else block
        elif value.startswith(":::"):
            block = value
        elif line.startswith("# ") and not re.search(r"\{#[\w-]+", line):
            line += f" {{#s{chapter}-{at}}}"
        out.append(line)
        at += len(re.sub(r"^#{4,} ", "### ", before)) + 1
    return "\n".join(out)


def deep_headings(text, prepared, stats):
    """Headings of the fourth level or below that are under one of the third become bold
    labels, as Kernfinch has three levels. Returns (text, their line numbers)."""
    from .portable import outside

    lines, before = text.split("\n"), prepared.split("\n")
    taken = {i for first, (last, _) in stats.items() for i in range(first, last + 1)}
    level, changed = 0, []
    for i in outside(lines):
        if i in taken or not (heading := re.match(r"(#{1,3}) (.+)", lines[i])):
            continue
        if not before[i].startswith("####"):
            level = len(heading[1])
        elif level == 3:
            name, key = re.fullmatch(r"(.*?)((?: \{#[\w-]+\})?)", heading[2].strip()).groups()
            if name and not re.search(r"[{}]|\*\*", name):
                lines[i] = f"**{name}**{key}"
                changed.append(i + 1)
    return "\n".join(lines), changed


def markdown(paths, root, meta, assets, external):
    from .manuscript import diagram_marks, display_marks, drawable, plain
    from .portable import (
        GONE,
        boxes,
        curled,
        divider,
        emphasis,
        front_matter,
        heading_notes,
        prepare,
        statblocks,
        summary,
        unwrap,
        warnings,
    )

    title = meta["title"]
    # The generated front matter must yield to the author's anchors, including links
    # to a supplied contents section. Duplicate source IDs remain an error.
    originals, unseen = [], []
    for path in paths:
        text = plain(path.read_bytes(), path.name).removeprefix("\ufeff")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        counts = docx.Losses()
        # A line separator inside a line is no end of a paragraph or a table row.
        originals.append(re.sub("[\u2028\u2029\u0085\v\f]", " ", text))
        separators = sum(a != b for a, b in zip(text, originals[-1]))
        originals[-1] = docx.visible(originals[-1], counts)
        for kind, count in (("line_separator", separators), ("invisible", counts.total())):
            if count:
                unseen.append(dict(file=path.name, kind=kind, count=count))
    reserved = {key for text in originals for key in re.findall(r"\{#([\w-]+)", text)}

    def generated(key):
        candidate = key
        while candidate in reserved:
            candidate = "kf-" + candidate
        return candidate

    start, toc = generated("title"), generated("contents")
    chapters = [
        (
            "front",
            f'# {title} {{#{start} family="title"}}\n\n# Contents {{#{toc} family="toc"}}\n\n:::toc\n:::\n',
            title,
        )
    ]
    art = root / "art"
    art.mkdir()
    illustrations = {}
    transformations = unseen
    review = []
    kept = drawable()
    used = {start, toc}
    for j, path in enumerate(paths, 1):
        key = f"chapter{j}"
        text, fields = front_matter(originals[j - 1], path.name, transformations)
        text, unknown = boxes(text, path.name, transformations)
        prepared = prepare(text, path.name, transformations)
        text, apart = unwrap(prepared, path.name, transformations)
        text = emphasis(text, path.name, transformations)
        text = heading_notes(text, path.name, transformations)
        text = curled(text, path.name, transformations)
        review += warnings(text, path.name, fields, apart)
        review += [
            dict(
                file=path.name,
                what=f'No box is called "{name}". It is set as a sidebar',
                count=len(at),
                lines=at[:20],
            )
            for name, at in unknown.items()
        ]
        text = anchored_sections(text, prepared, j)
        if j == 1:
            whole = text
            text = titled(text, title, path.name, transformations)
            repeated = text != whole
        stats = statblocks(text, path.name, transformations)
        text, deep = deep_headings(text, prepared, stats)
        if deep:
            transformations.append(summary(path.name, "heading_label", deep))
        rows = []
        end = 0
        for n, line in enumerate(text.rstrip("\n").split("\n"), 1):
            if n - 1 in stats:
                last, block = stats[n - 1]
                end = last + 1
                rows += [(n, row) for row in block]
            elif n > end:
                rows.append((n, line))
        out = []
        inside = drawing = hidden = False
        for at, (n, line) in enumerate(rows, 1):
            if line == GONE:
                continue
            value = line.strip()
            commented = hidden or "<!--" in value
            hidden = value.rfind("<!--") > value.rfind("-->") or hidden and "-->" not in value
            if not inside and not commented and (picture := IMAGE.fullmatch(value)):
                base = assets or path.parent
                href = Path(unquote(picture[2].strip("<> ")))
                require(not href.is_absolute(), "asset", "Use a relative image link")
                slot = re.sub(r"[^a-zA-Z0-9_-]", "-", href.stem)[:115] or "image"
                slot = f"img-{j}-{n}-{slot}"
                illustrations[slot] = copy_image(path.parent / href, base, art, slot)
                alt = re.sub(r'["{}]', "'", picture[1])
                out.extend([f':::art {{slot="{slot}" layout="auto" alt="{alt}"}}', ":::"])
                continue
            if not inside and divider(value) and before_section(rows, at):
                transformations.append(
                    dict(file=path.name, line=n, original=value, kind="divider_left_out")
                )
                continue
            if not inside and divider(value):
                transformations.append(dict(file=path.name, line=n, original=value, kind="scene"))
                out.extend([":::scene", ":::"])
                continue
            if value.startswith(":::"):
                inside = value != ":::"
                drawing = bool(re.search(r"\bdiagram\b", value))
            require(
                inside or commented or not IMAGE.search(line),
                "asset",
                "Place each image link on its own line",
                file=path.name,
                line=n,
            )
            if not value.startswith(":::"):
                # A sign in a diagram keeps one place, so that the columns stay in line.
                line, found = diagram_marks(line) if drawing else display_marks(line, kept)
                transformations += [
                    dict(
                        file=path.name,
                        line=n,
                        kind="symbol",
                        original=symbol,
                        substitute=substitute,
                        count=count,
                    )
                    for symbol, substitute, count in found
                ]
            out.append(line)
        if not next((ln for ln in out if ln.strip()), "").startswith("# "):
            heading = re.sub(r"[{}]", "", fields.get("title", "")) or path.stem
            out.insert(0, f"# {heading} {{#{key}}}")
        value = "\n".join(out) + "\n"
        try:
            blocks = read_blocks(value, key)
        except LayoutError as exc:
            exc.detail.setdefault("file", path.name)  # The name the author knows.
            raise
        for block in blocks:
            if block.key:
                require(
                    block.key not in used,
                    "duplicate",
                    "Use unique section identifiers",
                    key=block.key,
                )
                used.add(block.key)
            if block.kind == "art":
                slot = block.attr["slot"]
                if slot in illustrations:
                    continue
                base = assets or path.parent
                require(
                    re.fullmatch(r"[a-zA-Z0-9_-]{1,140}", slot), "asset", "Use a plain artwork ID"
                )
                candidates = [
                    base / "art" / (slot + suffix) for suffix in (".png", ".jpg", ".jpeg")
                ]
                hits = [f for f in candidates if f.is_file()]
                require(
                    len(hits) == 1,
                    "asset",
                    "Expected one local illustration for the slot",
                    slot=slot,
                )
                illustrations[slot] = copy_image(hits[0], base, art, slot)
        head = next(b.text for b in blocks if b.kind == "section")
        # The first file's running head: the title it repeated, not the first of its sections.
        chapters.append((key, value, (title if j == 1 and repeated else head)[:65]))
    from .semantic import named

    chapters, records = named(chapters, meta, used | set(external))
    if records:
        transformations.extend(dict(kind="named_reference", **r) for r in records)
    chapters, refs = resolve_references(chapters, external)
    for key, text, head in chapters:
        (root / "manuscript" / (key + ".md")).write_text(text, encoding="utf-8", newline="\n")
        meta["chapters"][key] = dict(running=head)
    write(root / "manuscript/book.json", meta)
    return dict(
        illustrations=list(illustrations.values()),
        transformations=transformations,
        external=refs,
        warnings=review,
    )


def ingest(paths, out, title, author="", assets=None, external=None, *, illustrations=None):
    from .manuscript import import_docx

    paths = [Path(f) for f in paths]
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new book folder")
    require(
        1 <= len(paths) <= 200 and len(set(p.resolve() for p in paths)) == len(paths),
        "input",
        "Choose unique source files in reading order",
    )
    word = len(paths) == 1 and paths[0].suffix.lower() == ".docx"
    require(
        word or all(p.suffix.lower() in (".md", ".markdown") for p in paths),
        "input",
        "Choose one DOCX or ordered Markdown files",
    )
    require(
        title.strip() and not re.search(r"[\r\n{}]", title + author),
        "title",
        "Use a plain book title and author",
    )
    require(
        external is None or isinstance(external, dict),
        "reference",
        "Give external titles as a JSON object of target IDs and section names",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp) / "project"
        (root / "manuscript").mkdir(parents=True)
        originals = root / "originals"
        originals.mkdir()
        files = []
        for n, p in enumerate(paths, 1):
            require(
                p.is_file() and p.stat().st_size <= (300_000_000 if word else 4_000_000),
                "input",
                "Choose a local manuscript within the file limit",
            )
            dest = originals / f"{n:03d}{p.suffix.lower()}"
            shutil.copyfile(p, dest)
            files.append(
                dict(
                    file=p.name,
                    path=dest.relative_to(root).as_posix(),
                    sha256=digest(dest.read_bytes()),
                )
            )
        meta = dict(title=title, author=author, parts=[], chapters={})
        write(
            root / "system.json",
            dict(
                version="1.1",
                name=title,
                composer="quality",
                finish_pages=True,
                optical=True,
                whole_word_endings=True,
                table_mode="flow",
            ),
        )
        write(root / "manuscript/book.json", meta)
        if word:
            try:
                items = import_docx(root, files[0]["path"], "text", split=True, external=external)[
                    "imported"
                ]
            except LayoutError as exc:
                if exc.detail.get("file") == Path(files[0]["path"]).name:
                    exc.detail["file"] = files[0]["file"]  # The name the author knows.
                raise
            items["coverage"] = word_inventory(originals / "001.docx")
        else:
            items = markdown(paths, root, meta, Path(assets) if assets else None, external or {})
        if illustrations is not None:
            from .illustrate import insert

            items["narrative_art"] = insert(root, illustrations)
        source = Source(root)
        require(
            all(
                digest(f.read_bytes()) == entry["sha256"]
                for f, entry in zip(paths, files, strict=True)
            ),
            "stale",
            "Source changed during intake",
        )
        for block in source.art:
            source.asset(block.attr["slot"])
        result = dict(
            format=1,
            title=title,
            files=files,
            chapters=len(source.chapters),
            sections=len(source.headings),
            art=len(source.art),
            project=source.hashes,
            details=items,
        )
        write(root / "intake.json", result)
        root.rename(out)
    return result


def verify_intake(root):
    path = root / "intake.json"
    if not path.is_file():
        return dict(status="No intake record")
    rec = strict_load(path.read_bytes())
    if rec.get("format") != 1:
        return dict(status="Legacy intake")
    expected = rec["project"] | {f["path"]: f["sha256"] for f in rec["files"]}
    changed = []
    for name, sha in expected.items():
        file = (root / name).resolve()
        if (
            not file.is_relative_to(root.resolve())
            or not file.is_file()
            or digest(file.read_bytes()) != sha
        ):
            changed.append(name)
    binding = rec["details"].get("reference_binding")
    if binding:
        evidence = root / "reference-bind.json"
        try:
            valid = (
                not evidence.is_symlink()
                and evidence.is_file()
                and digest(strict_load(evidence.read_bytes())) == binding
            )
        except (OSError, ValueError):
            valid = False
        if not valid:
            changed.append(evidence.name)
    return dict(
        status="Changed" if changed else "Verified",
        changed=changed,
        files=len(rec["files"]),
        sections=rec["sections"],
        art=rec["art"],
        coverage=rec["details"].get("coverage"),
        warnings=rec["details"].get("warnings", []),
        record_sha256=digest(path.read_bytes()),
    )
