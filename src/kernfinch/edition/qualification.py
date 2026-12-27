"""Check the entire current manuscript and build offline, revision-specific proof packets."""

import json
import re
import shutil
import unicodedata
from collections import Counter
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import pypdfium2 as pdfium

from ..comparison import read_text
from ..model import digest, require
from ..output import LOCK
from .brandbook import write
from .intake import verify_intake
from .publishing import entries, read, sample_status, verified, verify_catalog
from .signoff import review as review_items
from .source import Source
from .visualcheck import rule_clearance


def native_proof(folder):
    """The InDesign PDF saved with this revision, or None. One put in the folder later is
    not in its checksums, so nothing ties it to the book."""
    return folder / "adobe.pdf" if "adobe.pdf" in read(folder / "checksums.json") else None


def native_distribution(folder):
    """Flag page turns after native recomposition independently of link and fit tests."""
    if not native_proof(folder):
        return None

    def inventory(path):
        with pdfium.PdfDocument(path) as doc:
            texts = read_text(path, doc)
        return [
            Counter(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())
            for text in texts
        ]

    def sequence(path):
        with pdfium.PdfDocument(path) as doc:
            texts = read_text(path, doc, layout=True)
        return [
            "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())
            for text in texts
        ]

    from .ordercheck import evidence

    order = None
    if shutil.which("pdftotext"):
        left, right = (sequence(folder / name) for name in ("interior.pdf", "adobe.pdf"))
        order = [i for i, (a, b) in enumerate(zip_longest(left, right), 1) if a != b]
    interior, adobe = (inventory(folder / name) for name in ("interior.pdf", "adobe.pdf"))
    changed = [i for i, (a, b) in enumerate(zip_longest(interior, adobe), 1) if a != b]

    def total(pages):
        result = Counter()
        for page in pages:
            result.update(page)
        return result

    return dict(
        rule_clearance=rule_clearance(folder / "adobe.pdf"),
        kernfinch_pages=len(interior),
        adobe_pages=len(adobe),
        same_character_counts=total(interior) == total(adobe),
        review_pages=changed,
        layout_order_review=order,
        regional_order=evidence(folder, order),
        order_method="Poppler layout sequence of normalized letters and digits. Column interleaving can flag correct pages. Null when Poppler is unavailable.",
        scope="Extracted letters and digits per page, including running text. Inspect page turns. Counts cannot verify wording, reading order or visual fidelity.",
    )


def coverage(project, folder):
    """Check all current source IDs, table rows, destinations and referenced input bytes."""
    project = Path(project).resolve()
    s = Source(project)
    r = verified(folder)
    for name, sha in r["inputs"].items():
        require(
            digest(s.path(name).read_bytes()) == sha,
            "stale",
            "Rebuild after changing a manuscript or illustration",
            file=name,
        )
    sources = {b.src for _, _, seq in s.chapters for b in seq}
    pages = r["page_count"]
    missing = sorted(key for key in sources if not r["sources"].get(key))
    tables = {key: len(row["placements"]) for key, row in r["tables"].items()}
    require(
        not missing
        and all(1 <= n <= pages for pp in r["sources"].values() for n in pp)
        and tables == s.table_rows
        and not (s.ids - set(r["anchor_pages"]))
        and r["verification"]["pages"] == pages
        and len(r["sources"]) == r["blocks"],
        "coverage",
        "Page, block, table or destination coverage changed",
        missing=missing[:10],
    )
    intake = verify_intake(project)
    recorded = read(folder / "book.json")["review"].get("intake", {})
    require(
        not recorded.get("record_sha256")
        or recorded["record_sha256"] == intake.get("record_sha256"),
        "stale",
        "Restore the intake record for this proof",
    )
    require(intake["status"] != "Changed", "stale", "Reconcile modified originals and intake files")
    return dict(
        intake=intake,
        blocks=len(sources),
        tables=len(tables),
        table_rows=sum(tables.values()),
        destinations=len(r["anchor_pages"]),
        pages=pages,
        art_blocks=len(s.art),
    )


def interior_holds(report, source):
    """What stops the pages of a book from going to print, whatever its binding."""
    reasons = []
    if report["issues"]:
        reasons.append("Unresolved preflight errors")
    if source["intake"]["status"] != "Verified":
        reasons.append("No verified intake record")
    if (source["intake"].get("coverage") or {}).get("ordered_match") is False:
        reasons.append("Review differences in the original Word story")
    return reasons


def assess_pair(key, row, status, report, source):
    reasons = []
    if status["files"] != "Geometry verified":
        reasons.append(status["files"])
    if key == "kdp" and not 24 <= report["page_count"] <= 828:
        reasons.append("Outside the configured premium color page range")
    reasons += interior_holds(report, source)
    if status["physical"] == "Rework":
        reasons.append("A bound sample failed inspection")
    return dict(
        proof_id=row.get("proof_id"),
        files=status["files"],
        physical=status["physical"],
        hold=reasons,
        warnings=row["issues"],
        inspect_pages=row.get("inspect_pages", []),
        estimated_spine=row["geometry"]["estimated"],
        spine_mm=row["geometry"]["spine"],
        stock_check="Confirm the printer template, binding, stock and spine before ordering.",
    )


