"""Page numbers typed in a Word file, turned into references that follow their target.

A Word file made for another edition can carry that edition's page on its headings, as in
"The Village  PDF 06-07". A typed "page 6" then says which heading it means."""

import re

from ..docx import slug

TYPED = "page numbers typed in the text kept as they are: check them against this book"
TYPED_PAGE = re.compile(
    r"\b(?:pages?|pp?\.|Seiten?|S\.|págs?\.|páginas?)[ \u00a0\u202f]"
    r"(?P<first>\d{1,4})\b(?! ?(?:%|€|\$))"
    r"(?:(?P<join>[ \u00a0\u202f]?[–-][ \u00a0\u202f]?|[ \u00a0\u202f](?:and|und|et|y|e|&)[ \u00a0\u202f])"
    r"(?P<second>\d{1,4})\b(?! ?(?:%|€|\$)|[.,:]\d))?",
    re.I,
)
PLURAL = re.compile(r"(?:pages|pp\.|Seiten|págs\.|páginas)", re.I)
CLOSED = re.compile(r"\**(?:$|[ \u00a0\u202f]?[.,;:!?)\]…”»])")
# In a list such as "Tests (S. 10), Glocke (13), Gast (16 und 17)" only the first number
# has the word for page.
LISTED = re.compile(
    r"\((?P<first>\d{1,4})(?:(?P<join>[–-]| (?:and|und|et|y|e|&) )(?P<second>\d{1,4}))?\)"
)
SENTENCE = re.compile(r"[.!?…][\"”»“’)*]*\s+(?=[\"“„«‘¡¿(*]*[^\W\d_a-zß-öø-ÿ])")
PDF_LABEL = re.compile(r"\s+PDF (\d+)(?:[–-](\d+))?$")
HEADING = re.compile(r"^(#{1,3}) (.+?)(?: \{#([\w-]+)([^}]*)\})?$")


def unlabelled(blocks):
    """Blocks without the page labels of another edition, such as "The Village  PDF 06–07",
    when three or more headings carry one. Each such heading keeps its pages under "pages".
    Returns (blocks, how many were removed)."""
    heads = [
        n
        for n, b in enumerate(blocks)
        if b["role"].startswith("heading") and PDF_LABEL.search(b["text"])
    ]
    if len(heads) < 3:
        return blocks, 0
    out = list(blocks)
    for n in heads:
        label = PDF_LABEL.search(out[n]["text"])
        text = out[n]["text"][: label.start()]
        clip = {
            k: [(a, min(b, len(text))) for a, b in out[n][k] if a < len(text)]
            for k in ("italic", "bold")
        }
        first, last = int(label[1]), int(label[2] or label[1])
        out[n] = dict(out[n], text=text, pages=(first, max(first, last)), **clip)
    return out, len(heads)


class Place:
    """A heading that a page number can mean."""

    def __init__(self, chapter, line, text, key, pages=None):
        self.chapter, self.line, self.text, self.key = chapter, line, text, key
        self.pages, self.inner = pages, []


def places(chapters, labels):
    """The labelled headings in the chapters' Markdown, each with the headings under it.
    labels lists (heading text, pages) in the order the headings appear."""
    found, waiting = [], list(labels)
    for n, lines in enumerate(chapters):
        open_ = None
        directive = False
        for i, line in enumerate(lines):
            if line.startswith(":::"):
                directive = line != ":::"
            head = None if directive else HEADING.match(line)
            if not head:
                continue
            place = Place(n, i, head[2], head[3])
            # A label can lack its heading, when a stat block has taken the heading's place.
            at = next((k for k, (text, _) in enumerate(waiting) if text == head[2]), None)
            if at is not None:
                place.pages = waiting.pop(at)[1]
                found.append(place)
                open_ = place
            elif head[1] == "#":
                open_ = None
            elif open_:
                open_.inner.append(place)
    return found


def two_pages(m):
    """Whether both numbers after the word for page are pages. In "page 6 and 8 goblins" the
    8 counts goblins, so a word after the second number leaves it in doubt unless the word
    for page is plural or the numbers are a range."""
    return bool(
        PLURAL.match(m[0]) or m["join"] in ("-", "–") or CLOSED.match(m.string, m.end("second"))
    )


def named(place, before):
    """The heading under place that the words before a number name, or place itself."""
    words = before.replace("*", "")
    inner = [p for p in place.inner if " " in p.text and p.text.replace("*", "") in words]
    return max(inner, key=lambda p: len(p.text), default=place)


