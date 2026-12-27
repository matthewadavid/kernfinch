"""Local evidence for a specific edition, printer and digital reading copy."""

import json
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import pypdfium2 as pdfium
from pydantic import Field
from pypdf import PdfReader

from ..model import Model, digest, require
from ..output import LOCK
from . import pressprofile, signoff
from .identity import Hash
from .inspection import render
from .intent import blanks
from .publishing import entries, read, verify_catalog, verify_folder
from .qualification import coverage, native_distribution, native_proof


def empty(doc, n):
    """Whether a reader sees nothing on page n: no text, and one flat paper colour."""
    with closing(doc[n - 1].get_textpage()) as text:
        if text.count_chars():
            return False
    return all(low == high for low, high in render(doc, n).getextrema())


def accessibility(path, reserved=()):
    """Inspect PDF structure directly. The existence of a tag root is insufficient.

    reserved lists the pages the report calls intentional blanks. Each is accepted without
    tags only if it is empty in the PDF.
    """
    pdf = PdfReader(path)
    root = pdf.root_object
    info = root.get("/MarkInfo", {})
    if hasattr(info, "get_object"):
        info = info.get_object()
    tree = root["/StructTreeRoot"] if "/StructTreeRoot" in root else {}
    roles = tree["/RoleMap"] if "/RoleMap" in tree else {}
    counts = Counter()
    findings = []
    order = []
    previous = 0
    tagged = bool(tree and getattr(info.get("/Marked"), "value", info.get("/Marked")))
    language = str(root.get("/Lang", "")).strip()
    title = str((pdf.metadata or {}).get("/Title", "")).strip()
    if not tagged:
        findings.append("Missing marked structure")
    elif "/ParentTree" not in tree:
        findings.append("Missing marked content parent tree")
    if not language:
        findings.append("Missing document language")
    if not title:
        findings.append("Missing title")
    indices = {p.indirect_reference.idnum: i for i, p in enumerate(pdf.pages, 1)}
    last_mark = {}
    halves = set()
    backwards = set()
    links = []
    headings = []
    figures = []
    visited = set()
    pending = [(tree.get("/K"), None, None)]
    headers = {}
    nodes = 0
    while pending:
        ref, page, table = pending.pop()
        nodes += 1
        require(nodes <= 500000, "structure", "Structure tree exceeds inspection limit")
        if ref is None:
            continue
        if hasattr(ref, "idnum"):
            require(ref.idnum not in visited, "structure", "Repeated structure object")
            visited.add(ref.idnum)
        obj = ref.get_object() if hasattr(ref, "get_object") else ref
        if isinstance(obj, list):
            pending.extend((v, page, table) for v in reversed(obj))
            continue
        across = False
        if isinstance(obj, dict):
            if "/Pg" in obj:
                before = page
                page = indices.get(getattr(obj.raw_get("/Pg"), "idnum", None))
            raw = str(obj.get("/S", ""))
            tag = str(roles.get(raw, raw)).lstrip("/")
            if tag:
                counts[tag] += 1
                if tag == "Figure":
                    label = str(obj.get("/Alt", "")).strip()
                    if not label:
                        counts["missing_alt"] += 1
                    figures.append(dict(page=page, label=label))
                if tag == "Link":
                    label = str(obj.get("/Alt", "")).strip()
                    links.append(dict(page=page, label=label))
                if tag == "Table":
                    table = counts[tag]
                    headers[table] = 0
                if tag == "TH" and table:
                    headers[table] += 1
                if tag in {"H1", "H2", "H3", "H4", "H5", "H6"}:
                    level = int(tag[1])
                    if level > previous + 1:
                        counts["heading_jumps"] += 1
                        headings.append(dict(page=page, before=previous, level=level))
                    previous = level
            if "/K" in obj:
                pending.append((obj.get("/K"), page, table))
            if "/MCID" not in obj:
                continue
            # A picture across two pages has its other half on the next one.
            across = "/Pg" in obj and before not in (None, page)
        elif not isinstance(obj, int):
            continue
        mark = obj.get("/MCID") if isinstance(obj, dict) else obj
        if page and isinstance(mark, int) and table is None:
            if mark <= last_mark.get(page, -1):
                backwards.add(page)
            last_mark[page] = mark
        if page is None:
            counts["unassigned"] += 1
        elif across:
            halves.add(page)
        elif not order or order[-1] != page:
            order.append(page)
    if not any(counts[t] for t in ("H", "H1", "H2", "H3", "H4", "H5", "H6")):
        findings.append("No structural headings")
    for key, label in (
        ("missing_alt", "Figures without alternative text"),
        ("heading_jumps", "Skipped heading levels"),
        ("unassigned", "Content without a page"),
    ):
        if counts[key]:
            findings.append(f"{label} ({counts[key]})")
    import re

    labels = Counter(f["label"].casefold() for f in figures if f["label"])
    figure_review = []
    for item in figures:
        label = item["label"].casefold()
        issue = None
        if not label:
            issue = "missing"
        elif re.fullmatch(
            r"(?:figure|illustration|map|photo|image|art|picture|diagram)(?:\s+\d+)?|.*\.(?:png|jpe?g|webp|tiff?)",
            label,
        ):
            issue = "placeholder"
        elif re.match(r"^(?:(?:player|battle) )?map of ", label) and len(label.split()) < 12:
            issue = "check spatial detail"
        elif labels[label] > 1:
            issue = "repeated description"
        if issue:
            figure_review.append({**item, "reason": issue})
    if any(i["reason"] != "missing" for i in figure_review):
        findings.append("Review figure descriptions in context")
    weak = [
        r
        for r in links
        if not r["label"]
        or re.fullmatch(
            r"(?:page|p\.?|go to page)?\s*\d+|click here|here|more|link|read more",
            re.sub(r"\s*\(Page \d+\)$", "", r["label"], flags=re.I),
            re.I,
        )
    ]
    broken = []
    annotations = 0
    for n, p in enumerate(pdf.pages, 1):
        for ref in p.get("/Annots") or []:
            obj = ref.get_object()
            if obj.get("/Subtype") != "/Link":
                continue
            annotations += 1
            action = obj.get("/A")
            action = action.get_object() if action else {}
            dest = obj.get("/Dest", action.get("/D"))
            if isinstance(dest, list) and (
                not dest or getattr(dest[0], "idnum", None) not in indices
            ):
                broken.append(n)
            elif not dest and not action.get("/URI"):
                broken.append(n)
    if broken:
        findings.append(f"Links with unresolved destinations ({len(broken)})")
    if weak:
        findings.append(f"Review link wording ({len(weak)})")
    if tagged and annotations != len(links):
        findings.append("Link annotation and tag counts differ")
    if backwards:
        findings.append("Review within-page marked content sequence")
    no_headers = [i for i, v in headers.items() if not v]
    if no_headers:
        findings.append("Tables without tagged headers")
    reverse = [n for a, n in zip(order, order[1:]) if n < a]
    if reverse:
        findings.append("Tag order moves backwards between pages")
    missing = sorted(set(indices.values()) - set(order) - halves)
    confirmed = []
    if set(missing) & set(reserved):
        with pdfium.PdfDocument(path) as doc:
            confirmed = [n for n in missing if n in reserved and empty(doc, n)]
        missing = [n for n in missing if n not in confirmed]
    if missing:
        findings.append("Review pages without tagged content, including possible blanks")
    return dict(
        sha256=digest(Path(path).read_bytes()),
        pages=len(indices),
        marked=tagged,
        language=language,
        title=title,
        counts=dict(counts),
        tables_without_headers=no_headers,
        order_review=sorted(backwards),
        heading_review=headings,
        figure_review=figure_review,
        link_review=dict(annotations=annotations, weak=weak, unresolved=broken),
        reversed_pages=reverse,
        uncovered=missing,
        # Only when there are some: approvals are tied to a digest of this record.
        **(dict(blank_pages=confirmed) if confirmed else {}),
        findings=findings,
        scope="Structural screening. Check meaningful alt text, contrast and reading order with assistive technology.",
    )


