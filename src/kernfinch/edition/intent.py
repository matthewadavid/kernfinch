"""Reconcile sparse-page findings with declared and inferred section purposes."""

import re
from collections import Counter, defaultdict

from ..model import require


def purpose(section):
    value = section.attr.get("purpose")
    if value:
        require(
            value in ("map", "worksheet", "divider", "text", "blank"),
            "purpose",
            "Use map, worksheet, divider, blank or text",
            source=section.src,
        )
        return value, "declared"
    if section.attr.get("family") == "map" or section.attr.get("layout") in (
        "map",
        "mapspread",
        "battlemap",
    ):
        return "map", "layout"
    label = section.text + " " + str(section.attr.get("kicker", "")) + " " + section.key
    if re.search(r"(?i)\b(?:maps?|battlemap|cartography)\b", label.replace("_", " ")):
        return "map", "label"
    if re.search(
        r"(?i)\b(?:tracker|record sheet|worksheet|scorecard|character sheet|sign-in sheet)\b",
        label.replace("_", " "),
    ):
        return "worksheet", "label"
    return "text", "default"


def classify(book, report):
    sections = {b.key: b for _, b in book.s.headings}
    labels = {k: purpose(b) for k, b in sections.items()}
    images = {r["page"] for r in report["art"] if r["key"] != "logo"}
    occupied = defaultdict(set)
    writing = set()
    for _, _, seq in book.s.chapters:
        for block in seq:
            for page in book.sources.get(block.src, []):
                if block.kind not in ("section", "art", "map"):
                    occupied[page].add(block.kind)
                if block.kind == "table" and any(
                    not c.strip() for row in block.body[1:] for c in row
                ):
                    writing.add(page)
    short = {r["page"] for r in report["sparse_pages"]}
    rows = []
    for p in book.pages:
        n = p.number
        kind, reason = labels.get(p.section, ("text", "default"))
        owner = sections.get(p.section)
        title = owner.text if owner else ""
        content = occupied[n]
        has_art = n in images
        if p.kind == "blank" and not (content or has_art):
            kind, reason = "blank", "pagination"
        elif (
            kind == "text"
            and reason == "default"
            and n in writing
            and not content - {"table", "h2", "h3"}
        ):
            kind, reason = "worksheet", "empty cells"
        if n not in short and kind == "text":
            continue
        status, action = "review", "Review the break or supply the missing content."
        if kind == "map":
            if has_art or p.kind == "map":
                status, action = "artwork", "Check labels, scale and trim on the placed map."
            else:
                status, action = "missing_art", "Locate the map or confirm the page is a caption."
        elif kind in ("divider", "blank"):
            if content or has_art:
                status, action = (
                    "conflict",
                    "Content appears on a reserved page. Check its purpose.",
                )
            else:
                status, action = "reserved", "Keep the intentional space."
        elif kind == "worksheet":
            if reason == "declared":
                status, action = (
                    "reserved",
                    "Preserve writing space and check usability at print size.",
                )
            else:
                status, action = "confirm", "Confirm space for writing before rebalancing."
        elif has_art:
            status, action = "artwork", "Check the image frame and caption."
        rows.append(
            dict(
                page=n,
                section=p.section,
                title=title,
                purpose=kind,
                evidence=reason,
                status=status,
                sparse=n in short,
                action=action,
            )
        )
    return dict(pages=rows, counts=dict(Counter(x["status"] for x in rows)))


def blanks(report):
    """Pages the layout left empty on purpose, such as one that lets a chapter open on a
    right-hand page."""
    return {
        r["page"]
        for r in report.get("page_intent", {}).get("pages", [])
        if r["purpose"] == "blank" and r["status"] == "reserved"
    }


def triage(report, rows, editorial):
    """Raw findings stay visible. Only verified intentional space leaves the queue."""
    intent = {r["page"]: r for r in report.get("page_intent", {}).get("pages", [])}
    queue = []
    reserved = []
    for item in [dict(n, page=row["page"]) for row in rows for n in row["notes"]] + editorial[
        "findings"
    ]:
        mark = intent.get(item["page"])
        if mark and item["code"] in ("short_page", "sparse_page", "empty_heading"):
            item = dict(item, purpose=mark["purpose"], action=mark["action"], status=mark["status"])
            if mark["status"] == "reserved" and (
                item["code"] != "empty_heading" or mark["purpose"] == "divider"
            ):
                reserved.append(item)
                continue
        queue.append(item)
    return dict(review=queue, reserved=reserved)


def protected_sections(source):
    return {
        b.key
        for _, b in source.headings
        if purpose(b)[0] != "text" and purpose(b)[1] in {"declared", "layout"}
    }
