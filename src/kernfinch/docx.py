"""Read a Word manuscript (.docx) into text blocks, and report what could not be kept.

A .docx file is a zip of XML parts. This reads the main document, its styles and its
numbering, and keeps what a manuscript carries: headings, paragraphs, quotations, lists,
tables, text boxes, italic and bold. Whatever is left out or set differently (comments,
fields, tracked deletions, struck-out words, link addresses) is listed in the losses, with
how often it occurred. An element this reader does not know is a loss too, never silence.
"""

import re
import struct
import unicodedata
import zipfile
import zlib
from collections import Counter, deque
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree

from .model import LayoutError, require
from .typography import clean
from .wording import WORDING

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
LIMIT = 50_000_000  # Uncompressed bytes read from any one part.
PARAGRAPHS = 200_000  # A book of 1,024 pages, the most there can be, holds far fewer.
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # How old .doc files and encrypted .docx files start.


# What reading an archive or its XML raises when the file is damaged, protected or packed in a
# way Word does not use.
DAMAGE = (
    zipfile.BadZipFile,
    zlib.error,
    ElementTree.ParseError,
    EOFError,
    OSError,
    RuntimeError,
    struct.error,
)


@contextmanager
def package(path):
    """Open a Word file. One that cannot be read stops with its name, whichever part of it is
    damaged."""
    path = Path(path)
    try:
        with path.open("rb") as f:
            start = f.read(8)
        require(
            start != OLE,
            "docx",
            "This is an old .doc file, or a .docx with a password. Open it in Word and save a "
            ".docx copy without a password",
            file=path.name,
        )
        with zipfile.ZipFile(path) as archive:
            yield archive
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise LayoutError("docx", "There is no such Word file", file=path.name) from exc
    except (PermissionError, RecursionError):
        raise
    except DAMAGE as exc:
        raise LayoutError(
            "docx",
            "This file cannot be read as a .docx. It may be damaged or cut off. Open it in Word "
            "and save a new copy",
            file=path.name,
        ) from exc


def part(archive, name):
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    require(info.file_size <= LIMIT, "docx", "A part of this file is too large", part=name)
    data = archive.read(info)
    count = sum(data.count(tag) for tag in (b"<w:p>", b"<w:p ", b"<w:p/"))
    require(
        count <= PARAGRAPHS,
        "docx",
        f"This .docx has more than {PARAGRAPHS:,} paragraphs. Split it into smaller files",
        file=Path(archive.filename or "").name or None,
        paragraphs=count,
    )
    return ElementTree.fromstring(data)


class Styles(dict):
    """Paragraph and character style IDs to lower-case names. looks holds what a style's
    definition sets of LOOKS, as {tag: True or False}, for each style ID."""

    looks = {}


LOOKS = ("b", "i", "vanish")


def style_names(archive):
    """The Styles of a document, following basedOn."""
    root = part(archive, "word/styles.xml")
    names, based, looks = Styles(), {}, {}
    if root is None:
        return names
    for style in root.iter(W + "style"):
        sid = style.get(W + "styleId")
        name = style.find(W + "name")
        names[sid] = (name.get(W + "val") if name is not None else sid or "").lower()
        parent = style.find(W + "basedOn")
        if parent is not None:
            based[sid] = parent.get(W + "val")
        props = style.find(W + "rPr")
        looks[sid] = {t: on(props, t) for t in LOOKS if switch(props, t) is not None}

    def look(sid, depth=0):
        above = look(based[sid], depth + 1) if sid in based and depth < 10 else {}
        return above | looks.get(sid, {})

    def resolve(sid, depth=0):
        name = names.get(sid, (sid or "").lower())
        if VERSE.search(name):
            return name  # Its own name says more than the style it is based on.
        if role_of(name) == "body" and sid in based and depth < 10:
            return resolve(based[sid], depth + 1)
        return name

    found = Styles({sid: resolve(sid) for sid in names})
    found.looks = {sid: look(sid) for sid in names}
    return found


TAB_KINDS = {
    "left": "left",
    "start": "left",
    "right": "right",
    "end": "right",
    "center": "center",
    "decimal": "decimal",
}
LEADERS = {"dot": ".", "middleDot": ".", "underscore": "_", "heavy": "_"}


def tab_set(elements, inherited=()):
    """Word tab stops, as {position in twips: (kind, leader)}, from w:tabs elements over
    inherited ones: a "clear" stop removes an inherited stop at its position."""
    stops = dict(inherited)
    for tabs in elements:
        for tab in tabs.findall(W + "tab"):
            try:
                pos = int(tab.get(W + "pos", ""))
            except ValueError:
                continue
            kind = tab.get(W + "val", "left")
            if kind == "clear":
                stops.pop(pos, None)
            elif kind in TAB_KINDS:
                stops[pos] = (TAB_KINDS[kind], LEADERS.get(tab.get(W + "leader", ""), ""))
    return stops


def style_tabs(archive):
    """Paragraph style IDs to their tab stops, following basedOn."""
    root = part(archive, "word/styles.xml")
    own, based = {}, {}
    if root is None:
        return {}
    for style in root.iter(W + "style"):
        sid = style.get(W + "styleId")
        own[sid] = style.findall(f"{W}pPr/{W}tabs")
        parent = style.find(W + "basedOn")
        if parent is not None:
            based[sid] = parent.get(W + "val")

    def resolve(sid, depth=0):
        inherited = resolve(based[sid], depth + 1) if sid in based and depth < 10 else {}
        return tab_set(own.get(sid, []), inherited)

    return {sid: resolve(sid) for sid in own}


def text_width(body):
    """The text width of the document's last section in twips, or US Letter's default."""
    sect = body.find(f"{W}body/{W}sectPr")
    width, margins = 12240, 2880
    if sect is not None:
        size, mar = sect.find(W + "pgSz"), sect.find(W + "pgMar")
        try:
            if size is not None:
                width = int(size.get(W + "w", width))
            if mar is not None:
                margins = int(mar.get(W + "left", 1440)) + int(mar.get(W + "right", 1440))
        except ValueError:
            pass
    return max(width - margins, 1440)


def stop_spec(stops, width):
    """A tabs block's stops, as percentages of the Word text width."""
    out = []
    for pos, (kind, leader) in sorted(stops.items()):
        share = round(min(max(pos / width, 0), 1) * 100, 1)
        if out and share <= out[-1][1]:
            continue
        out.append((kind, share, leader))
    return ", ".join(f"{k} {p:g}%" + (f" {lead}" if lead else "") for k, p, lead in out)


# How the book numbers each list level: 1., then a., then i.
BOOK_NUMBERS = ("decimal", "lowerLetter", "lowerRoman")