class FinalDecision(Model):
    evidence: Hash
    previous: Hash | None
    action: Literal["approve", "return"]
    reviewer: str = Field(pattern=r"\S", max_length=120)
    reason: str = Field(pattern=r"\S", max_length=1400)
    assistive_review: bool


def ledger(log, evidence, holds, decision=None, record=False):
    require(log.resolve() == log.absolute(), "path", "Choose a local approval history")
    head = latest = None
    events = sorted(log.glob("*.json"))

    def validate(action):
        require(action.previous == head, "stale", "Refresh the approval history")
        if action.action == "approve":
            require(
                action.assistive_review and not holds,
                "hold",
                "Resolve the checks and inspect reading order before approval",
            )

    for i, path in enumerate(events, 1):
        require(
            path.name == f"{i:06d}.json" and not path.is_symlink(),
            "history",
            "Approval sequence changed",
        )
        row = read(path)
        require(row["sha256"] == digest(row["entry"]), "history", "Approval record changed")
        item = FinalDecision.model_validate(row["entry"]["decision"])
        require(item.previous == head, "history", "Broken approval sequence")
        if item.evidence == evidence:
            validate(item)
            latest = item.action
        else:
            latest = None
        head = row["sha256"]
    require(not record or decision, "decision", "Supply a final decision")
    if decision:
        require(decision.evidence == evidence, "stale", "Review the new edition evidence")
        validate(decision)
        if record:
            log.mkdir(exist_ok=True, parents=True)
            entry = dict(
                decision=decision.model_dump(), when=datetime.now(timezone.utc).isoformat()
            )
            head = digest(entry)
            with (log / f"{len(events) + 1:06d}.json").open("x", encoding="utf-8") as stream:
                json.dump(dict(entry=entry, sha256=head), stream, indent=2)
            latest = decision.action
    return dict(
        previous=head, decision=latest, recorded=record, approved=latest == "approve" and not holds
    )


