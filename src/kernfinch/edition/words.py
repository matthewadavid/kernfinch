"""Positioned PDF token alignment and independent manuscript tracing."""

import csv
import difflib
import json
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from kernfinch.branding import branded

from ..comparison import sha
from ..model import require
from .boxes import BOXES
from .boxes import passages as box_text
from .source import LINK, REF, Block, Source


def clean(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


DASHES = str.maketrans("−‐‑–⁄", "----/")


def figures(text):
    """A word with a number in it, with the signs that are part of the amount: +5, 1.5, $12.
    Hyphens before letters do not count, because a line break can hide one."""
    text = unicodedata.normalize("NFKC", text).casefold().translate(DASHES)
    if not any(c.isdigit() for c in text):
        return ""
    text = text.strip("\"'“”‘’«»()[]{}*—…,;:!?").rstrip(".")
    return re.sub(r"-(?!\d)", "", text)


@dataclass
class Word:
    text: str
    page: int
    box: list
    src: str = ""

    @property
    def key(self):
        return clean(self.text)


def extract(path):
    run = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-raw", "-bbox", str(Path(path).resolve()), "-"],
        capture_output=True,
    )
    require(run.returncode == 0, "extract", "Poppler could not read the PDF")
    try:
        root = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", run.stdout))
    except ET.ParseError as err:
        raise ValueError("Invalid positioned text from Poppler") from err
    result = []
    for n, page in enumerate(root.iterfind(".//{*}page"), 1):
        height = float(page.get("height"))
        words = []
        for elem in page.iterfind(".//{*}word"):
            box = [round(float(elem.get(k)), 2) for k in ("xMin", "yMin", "xMax", "yMax")]
            text = elem.text or ""
            if clean(text):
                words.append(Word(text, n, box))
        # Running titles at either end of the page stream can interrupt a paragraph.
        for reverse in [False, True]:
            if reverse:
                words.reverse()
            while words and (
                words[0].box[1] > 0.9 * height
                and clean(words[0].text) == str(n)
                or words[0].box[3] < height * 0.083
                # Running heads are set in capitals; "ACT 1:" has a word with no letters.
                and words[0].text == words[0].text.upper()
            ):
                words.pop(0)
            if reverse:
                words.reverse()
        for w in words:
            if (
                result
                and result[-1].page == n
                and result[-1].text.endswith(("-", "‐", "­"))
                and w.box[1] > result[-1].box[1] + 3
                and w.text[0].islower()
            ):
                # Keep the first fragment's box as the jump target.
                result[-1].text = result[-1].text[:-1] + w.text
            else:
                result.append(w)
    require(result, "extract", "No selectable words in the PDF")
    return result


def table_words(block, table, pages, words, anchors, bleed):
    """Use cell geometry to check row and column identity independently of PDF stream order.

    A row broken across pages appears in two regions; its parts are read in order and
    checked as one cell. The header is checked on every page that repeats it.
    """
    cells = {}
    for region in table.get("regions", []):
        page = region["page"]
        ids = pages[page]
        top = bleed + region["y"]
        numbers = region.get("rows") or [0, *range(region["first"], region["last"] + 1)]
        for n, (row, h) in enumerate(zip(numbers, region["heights"], strict=True)):
            left = bleed + region["x"]
            for col, width in enumerate(table["widths"], 1):
                matches = [
                    i
                    for i in ids
                    if left <= (words[i].box[0] + words[i].box[2]) / 2 < left + width
                    and top <= (words[i].box[1] + words[i].box[3]) / 2 < top + h
                ]
                key = (row, col) if row else (0, col, page, n)
                cell = cells.setdefault(key, dict(row=row, col=col, pages=[], matches=[], box=None))
                cell["pages"].append(page)
                cell["matches"] += matches
                cell["box"] = cell["box"] or [
                    round(c, 2) for c in (left, top, left + width, top + h)
                ]
                left += width
            top += h
    for cell in cells.values():
        row, col, matches = cell["row"], cell["col"], cell["matches"]
        label = f"{block.src}/r{row}c{col}"
        expected = clean(
            LINK.sub(
                lambda m: m[1] + " " + str(anchors[m[2]]),
                REF.sub(lambda m: str(anchors[m[1]]), block.body[row][col - 1]),
            )
        )
        actual = "".join(words[i].key for i in matches)
        if expected or actual:
            ok = bool(expected) and actual == expected
            if ok:
                for i in matches:
                    words[i].src = label
            yield dict(
                kind="cell",
                source=label,
                pages=list(dict.fromkeys(cell["pages"])),
                characters=len(expected),
                status="found" if ok else "unresolved",
                box=cell["box"],
                word_ids=[i + 1 for i in matches],
            )


NOTE = re.compile(r"\[\^([^\]]+)\]")
# Blocks without text of their own.
WORDLESS = ("scene", "logo", "illustrations", "toc", "pagebreak", "column")