class Numbering:
    """The numbers Word shows on list paragraphs.

    Lists (w:num) that share a definition (w:abstractNum) count on from each other, unless
    a list has a start override: Word's "Restart at 1" makes a new list with one."""

    def __init__(self, archive):
        self.levels, self.shared, self.restarts, self.counts = {}, {}, {}, {}
        self.styles = self.styled(archive)
        root = part(archive, "word/numbering.xml")
        if root is None:
            return
        formats = {
            abstract.get(W + "abstractNumId"): self.read(abstract)
            for abstract in root.iter(W + "abstractNum")
        }
        for num in root.iter(W + "num"):
            ref = num.find(W + "abstractNumId")
            if ref is None:
                continue
            key, shared = num.get(W + "numId"), ref.get(W + "val")
            self.shared[key] = shared
            self.levels[key] = dict(formats.get(shared, {}))
            for override in num.findall(W + "lvlOverride"):
                self.levels[key].update(self.read(override))
                level = int(override.get(W + "ilvl", "0"))
                start = override.find(W + "startOverride")
                if start is not None:
                    self.restarts.setdefault(key, {})[level] = int(start.get(W + "val", "1"))

    @staticmethod
    def read(parent):
        levels = {}
        for level in parent.findall(W + "lvl"):
            fmt, start = level.find(W + "numFmt"), level.find(W + "start")
            text = level.find(W + "lvlText")
            fmt = fmt.get(W + "val") if fmt is not None else "bullet"
            if fmt != "bullet" and text is not None:
                # A label such as "Room %1:" says more than its number.
                if re.search(r"[^\W\d_]", re.sub(r"%\d", "", text.get(W + "val", ""))):
                    fmt += " in words"
            levels[int(level.get(W + "ilvl", "0"))] = (
                fmt,
                int(start.get(W + "val", "1")) if start is not None else 1,
            )
        return levels

    @staticmethod
    def styled(archive):
        """Style ID -> (numId, level) of the list a paragraph style belongs to, if any."""
        root = part(archive, "word/styles.xml")
        found, based = {}, {}
        for style in root.iter(W + "style") if root is not None else ():
            sid = style.get(W + "styleId")
            if (parent := style.find(W + "basedOn")) is not None:
                based[sid] = parent.get(W + "val")
            if (num := style.find(f"{W}pPr/{W}numPr")) is not None:
                key, level = num.find(W + "numId"), num.find(W + "ilvl")
                if key is not None:
                    found[sid] = (
                        key.get(W + "val"),
                        int(level.get(W + "val", "0")) if level is not None else 0,
                    )

        def resolve(sid):
            for _ in range(10):
                if sid in found or sid not in based:
                    break
                sid = based[sid]
            return found.get(sid)

        return {sid: where for sid in {*found, *based} if (where := resolve(sid))}

    def of(self, props, style):
        """The (list, level) of a paragraph, from itself or its style. The list "0" is
        Word's way to take a paragraph out of its style's list."""
        num = props.find(W + "numPr") if props is not None else None
        key = num.find(W + "numId") if num is not None else None
        level = num.find(W + "ilvl") if num is not None else None
        own = int(level.get(W + "val", "0")) if level is not None else None
        if key is not None:
            return key.get(W + "val"), own or 0
        key, at = self.styles.get(style, (None, 0))
        if key not in self.levels:
            return (None, own or 0) if num is not None else (None, None)
        return key, at if own is None else own

    def item(self, key, level):
        """The next paragraph of a list at a level, as (kind, number, format)."""
        fmt, start = self.levels.get(key, {}).get(level, ("bullet", 1))
        count = self.counts.setdefault(self.shared.get(key, key), {})
        # A start override applies once, where its list begins.
        for at, value in self.restarts.pop(key, {}).items():
            count[at] = value - 1
        for deeper in [k for k in count if k > level]:
            del count[deeper]
        if fmt in ("bullet", "none"):
            return "bullet", None, fmt
        count[level] = count.get(level, start - 1) + 1
        return "number", count[level], fmt


def role_of(name):
    name = (name or "").lower()
    if name == "title":
        return "title"
    if name.startswith("caption"):
        return "caption"
    if re.fullmatch(r"toc( ?\d| ?heading)", name):
        return "toc"
    if match := re.fullmatch(r"heading ?([1-9])", name):
        return f"heading{min(3, int(match[1]))}"
    if "quote" in name or "block text" in name:
        return "quote"
    if name.startswith("list number"):
        return "number"
    if name.startswith("list bullet") or name == "list paragraph":
        return "bullet"
    return "body"


def style_level(name):
    """List level named by a style such as List Number 2, from 0."""
    match = re.fullmatch(r"list (?:number|bullet) ?([2-9])", (name or "").lower())
    return int(match[1]) - 1 if match else 0


def switch(props, tag):
    """Whether a run property is on: when present without val, or with a true val. None
    when it is not there, so that a style decides."""
    el = props.find(W + tag) if props is not None else None
    return None if el is None else el.get(W + "val", "true") not in ("false", "0", "none")


def on(props, tag):
    return bool(switch(props, tag))


# Signs that take no space and that the fonts of a book cannot draw: soft hyphens, joiners,
# direction marks and the variation signs after a symbol.
UNSEEN = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufe0e\ufe0f\ufeff]")
INVISIBLE = "invisible characters left out, such as soft hyphens"


def visible(text, losses):
    """Text without invisible characters, and with each accented letter as one sign. A
    Unicode line or paragraph separator becomes a line break."""
    text, count = UNSEEN.subn("", text)
    if count:
        losses[INVISIBLE] += count
    return unicodedata.normalize("NFC", re.sub("[\u2028\u2029\u0085\v\f]", "\n", text))


class Losses(Counter):
    """What was left out or set differently, by count, with the words concerned where
    seeing them saves the author a search."""

    def __init__(self, entries=()):
        super().__init__({entry["what"]: entry["count"] for entry in entries})
        self.words = {entry["what"]: list(entry["text"]) for entry in entries if "text" in entry}

    def quote(self, what, text):
        self[what] += 1
        text = " ".join(text.split())
        found = self.words.setdefault(what, [])
        if text and len(found) < 12:
            found.append(text[:80])

    def listed(self):
        return [
            {"what": k, "count": v} | ({"text": self.words[k]} if self.words.get(k) else {})
            for k, v in sorted(self.items())
        ]


def local(node):
    return node.tag.rpartition("}")[2]


def readable(node):
    """Word saves newer drawings twice: as mc:Choice and, for older programs, as
    mc:Fallback. The first version with words or a picture in it, or None."""
    for option in [*node.findall(MC + "Choice"), *node.findall(MC + "Fallback")]:
        if holds(option):
            return option
    return None


def holds(node):
    """Whether there are words or a picture in a node."""
    return any(
        (el.tag == W + "t" and (el.text or "").strip()) or local(el) in ("blip", "imagedata")
        for el in node.iter()
    )


def drawing(node):
    """The pictures, as (relationship ID, alt text), and the text boxes in a drawing."""
    pictures, boxes = [], []
    info = next(node.iter(WP + "docPr"), None)
    alt = (info.get("descr") or info.get("title") or "") if info is not None else ""

    def search(parent):
        for el in parent:
            name = local(el)
            if name == "AlternateContent":
                if (option := readable(el)) is not None:
                    search(option)
                continue
            if name == "txbxContent":
                boxes.append(el)
                continue
            rid = el.get(R + "embed") if name == "blip" else None
            if name == "imagedata":
                rid = el.get(R + "id")
            if rid and rid not in [r for r, _ in pictures]:
                pictures.append((rid, " ".join(alt.split())))
            search(el)

    search(node)
    return pictures, boxes


# Marks with no text of their own, and records of how a paragraph or run was edited.
SILENT = {
    *("rPr", "pPr", "bookmarkStart", "bookmarkEnd", "commentRangeEnd", "commentReference"),
    *("proofErr", "permStart", "permEnd", "lastRenderedPageBreak", "softHyphen", "instrText"),
    *("moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"),
    *("customXmlInsRangeStart", "customXmlInsRangeEnd", "customXmlDelRangeStart"),
    *("customXmlDelRangeEnd", "delText", "delInstrText", "footnoteRef", "endnoteRef"),
    *("annotationRef", "separator", "continuationSeparator", "sdtPr", "sdtEndPr", "smartTagPr"),
    *("customXmlPr", "fldData"),
}
RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
LOWERED = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
STRUCK = "struck-out words kept as ordinary text: check each one"
SHIFTED = "raised or lowered text set on the line"


