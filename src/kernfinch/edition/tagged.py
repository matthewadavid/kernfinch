"""Logical reading order for native digital proofs. Print separations are unchanged."""

import re
from bisect import bisect_right
from collections import defaultdict
from io import BytesIO
from itertools import accumulate

from pypdf import PdfWriter
from pypdf.generic import ArrayObject as Array
from pypdf.generic import (
    BooleanObject,
    ContentStream,
    DictionaryObject,
    NameObject,
    StreamObject,
)
from pypdf.generic import NumberObject as Number
from pypdf.generic import TextStringObject as Text

from ..model import require
from .source import LINK
from .type import Cut, Origin, tokens


def name(value):
    return NameObject("/" + value)


def fields(**values):
    return DictionaryObject({name(k): v for k, v in values.items()})


def opening(text):
    """The first sentence of a paragraph, to name a link to it. Empty without letters."""
    text = LINK.sub(r"\1", re.sub(r"[*_`]|\{\{.*?\}\}|\[\^[^\]]+\]", "", text)).strip()
    title = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    if len(title) > 76:
        title = title[:74].rsplit(" ", 1)[0] + "…"
    return title if any(c.isalpha() for c in title) else ""


class Tags:
    """Collect marked content in the same pass that paints it, without reflow."""

    def __init__(self, edition):
        self.pages = []
        self.lines = []
        self.open = {}  # Where a word that goes on in the next line starts: {origin: place}.
        self.connect = []
        self.depth = []
        self.adjusted = []
        self.targets = {number: key for key, number in edition.s.targets.items()}
        self.labels = {h.key: h.text for _, h in edition.s.headings}
        self.labels.update(edition.outline)
        for _, _, blocks in edition.s.chapters:
            for b in blocks:
                if b.key and b.kind in ("h2", "h3"):
                    self.labels[b.key] = b.text
                elif b.key and b.key not in self.labels:
                    self.labels[b.key] = opening(b.text or " ".join(map(str, b.body or ())))
            pending = None
            for b in blocks:
                if b.kind == "section":
                    pending = b.key if re.fullmatch(r"\d+", b.text.strip()) else None
                elif pending and b.kind in ("body", "h2", "h3"):
                    title = opening(b.text)
                    if title:
                        self.labels[pending] = title
                        pending = None
        self.tables = defaultdict(list)
        self.alt = {b.attr["slot"]: b.attr.get("alt", "") for b in edition.s.art}
        if hasattr(edition.s, "selection"):
            self.alt.setdefault("logo", edition.s.selection.brand.imprint)
        for source, table in edition.tables.items():
            for area in table.get("regions", ()):
                self.tables[area["page"]].append(
                    (
                        source,
                        area,
                        list(accumulate(table["widths"])),
                        list(accumulate(area["heights"])),
                    )
                )

    def cell(self, page, x, y):
        for key, area, cols, rows in self.tables[page]:
            left, top = x - area["x"], y - area["y"]
            if 0 <= left < area["w"] and 0 <= top < area["h"]:
                return (
                    key,
                    min(bisect_right(rows, top), len(rows) - 1),
                    min(bisect_right(cols, left), len(cols) - 1),
                    len(cols),
                )

    def divided(self, text, glyphs):
        """Draw a word whose last glyph is an added hyphen, as a soft hyphen. PDF asks for this
        so that a reader can tell it from a hyphen in the text."""
        text.textOut(glyphs[:-1])
        text._code.append("/Span <</ActualText <FEFF00AD>>> BDC")
        text.textOut(glyphs[-1:])
        text._code.append("EMC")

    def whole(self, origin, value, lines, last):
        """The text of a line, less the end of a word that started on an earlier line. That
        moves up to its beginning. Nothing else on the line leaves None."""
        place = lines, len(lines)
        if begun := self.open.pop(origin, None):
            row, at, added = begun
            end, _, value = value.partition(" ")
            row[at] = (row[at][:-1] if added else row[at]) + end
            if not value:
                value, place = None, (row, at)
        if isinstance(last, Cut):
            self.open[origin] = (*place, last.added)
        return value

    def operations(self, c, page):
        entries = []
        self.pages.append(entries)
        lines, internal, external = [], [], []
        self.lines.append(lines)
        self.connect.append((internal, external))
        for index, op in enumerate(page.box.ops):
            kind, x, y, *d = op
            role, origin, cell, alt, flow = None, None, None, "", None
            if kind == "art":
                role = "Figure"
                alt = self.alt.get(d[0], "")
                if d[3] in ("left", "right"):  # One picture across two pages.
                    origin = d[3]
            if kind == "balloon":
                role = "P"
            if kind == "line":
                runs = d[3]
                origin = getattr(runs, "origin", None)
                initial = origin == "initial"
                if initial:
                    # A large first letter is a line of its own, before the first line.
                    origin = next(o[6].origin for o in page.box.ops[index + 1 :] if o[0] == "line")
                label = getattr(origin, "role", None)
                flow = getattr(origin, "flow", None)
                cell = self.cell(page.number, x, y)
                if cell:
                    role = "TH" if not cell[1] else "TD"
                elif label not in {"running head", "folio", "ornament"}:
                    role = {"chapter title": "H1", "h2": "H2", "h3": "H3", "footnote": "Note"}.get(
                        label, "P"
                    )
                    if flow in {"Heading 2", "Heading 3", "Quote"}:
                        role = {"Heading 2": "H2", "Heading 3": "H3", "Quote": "BlockQuote"}[flow]
                    if origin == "label":
                        role = "Lbl"
            if role and role in {"H1", "H2", "H3"}:
                requested = int(role[1])
                while self.depth and self.depth[-1] >= requested:
                    self.depth.pop()
                self.depth.append(requested)
                if len(self.depth) != requested:
                    self.adjusted.append(
                        dict(
                            page=page.number,
                            mcid=len(entries),
                            original=role,
                            level=len(self.depth),
                        )
                    )
                role = f"H{len(self.depth)}"
            if role:
                value = ""
                if kind == "line":
                    keys = (
                        [runs.link[0]]
                        if getattr(runs, "link", None)
                        else [
                            self.targets[number]
                            for _, _, w in runs
                            for _, _, number in getattr(w, "links", ())
                        ]
                    )
                    internal.extend(
                        (len(entries), self.labels.get(key, ""), bool(getattr(runs, "link", None)))
                        for key in keys
                    )
                    if getattr(origin, "url", None):
                        external.append((len(entries), origin.url, True))
                    last = None
                    for offset, face, word in runs:
                        if last is not None and offset - last > 0.3:
                            value += " "
                        value += word
                        last = offset + getattr(runs, "factor", 1) * page.types.width(
                            ((face, word),), d[0], d[1]
                        )
                    if initial:
                        first = "".join(part for _, part in tokens(origin.text, origin.face)[0])
                        if first[1:2].strip():
                            self.open[origin] = lines, len(lines), False
                    elif isinstance(origin, Origin):
                        value = self.whole(origin, value, lines, runs[-1][2])
                lines.append(value)
                c.addLiteral(f"/{role} <</MCID {len(entries)}>> BDC")
                entries.append((role, origin, cell, alt, flow))
            else:
                c.addLiteral("/Artifact BMC")
            yield index, op
            c.addLiteral("EMC")

    def save(self, path):
        """Install the tree, reciprocal parent references and annotation keys."""
        writer = PdfWriter(clone_from=BytesIO(path.read_bytes()))
        require(len(writer.pages) == len(self.pages), "structure", "Tagged page count changed")
        root = writer.root_object
        tree = fields(Type=name("StructTreeRoot"), K=Array())
        tree_ref = writer._add_object(tree)
        root[name("StructTreeRoot")] = tree_ref
        root[name("MarkInfo")] = fields(Marked=BooleanObject(True))
        root[name("ViewerPreferences")] = fields(DisplayDocTitle=BooleanObject(True))
        parents = Array()
        page_ref = None

        def node(parent, role):
            entry = fields(Type=name("StructElem"), S=name(role), P=parent, K=Array())
            if page_ref:
                entry[name("Pg")] = page_ref
            ref = writer._add_object(entry)
            parent.get_object()["/K"].append(ref)
            return ref

        document = node(tree_ref, "Document")
        key = 0
        across = None  # The figure whose other half is on the next page.
        for page, entries, mapping in zip(writer.pages, self.pages, self.connect, strict=True):
            page_ref = page.indirect_reference
            page[name("Tabs")] = name("S")
            page[name("StructParents")] = Number(key)
            owners = Array()
            parents.extend([Number(key), owners])
            key += 1
            tables = {}
            previous = group = item = None
            annotations = [
                ref
                for ref in page.get("/Annots", [])
                if ref.get_object().get("/Subtype") == "/Link"
            ]
            refs = defaultdict(list)
            require(
                len(annotations) == len(mapping[0]) + len(mapping[1]),
                "structure",
                "Unmatched link annotation",
            )
            for (index, text, whole), ref in zip(mapping[0] + mapping[1], annotations, strict=True):
                refs[index].append((text, whole, ref))
            for i, (role, origin, cell, alt, flow) in enumerate(entries):
                if role == "Figure" and origin == "right" and across:
                    owners.append(across)
                    across.get_object()["/K"].append(
                        fields(Type=name("MCR"), Pg=page_ref, MCID=Number(i))
                    )
                    across = previous = group = item = None
                    continue
                if cell:
                    source, row, col, width = cell
                    if source not in tables:
                        tables[source] = (node(document, "Table"), {})
                    table, rows = tables[source]
                    if row not in rows:
                        tr = node(table, "TR")
                        rows[row] = [node(tr, role) for _ in range(width)]
                        if role == "TH":
                            for header in rows[row]:
                                header.get_object()[name("A")] = fields(
                                    O=name("Table"), Scope=name("Column")
                                )
                    target = rows[row][col]
                    group = item = previous = None
                elif role == "Lbl" or (flow or "").split(" ")[0] in {"Bullet", "Number"}:
                    if group is None:
                        group = node(document, "L")
                    if (
                        role == "Lbl"
                        or item is None
                        or (previous and previous[0] == "LBody" and previous[1] is not origin)
                    ):
                        item = node(group, "LI")
                    tag = "Lbl" if role == "Lbl" else "LBody"
                    if (
                        not previous
                        or previous[0] != tag
                        or previous[1] is not origin
                        or tag == "Lbl"
                    ):
                        target = node(item, tag)
                    previous = (tag, origin)
                else:
                    group = item = None
                    if (
                        not previous
                        or previous[0] != role
                        or origin is None
                        or origin is not previous[1]
                    ):
                        target = node(document, role)
                    previous = (role, origin)
                    if role == "Figure" and origin == "left":
                        across = target
                if alt.strip():
                    target.get_object()[name("Alt")] = Text(alt)
                # Keep each annotation beside its text, including inside list or table cells.
                # Whole-line links own their marked text. An inline reference follows its line.
                entire = len(refs[i]) == 1 and refs[i][0][1]
                if not entire:
                    owners.append(target)
                    target.get_object()["/K"].append(Number(i))
                for text, _, ref in refs[i]:
                    annotation = ref.get_object()
                    link = node(target, "Link")
                    contents = str(
                        annotation.get("/Contents") or annotation.get("/A", {}).get("/URI") or ""
                    )
                    label = (
                        f"{text} ({contents})" if text and text != contents else contents or text
                    )
                    annotation[name("Contents")] = Text(label)
                    link.get_object()[name("Alt")] = Text(label)
                    annotation[name("StructParent")] = Number(key)
                    children = link.get_object()["/K"]
                    children.append(fields(Type=name("OBJR"), Obj=ref, Pg=page_ref))
                    if entire:
                        owners.append(link)
                        children.append(Number(i))
                    parents.extend([Number(key), link])
                    key += 1
        tree[name("ParentTree")] = writer._add_object(fields(Nums=parents))
        tree[name("ParentTreeNextKey")] = Number(key)
        writer.write(path)
        writer.close()


