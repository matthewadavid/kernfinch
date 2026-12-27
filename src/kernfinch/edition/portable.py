"""Recognize unambiguous portable manuscript structures before parsing Markdown.

Every step keeps one line for each line of the original, so that the record gives the
original's line numbers. A line that has gone elsewhere is left as GONE."""

import re
from html import unescape

from ..docx import (
    LABEL,
    RULE,
    SCORE,
    column_abilities,
    row_abilities,
    scene_break,
    statblock,
    wide_abilities,
)
from ..model import require
from ..wording import WORDING
from .source import CONTAINERS, NOTE, STAR, braces, stars

GONE = "\0"

# Signs in a diagram that no bundled face has, or that are wider than one place, and what is
# drawn for them. Each takes one place, so the columns stay in line.
SIGNS = {"►": "▶", "◄": "◀", "□": "☐", "☒": "☑", "✗": "×", "✘": "×", "★": "◆", "☆": "◇"}
FENCE = re.compile(r"(`{3,})([^`]*)|(~{3,}) *(\w[^~]*)")
# A front matter line: a field, a list item or text under one, or a comment.
FIELD = re.compile(r"([\w.-]+):(?:\s+(.*))?")
UNDER = re.compile(r"\s+\S.*|- .*|#.*|\s*")
# Lines that open a block of their own, so never the rest of the line above.
OPENS = re.compile(r"#{1,6}(?:\s|$)|:::|\||Table:|<!--|!\[|\[\^[^\]]+\]:|[-*+] |\\|=+$|$")
ITEM = re.compile(r"\s*(?:[-*]|\d{1,9}[.)]) +(?=\S)|\[\^[\w-]+\]:\s+")
NUMBERED = re.compile(r"(\d{1,9})[.)] ")
NOTE_LINE = re.compile(r"\s*\[\^[^\]]+\]:")
ENDED = re.compile(r"[.!?:…][\"'”’»)\]*_]*$")
# Text in which an underscore is not emphasis: references, IDs, addresses, code and tags.
OTHER = (
    r"\{\{[^}\n]*\}\}|\{[^}\n]*\}|!?\[[^\]\n]*\]\([^)\n]*\)|`[^`\n]+`|<[A-Za-z/!][^>\n]*>"
    r"|https?://\S+|\[\^[\w-]+\]"
)
UNDERSCORE = re.compile(
    rf"(?P<other>{OTHER})|(?P<escaped>\\[_*])"
    r"|(?<![\w\\])(?P<mark>_{1,3})(?=[^\W_]|[\"'“‘«*(\[¡¿…—{])"
    rf"(?P<text>(?:{OTHER}|\\_|(?<=[^\W_])_(?=[^\W_])|[^_\n])+?)(?<![\s\\_])(?P=mark)(?!\w)"
)
# Markdown that Kernfinch does not set. It prints as typed, so the record says where.
TYPED = {
    "Code marks (`) print as typed": r"(?<!`)`[^`\n]+`(?!`)",
    "Web links print as typed, with their address": r"(?<!!)\[[^\]\n]+\]\((?!#)[^)\n]+\)",
    "Reference links print as typed": r"(?<!!)\[[^\]\n]+\]\[[^\]\n]*\]|^\s*\[[^\]^\n]+\]:\s+\S+",
    "Strikethrough marks (~~) print as typed": r"~~(?=\S)[^~\n]+~~",
    "HTML tags print as typed": r"</?[A-Za-z][^>\n]*>",
    "Underscores print as typed": r"(?<![\w\\])_{1,3}(?=[^\W_])",
    "Backslashes before punctuation print as typed": r"(?<=.)\\(?=[#\[\]()~`.!'\"$@>+-])",
    "Long rows of underscores print as typed": r"^\s*_{10,}\s*$",
}
CHECK = re.compile(r"^(\|\s*[^|0-9]+?) +([0-9]{1,2})(\s*(?:\([^|()]+\))?\s*)\|([^|]+)\|(?:\s*\|)?$")
QUOTED = re.compile(r"\s*> (?= *(?:[-*+] |(\d{1,9})[.)] ))")
TASK = re.compile(r"(\s*(?:[-*+]|\d{1,9}[.)]) )\[([ xX])\] (?=\S)")
ENTITY = re.compile(r"&(?:[A-Za-z][A-Za-z0-9]{1,30}|#\d{1,7}|#[xX][0-9A-Fa-f]{1,6});")
CODE = re.compile(r"(`[^`\n]+`)")