def passages(b):
    """The pieces of a block's text that stand together on its pages, or None when they
    cannot be looked for: they are set apart, or changed on the way."""
    if b.kind in ("body", "bullet", "number", "quote", "section", "h2", "h3", "footnote"):
        return [b.text]
    if b.kind == "panels":
        return [line.partition("|")[2] for line in b.body]
    if b.kind == "tabs":
        return [" ".join(line.split("\t")) for line in b.body]
    if b.kind == "verse":
        return b.body
    if b.kind in BOXES:
        return box_text(b)
    return None


def trace(source, report, words):
    """Look for every passage of the manuscript on the pages where the report puts it. A
    block that this cannot do is listed as not checked."""
    s = Source(source)
    require(
        all(report["inputs"].get(k) == v for k, v in s.hashes.items()),
        "source",
        "Manuscript or settings changed since composition",
    )
    pages = defaultdict(list)
    for i, w in enumerate(words):
        pages[w.page].append(i)
    audits = []
    a = report["anchor_pages"]
    for chapter, _, blocks in s.chapters:
        notes = s.notes.get(chapter, {})

        def cite(m):
            return str(notes[m[1]][0]) if m[1] in notes else m[0]

        # Notes stand at the foot of a page or at the end, away from the text that cites them.
        found = {src: [] for _, _, src in notes.values()}
        for row in report.get("footnotes", ()):
            if row["chapter"] == chapter and row["id"] in notes:
                found[notes[row["id"]][2]].append(row["page"])
        below = [Block("footnote", f"{n} {text}", src=src) for n, text, src in notes.values()]
        for b in [*blocks, *below]:
            if b.kind == "table":
                audits.extend(
                    table_words(
                        b,
                        report["tables"][b.src],
                        pages,
                        words,
                        a,
                        report["design"]["bleed_mm"] * 72 / 25.4,
                    )
                )
                continue
            texts = passages(b)
            where = found.get(b.src) if b.kind == "footnote" else report["sources"].get(b.src)
            if texts is None or not where:
                if b.kind not in WORDLESS and clean(" ".join(map(str, [b.text, *(b.body or [])]))):
                    audits.append(dict(source=b.src, kind=b.kind, status="not checked"))
                continue
            for text in texts:
                target = clean(
                    LINK.sub(
                        lambda m: m[1] + " " + str(a[m[2]]),
                        REF.sub(lambda m: str(a[m[1]]), NOTE.sub(cite, text)),
                    )
                )
                if not target:
                    continue
                leaves = list(dict.fromkeys(where))
                indices = [i for p in leaves for i in pages[p]]
                ids = [i for i in indices for _ in words[i].key]
                flat = "".join(words[i].key for i in indices)
                pos = flat.find(target)
                # Repeated phrases may also occur as a substring of a longer word.
                # Prefer complete token boundaries and disjoint positions.
                hits = []
                while pos >= 0:
                    stop = pos + len(target)
                    if (not pos or ids[pos] != ids[pos - 1]) and (
                        stop == len(ids) or ids[stop - 1] != ids[stop]
                    ):
                        hits.append(pos)
                    pos = flat.find(target, pos + 1)
                pos = hits[0] if hits else flat.find(target)
                row = dict(
                    source=b.src,
                    kind=b.kind,
                    pages=leaves,
                    characters=len(target),
                    status="unresolved",
                )
                if pos >= 0:
                    first, last = ids[pos], ids[pos + len(target) - 1]
                    if (len(hits) > 1 or (not hits and flat.find(target, pos + 1) >= 0)) or any(
                        words[i].src for i in range(first, last + 1)
                    ):
                        row["status"] = "ambiguous"
                    else:
                        row.update(
                            status="found", first=first + 1, last=last + 1, box=words[first].box
                        )
                        for i in range(first, last + 1):
                            words[i].src = b.src
                    if row["status"] == "ambiguous":
                        row["matches"] = [[ids[q] + 1, ids[q + len(target) - 1] + 1] for q in hits]
                elif b.kind == "section":  # A title page or a plate can leave its title out.
                    row["status"] = "not checked"
                audits.append(row)
    # Resolve short repeated phrases only if exactly one unclaimed occurrence
    # is bounded by the surrounding source paragraphs in physical reading order.
    prev = 0
    for index, item in enumerate(audits):
        if item["kind"] in ("cell", "footnote"):
            continue
        if item["status"] == "ambiguous":
            following = next(
                (
                    n["first"]
                    for n in audits[index + 1 :]
                    if n.get("first") and n["kind"] != "footnote"
                ),
                len(words) + 1,
            )
            choices = [
                (a, b)
                for a, b in item.get("matches", [])
                if prev < a <= b < following and not any(t.src for t in words[a - 1 : b])
            ]
            if len(choices) == 1:
                a, b = choices[0]
                item.update(
                    status="found", first=a, last=b, box=words[a - 1].box, method="neighbors"
                )
                for t in words[a - 1 : b]:
                    t.src = item["source"]
        if "last" in item:
            prev = item["last"]
    return audits