def package(path, folder, key, pair, name, revision, book, approvals):
    from .bound import Review, form

    relative = Path("production/printers") / key
    checks = read(folder / "checksums.json")
    require(not pair["hold"], "printer", "Resolve holds before building the sample packet")
    with ZipFile(path, "x", ZIP_DEFLATED) as packet:
        for file in ["interior.pdf", "wrap.pdf", "ticket.pdf"]:
            data = (folder / relative / file).read_bytes()
            require(
                digest(data) == checks.get((relative / file).as_posix()),
                "stale",
                "Print file changed during packaging",
            )
            packet.writestr(("Inspection/" if file == "ticket.pdf" else "Proof/") + file, data)
        row = read(folder / "production/production.json")["printers"][key]
        template = form(book, revision, key, pair["proof_id"])
        for filename, data in {
            "review": template,
            "review.schema": Review.model_json_schema(),
            "specs": dict(
                **template,
                binding="paperback",
                estimated_spine=pair["estimated_spine"],
                pages=row["pages"],
                trim_mm=row["trim_mm"],
                spine_mm=pair["spine_mm"],
                bleed_mm=row["bleed_mm"],
                interior_sha256=row["interior_sha256"],
                wrap_sha256=row["wrap_sha256"],
                warnings=pair["warnings"],
                inspect_pages=pair["inspect_pages"],
            ),
            "approvals": approvals,
            "editorial": read(folder / "book.json")["review"].get(
                "completion", {"scope": "Run manuscript-check for this edition."}
            ),
        }.items():
            packet.writestr(
                "Inspection/" + filename + ".json",
                json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            )
        lines = [
            name,
            "Local sample review only",
            key,
            revision,
            pair["proof_id"],
            "Keep the inspection ticket out of the book. Match its ID to this exact pair.",
            "Check a physical bound sample for trim, spine, gutter, registration, color and sequence.",
            "Use the printer's current tolerances and record each sample in the production library.",
            pair["stock_check"],
            "The paperback dimensions in specs.json are local targets. Check editorial.json before production.",
            "Complete a copy of review.json using review.schema.json with the supplier specification first.",
            "Run kernfinch bound-check LIBRARY review.json. Resolve holds and obtain a real sample separately.",
            "Add its measurements and observations, then use --record to save the inspection locally.",
            *pair["warnings"],
        ]
        packet.writestr("Inspection/README.txt", "\n".join(lines) + "\n")
    with ZipFile(path) as packet:
        require(packet.testzip() is None, "printer", "Check the sample packet")
    return dict(path=path.name, sha256=digest(path.read_bytes()))


def qualify(library, out=None):
    """A device sheet cannot satisfy the bound-sample requirement."""
    library = Path(library).resolve()
    if out is not None:
        out = Path(out)
        require(
            not out.exists() and not out.is_symlink() and not out.resolve().is_relative_to(library),
            "path",
            "Use a new packet folder outside the library",
        )
        out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent if out else None) as tmp:
        catalog = read(library / "catalog.json")
        require(
            all(re.fullmatch(r"[a-z][a-z0-9-]{0,38}", k) for k in catalog),
            "catalog",
            "Invalid book ID",
        )
        original = verify_catalog(library)
        result = dict(
            books={},
            total_pages=0,
            profiles=0,
            on_hold=0,
            bound_passes=0,
            scope="Local checks only. Review every warning and inspect a bound copy of each intended edition.",
        )
        stage = Path(tmp) / "samples"
        stage.mkdir()
        for name, config in catalog.items():
            folder = entries(library, name)[-1]
            state = sample_status(folder)
            project = Path(config["root"])
            source = coverage(project, folder)
            report = verified(folder)
            from .visualcheck import inspect as visual_check

            rendered = visual_check(folder)
            if out:
                write(stage / f"{name}-rendered.json", rendered)
            approvals = review_items(folder, read(folder / "book.json"), state["revision"])
            pairs = {}
            for key, row in state["printers"].items():
                require(row["pages"] == source["pages"], "stale", "Profile page count changed")
                pair = assess_pair(key, row, state["validation"][key], report, source)
                pairs[key] = pair
                result["profiles"] += 1
                result["on_hold"] += bool(pair["hold"])
                result["bound_passes"] += pair["physical"] == "Sample checks passed"
                if out and not pair["hold"]:
                    path = stage / f"{name}-{folder.name}-{key}.zip"
                    pair["packet"] = package(
                        path, folder, key, pair, report["title"], state["revision"], name, approvals
                    )
            result["total_pages"] += source["pages"]
            result["books"][name] = dict(
                title=report["title"],
                revision=folder.name,
                checksum=state["revision"],
                source=source,
                approvals=approvals,
                completion=read(folder / "book.json")["review"].get("completion"),
                native=native_distribution(folder),
                profiles=pairs,
                rendered={k: rendered[k] for k in ("pdf_sha256", "counts", "findings")},
                visual=report["critique"]["counts"],
                editorial=report["critique"].get("editorial"),
                low_resolution=report["below_300_ppi"],
                typography=report["typography"]["flagged_lines"],
            )
        require(
            original == verify_catalog(library), "stale", "Library changed while checking proofs"
        )
        if out:
            write(stage / "qualification.json", result)
            stage.rename(out)
        return result