def shifted(text, props, losses):
    """Raised and lowered digits as characters of their own, so 10³ does not become 103.
    A raised number with a sign, as in 10⁻³, is written 10^-3: few fonts have that sign.
    The ending of an ordinal, as in 5th, is set on the line."""
    at = props.find(W + "vertAlign") if props is not None else None
    kind = at.get(W + "val") if at is not None else None
    word = text.strip()
    if kind not in ("superscript", "subscript") or not word:
        return text
    if re.fullmatch(r"[0-9]+", word):
        return text.translate(RAISED if kind == "superscript" else LOWERED)
    if kind == "superscript" and re.fullmatch(r"[+\-−–][0-9]+", word):
        return text.replace(word, "^" + word)
    if word.lower() not in ("st", "nd", "rd", "th"):
        losses.quote(SHIFTED, text)
    return text


def runs(element, losses, styles, cite=None, pictures=None, boxes=None):
    """(text, italic, bold) pieces of a paragraph or cell paragraph, in order. With
    pictures, a list, each picture's (relationship ID, alt text) is added to it. With
    boxes, a list, each text box's content is added to it; otherwise its words follow
    the text it is anchored to."""
    out = []

    def draw(node):
        found, texts = drawing(node)
        if not found and not texts:
            losses["images and drawings left out"] += 1
        if pictures is not None:
            pictures.extend(found)
        elif found:
            losses["images and drawings left out"] += len(found)
        for box in texts:
            if not holds(box):
                continue
            losses["text boxes set after the paragraph they belong to"] += 1
            if boxes is not None:
                boxes.append(box)
                continue
            for p in box.iter(W + "p"):
                out.append((" ", False, False))
                out.extend(runs(p, losses, styles, cite, pictures))

    for node in element:
        tag = local(node)
        if tag == "AlternateContent":
            option = readable(node)
            if option is None:
                losses["images and drawings left out"] += 1
            else:
                out += runs(option, losses, styles, cite, pictures, boxes)
        elif tag in ("drawing", "pict", "object"):
            draw(node)
        elif tag in (
            *("hyperlink", "ins", "moveTo", "smartTag", "customXml", "sdt", "sdtContent"),
            *("fldSimple", "bdo", "dir"),
        ):
            if tag in ("ins", "moveTo"):
                losses["tracked insertions kept as text"] += 1
            if tag == "fldSimple":
                losses["fields kept as their last result"] += 1
            inner = runs(node, losses, styles, cite, pictures, boxes)
            if tag == "hyperlink" and node.get(R + "id") and joined(inner).strip():
                losses.quote("link addresses left out: the linked words are kept", joined(inner))
            out += inner
        elif tag in ("del", "moveFrom"):
            losses["tracked deletions left out"] += 1
        elif tag == "commentRangeStart":
            losses["comments left out"] += 1
        elif tag == "r":
            props = node.find(W + "rPr")
            named, look = "", {}
            if props is not None and (ref := props.find(W + "rStyle")) is not None:
                named = styles.get(ref.get(W + "val"), "")
                look = getattr(styles, "looks", {}).get(ref.get(W + "val"), {})
            look = look | {t: on(props, t) for t in LOOKS if switch(props, t) is not None}
            italic = look.get("i", "emphasis" in named or "italic" in named)
            bold = look.get("b", "strong" in named or "bold" in named)
            words = "".join(t.text or "" for t in node.findall(W + "t"))
            if look.get("vanish"):
                losses["hidden text left out"] += 1
                continue
            if words.strip():
                if on(props, "strike") or on(props, "dstrike"):
                    losses.quote(STRUCK, words)
                if on(props, "u"):
                    losses.quote("underlining left out: the words are kept", words)
                if on(props, "caps") or on(props, "smallCaps"):
                    losses.quote("capitals set as formatting left out: check these words", words)
            for child in node:
                ctag = local(child)
                if ctag == "t":
                    piece = visible(child.text or "", losses)
                    for part_, line in enumerate(piece.split("\n")):
                        if part_:
                            out.append(("\n", False, False))
                        if line:
                            out.append((shifted(line, props, losses), italic, bold))
                elif ctag in ("tab", "ptab"):
                    out.append(("\t", False, False))
                elif ctag in ("br", "cr"):
                    # A line break; a page or column break only parts the text.
                    within = child.get(W + "type", "textWrapping") == "textWrapping"
                    out.append(("\n" if within else " ", False, False))
                elif ctag == "noBreakHyphen":
                    out.append(("‑", italic, bold))
                elif ctag in ("drawing", "pict", "object"):
                    draw(child)
                elif ctag == "AlternateContent":
                    option = readable(child)
                    if option is None:
                        losses["images and drawings left out"] += 1
                    elif words := "".join(t.text or "" for t in option.findall(W + "t")):
                        out.append((shifted(words, props, losses), italic, bold))
                    else:
                        draw(option)
                elif ctag in ("footnoteReference", "endnoteReference") and cite:
                    out.append((cite(ctag[:-9], child.get(W + "id")), False, False))
                elif ctag == "footnoteReference":
                    losses["footnotes left out"] += 1
                elif ctag == "endnoteReference":
                    losses["endnotes left out"] += 1
                elif ctag == "fldChar":
                    # The result text follows in later runs.
                    if child.get(W + "fldCharType") == "begin":
                        losses["fields kept as their last result"] += 1
                elif ctag == "sym":
                    font, char = child.get(W + "font", ""), child.get(W + "char", "")
                    losses.quote("symbols from a symbol font left out", f"{font} {char}")
                elif ctag not in SILENT:
                    losses[f"unsupported {ctag} left out"] += 1
        elif tag in ("oMath", "oMathPara"):
            losses.quote(
                "equations left out", "".join(t.text or "" for t in node.iter() if local(t) == "t")
            )
        elif tag not in SILENT:
            losses[f"unsupported {tag} left out"] += 1
    return out


def tab_fields(pieces):
    """A paragraph's parts between tab characters, each as (text, italic, bold) spans, or
    None when it has no tab or a part is too long to be one line of a tab block."""
    if not any(piece == "\t" for piece, _, _ in pieces):
        return None
    groups = [[]]
    for piece in pieces:
        if piece[0] == "\t":
            groups.append([])
        else:
            groups[-1].append(piece)
    fields = [spans(group) for group in groups]
    if any(len(text) > 60 for text, _, _ in fields) or not any(t for t, _, _ in fields[1:]):
        return None
    return fields


def page_breaks(node):
    """Whether a paragraph starts a new page, and whether the next one does."""
    props = node.find(W + "pPr")
    before, after, text = on(props, "pageBreakBefore"), False, False
    for el in node.iter():
        if el.tag == W + "t" and (el.text or "").strip():
            text = True
        elif el.tag == W + "br" and el.get(W + "type") == "page":
            before, after = before or not text, text
    if props is not None and (sect := props.find(W + "sectPr")) is not None:
        kind = sect.find(W + "type")
        after = after or kind is None or kind.get(W + "val") != "continuous"
    return before, after


def joined(pieces):
    return "".join(text for text, _, _ in pieces)


VERSE = re.compile(r"verse|poem|poetry|stanza|lyric")