def align(left, right):
    """Anchor on three-word contexts, then reconcile intervening individual words."""
    a, b = ([w.key for w in group] for group in (left, right))

    def contexts(t):
        return list(zip(t, t[1:], t[2:]))

    pairs = {}
    i = j = 0
    for x, y, n in difflib.SequenceMatcher(None, contexts(a), contexts(b)).get_matching_blocks():
        if not n:
            x, y = len(a), len(b)
        if x < i or y < j:
            continue
        for u, v, k in difflib.SequenceMatcher(
            None, a[i:x], b[j:y], autojunk=max(x - i, y - j) > 1200
        ).get_matching_blocks():
            pairs.update((i + u + z, j + v + z) for z in range(k))
        # A matching trigram proves its first word. The next two are checked in the next gap.
        pairs.update((x + z, y + z) for z in range(n))
        i, j = x + n, y + n
    # Recover identical runs that moved out of sequence, including reordered columns.
    used = set(pairs.values())

    def freegrams(tokens, taken):
        return [
            (k, g)
            for k, g in enumerate(contexts(tokens))
            if all(t not in taken for t in range(k, k + 3))
        ]

    missing = freegrams(a, pairs)
    targets = freegrams(b, used)
    ca, cb = Counter(g for k, g in missing), Counter(g for k, g in targets)
    dest = {g: k for k, g in targets}
    for x, g in missing:
        if x in pairs or ca[g] != 1 or cb[g] != 1:
            continue
        y = dest[g]
        if any(t in used for t in range(y, y + 3)):
            continue
        while x and y and a[x - 1] == b[y - 1] and x - 1 not in pairs and y - 1 not in used:
            x -= 1
            y -= 1
        while x < len(a) and y < len(b) and a[x] == b[y] and x not in pairs and y not in used:
            pairs[x] = y
            used.add(y)
            x += 1
            y += 1
    # Only label equal-length, short, anchored replacements as possible substitutions.
    for i, w in enumerate(left):
        if i in pairs:
            j = pairs[i]
            if figures(w.text) != figures(right[j].text):
                yield "changed", i, j
            else:
                yield ("same" if w.page == right[j].page else "moved"), i, j
        else:
            j = pairs.get(i - 1, -2) + 1
            if j >= 0 and j < len(b) and j not in used and pairs.get(i + 1) == j + 1:
                used.add(j)
                yield "changed", i, j
            else:
                yield "removed", i, None
    for j in range(len(b)):
        if j not in used:
            yield "added", None, j


def compare_words(original, candidate, out, source=None, report=None, visual=False):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new review folder")
    require((source is None) == (report is None), "source", "Supply both --source and --report")
    original, candidate = Path(original), Path(candidate)
    left, right = extract(original), extract(candidate)
    before, after = sha(original), sha(candidate)
    checks = []
    if source:
        record = json.loads(Path(report).read_text(encoding="utf-8"))
        require(record["pdf_sha256"] == after, "report", "The report belongs to a different proof")
        checks = trace(source, record, right)
    counts = Counter()
    exceptions = []
    shifts = []

    def cell(w):
        # Poppler output may be opened in a spreadsheet.
        if not w:
            return ["", "", "", ""]
        return [
            w.page,
            " ".join(map(str, w.box)),
            ("'" if w.text.startswith(("=", "+", "-", "@")) else "") + w.text,
            w.src,
        ]

    def context(t, i):
        if i is None:
            return None
        return [
            t[i].page,
            " ".join(w.text for w in t[max(i - 4, 0) : i]),
            t[i].text,
            " ".join(w.text for w in t[i + 1 : i + 5]),
            t[i].box,
            t[i].src,
        ]

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "review"
        folder.mkdir()
        with (folder / "words.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "status",
                    "old_id",
                    "new_id",
                    *[
                        f"{a}_{b}"
                        for a in ("old", "new")
                        for b in ("page", "box", "word", "source")
                    ],
                ]
            )
            for kind, i, j in align(left, right):
                counts[kind] += 1
                writer.writerow(
                    [
                        kind,
                        i + 1 if i is not None else "",
                        j + 1 if j is not None else "",
                        *cell(left[i] if i is not None else None),
                        *cell(right[j] if j is not None else None),
                    ]
                )
                if kind != "same":
                    exceptions.append([kind, context(left, i), context(right, j)])
                elif visual and max(abs(left[i].box[k] - right[j].box[k]) for k in (0, 1)) > 2:
                    shifts.append(["shifted", context(left, i), context(right, j)])
        summary = dict(
            original=before,
            candidate=after,
            words=[len(left), len(right)],
            counts=counts,
            trace=Counter(c["status"] for c in checks if c["kind"] != "cell"),
            table_cells=Counter(c["status"] for c in checks if c["kind"] == "cell"),
        )
        if visual:
            from .visual import make

            summary["shifts_over_two_points"] = len(shifts)
            make(folder, original, candidate, exceptions + shifts)
        (folder / "summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8", newline="\n"
        )
        (folder / "source.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8", newline="\n"
        )
        data = json.dumps(dict(summary=summary, rows=exceptions)).replace("<", "\\u003c")
        (folder / "index.html").write_text(
            branded(Path(__file__).with_name("words.html")).replace("/*DATA*/", data),
            encoding="utf-8",
            newline="\n",
        )
        folder.rename(out)
    return summary