def tag_cover(writer, page, alt):
    """Add a cover, already the first page of a tagged book, to the reading order as one
    picture described by alt. Its web links follow it."""
    tree = writer.root_object["/StructTreeRoot"]
    document = tree["/K"].get_object()[0]
    parents, key = tree["/ParentTree"]["/Nums"], int(tree["/ParentTreeNextKey"])
    here = page.indirect_reference

    # Marks and keys from the program that made the cover belong to a tree it no longer has.
    art = page["/Resources"].get("/XObject") if "/Resources" in page else None
    for held in (page, *(ref.get_object() for ref in (art.get_object() if art else {}).values())):
        held.pop("/StructParents", None)
        held.pop("/StructParent", None)
    painted = page.get_contents()
    data = painted.get_data() if painted is not None else b""
    if re.search(rb"\b(?:BMC|BDC|MP|DP)\b", data):
        content, kept, open_marks = ContentStream(painted, writer), [], []
        for operands, operator in content.operations:
            if operator in (b"BMC", b"BDC"):
                open_marks.append(operands[0] == "/OC")  # A layer, which can be hidden.
                keep = open_marks[-1]
            elif operator == b"EMC":
                keep = open_marks.pop() if open_marks else False
            else:
                keep = operator not in (b"MP", b"DP")
            if keep:
                kept.append((operands, operator))
        content.operations = kept
        data = content.get_data()
    stream = StreamObject()
    stream.set_data(b"/Figure <</MCID 0>> BDC\n" + data + b"\nEMC\n")
    page[name("Contents")] = writer._add_object(stream.flate_encode())

    def node(role, label, child):
        return writer._add_object(
            fields(
                Type=name("StructElem"),
                S=name(role),
                P=document,
                Pg=here,
                Alt=Text(label),
                K=Array([child]),
            )
        )

    front = [node("Figure", alt or "Front cover", Number(0))]
    page[name("Tabs")] = name("S")
    page[name("StructParents")] = Number(key)
    parents.extend([Number(key), Array(front)])
    for ref in page.get("/Annots") or []:
        note = ref.get_object()
        if note.get("/Subtype") != "/Link":
            note.pop("/StructParent", None)
            continue
        key += 1
        label = str(note.get("/Contents") or note["/A"]["/URI"])
        note[name("Contents")] = Text(label)
        note[name("StructParent")] = Number(key)
        front.append(node("Link", label, fields(Type=name("OBJR"), Obj=ref, Pg=here)))
        parents.extend([Number(key), front[-1]])
    document.get_object()["/K"][:0] = front
    tree[name("ParentTreeNextKey")] = Number(key + 1)