def verse_lines(pieces, name):
    """A paragraph's lines, each as (text, italic, bold) spans, when its line breaks are
    meant: in a verse style, or three or more short lines. Otherwise None."""
    groups = [[]]
    for piece in pieces:
        if piece[0] == "\n":
            groups.append([])
        else:
            groups[-1].append(piece)
    lines = [spans(group) for group in groups]
    while lines and not lines[-1][0]:
        lines.pop()
    while lines and not lines[0][0]:
        lines.pop(0)
    if len(lines) < 2:
        return None
    if VERSE.search(name) or (len(lines) > 2 and all(len(text) <= 90 for text, _, _ in lines)):
        return lines
    return None


def spans(pieces):
    """Joined text with whitespace normalized, and its italic and bold character ranges."""
    text, italic, bold = "", [], []
    for piece, it, bd in pieces:
        start = len(text)
        text += piece
        for flag, ranges in ((it, italic), (bd, bold)):
            if flag and piece:
                if ranges and ranges[-1][1] == start:
                    ranges[-1][1] = len(text)
                else:
                    ranges.append([start, len(text)])
    # Map offsets through whitespace normalization, character by character.
    out, mapping = [], []
    for i, ch in enumerate(text):
        ch = " " if ch in "\t\n\r" else ch
        if ch == " " and (not out or out[-1] == " "):
            mapping.append(len(out))
            continue
        mapping.append(len(out))
        out.append(ch)
    mapping.append(len(out))
    norm = "".join(out)
    stripped = norm.rstrip(" ")

    def remap(ranges):
        result = []
        for a, b in ranges:
            a, b = mapping[a], min(mapping[b], len(stripped))
            # Keep ranges on visible text: no spaces at either end.
            while a < b and stripped[a] == " ":
                a += 1
            while b > a and stripped[b - 1] == " ":
                b -= 1
            if a < b:
                if result and result[-1][1] >= a:
                    result[-1][1] = b
                else:
                    result.append([a, b])
        return result

    return clean(stripped), remap(italic), remap(bold)


def story_nodes(container, losses, depth=0):
    """Unwrap body content controls, omitting only a generated table of contents."""
    require(depth <= 16, "docx", "Content controls are nested too deeply")
    for node in container:
        if node.tag == W + "customXml" or local(node) == "AlternateContent":
            inner = node if node.tag == W + "customXml" else readable(node)
            if inner is None:
                losses["images and drawings left out"] += 1
            else:
                yield from story_nodes(inner, losses, depth + 1)
            continue
        if node.tag != W + "sdt":
            yield node
            continue
        body = node.find(W + "sdtContent")
        if body is None:
            losses["empty content controls"] += 1
        elif node.find(
            f"{W}sdtPr/{W}docPartObj/{W}docPartGallery[@{W}val='Table of Contents']"
        ) is not None and any(
            re.match(r"\s*TOC\b", s.text or "", re.I) for s in body.iter(W + "instrText")
        ):
            losses["generated contents replaced"] += 1
        else:
            losses["content controls opened"] += 1
            yield from story_nodes(body, losses, depth + 1)


def story_text(root):
    """The words of the main story in the order read() gives them, straight from the XML."""
    out = []

    def walk(node, boxes=None):
        tag = local(node)
        if tag in ("del", "moveFrom"):
            return
        if tag == "AlternateContent":
            if (option := readable(node)) is not None:
                walk(option, boxes)
        elif node.tag == W + "t":
            out.append(node.text or "")
        elif tag == "txbxContent" and boxes is not None:
            boxes.append(node)
        else:
            # A text box follows its paragraph. Inside a table cell it stays in place.
            own = [] if tag == "p" and boxes is not None else boxes
            for child in node:
                walk(child, None if tag == "tbl" else own)
            if own is not boxes:
                for box in own:
                    for child in box:
                        walk(child, [])

    for node in story_nodes(root, Counter()):
        walk(node, [])
    return "".join(out)


def grid_parts(parent, tag):
    """The rows of a table or the cells of a row, also those inside content controls."""
    for node in parent:
        if node.tag == W + tag:
            if tag != "tr" or node.find(f"{W}trPr/{W}del") is None:
                yield node
        elif node.tag == W + "customXml":
            yield from grid_parts(node, tag)
        elif node.tag == W + "sdt" and (body := node.find(W + "sdtContent")) is not None:
            yield from grid_parts(body, tag)


def cell_paragraphs(cell, losses, styles, cite, depth, pictures=None):
    """Preserve the cell's reading order. Use visible row and column boundaries inline."""
    for node in story_nodes(cell, losses):
        if node.tag == W + "p":
            yield spans(runs(node, losses, styles, cite, pictures))
        elif node.tag == W + "tbl":
            losses["nested tables retained as ordered rows"] += 1
            for row in table_rows(node, losses, styles, cite, depth=depth + 1):
                yield (" · ".join(row), [], [])


def table_rows(table, losses, styles, cite, full_width=None, *, depth=0, pictures=None):
    """Flatten a Word row at its *grid* coordinates, including omitted edge cells."""
    require(depth <= 12, "table", "Word tables are nested too deeply")
    grid = table.find(W + "tblGrid")
    width = len(grid.findall(W + "gridCol")) if grid is not None else 0

    def count(parent, spec, default):
        node = parent.find("/".join(W + tag for tag in spec))
        if node is None:
            return default
        value = node.get(W + "val", "")
        require(
            value.isdecimal() and len(value) <= 4 and default <= int(value) <= 1024,
            "table",
            "Invalid Word table grid size",
            field=spec[-1],
        )
        return int(value)

    require(width <= 1024, "table", "Word table has too many grid columns")
    rows = list(grid_parts(table, "tr"))
    # Word sometimes reserves an unused final grid column as a margin around
    # a single stack of text boxes. Require an empty spanning cap and identical
    # one-cell rows, never an omitted cell within an ordinary multi-column grid.
    boxed = (
        width == 2
        and len(rows) > 1
        and all(len(list(grid_parts(tr, "tc"))) == 1 for tr in rows)
        and not any(rows[0].itertext())
        and count(rows[0].find(W + "tc"), ("tcPr", "gridSpan"), 1) == width
        and all(count(row, ("trPr", "gridAfter"), 0) == 1 for row in rows[1:])
    )
    for n, tr in enumerate(rows, 1):
        row = [""] * count(tr, ("trPr", "gridBefore"), 0)
        for tc in grid_parts(tr, "tc"):
            span = count(tc, ("tcPr", "gridSpan"), 1)
            require(
                len(row) + span <= (width or 1024),
                "table",
                "Word cells exceed the declared column grid",
                row=n,
            )
            parts = list(cell_paragraphs(tc, losses, styles, cite, depth, pictures))
            if (
                full_width is not None
                and (span == width or boxed)
                and tc.find(W + "tcPr/" + W + "vMerge") is None
            ):
                full_width[n - 1] = [
                    dict(role="body", text=t, italic=it, bold=bd) for t, it, bd in parts if t
                ]
            elif n > 1 and any(it or bd for t, it, bd in parts if t):
                losses["italic and bold in table cells left out"] += 1
            text = " ".join(t for t, _, _ in parts).strip()
            row.append(text)
            if span > 1:
                losses["merged table cells split"] += 1
                row.extend([""] * (span - 1))
        row.extend([""] * count(tr, ("trPr", "gridAfter"), 0))
        # Without tblGrid, use the first complete row as the grid. Padding a
        # shorter row at the right would silently guess where a gap belongs.
        if not width:
            width = len(row)
        require(
            0 < len(row) == width <= 1024,
            "table",
            "Word row does not match its column grid",
            row=n,
            expected=width,
            actual=len(row),
        )
        yield row