def readiness(library, book, printer, job=None, decision=None, record=False):
    """No external effect. Recheck the edition, supplier evidence and inspection each time."""
    with LOCK:
        library = Path(library).resolve()
        verify_catalog(library)
        catalog = read(library / "catalog.json")
        require(
            book in catalog and printer in ("bookvault", "kdp", "ingram"),
            "book",
            "Choose a current printer and book",
        )
        folder = entries(library, book)[-1]
        revision = verify_folder(folder)
        data = coverage(catalog[book]["root"], folder)
        review = signoff.review(folder, read(folder / "book.json"), revision)
        report = read(folder / "report.json")
        holds = []
        pdf = native_proof(folder)
        if not pdf:
            pdf = folder / "interior.pdf"
            if (folder / "adobe.pdf").exists():
                holds.append("Remove adobe.pdf, which was not saved with this revision")
        screen = accessibility(pdf, blanks(report))
        if not screen["marked"]:
            holds.append("Tagged reading copy pending")
        holds.extend(screen["findings"])
        if screen["pages"] != data["pages"]:
            holds.append("Reading copy page count changed")
        distribution = native_distribution(folder)
        if distribution and (
            distribution["review_pages"] or not distribution["same_character_counts"]
        ):
            holds.append("Reconcile text with the approved layout")
        if review["open"]:
            holds.append("Resolve open editorial and artwork decisions")
        if data["intake"]["status"] != "Verified":
            holds.append("Verify manuscript intake")
        if report["issues"]:
            holds.append("Resolve layout errors")
        physical = None
        supplier = None
        if job:
            supplier = read(Path(job) / "job.json")
            require(
                (supplier["book"], supplier["revision"], supplier["printer"])
                == (book, revision, printer),
                "stale",
                "Choose the matching supplier job",
            )
            if supplier.get("inspection"):
                physical = pressprofile.check(library, Path(job))
                holds.extend(physical.get("holds", []))
            else:
                holds.append("Supplier job incomplete")
                holds.extend(supplier["holds"])
        else:
            holds.append("Supplier confirmation pending")
        if not physical or physical["physical"] != "Sample checks passed":
            holds.append("Bound copy measurements pending or failed")
        evidence = dict(
            book=book,
            revision=revision,
            printer=printer,
            editorial=review,
            reading=screen,
            distribution=distribution,
            supplier=supplier,
            inspection=physical,
            holds=holds,
        )
        fingerprint = digest(evidence)
        state = ledger(
            folder.parent / "approvals" / folder.name / printer,
            fingerprint,
            holds,
            FinalDecision.model_validate(read(decision)) if decision else None,
            record,
        )
        return dict(
            **evidence,
            **state,
            evidence=fingerprint,
            form=FinalDecision.model_json_schema(),
            status="Held" if holds else "Approved" if state["approved"] else "Awaiting publisher",
            scope="Local review only. No order, upload or printer acceptance.",
        )