def divider(line):
    """Whether a line is a rule or a row of ornaments. "___" is a rule in Markdown too, but a
    longer row of underscores is a line to write on."""
    return scene_break(dict(role="body", text=line)) or bool(
        re.fullmatch(r"(?:_ *){3,9}", line.strip())
    )


def quoted_table(lines, i):
    """The line after a complete table inside a quotation that starts at line i, or 0."""
    end = i
    while end < len(lines) and re.fullmatch(r"\s*> *\|.*\|\s*", lines[end]):
        end += 1
    cells = [line.strip()[1:].strip()[1:-1].split("|") for line in lines[i:end]]
    whole = len(cells) > 2 and len({len(row) for row in cells}) == 1
    return end if whole and all(re.fullmatch(r"\s*:?-+:?\s*", c) for c in cells[1]) else 0


def ticked(line):
    """A list item with a tick box as a sign."""
    task = TASK.match(line)
    return f"{task[1]}{'☐' if task[2] == ' ' else '☑'} {line[task.end() :]}" if task else line


def decoded(line):
    """A line with its HTML entities, such as &mdash;, as the characters they stand for."""

    def swap(m):
        sign = unescape(m[0])
        # A bar would divide a table cell, and an asterisk would mark emphasis.
        return m[0] if sign == "|" else sign.replace("*", "\\*")

    return "".join(
        part if n % 2 else ENTITY.sub(swap, part) for n, part in enumerate(CODE.split(line))
    )


def listed(quoted, lines, i, hung):
    """Whether a quoted line that starts with a number opens a list. In running text only 1
    does, so a line that begins with a year stays text."""
    number = quoted[1]
    above = lines[i - 1].strip() if i else ""
    return (
        not number
        or hung
        or number == "1"
        or len(number) < 3
        and not (above.startswith(">") and above != ">")
    )