def read(path, notes=False, images=False):
    """The blocks of a .docx: see read_story. A damaged file is refused by name."""
    try:
        return read_story(path, notes, images)
    except LayoutError as exc:
        exc.detail.setdefault("file", Path(path).name)
        raise
    except (ValueError, RecursionError) as exc:
        raise LayoutError(
            "docx",
            "This .docx is damaged. Open it in Word and save it again",
            file=Path(path).name,
            fault=str(exc)[:200],
        ) from exc


def read_story(path, notes, images):
    """Blocks: {role, text, italic, bold} or {role: "table", rows}. Returns (blocks, losses).

    With notes, footnote and endnote references become [^id] markers and each note
    follows the text as a {role: "note", key, text, italic, bold} block. With images,
    each picture in the body becomes a {role: "image", name, data, alt} block, where name
    is its file name in the package; this includes picture-only tables. Mixed grid and note images remain unsupported.
    A block that starts a new page in Word has page: True."""
    path = Path(path)
    with package(path) as archive:
        body = part(archive, "word/document.xml")
        require(body is not None, "docx", "This .docx has no main document", file=path.name)
        styles = style_names(archive)
        numbering = Numbering(archive)
        tabbed = style_tabs(archive)
        width = text_width(body)
        losses = Losses()
        blocks = []
        cited, parts = [], {}

        def add_pictures(pictures):
            for rid, alt in pictures or []:
                target = links.get(rid)
                try:
                    info = archive.getinfo(target) if target else None
                except KeyError:
                    info = None
                if info is None or info.file_size > LIMIT:
                    losses["images and drawings left out"] += 1
                    continue
                blocks.append(dict(role="image", name=target, data=archive.read(info), alt=alt))

        def cite(kind, number):
            if kind not in parts:
                tree = part(archive, f"word/{kind}s.xml")
                found = tree if tree is not None else []
                parts[kind] = {n.get(W + "id"): n for n in found if n.get(W + "id")}
            if number not in parts[kind]:
                losses[f"{kind}s with no text left out"] += 1
                return ""
            key = f"{kind[0]}{number}"
            cited.append((parts[kind][number], key))
            return f"[^{key}]"

        cite = cite if notes else None
        links = {}
        if images:
            rels = part(archive, "word/_rels/document.xml.rels")
            for rel in rels if rels is not None else []:
                if rel.get("TargetMode") != "External":
                    links[rel.get("Id")] = "word/" + rel.get("Target", "").lstrip("/").removeprefix(
                        "word/"
                    )
        root = body.find(W + "body")
        require(root is not None, "docx", "This .docx has no body", file=path.name)
        fresh, after = False, False  # A page break waiting for the next block.
        queue = deque(story_nodes(root, losses))
        while queue:
            node = queue.popleft()
            tag = local(node)
            count_before = len(blocks)
            if tag == "p":
                before, after = page_breaks(node)
                fresh = fresh or before
                props = node.find(W + "pPr")
                name, listed, level, number = "", None, None, None
                stops, style = {}, None
                if props is not None:
                    if (ref := props.find(W + "pStyle")) is not None:
                        style = ref.get(W + "val", "")
                        if styles.looks.get(style, {}).get("vanish"):
                            losses["hidden text left out"] += 1
                            fresh, after = fresh or after, False
                            continue
                        name = styles.get(style, style.lower())
                        stops = tabbed.get(style, {})
                    stops = tab_set(props.findall(W + "tabs"), stops)
                role = role_of(name)
                key, level = numbering.of(props, style)
                if key == "0":
                    level = None
                    role = "body" if role in ("bullet", "number") else role
                elif level is not None:
                    listed, number, shown = numbering.item(key, level)
                    if listed != "number":
                        pass
                    elif role not in ("body", "bullet", "number"):
                        losses["automatic numbers on headings and other styles left out"] += 1
                    elif shown != BOOK_NUMBERS[min(level, 2)]:
                        losses["list numbers set in the book's style, not Word's"] += 1
                if role == "toc":
                    # The book makes its own contents page from its chapters.
                    losses["contents list entries left out"] += 1
                    fresh, after = fresh or after, False
                    continue
                if listed and role in ("body", "bullet", "number"):
                    role = listed
                pictures = [] if images else None
                boxes = []
                pieces = runs(node, losses, styles, cite, pictures, boxes)
                queue.extendleft(reversed([n for box in boxes for n in story_nodes(box, losses)]))
                fields = tab_fields(pieces) if stops and role == "body" and not listed else None
                if fields and len(fields) - 1 <= len(stops):
                    blocks.append(dict(role="tabs", stops=stop_spec(stops, width), fields=fields))
                    pieces = []
                simple = role in ("body", "quote") and not verse_lines(pieces, name)
                for pieces in split_blank(pieces) if simple else [pieces]:
                    text, italic, bold = spans(pieces)
                    if not text:
                        continue
                    block = dict(role=role, text=text, italic=italic, bold=bold)
                    if role in ("body", "quote") and (lines := verse_lines(pieces, name)):
                        block.update(role="verse", lines=lines)
                    elif (broken := len(re.findall(r"\S\s*\n(?=\s*\S)", joined(pieces)))) > 0:
                        losses["line breaks within a paragraph set as spaces"] += broken
                    if role in ("bullet", "number"):
                        block["level"] = level if level is not None else style_level(name)
                        if number is not None:
                            block["number"] = number
                    blocks.append(block)
                # Pictures follow their paragraph's text, so a caption below is next to them.
                add_pictures(pictures)

            elif tag == "tbl":
                wide = {}
                pictures = [] if images else None
                rows = list(table_rows(node, losses, styles, cite, wide, pictures=pictures))
                if pictures and not any(text for row in rows for text in row):
                    # Word often wraps a standalone plate in a borderless grid.
                    add_pictures(pictures)
                    losses["picture-only tables restored as artwork"] += 1
                else:
                    if pictures:
                        losses["images and drawings left out"] += len(pictures)
                    block = dict(role="table", rows=rows)
                    # Keep original grid rows for other importers. The edition can restore
                    # paragraphs in one-column boxes and explicitly merged table footers.
                    start = len(rows)
                    while start - 1 in wide:
                        start -= 1
                    if start < len(rows) and (
                        start >= 2 or (start == 0 and (len(rows[0]) == 1 or not wide[0]))
                    ):
                        block["callouts"] = [p for i in range(start, len(rows)) for p in wide[i]]
                        block["grid_rows"] = start
                    blocks.append(block)
            elif tag in ("oMath", "oMathPara"):
                runs([node], losses, styles)
            elif tag != "sectPr" and tag not in SILENT:
                losses[f"unsupported {tag} left out"] += 1
            if fresh and len(blocks) > count_before:
                blocks[count_before]["page"] = True
                fresh = False
            fresh, after = fresh or after, False
        for note, key in cited:
            pieces = []
            for p in story_nodes(note, losses):
                if p.tag == W + "tbl":
                    losses["tables in notes set as text"] += 1
                    for row in table_rows(p, losses, styles, None):
                        pieces += [(" · ".join(c for c in row if c) + " ", False, False)]
                elif p.tag == W + "p":
                    pieces += runs(p, losses, styles) + [(" ", False, False)]
            text, italic, bold = spans(pieces)
            blocks.append(dict(role="note", key=key, text=text, italic=italic, bold=bold))
        moved = heading_notes(blocks)
        if moved:
            losses["footnotes on headings moved to the paragraph below"] += moved
        require(
            blocks,
            "docx",
            "There is nothing to import in this .docx",
            file=path.name,
            left_out=losses.listed(),
        )
    return blocks, losses.listed()


