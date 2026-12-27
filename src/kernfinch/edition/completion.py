"""Read-only manuscript readiness checks, independent of pagination and print geometry."""

import re
from collections import Counter
from pathlib import Path

from ..model import LayoutError
from ..output import LOCK
from .source import Source

PENDING = r"(?:pending|to be (?:supplied|added|confirmed|locked|approved|inserted)|missing|provisional|temporary|placeholder|awaiting|incomplete|TBD|TK)"
CREDIT = r"(?:credits?|cover art|author|illustrator|copyright|ISBN|byline|consultant|editor|art direction)"
IMAGE = r"(?:art(?:work)?|images?|illustrations?|figures?|photographs?|plates?|maps?|cartography)"
RULES = [
    (
        "unfinished_credit",
        rf"\b{CREDIT}\b.{{0,90}}\b{PENDING}\b|\b{PENDING}\b.{{0,28}}\b{CREDIT}\b",
        "Confirm the credit, identifier or permission with the publisher.",
    ),
    (
        "pending_art",
        rf"\b{IMAGE}\b.{{0,40}}\b{PENDING}\b|\b{PENDING}\b.{{0,24}}\b{IMAGE}\b|\b(?:place|insert)\s+(?:the )?{IMAGE}\b|^\[?{IMAGE} to come\b",
        "Supply the approved illustration or remove the production instruction.",
    ),
    (
        "production_note",
        r"^(?:production draft|production (?:note|instruction)|(?:editor|designer|layout|typesetter)(?:.s)? note|draft notice|do not print|remove before|internal use only|for review only)\b",
        "Decide if this instruction belongs in the reader edition.",
    ),
    (
        "placeholder",
        r"\b(?:TODO|FIXME|TBD|TBC|TK)\b|(?i:\b(?:placeholder|lorem ipsum)\b)|\[\s*(?i:insert|replace|add|check|supply)\b|(?i:\bpage\s+(?:XX+\b|\?+))",
        "Replace or explicitly confirm this placeholder.",
    ),
]
CHECKS = [
    (code, re.compile(pattern, re.I if code != "placeholder" else 0), action)
    for code, pattern, action in RULES
]
HEADINGS = {"section": 1, "h2": 2, "h3": 3}


def scan(source, report=None):
    rows = []
    locations = (report or {}).get("sources", {})

    def flag(code, block, text, action):
        key = block.src if block else "manuscript/book.json"
        rows.append(
            dict(
                code=code,
                source=key,
                pages=locations.get(key, []),
                excerpt=" ".join(text.split())[:150],
                action=action,
            )
        )

    for item in source.meta.get("pending_references", []):
        flag(
            "unresolved_reference",
            None,
            item["label"],
            "Confirm the named destination and replace the label with a live reference.",
        )
        rows[-1]["source"] = f"{item['chapter']}:{item['line']}"
        rows[-1]["pages"] = locations.get(rows[-1]["source"], [])
    author = source.meta.get("author", "").strip()
    if not author or re.fullmatch(PENDING, author, re.I):
        flag(
            "unfinished_credit", None, author, "Confirm an author or a deliberate unsigned edition."
        )
    elif (
        report
        and author.casefold() == ((report.get("brand") or {}).get("imprint") or "").casefold()
    ):
        flag("imprint_byline", None, author, "Verify that the imprint should also be the author.")
    for name, _, blocks in source.chapters:
        if name == "front" and not blocks:
            continue
        for i, block in enumerate(blocks):
            text = block.text
            if block.kind == "table":
                text = "\n".join([text, *(" ".join(r) for r in block.body)])
            if block.kind == "art":
                key = block.attr["slot"]
                try:
                    source.asset(key)
                except (LayoutError, OSError):
                    flag(
                        "missing_art", block, key, "Restore a readable project image at this slot."
                    )
            copy = text.strip(" \t*[]#_")
            if block.kind in HEADINGS and re.fullmatch(
                r"(?:appendix\s+\w+\s*[-:.]\s*)?(?:(?:player|gm|battle|regional|location)\s+)?(?:maps?|atlas|credits?(?: & legal)?|acknowledg(?:e)?ments?|illustrations?|appendix|appendices|bibliography)",
                copy,
                re.I,
            ):
                body = False
                for next_block in blocks[i + 1 :]:
                    if HEADINGS.get(next_block.kind, 9) <= HEADINGS[block.kind]:
                        break
                    if next_block.kind not in HEADINGS and next_block.kind not in (
                        "scene",
                        "break",
                    ):
                        body = True
                        break
                if not body:
                    flag(
                        "empty_section",
                        block,
                        copy,
                        "Supply the section or verify that this is a deliberate divider.",
                    )
            # A printed page number cannot follow a reflow. Limit this check to
            # bare parenthesized references so named external titles remain separate.
            for match in re.finditer(r"\(pp?\.\s*\d+(?:[–-]\d+)?\)", text, re.I):
                flag(
                    "printed_reference",
                    block,
                    text[max(0, match.start() - 44) : match.end() + 48],
                    "Verify this printed page against the current edition or link a destination.",
                )
                rows[-1]["offset"] = match.start()
            for line in text.splitlines():
                for code, pattern, action in CHECKS:
                    if match := pattern.search(
                        line.strip(" \t*[]#_") if code == "production_note" else line
                    ):
                        flag(code, block, line[max(0, match.start() - 36) :], action)
                        break
    return dict(
        counts=dict(Counter(x["code"] for x in rows)),
        findings=rows,
        pages=sorted({n for r in rows for n in r["pages"]}),
        scope="Editorial signals only. Confirm credits, permissions, artwork and required sections manually.",
    )


def inspect(root):
    with LOCK:
        return scan(Source(Path(root).resolve()))