# Require a whole list, including its opening item. A page citation in ordinary
# prose does not describe the units of later quantities. Short lists need opt-in.
ITEM = r"[^\W\d_][^\d(),;.!?:|]{0,79}"
STATS = re.compile(
    r"\b(?:armor class|armour class|hit points?|AC|HP|damage|price|cost|weight)\b", re.I
)


def list_entries(line, first, short_lists):
    if (
        not re.fullmatch(rf"\s*\*?{ITEM}\s*\(", line[: first.start()])
        or line[first.end() : first.end() + 1] != ")"
    ):
        return set()
    pos = first.end() + 1
    entries = set()
    for item in LISTED.finditer(line, pos):
        label = line[pos : item.start()]
        if not re.fullmatch(rf"\s*[,;]\s*\*?{ITEM}\s*", label) or STATS.search(label):
            return set()
        entries.add(item.start())
        pos = item.end()
    if line[pos:].strip() not in ("", ".", "…") or (len(entries) < 2 and not short_lists):
        return set()
    return entries


def link(made, labels, used, *, short_lists=False):
    """Turn typed page numbers into references. made lists (name, Markdown, running head).
    Returns (made, linked, left): linked says where each number now leads, and left lists
    the unknown or ambiguous numbers that need review."""
    chapters = [markdown.split("\n") for _, markdown, _ in made]
    by_page = {}
    for place in places(chapters, labels):
        for page in range(place.pages[0], place.pages[1] + 1):
            by_page.setdefault(page, place)
    linked, left = [], []

    def around(line, m):
        return " ".join(line[max(0, m.start() - 40) : m.end() + 12].replace("*", "").split())

    def typed(line, at):
        """The next number with the word for page, without a second one that is in doubt."""
        m = TYPED_PAGE.search(line, at)
        if m and m["second"] and not two_pages(m):
            return TYPED_PAGE.search(line, m.start(), m.end("first")), m
        return m, None

    def key(place):
        if not place.key:
            stem, n = slug(place.text), 2
            place.key = stem
            while place.key in used:
                place.key, n = f"{stem}-{n}", n + 1
            used.add(place.key)
            chapters[place.chapter][place.line] += f" {{#{place.key}}}"
        return place.key

    def rewrite(name, line):
        out, at, sentence = "", 0, None
        entries = set()
        while True:
            listed = LISTED.search(line, at) if sentence is not None else None
            if listed and SENTENCE.search(line, sentence, listed.start()):
                listed = None
            cited, doubt = typed(line, at)
            m = min(
                (m for m in (cited, listed) if m),
                key=lambda m: m.start(),
                default=None,
            )
            if not m:
                return out + line[at:]
            if doubt and m is cited:
                left.append(
                    dict(
                        chapter=name,
                        text=around(line, doubt),
                        pages=[int(doubt["second"])],
                        reason="ambiguous quantity",
                    )
                )
            start = max((s.end() for s in SENTENCE.finditer(line, 0, m.start())), default=0)
            before = line[max(start, at) : m.start()]
            numbers = [int(m[g]) for g in ("first", "second") if m[g]]
            hits = [by_page.get(n) for n in numbers]
            if m is not listed:
                entries = list_entries(line, m, short_lists) if None not in hits else set()
            elif m.start() not in entries:
                left.append(
                    dict(
                        chapter=name,
                        text=around(line, m),
                        pages=numbers,
                        reason="ambiguous quantity",
                    )
                )
                out, at = out + line[at : m.end()], m.end()
                continue
            if None in hits or len({id(h) for h in hits}) < len(hits):
                # An unknown page, or two pages that are now one place: the words around
                # them need a person.
                left.append(dict(chapter=name, text=around(line, m), pages=numbers))
                out, at = out + line[at : m.end()], m.end()
            else:
                for group, number, place in zip(("first", "second"), numbers, hits):
                    target = named(place, before)
                    out += line[at : m.start(group)] + "{{page:" + key(target) + "}}"
                    at = m.end(group)
                    linked.append(
                        dict(
                            chapter=name,
                            text=around(line, m),
                            page=number,
                            target=target.key,
                            heading=target.text,
                            inferred=m is listed,
                        )
                    )
            sentence = m.end()

    for (name, _, _), lines in zip(made, chapters):
        for i, line in enumerate(lines):
            if not line.startswith(("#", ":::")):
                lines[i] = rewrite(name, line)
    return [(n, "\n".join(c), h) for (n, _, h), c in zip(made, chapters)], linked, left