CITED = re.compile(r"\s*\[\^[\w-]+\]")


def heading_notes(blocks):
    """Move each footnote on a heading to the end of the next paragraph, because a heading
    is also set in the contents and at the top of pages. Returns how many moved."""
    count = 0
    for i, block in enumerate(blocks):
        if not block["role"].startswith(("title", "heading")):
            continue
        found = CITED.findall(block["text"])
        below = next((b for b in blocks[i + 1 :] if b["role"] in ("body", "quote")), None)
        if found and below:
            block.update(text=CITED.sub("", block["text"]), italic=[], bold=[])
            below["text"] += "".join(f.strip() for f in found)
            count += len(found)
    return count


# Book manuscripts ------------------------------------------------------------------------


ORNAMENTS = {"#", "⁂", "❦", "❧", "⸻"}


def split_blank(pieces):
    """The pieces of a paragraph divided where two or more line breaks leave a blank line,
    which reads as the start of a new paragraph."""
    text = joined(pieces)
    gaps = [m.span() for m in re.finditer(r"[ \t]*\n[ \t]*\n\s*", text)]
    if not gaps:
        return [pieces]
    letters = [(c, *flags) for piece, *flags in pieces for c in piece]
    starts, ends = [0, *(b for _, b in gaps)], [*(a for a, _ in gaps), len(text)]
    return [letters[a:b] for a, b in zip(starts, ends)]


def scene_break(block):
    """A paragraph of ornaments only, such as "* * *", "• • •", "---" or "#"."""
    marks = "".join(block.get("text", "").split())
    return block["role"] == "body" and (
        marks in ORNAMENTS
        or re.fullmatch(r"([•*·~#⁂❦❧◆◇—–-])\1{2,}", marks) is not None
        or re.fullmatch(r"[─—–-]*(?:[⚜⚔❦❧✦✧✥✶✷✤★◆◇]\ufe0f?[─—–-]*)+", marks) is not None
    )


def slug(text):
    words = re.findall(r"[A-Za-z0-9]+", text.lower())[:5]
    return "-".join(words) or "chapter"


def marked(block, losses=None):
    """Paragraph text with *italic* and **bold** markers."""
    text = block["text"]
    # The manuscript reads each marker as a toggle, so emit one wherever a flag changes.
    # Ranges start and end on visible characters, so no marker touches a space.
    flags = [[False, False] for _ in range(len(text) + 1)]
    for index, ranges in ((0, block["italic"]), (1, block["bold"])):
        for a, b in ranges:
            for k in range(a, b):
                flags[k][index] = True
    out, state = [], [False, False]
    for k in range(len(text) + 1):
        if flags[k][1] != state[1]:
            out.append("**")
        if flags[k][0] != state[0]:
            out.append("*")
        state = flags[k][:]
        if k < len(text):
            out.append(literal(text[k]))
    return "".join(out)


def literal(text):
    """Text whose asterisks are printed: the manuscript reads others as emphasis."""
    return text.replace("*", "\\*")


def to_markdown(blocks, chapter=None, losses=(), used=None):
    """A manuscript chapter. The first title or level 1 heading opens it; if there is none,
    chapter gives the opening heading. used collects heading IDs, so chapters made from
    one document can share it and keep their IDs unique. Returns (markdown, losses)."""
    loss = Losses(losses)
    counted = []  # [indent, last number] per open list level, as the manuscript counts them.
    lines, opened = [], False
    used = set() if used is None else used

    def opening(lines):
        """Open the chapter with its own heading when no title or level 1 heading has."""
        title = chapter or "Untitled"
        key, n = slug(title), 2
        while key in used:
            key, n = f"{slug(title)}-{n}", n + 1
        used.add(key)
        lines += [f"# {title} {{#{key}}}", ""]
        return True

    converted = []
    for block in blocks:
        if "grid_rows" not in block:
            converted.append(block)
            continue
        n = block["grid_rows"]
        if n:
            converted.append(dict(role="table", rows=block["rows"][:n]))
        converted.extend(block["callouts"])
        loss["full-width Word rows kept as paragraphs"] += len(block["rows"]) - n
    blocks = typed_lists(captioned(converted))
    for i, block in enumerate(blocks):
        role = block["role"]
        if role not in ("bullet", "number") and (role != "image" or "slot" in block):
            counted = []
        if scene_break(block):
            # An ornament divides two passages: under a heading, after another ornament or
            # at the end of the chapter it has nothing to divide.
            before = blocks[i - 1]["role"] if i else "title"
            rest = [b for b in blocks[i + 1 :] if b["role"] != "note"]
            if before.startswith(("title", "heading")) or not rest or scene_break(rest[0]):
                loss["ornaments next to a heading or chapter end left out"] += 1
            else:
                lines += [":::scene", ":::", ""]
            continue
        if role == "tabs":
            opened = opened or opening(lines)
            before = blocks[i - 1] if i else None
            line = "\t".join(
                marked(dict(text=t, italic=it, bold=bd), loss).replace("|", "/")
                for t, it, bd in block["fields"]
            )
            if before and before["role"] == "tabs" and before["stops"] == block["stops"]:
                lines.insert(len(lines) - 2, line)
            else:
                lines += [f':::tabs {{stops="{block["stops"]}"}}', line, ":::", ""]
            continue
        if role == "image":
            if "slot" not in block:
                what = "images and drawings left out"
                if "fault" in block:
                    what = f"{block['fault']} left out: {block['name'].rpartition('/')[2]}"
                loss[what] += 1
                continue
            opened = opened or opening(lines)
            alt = block.get("alt", "").replace('"', "'").replace("{", "(").replace("}", ")")
            head = f':::art {{slot="{block["slot"]}" layout="auto"' + (
                f' alt="{alt}"}}' if alt else "}"
            )
            caption = block.get("caption")
            lines += [head] + ([marked(caption, loss)] if caption else []) + [":::", ""]
            continue
        if role == "table":
            opened = opened or opening(lines)
            bars = sum(c.count("|") for row in block["rows"] for c in row)
            if bars:
                loss["vertical bars in table cells set as slashes"] += bars
            rows = [[literal(c.replace("|", "/")) for c in row] for row in block["rows"] if row]
            width = max((len(r) for r in rows), default=0)
            if len(rows) < 2 or not 1 < width <= 16:
                loss["tables that are not 2 to 16 columns with a header, kept as paragraphs"] += 1
                lines += [escape_start(" ".join(c for c in row if c)) for row in rows if any(row)]
                lines.append("")
                continue
            rows = [r + [""] * (width - len(r)) for r in rows]
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + " --- |" * width)
            lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
            lines.append("")
            continue
        if role == "verse":
            opened = opened or opening(lines)
            rows = [marked(dict(text=t, italic=it, bold=bd), loss) for t, it, bd in block["lines"]]
            # Verse paragraphs that follow each other are stanzas of one poem.
            if i and blocks[i - 1]["role"] == "verse":
                del lines[-2:]
                lines += ["", *rows, ":::", ""]
            else:
                lines += [":::verse", *rows, ":::", ""]
            continue
        text = marked(block, loss)
        if role == "note":
            lines += [f"[^{block['key']}]: {text or '(empty note)'}", ""]
            continue
        if role in ("title", "heading1"):
            key = slug(block["text"])
            n = 2
            while key in used:
                key, n = f"{slug(block['text'])}-{n}", n + 1
            used.add(key)
            extra = "".join(
                f' {k}="{plain_heading(v).replace(chr(34), chr(39))}"'
                for k, v in block.get("attr", {}).items()
            )
            lines += [f"# {plain_heading(block['text'])} {{#{key}{extra}}}", ""]
            opened = True
            continue
        opened = opened or opening(lines)
        if role in ("heading2", "heading3"):
            lines += [f"{'##' if role == 'heading2' else '###'} {plain_heading(block['text'])}", ""]
        elif role == "quote":
            lines += [f"> {text}", ""]
        elif role in ("bullet", "number"):
            # Three spaces a level nests the item; the book engine numbers the list.
            depth = block.get("level", 0)
            if depth > 2:
                loss["list levels below the third, set at the third"] += 1
            number = block.get("number")
            marker = "-" if role == "bullet" else f"{1 if number is None else number}."
            indent = 3 * min(depth, 2)
            while len(counted) > 1 and indent < counted[-1][0]:
                counted.pop()
            if not counted or indent > counted[-1][0]:
                counted.append([indent, None])
            last = counted[-1]
            if role == "number":
                # The manuscript counts a run of items on from its first. Where Word's
                # number is another one, a new list starts with it.
                following = number if last[1] is None else last[1] + 1
                if number not in (None, following):
                    lines.append(MARK)
                last[1] = next((n for n in (number, following) if n is not None), 1)
            else:
                last[1] = None
            lines += [f"{' ' * indent}{marker} {text}", ""]
        else:
            lines += [escape_start(text), ""]
    if not opened:
        opening(lines)
    markdown = statblocks("\n".join(lines).rstrip() + "\n")
    return unmarked(markdown).replace(MARK, NEW_LIST), loss.listed()