def verify_structure(pdf):
    """Check the reciprocal mapping of native page operators and annotation keys."""
    import re

    tree = pdf.root_object["/StructTreeRoot"]
    numbers = tree["/ParentTree"]["/Nums"]
    parents = dict(zip(numbers[::2], numbers[1::2], strict=True))
    used = set()
    spans = links = 0
    for page in pdf.pages:
        key = page["/StructParents"]
        require(key not in used and key in parents, "structure", "Missing or repeated page key")
        used.add(key)
        index = parents[key]
        stream = page.get_contents().get_data()
        ids = [int(m) for m in re.findall(rb"(?m)^/\w+ <</MCID (\d+)>> BDC\s*$", stream)]
        require(ids == list(range(len(index))), "structure", "Content identifiers changed")
        spans += len(ids)
        for mcid, ref in enumerate(index):
            entry = ref.get_object()
            here = page.indirect_reference
            require(
                (entry.raw_get("/Pg") == here and mcid in entry["/K"])
                # The other half of a picture across two pages.
                or any(
                    isinstance(k, dict) and k.get("/MCID") == mcid and k.raw_get("/Pg") == here
                    for k in entry["/K"]
                ),
                "structure",
                "Marked content has a different parent",
            )
        for ref in page.get("/Annots", []):
            annotation = ref.get_object()
            if annotation.get("/Subtype") != "/Link":
                continue
            k = annotation["/StructParent"]
            require(
                k in parents and k not in used, "structure", "Missing or repeated annotation key"
            )
            used.add(k)
            entry = parents[k].get_object()
            require(
                entry["/S"] == "/Link" and entry["/K"][0].raw_get("/Obj") == ref,
                "structure",
                "Link target changed",
            )
            links += 1
    require(
        len(used) == len(parents) == tree["/ParentTreeNextKey"],
        "structure",
        "Unused structure keys",
    )
    return dict(marked_content=spans, tagged_links=links, checked_pages=len(pdf.pages))
