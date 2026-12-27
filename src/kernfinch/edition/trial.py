"""Pin a cohort before composition. Never drop a manuscript that fails to build."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, process_time

import pypdfium2 as pdf
from pypdf.errors import PyPdfError
from pypdfium2 import PdfiumError

from .. import __version__
from ..model import LayoutError, digest, require
from ..output import LOCK
from .brandbook import write
from .brands import catalog, load
from .builder import draft
from .inspection import render
from .printpdf import produce
from .publishing import Catalog, Plan, read, verified
from .remedy import repair_plan


def inputs(root):
    require(
        root.is_dir() and (root / "manuscript/book.json").is_file(),
        "project",
        "Choose a book project",
    )
    result = {}
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if rel.parts[0] == "builds" or any(n.startswith(".") for n in rel.parts):
            continue
        require(
            not f.is_symlink() and f.resolve().is_relative_to(root),
            "path",
            "Use local project files",
            file=str(rel),
        )
        if f.is_file():
            result[rel.as_posix()] = digest(f.read_bytes())
    return result


def resolve(config, refocus):
    base = config.resolve().parent
    books = Catalog.model_validate(read(config)).books
    rows = {}
    jobs = []
    for b in books:
        require(
            b.id not in rows and bool(b.design) != bool(b.brand) and not (b.design and b.template),
            "trial",
            "Each book needs a unique ID and either a recipe or a brand",
        )
        root = (base / b.project).resolve()
        if b.design:
            recipe = Plan.model_validate(read(base / b.design))
            instruction = dict(design=recipe.revision())
        else:
            require(
                b.engine == "rules",
                "trial",
                "Save the Apple design as a fixed recipe before benchmarking",
            )
            recipe = load(b.brand if b.brand in catalog() else str(base / b.brand))
            instruction = dict(
                brand=digest(recipe.model_dump()), brief=b.brief, template=b.template
            )
        rows[b.id] = dict(scope=b.scope, inputs=inputs(root), instruction=instruction)
        jobs.append((b, root, recipe))
    return dict(format=1, refocus=refocus, books=rows), jobs


def seal(config, out, refocus=False):
    plan, jobs = resolve(config, refocus)
    require(
        not out.exists()
        and not out.is_symlink()
        and not any(out.resolve().is_relative_to(root) for _, root, _ in jobs),
        "path",
        "Use a new lock file outside the project folders",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    write(out, dict(protocol=plan, checksum=digest(plan)))
    return dict(checksum=digest(plan), books=list(plan["books"]), path=str(out))


def stage(root, recipe, dest, refocus, row):
    row["recipe"] = recipe.revision()
    write(dest / "original.json", recipe.patch())
    row["stage"] = "initial"
    produce(root, dest / "initial", design=recipe.patch())
    first = verified(dest / "initial")
    row["initial"] = first["critique"]["counts"]
    row["stage"] = "repair"
    wall, cpu = monotonic(), process_time()
    proposal = repair_plan(root, recipe, refocus=refocus)
    row["search"] = dict(
        elapsed_seconds=round(monotonic() - wall, 4),
        process_seconds=round(process_time() - cpu, 4),
        trials=len(proposal["trials"]),
        skipped=proposal.get("repeated_trials_skipped", 0),
        light_turns=proposal.get("light_turns"),
    )
    write(dest / "proposal.json", proposal)
    if proposal["applied"]:
        produce(root, dest / "repaired", design=proposal["design"])
    row["folder"] = "repaired" if proposal["applied"] else "initial"
    result = verified(dest / row["folder"])
    require(first["inputs"] == result["inputs"], "stale", "Input changed during trial")
    row.update(
        stage="complete",
        pages=result["page_count"],
        after=result["critique"]["counts"],
        issues=len(result["issues"]),
        low=len(result["below_300_ppi"]),
        flags=result["typography"]["flagged_lines"],
        anchors=len(result["anchor_pages"]),
        inputs=digest(result["inputs"]),
        pdf=result["pdf_sha256"],
    )


def run(config, lock, out):
    frozen = read(lock)
    data = frozen["protocol"]
    sha = digest(data)
    require(sha == frozen["checksum"], "trial", "Modified trial lock")
    plan, jobs = resolve(config, data["refocus"])
    require(plan == data, "stale", "Inputs or design instructions changed after locking")
    require(
        not out.exists()
        and not out.is_symlink()
        and not any(out.resolve().is_relative_to(root) for _, root, _ in jobs),
        "exists",
        "Use a new output folder outside the projects",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "trial"
        folder.mkdir()
        result = dict(protocol=sha, version=__version__, books={})
        for b, root, recipe in jobs:
            dest = folder / b.id
            dest.mkdir()
            row = dict(stage="draft")
            result["books"][b.id] = row
            try:
                initial = recipe if b.design else draft(root, b.brief, recipe, b.template, b.engine)
                stage(root, initial, dest, data["refocus"], row)
            except (ValueError, OSError, PyPdfError, PdfiumError) as err:
                row["error"] = (
                    err.detail if isinstance(err, LayoutError) else dict(message=str(err)[:500])
                )
        require(
            resolve(config, data["refocus"])[0] == plan and read(lock) == frozen,
            "stale",
            "Trial inputs changed during composition",
        )
        result["finished"] = sum(v["stage"] == "complete" for v in result["books"].values())
        result["files"] = inputs_for_run(folder)
        write(folder / "trial.json", dict(result=result, checksum=digest(result)))
        folder.rename(out)
        return {k: v for k, v in result.items() if k != "files"}


def inputs_for_run(folder):
    files = {}
    for f in folder.rglob("*"):
        require(not f.is_symlink(), "trial", "Unexpected linked result")
        if f.is_file() and f != folder / "trial.json" and not f.name.startswith("."):
            files[f.relative_to(folder).as_posix()] = digest(f.read_bytes())
    return files


def checked(folder):
    data = read(folder / "trial.json")
    result = data["result"]
    require(
        data["checksum"] == digest(result) and inputs_for_run(folder) == result["files"],
        "trial",
        "Trial result was modified",
    )
    return result


def differences(left, right):
    changes = []
    with (
        LOCK,
        pdf.PdfDocument(left / "interior.pdf") as original,
        pdf.PdfDocument(right / "interior.pdf") as current,
    ):
        for n in range(max(len(original), len(current))):
            if (
                n >= min(len(original), len(current))
                or original.get_page_size(n) != current.get_page_size(n)
                or render(original, n + 1).tobytes() != render(current, n + 1).tobytes()
            ):
                changes.append(n + 1)
    return changes


def compare(before, after):
    a, b = checked(before), checked(after)
    require(
        a["protocol"] == b["protocol"] and a["books"].keys() == b["books"].keys(),
        "trial",
        "Compare the same locked cohort",
    )
    rows = {}
    for k, x in a["books"].items():
        y = b["books"][k]
        row = dict(before=x, after=y)
        rows[k] = row
        if x["stage"] != "complete" or y["stage"] != "complete":
            row["comparable"] = False
            continue
        require(
            Path(k).name == k
            and k not in ("", ".", "..")
            and all(j["folder"] in ("initial", "repaired") for j in (x, y)),
            "path",
            "Invalid trial result path",
        )
        left = before / k / x["folder"]
        right = after / k / y["folder"]
        old, new = verified(left), verified(right)
        row["comparable"] = old["inputs"] == new["inputs"] and old["brand"] == new["brand"]
        row["same_starting_recipe"] = x["recipe"] == y["recipe"]
        row["moved"] = [
            n
            for n in old["anchor_pages"].keys() | new["anchor_pages"].keys()
            if old["anchor_pages"].get(n) != new["anchor_pages"].get(n)
        ]
        row["moved"].sort()
        row["initial_changed_pages"] = differences(before / k / "initial", after / k / "initial")
        row["changed_pages"] = differences(left, right)
    return dict(
        protocol=a["protocol"], versions=[a["version"], b["version"]], render_dpi=72, books=rows
    )