# A comment on its own line above a numbered item starts a new list with that item's number.
NEW_LIST = "<!-- new list -->"
MARK = "\x00list"  # Stands for it until the author's own "<!--" is protected.


def unmarked(text):
    """Text in which a typed "<!--" is no manuscript comment, which would hide what follows."""
    return text.replace("<!--", "<\\!--")


SCORE = re.compile(r"\d+ \([+\-−–]?\d+\)")
# The older layout: the six abilities across the top, with one row of scores.
ABILITIES = re.compile(r"\|((?: [^|\n]+ \|){6})\n\|( --- \|){6}\n\|(.+)\|")
# The 2024 layout: one row per ability, with its score, modifier and saving throw.
COLUMN_ABILITIES = re.compile(r"\|(?: [^|\n]+ \|){4}\n\|( --- \|){4}((?:\n\|.+\|){6})")
BONUS = r"[+\-−–]?\d+"
LABEL = re.compile(r"\*\*([^*]+?):?\*\*:?\s+")


def stat_lines(para, words):
    """A paragraph of stat block labels, such as "**AC** 12 **Initiative** +2", as
    (label, value) pairs, or None when it holds anything else."""
    parts = LABEL.split(para)
    if parts[0].strip() or len(parts) < 3:
        return None
    pairs = [(parts[k], parts[k + 1].strip()) for k in range(1, len(parts), 2)]
    if not all(k in words.keys and v for k, v in pairs):
        return None
    return pairs


def row_abilities(para, words):
    """The scores under a row of the six abilities, or None."""
    table = ABILITIES.fullmatch(para)
    if not table or tuple(c.strip().upper() for c in table[1].split("|")[:6]) != words.abilities:
        return None
    return [c.strip() for c in table[3].split("|")]


def column_abilities(para, words):
    """The 2024 ability table as (scores, saves), or None."""
    table = COLUMN_ABILITIES.fullmatch(para)
    if not table:
        return None
    scores, saves = [], []
    for name, row in zip(words.abilities, table[2].strip("\n").split("\n")):
        cells = [c.strip() for c in row.strip("|").split("|")]
        if (
            len(cells) != 4
            or cells[0][:3].upper() != name
            or not re.fullmatch(r"\d+", cells[1])
            or not all(re.fullmatch(BONUS, c) for c in cells[2:])
        ):
            return None
        scores.append(f"{cells[1]} ({cells[2]})")
        saves.append(cells[3])
    return scores, saves


def wide_abilities(para, words):
    """The 2024 ability table in its printed form, as (scores, saves), or None: two rows of
    three abilities, each with its score, modifier and saving throw."""
    rows = [[c.strip() for c in row.strip().strip("|").split("|")] for row in para.split("\n")]
    if len(rows) != 4 or any(len(row) != 12 for row in rows):
        return None
    cells = [row[k : k + 4] for row in rows[2:] for k in (0, 4, 8)]
    if tuple(c[0].strip("* ")[:3].upper() for c in cells) != words.abilities or not all(
        re.fullmatch(r"\d+", c[1]) and all(re.fullmatch(BONUS, v) for v in c[2:]) for c in cells
    ):
        return None
    return [f"{c[1]} ({c[2]})" for c in cells], [c[3] for c in cells]


RULE = "\x00rule"  # A line across the page between two parts of a stat block.


def more_follows(paras, j, words, section=False):
    """Whether the plain paragraph at j is still inside a stat block, as a spell list is:
    the next heading is one of the block's own, such as Actions. After such a heading
    (section) it can also be the text below that heading, or stand between two actions."""
    if section:
        below = "".join(paras[j + 1 : j + 2])
        if paras[j - 1].startswith("### ") or re.match(r"\*{2,3}[^*\s]", below):
            return True
    for para in paras[j:]:
        if head := re.fullmatch(r"(#+) (.+)", para):
            return len(head[1]) == 3 and head[2] in words.sections
        if any(label in words.armor for label, _ in stat_lines(para, words) or ()):
            return False  # Another creature.
    return False


def statblock(paras, i, words):
    """The stat block that starts with the heading at paras[i], as (lines, end), or None.
    A block is a level 2 or 3 heading (the name), a line with the size, type and alignment
    (italic, or plain directly above the labels), Armor Class and Hit Points lines (one
    label to a line, or several as in the 2024 layout), and an ability table (STR to CHA
    across, or the 2024 table of one row per ability with Score, Mod and Save), then traits
    and actions. words gives the labels in one language.
    It ends at the next heading that is not Actions, Reactions or another action list, at a
    plain paragraph that no action follows, and at a picture. A block with a footnote is
    left as text, since a stat block has no place for one."""
    heading = re.fullmatch(r"#{2,3} (.+)", paras[i])
    if not heading or i + 2 >= len(paras) or "[^" in heading[1]:
        return None
    kind = re.fullmatch(r"\*([^*].*[^*]|[^*])\*", paras[i + 1])
    if not kind and stat_lines(paras[i + 2], words):
        kind = re.fullmatch(r"([^\W\d_][^*|:\n]{2,119})", paras[i + 1])
    if not kind:
        return None
    lines = [f"name: {heading[1]}", f"type: {kind[1]}"]
    seen, j = set(), i + 2
    while j < len(paras):
        para = paras[j]
        pairs = stat_lines(para, words)
        row = row_abilities(para, words)
        column = column_abilities(para, words) or wide_abilities(para, words)
        if pairs:
            for key, value in pairs:
                lines.append(f"{key}: {value}")
                seen.add(key)
        elif column:
            lines.append("abilities: " + " ".join(column[0]))
            lines.append("saves: " + " ".join(column[1]))
            seen.add("abilities")
        elif row:
            if len(row) != 6 or not all(SCORE.fullmatch(c) for c in row):
                return None
            lines.append("abilities: " + " ".join(row))
            seen.add("abilities")
        elif para != RULE:
            break
        j += 1
    if not (words.armor & seen and words.health & seen and "abilities" in seen):
        return None
    section = False
    while j < len(paras):
        para = paras[j]
        head = re.fullmatch(r"(#+) (.+)", para)
        if head:
            if len(head[1]) != 3 or head[2] not in words.sections:
                break
            section = True
            lines.append(para)
        elif para == RULE:
            # The rule below the last action closes the block.
            below = next((p for p in paras[j:] if p != RULE), "")
            own = below.startswith("### ") and below[4:] in words.sections
            if not own and not re.match(r"\*{1,3}[^*\s]", below):
                break
        elif para.startswith(("|", ":::", "[^", ">", "Table:", "![")):
            break
        elif item := re.match(rf"(?:{MARK}\n)?\s*([-*]|\d+\.) ", para):
            # List items become lines of their own. Those that open with a name or a label
            # in italic or bold, as spell lists do, need no bullet. A number stays.
            text = para[item.end() :]
            if item[1] not in "-*":
                text = f"{item[1]} {text}"
            lines.append(text if text.startswith("*") or item[1] not in "-*" else "- " + text)
        elif re.match(r"\\(?:[-*] |\d+[.)] )", para):
            lines.append(para[1:])  # A typed number or dash.
        elif para.startswith("\\"):
            break
        elif para.startswith("*") or more_follows(paras, j, words, section):
            lines.append(para)
        else:
            break
        j += 1
    while paras[j - 1] == RULE:
        j -= 1
    return None if any("[^" in line for line in lines) else (lines, j)