def prepare(text, filename, log):
    """Preserve line numbers, ignore native directives and never infer missing cell values."""
    lines = text.split("\n")
    fenced = native = False
    table = checklist = hung = False
    rows = 0  # Where a table in a quotation ends.
    for i, line in enumerate(lines):
        value = line.strip()
        typed = line
        if native:
            native = value != ":::"
            continue
        if not fenced and ENTITY.search(line):
            line = decoded(line)
            value = line.strip()
        if not fenced and re.match(r" {0,3}>(?=[^\s>])", line):
            line = line.replace(">", "> ", 1)
            value = line.strip()
        if not fenced and value.startswith(":::"):
            native = True
            continue
        fence = FENCE.fullmatch(value)
        if fenced:
            closes = set(value) == {fenced[0]} and len(value) >= len(fenced)
        if fenced and closes or not fenced and fence:
            new = ":::" if fenced else ":::verse {diagram}"
            fenced = "" if fenced else fence[1] or fence[3]
            table = checklist = False
            reason = "diagram_delimiter"
        elif fenced:
            require(
                not value.startswith(":::"),
                "diagram",
                "A literal row conflicts with a block delimiter",
            )
            new = "".join(SIGNS.get(c, c) for c in line.expandtabs(4))
            new = new.replace("<!--", "<\\!--")
            reason = "diagram_symbols"
        elif re.fullmatch("={3,}", value) and plain_line(lines, i - 1):
            # A title underlined with equals signs.
            new = GONE
            reason = "underlined_title"
            lines[i - 1] = "# " + lines[i - 1].strip()
        elif (quoted := QUOTED.match(line)) and listed(quoted, lines, i, hung):
            # A quotation is running text, so a list or a table in one stands on its own.
            new = ticked(re.sub(r"^( *)\+ ", r"\1- ", line[quoted.end() :]))
            reason = "quoted_list"
            hung = True
            table = checklist = False
        elif i < rows or (rows := quoted_table(lines, i)):
            new = value[1:].strip()
            reason = "quoted_table"
            hung = table = checklist = False
        elif hung and i and (rest := re.match(r"> {3,}(?=\S)", line)):
            new = line[rest.start() + 1 :]  # The rest of the item above.
            reason = "quoted_list"
        elif (
            hung
            and i
            and re.match(r"> (?=\S)", line)
            and lines[i - 1].strip()
            and (not ENDED.search(lines[i - 1].rstrip()) or line[2].islower())
        ):
            # A sentence that the item above began.
            item = ITEM.match(lines[i - 1])
            indent = item.end() if item else len(lines[i - 1]) - len(lines[i - 1].lstrip())
            new = " " * indent + line[2:]
            reason = "quoted_list"
        elif re.match(r"\s*\+ (?=\S)", line):
            new = ticked(line.replace("+", "-", 1))
            reason = "list_mark"
        elif re.match(r"#(?![#\s])", value):
            new = "\\" + value  # Text such as "#4": a heading has a space after its signs.
            reason = "number_sign"
        else:
            new = line
            reason = "print_symbols"
            hung = False
            if not value.startswith("|"):
                table = checklist = False
            elif i == 0 or not lines[i - 1].lstrip().startswith("|") and not checklist:
                table = bool(re.fullmatch(r"\|\s*Check\s*\|\s*DC\s*\|[^|]+\|", value, re.I))
                checklist = bool(re.fullmatch(r"\|\s*☐\s*\|[^|]+\|[^|]+\|", value)) and (
                    i + 1 == len(lines) or not re.match(r"\s*\|\s*[:-]", lines[i + 1])
                )
            if table and (m := CHECK.fullmatch(value)):
                new = f"{m[1]} | {m[2]}{m[3]}|{m[4]}|"
                reason = "difficulty_cell"
            elif checklist and re.fullmatch(r"\|\s*☐\s*\|[^|]+\|[^|]+\|", value):
                cells = [c.strip() for c in value.strip("| ").split("|")]
                new = f"- ☐ {cells[1]} — {cells[2]}"
                reason = "checklist"
            elif TASK.match(line):
                new = ticked(line)
                reason = "checklist"
            elif line != typed:
                reason = "entity" if ENTITY.search(typed) else "quotation_mark"
        if new != typed:
            entry = dict(file=filename, line=i + 1, kind=reason, original=typed, substitute=new)
            if new == GONE:
                entry.update(line=i, original=lines[i - 1][2:], substitute=lines[i - 1])
            log.append(entry)
            lines[i] = new
    require(not fenced, "diagram", "Close the fenced diagram", file=filename)
    return "\n".join(lines)


def summary(filename, kind, lines):
    return dict(file=filename, kind=kind, count=len(lines), lines=lines[:20])


def plain_line(lines, i):
    """Whether a line of ordinary text stands alone at i."""
    return (
        i >= 0
        and lines[i].strip() not in ("", GONE)
        and not OPENS.match(lines[i].strip())
        and not lines[i].startswith(("    ", "\t", ">"))
        and (i == 0 or lines[i - 1].strip() in ("", GONE))
    )


def outside(lines, prose=False):
    """The index of each line outside Kernfinch blocks and comments. With prose, also the
    lines inside blocks other than diagrams."""
    block, comment = "", False
    for i, line in enumerate(lines):
        value = line.strip()
        if block:
            if value == ":::":
                block = ""
            elif prose and not re.search(r"\bdiagram\b", block):
                yield i
            continue
        if comment or value.startswith("<!--"):
            comment = "-->" not in value
            continue
        if value.startswith(":::"):
            block = value
            continue
        if line != GONE:
            yield i