def statblocks(markdown):
    """Fifth edition stat blocks written out as headings, bold labels and an ability
    table become statblock directives that flow with the text. The labels may be in any
    language the wording module knows."""
    paras = markdown.rstrip("\n").split("\n\n")
    out, i = [], 0
    while i < len(paras):
        tries = (statblock(paras, i, words) for words in WORDING.values())
        found = next((t for t in tries if t), None)
        if found:
            lines, i = found
            out.append(':::statblock {page="flow"}\n' + "\n".join(lines) + "\n:::")
        else:
            out.append(paras[i])
            i += 1
    return "\n\n".join(out) + "\n"


def captioned(blocks):
    """Blocks with each Caption paragraph moved onto the imported picture it belongs to:
    the one before it, or else the one after it. A caption with no imported picture next
    to it stays as body text."""
    out, skip = [], set()
    for i, block in enumerate(blocks):
        if i in skip:
            continue
        if block["role"] == "image" and "slot" in block:
            block = dict(block)
            after = blocks[i + 1] if i + 1 < len(blocks) else None
            before = out[-1] if out else None
            if after and after["role"] == "caption":
                block["caption"] = after
                skip.add(i + 1)
            elif before and before["role"] == "caption":
                block["caption"] = out.pop()
        out.append(block)
    return [dict(b, role="body") if b["role"] == "caption" else b for b in out]


def typed_lists(blocks):
    """Blocks with paragraphs typed as 1. 2. 3., one after the other, made list items, so
    that their lines align. Each keeps its number. Any other typed number stays text."""

    def number(block):
        found = re.match(r"(\d{1,9})\. (?=\S)", block["text"]) if block["role"] == "body" else None
        styled = [*block.get("italic", ()), *block.get("bold", ())]
        if found and all(a >= found.end() for a, _ in styled):
            return int(found[1]), found.end()
        return None, 0

    numbers = [(None, 0), *(number(block) for block in blocks), (None, 0)]
    out = []
    for i, block in enumerate(blocks, 1):
        n, at = numbers[i]
        if n is not None and (numbers[i - 1][0] == n - 1 or numbers[i + 1][0] == n + 1):
            moved = {k: [[a - at, b - at] for a, b in block[k]] for k in ("italic", "bold")}
            block = dict(block, role="number", number=n, text=block["text"][at:], **moved)
        out.append(block)
    return out


def plain_heading(text):
    return literal(text).replace("{", "(").replace("}", ")")


def escape_start(text):
    """Body text that would read as another block, such as "3) Third room" or "# 4", keeps
    its meaning with a backslash before it, which the manuscript reader takes away."""
    if re.match(r"\\?(#|[-*>] |\d{1,9}[.)] |:::|\||Table:|\[\^[^\]]+\]:)", text):
        return "\\" + text
    return text


# Core stories ----------------------------------------------------------------------------


def to_paragraphs(blocks, roles, bold=None, losses=()):
    """Story paragraphs. roles maps a block role (title, heading1, heading2, heading3, body,
    quote, bullet, number) to a paragraph style; unmapped roles use roles["body"]. Italic
    becomes emphasis; bold becomes spans of the bold character style, if one is given."""
    loss = Losses(losses)
    out = []
    for block in blocks:
        if block["role"] == "table":
            loss["tables left out: add a table item for them"] += 1
            continue
        role = block["role"]
        if role not in roles:
            if role in ("bullet", "number"):
                loss["list markers left out"] += 1
            role = "body"
        paragraph = {"style": roles[role], "text": block["text"]}
        if block["italic"]:
            paragraph["emphasis"] = block["italic"]
        if block["bold"]:
            if bold:
                outside = [
                    {"start": a, "end": b, "style": bold}
                    for a, b in block["bold"]
                    if not any(a < y and x < b for x, y in block["italic"])
                ]
                if len(outside) < len(block["bold"]):
                    loss["bold within italic kept as italic"] += 1
                if outside:
                    paragraph["spans"] = outside
            else:
                loss["bold left out: give a bold character style to keep it"] += 1
        out.append(paragraph)
    return out, loss.listed()


def into_story(doc, root, source, story, roles=None, bold=None):
    """A batch that replaces a story's paragraphs with a Word file's, and what was left out.
    The file is named relative to root. Without roles, each block role uses the document
    style of the same name when there is one (title, heading, quote), and body otherwise."""
    require(root is not None, "docx", "Start with --root or --source to read Word files")
    base = Path(root).resolve()
    path = (base / source).resolve()
    require(
        source.lower().endswith(".docx")
        and path.is_relative_to(base)
        and path.is_file()
        and not (base / source).is_symlink(),
        "path",
        "Name a .docx file under the document's root",
        path=source,
    )
    require(story in doc.stories, "unknown_target", "No such story", story=story)
    styles = set(doc.styles)
    if roles is None:
        fallback = "body" if "body" in styles else doc.stories[story].paragraphs[0].style
        roles = {"body": fallback}
        for role, names in {
            "title": ("title",),
            "heading1": ("heading", "heading1", "title"),
            "heading2": ("subheading", "heading2", "heading"),
            "heading3": ("heading3", "subheading", "heading"),
            "quote": ("quote", "quotation"),
        }.items():
            roles[role] = next((n for n in names if n in styles), fallback)
    require("body" in roles, "roles", "roles needs a body style")
    unknown = sorted({s for s in roles.values() if s not in styles})
    require(not unknown, "roles", "roles name styles the document does not have", unknown=unknown)
    require(
        bold is None or bold in doc.char_styles,
        "bold",
        "bold names a character style; add one with font semibold",
        bold=bold,
    )
    blocks, losses = read(path)
    paragraphs, losses = to_paragraphs(blocks, roles, bold, losses)
    require(paragraphs, "docx", "The Word file has no text", file=source)
    return {"edits": [dict(kind="story", id=story, set={"paragraphs": paragraphs})]}, losses