def front_matter(text, filename, log):
    """Take the YAML fields off the top of a file. Returns (text, the fields)."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return text, {}
    end = next((i for i, v in enumerate(lines[1:], 1) if v.rstrip() in ("---", "...")), 0)
    inside = lines[1:end]
    fields = {}
    for line in inside:
        if field := FIELD.fullmatch(line.rstrip()):
            fields[field[1]] = (field[2] or "").strip().strip("\"'")
        elif not fields or not UNDER.fullmatch(line):
            return text, {}
    if not fields:
        return text, {}
    log.append(
        dict(file=filename, line=1, kind="front_matter", original="\n".join(inside), count=end + 1)
    )
    lines[: end + 1] = [GONE] * (end + 1)
    return "\n".join(lines), fields


def unwrap(text, filename, log):
    """Join lines that an editor broke at its margin. Returns (text, the lines left as
    paragraphs of their own directly below another).

    A line on its own is a paragraph here, unlike in most Markdown, so lines are joined only
    where the text shows the break: a list item or note whose next line is indented under it,
    a long line that stops in the middle of a sentence, or lines that all fill one margin."""
    lines = text.split("\n")
    gaps = [i for i in outside(lines) if lines[i].strip() == ">"]
    if gaps:
        # A blank line inside a quotation parts two of its paragraphs.
        log.append(summary(filename, "quotation_gap", [i + 1 for i in gaps]))
        for i in gaps:
            lines[i] = ""
    pairs = {}  # The line above each line that could be its continuation.
    hung = set()
    inner, last = None, None
    for i in outside(lines):
        above, line = lines[i - 1] if i else "", lines[i]
        value = line.strip()
        follows = last == i - 1
        last = None
        if divider(value):
            inner = None
            continue
        item = ITEM.match(line)
        if not value or re.match(r"#{1,6}(?:\s|$)|\||Table:|!\[", value):
            inner = None
            continue
        last = i
        quote = value.startswith("> ")
        rest = value[2:].strip() if quote else value
        number = NUMBERED.match(rest)
        if (
            follows
            and not above.endswith(("  ", "\\"))
            and quote == above.strip().startswith("> ")
            and not OPENS.match(rest)
            and not (number and (number[1] == "1" or inner is not None or ENDED.search(above)))
        ):
            indent = len(line) - len(line.lstrip())
            if inner is not None and indent > inner:
                hung.add(i)
                pairs[i] = i - 1
            elif inner is not None or indent <= len(above) - len(above.lstrip()):
                pairs[i] = i - 1
        elif not follows or item:
            inner = None
        if item and i not in pairs:
            inner = len(line) - len(line.lstrip())

    def full(i, width):
        first = re.match(r"(?:> )?(\S+)", lines[i].strip())[1]
        return len(lines[i - 1].rstrip()) + 1 + len(first) > width

    def broken(i):
        above, text = lines[i - 1].rstrip(), lines[i].strip().removeprefix("> ")
        return (
            55 <= len(above) <= 120
            and not ENDED.search(above)
            and (text[0].islower() or text[0] in "&,;)")
            and not re.match(r"\w+: ", text)
        )

    free = [i for i in pairs if i not in hung]
    joins = hung | {i for i in free if broken(i)}
    sizes = sorted(len(lines[i - 1].rstrip()) for i in free)
    margin = sizes[int(0.9 * len(sizes))] if len(sizes) > 3 else 0
    if 55 <= margin <= 120:
        filled = [i for i in free if full(i, margin)]
        middle = [
            i
            for i in filled
            if not ENDED.search(lines[i - 1].rstrip()) or lines[i].strip()[0].islower()
        ]
        if len(filled) >= 0.7 * len(free) and len(middle) >= 0.5 * len(filled):
            joins |= set(filled)
    # The rest of a paragraph with one such break in it fills the same margin.
    run = []
    for i in [*free, None]:
        if run and i != run[-1] + 1:
            if any(k in joins for k in run):
                width = max(len(lines[k - 1].rstrip()) for k in run)
                joins |= {k for k in run if 55 <= width <= 120 and full(k, width)}
            run = []
        if i is not None:
            run.append(i)

    start = {}
    for i in sorted(joins):
        first = start[i] = start.get(i - 1, i - 1)
        above, value = lines[first].rstrip(), lines[i].strip().removeprefix("> ")
        # A compound or a dash at the end of a line had no space after it.
        closed = re.search(r"\w-$|\S—$", above) and not re.match(
            r"(?:and|or|to|und|oder|bis|et|ou|y|o|e)\s", value
        )
        lines[first] = above + ("" if closed else " ") + value
        # Hard breaks stay with the last line.
        if lines[i].endswith("  "):
            lines[first] += "  "
        lines[i] = GONE
    if joins:
        log.append(summary(filename, "wrapped_lines", [i + 1 for i in sorted(joins)]))
    return "\n".join(lines), [i + 1 for i in free if i not in joins]


def emphasis(text, filename, log):
    """Underscores around words mean italic, two bold: write them as asterisks."""
    lines = text.split("\n")
    changed = []

    def swap(m):
        if m["other"]:
            return m[0]
        if m["escaped"]:
            return m[0].replace("\\_", "_")
        inside = UNDERSCORE.sub(swap, m["text"])
        return "*" * len(m["mark"]) + inside + "*" * len(m["mark"])

    for i in outside(lines, prose=True):
        new = UNDERSCORE.sub(swap, lines[i]) if "_" in lines[i] else lines[i]
        if new != lines[i]:
            changed.append(i + 1)
            lines[i] = new
    if changed:
        log.append(summary(filename, "underscore_emphasis", changed))
    return "\n".join(lines)


def heading_notes(text, filename, log):
    """Move each footnote marker in a heading to the end of the next paragraph, because a
    heading is also set in the contents and at the top of pages."""
    lines = text.split("\n")
    prose = list(outside(lines))
    moved = []
    for i in prose:
        if not re.match(r"#{1,6} ", lines[i]) or not (found := NOTE.findall(lines[i])):
            continue
        below = next(
            (
                k
                for k in prose
                if k > i
                and lines[k].strip()
                and not divider(lines[k].strip())
                and (not OPENS.match(lines[k].strip()) or ITEM.match(lines[k]))
                and not NOTE_LINE.match(lines[k])
            ),
            None,
        )
        if below is None:
            continue
        lines[i] = re.sub(r"\s*\[\^[\w-]+\]", "", lines[i])
        end = re.search(r"(?:\s*\{#[\w-]+\})?(?:\\|  )?$", lines[below])
        marks = "".join(f"[^{key}]" for key in found)
        lines[below] = lines[below][: end.start()] + marks + end[0]
        moved.append(i + 1)
    if moved:
        log.append(summary(filename, "heading_note", moved))
    return "\n".join(lines)


def paragraphs(lines):
    """The paragraphs outside blocks and comments as (text, first line, last line). A table
    is one paragraph, written as the Word import writes it. None marks a block or comment."""
    out, last = [], -1
    for i in outside(lines):
        value = lines[i].strip()
        if any(lines[k] not in ("", GONE) and lines[k].strip() for k in range(last + 1, i)):
            out.append(None)
        if value.startswith("|") and value.endswith("|") and len(value) > 1:
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", value[1:-1])]
            cells = ["---" if re.fullmatch(r":?-+:?", c) else c for c in cells]
            row = "| " + " | ".join(cells) + " |"
            if out and out[-1] and last == i - 1 and out[-1][0].startswith("|"):
                out[-1] = (out[-1][0] + "\n" + row, out[-1][1], i)
            else:
                out.append((row, i, i))
        elif value:
            out.append((value, i, i))
        last = i
    return out


def statblocks(text, filename, log):
    """Stat blocks written out in Markdown, as (first line: (last line, directive)). The name
    is a heading or a line in bold, and rules between the parts are left out. Everything else
    is as in the Word import."""
    found = {}
    paras = paragraphs(text.split("\n"))
    k = 0
    while k < len(paras):
        here = paras[k]
        k += 1
        name = here and re.fullmatch(r"#{2,3} ([^{}]+)|\*\*([^*{}]+)\*\*", here[0])
        if not name:
            continue
        end = next((j for j in range(k, len(paras)) if paras[j] is None), len(paras))
        rest = [(RULE, *p[1:]) if divider(p[0]) else p for p in paras[k:end]]
        parts = ["### " + (name[1] or name[2]).strip(), *(p[0] for p in rest)]
        block = next(filter(None, (statblock(parts, 0, words) for words in WORDING.values())), None)
        if not block:
            continue
        rows, count = block
        last = rest[count - 2][2]
        found[here[1]] = last, [':::statblock {page="flow"}', *rows, ":::"]
        log.append(
            dict(
                file=filename,
                line=here[1] + 1,
                kind="statblock",
                original=here[0],
                count=last - here[1] + 1,
            )
        )
        k = next((j for j in range(k, end) if paras[j][1] > last), end)
    return found


def warnings(text, filename, fields, apart):
    """What an author should look at: text left out, and Markdown that prints as typed."""
    lines = text.split("\n")
    found = {what: [] for what in TYPED}
    rules, lone, slips = [], [], []
    for i in outside(lines, prose=True):
        if re.fullmatch(r"\s*-{3,}\s*", lines[i]) and plain_line(lines, i - 1):
            rules.append(i + 1)
        for what, pattern in TYPED.items():
            # Underscores and tags inside code or an address are part of it.
            line = lines[i]
            if what.startswith("Underscores"):
                line = re.sub(OTHER, "", line)
            found[what] += [i + 1] * len(re.findall(pattern, line))
        row = lines[i].strip()
        for cell in re.split(r"(?<!\\)\|", row) if row.startswith("|") else [row]:
            item = ITEM.match(cell)
            cell = cell[item.end() :] if item else cell
            if not divider(cell.strip()):
                cell = cell.replace("\\*", "")
                kept = stars(cell)
                lone += [i + 1] * kept.count(STAR)
                slips += [i + 1] * (cell.count("*") - kept.count("*") - kept.count(STAR))
    out = []
    if fields:
        out.append(
            dict(
                file=filename,
                what="Front matter left out: " + ", ".join(fields),
                count=len(fields),
                lines=[1],
            )
        )
    found["Asterisks with no partner print as typed"] = lone
    found["Asterisks left over at a quotation mark are left out"] = slips
    found["Lines directly below another are paragraphs of their own"] = apart
    found["A rule below a line of text is a scene break, not an underlined heading"] = rules
    for what, at in found.items():
        if at:
            entry = dict(file=filename, what=what, count=len(at))
            out.append(entry | dict(lines=sorted(set(at))[:20]))
    return out


# What other tools call their boxes. Any other name becomes a sidebar.
BOX_NAMES = {
    "read-aloud": "readaloud boxed boxedtext boxtext narration descriptive description flavor",
    "dm": "gm gmnote dmnote gmnotes dmnotes referee keeper",
    "epigraph": "epigraph",
    "guide": "guide",
    "alert": "warning caution danger important attention alert",
}
KNOWN = {alias: name for name, names in BOX_NAMES.items() for alias in names.split()}
TEXT_BOXES = ("sidebar", "dm", "read-aloud", "aside", "guide")
OPENING = re.compile(
    r":{3,}\s*(?:\{\s*(?P<braced>[^}]*)\}|(?P<name>[A-Za-z][\w-]*)\s*"
    r"(?:\[(?P<label>[^\]]*)\])?(?P<rest>.*))"
)
WRAPPER = re.compile(r"\s*(?:</?(?:div|section|article|aside)\b[^>]*>\s*)+", re.I)


def box_opening(value):
    """How Kernfinch writes the first line of a box from another tool, as (the line, the name
    in the manuscript or None when it is a usual one), or None when nothing has to change."""
    m = OPENING.fullmatch(value)
    if not m or braces(value) and m["name"] in CONTAINERS and not m["label"]:
        return None
    title = m["label"] or ""
    if m["braced"] is not None:
        classes = re.findall(r"\.([\w-]+)", m["braced"])
        found = re.search(r'\btitle="([^"]*)"', m["braced"])
        name, title = classes[0] if classes else "sidebar", found[1] if found else ""
    else:
        name, title = m["name"], title or m["rest"].strip()
    plain = re.sub(r"[-_]", "", name).lower()
    if name in CONTAINERS and name not in TEXT_BOXES:
        return None  # What follows the name of another block has a meaning of its own.
    if name in TEXT_BOXES and not title:
        return None
    kind = name if name in TEXT_BOXES else KNOWN.get(plain, "sidebar")
    tone = ""
    if kind == "alert":
        kind, tone = "sidebar", ' tone="alert"'
    usual = name in TEXT_BOXES or plain in KNOWN
    usual = usual or plain in ("note", "tip", "info", "hint", "box", "callout", "example")
    title = re.sub(r'["{}]', "'", title.strip().strip("*"))
    if kind in ("aside", "guide", "epigraph") and title:
        kind = "sidebar"  # These have no place for a title.
    detail = (f'title="{title}"' if title else "") + tone
    return f":::{kind}" + (f" {{{detail.strip()}}}" if detail else ""), None if usual else name


def boxes(text, filename, log):
    """Boxes as other tools write them, and wrappers of HTML that hold nothing themselves.
    Returns (text, the names that no box has with the lines they are on). A line stays a line."""
    lines = text.split("\n")
    unknown, wrappers = {}, []
    inside = fence = ""
    for i, line in enumerate(lines):
        value = line.strip()
        if inside:
            if re.fullmatch(":{3,}", value):
                inside, lines[i] = "", ":::"
            elif inside in TEXT_BOXES:
                lines[i] = GONE if WRAPPER.fullmatch(line) else decoded(line)
            continue
        if fence or FENCE.fullmatch(value):
            if not fence:
                fence = value[:3]
            elif value.startswith(fence) and not value.strip(fence[0]):
                fence = ""
            continue
        if WRAPPER.fullmatch(line):
            wrappers.append(i + 1)
            lines[i] = GONE
            continue
        if not value.startswith(":::") or value == ":::":
            continue
        if re.match(r":{3,}\s*statblock\b", value) and (block := written_out(lines, i)):
            end, rows = block
            log.append(
                dict(
                    file=filename,
                    line=i + 1,
                    kind="statblock",
                    original=line,
                    count=end - i + 1,
                )
            )
            lines[i : end + 1] = rows + [GONE] * (end + 1 - i - len(rows))
            inside = "statblock"
            continue
        if new := box_opening(value):
            log.append(
                dict(file=filename, line=i + 1, kind="box", original=line, substitute=new[0])
            )
            lines[i] = new[0]
            if new[1]:
                unknown.setdefault(new[1], []).append(i + 1)
        inside = re.match(r":::\s*([\w-]*)", lines[i])[1]
        lines[i] = re.sub(r"^:::\s+", ":::", lines[i].strip())
    if wrappers:
        log.append(summary(filename, "html_wrapper", wrappers))
    return "\n".join(lines), unknown


def written_out(lines, start):
    """The last line of a stat block box that is written as text, and its lines as Kernfinch
    writes them, or None. The box says where it ends, so its headings can have any words."""
    end = next((k for k in range(start + 1, len(lines)) if lines[k].strip() == ":::"), 0)
    body = [decoded(line) for line in lines[start + 1 : end]]
    paras = [
        "\n".join(line.strip() for line in part.split("\n"))
        for part in re.split(r"\n\s*\n", "\n".join(body).strip("\n"))
    ]
    paras = [p for p in paras if not WRAPPER.fullmatch(p) and not divider(p)]
    if len(paras) < 4 or paras[0].startswith("name: "):
        return None
    name = re.fullmatch(r"#{1,6} ([^{}\n]+)|\*\*([^*{}\n]+)\*\*", paras[0])
    kind = re.fullmatch(r"\*([^*\n]+)\*|([^\W\d_][^*|:\n]{2,119})", paras[1])
    if not name or not kind:
        return None
    for words in WORDING.values():
        rows = [f"name: {(name[1] or name[2]).strip()}", f"type: {kind[1] or kind[2]}"]
        scores = 0
        for at, para in enumerate(paras[2:], 2):
            pairs = labels(para)
            if scored := (column_abilities(para, words) or wide_abilities(para, words)):
                rows += ["abilities: " + " ".join(scored[0]), "saves: " + " ".join(scored[1])]
                scores += 1
            elif (row := row_abilities(para, words)) and all(SCORE.fullmatch(c) for c in row):
                rows.append("abilities: " + " ".join(row))
                scores += 1
            elif para.startswith("#") or re.match(r"\*\*\*|_\*\*|\*\*_", para) or not pairs:
                break
            else:
                rows += [f"{key}: {value}" for key, value in pairs]
        else:
            at = len(paras)
        if scores != 1:
            continue
        for para in paras[at:]:
            if para.startswith(("|", ":::", "![")):
                return None  # A stat block has no place for it.
            for line in para.split("\n"):
                rows.append(re.sub(r"^#{1,6} ", "### ", line))
        # A box needs its two marks, and no more lines than it had.
        if len(rows) + 2 <= end + 1 - start:
            return end, [':::statblock {page="flow"}', *rows, ":::"]
    return None


def labels(para):
    """Labels in bold with what follows each, one or more to a line, or None."""
    parts = LABEL.split(para)
    if parts[0].strip() or len(parts) < 3 or len(para) > 400:
        return None
    pairs = [(parts[k].strip(), parts[k + 1].strip()) for k in range(1, len(parts), 2)]
    return pairs if all(value and ": " not in key for key, value in pairs) else None


KEEP = re.compile(r"(`[^`\n]+`|<[^>\n]+>|\{[^}\n]*\}|https?://\S+|\]\([^)\n]*\))")


def curled(text, filename, log):
    """Typed quotation marks and apostrophes as a book prints them, in English text. Marks for
    feet and inches stay, and so does everything in code, tags, addresses and braces."""
    words = re.findall(r"[a-z]+", text.lower())
    common = sum(w in ("the", "and", "of", "to", "a", "in") for w in words)
    if common < 0.08 * len(words) or re.search("[„«‹]", text):
        return text
    lines = text.split("\n")
    changed = []
    for i in outside(lines, prose=True):
        if not re.search("[\"']", lines[i]) or re.match(r"\s*(?:abilities|saves): ", lines[i]):
            continue
        cells = re.split(r"(?<!\\)(\|)", lines[i]) if lines[i].lstrip()[:1] == "|" else [lines[i]]
        new = "".join(curl(cell) for cell in cells)
        if new != lines[i]:
            changed.append(i + 1)
            lines[i] = new
    if changed:
        log.append(summary(filename, "quotation_marks", changed))
    return "\n".join(lines)


def curl(text):
    out = []
    double = single = False
    pieces = KEEP.split(text)
    whole = "".join(pieces)
    at = 0
    for n, piece in enumerate(pieces):
        if n % 2:
            out.append(piece)
            at += len(piece)
            continue
        for c in piece:
            before, after = whole[at - 1 : at] if at else "", whole[at + 1 : at + 2]
            starts = (not before or before in " \t\u00a0([{—–/“‘\"'*_-") and after.strip() != ""
            if c == '"':
                if before.isdigit() and not double:
                    pass  # Inches.
                elif starts and not (double and before in "—–-*_'\""):
                    c, double = "“", True
                else:
                    c, double = "”", False
            elif c == "'":
                rest = whole[at + 1 :]
                if before.isdigit() and not single and not after.isalpha():
                    pass  # Feet, or minutes.
                elif starts and not single and before not in "’":
                    clipped = re.match(r"(?:\d\ds?|t(?:is|was|il)|em|cause|round|bout|n)\b", rest)
                    closes = re.search(r"(?<=\S)'(?![A-Za-z])", rest)
                    if closes and not clipped:
                        c, single = "‘", True
                    else:
                        c = "’"
                else:
                    if single and not after.isalpha():
                        single = False
                    c = "’"
            out.append(c)
            at += 1
    return "".join(out)
