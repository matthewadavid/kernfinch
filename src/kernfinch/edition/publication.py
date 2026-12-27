"""Compose, compare and package template proofs without editing the source project."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from ..handoff import export_edition, package, verify
from ..idml import export
from ..model import digest, require, strict_load
from ..output import LOCK, proof, raster
from .brandbook import compare, write
from .brands import audit
from .printpdf import compose_edition, produce
from .sheets import build
from .templates import Plan, library, plan


def review(recipe, root, baseline=None):
    from .revisions import snapshot

    source = {"brand": recipe.brand.model_dump(), "mode": recipe.mode} if recipe.brand else {}
    original, prior = compose_edition(root, source)
    e, r = compose_edition(root, recipe.patch())
    require(prior["inputs"] == r["inputs"], "stale", "Source changed during template review")
    report = impact(recipe, prior, r)
    old = snapshot(original, prior)["pages"]
    new = snapshot(e, r)["pages"]
    report["changed"] = [
        n + 1 for n in range(max(len(old), len(new))) if old[n : n + 1] != new[n : n + 1]
    ]
    if baseline is not None:
        report["comparison"] = compare(baseline, r)
    return e, r, report


def impact(recipe, prior, r):
    details = compare(prior, r)
    missing = sorted(set(prior["sources"]) - set(r["sources"]))
    lost = sorted(set(prior["anchor_pages"]) - set(r["anchor_pages"]))
    brand = audit(r, recipe.brand, recipe.mode) if recipe.brand else None
    return dict(
        **details,
        ok=not (missing or lost or r["issues"]) and (not brand or brand["ok"]),
        missing_sources=missing,
        lost_targets=lost,
        template=r["template"],
        brand=brand,
        base_revision=prior["revision"],
    )


def attachments(recipe, supplements):
    """Resolve detachable sheets before rendering the book. Use the same brand snapshot."""
    if supplements is None:
        return {}
    require(
        recipe.template.parts and recipe.brand is not None,
        "template",
        "Choose an interior and an imprint for a publication set",
    )
    require(
        isinstance(supplements, dict) and 1 <= len(supplements) <= 32,
        "template",
        "Supply 1 to 32 named sheets",
    )
    resolved = {}
    for name, item in supplements.items():
        require(
            isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", name),
            "name",
            "Use a lowercase sheet name with letters, digits and dashes",
        )
        require(
            isinstance(item, dict)
            and set(item) - {"builder"} == {"template", "sheet"}
            and isinstance(item["template"], str)
            and isinstance(item["sheet"], dict),
            "template",
            "Supply a template ID and sheet data",
            name=name,
        )
        child = plan(item["template"], recipe.brand, mode=recipe.mode)
        require(
            child.template.parts is None,
            "template",
            "A supplement requires a sheet template",
            name=name,
        )
        if "builder" in item:
            child = Plan.model_validate({**child.model_dump(), "builder": item["builder"]})
        resolved[name] = (child, item["sheet"])
    return resolved


def publish(
    recipe,
    root,
    out,
    sheet=None,
    baseline=None,
    idml=False,
    native=False,
    supplements=None,
    preserve_pages=False,
):
    require(
        not preserve_pages or (sheet is None and (idml or native)),
        "idml",
        "Page preservation requires a book handoff",
    )
    extra = attachments(recipe, supplements)
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new proof folder")
    require(
        (sheet is None) == bool(recipe.template.parts),
        "template",
        "Supply sheet data only for a single-sheet layout",
    )
    require(not sheet or baseline is None, "template", "The comparison needs a book project")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        dest = Path(tmp) / "proof"
        dest.mkdir()
        patch = recipe.patch()
        write(dest / "design.json", patch)
        handoff = dest / "InDesign"
        if sheet is None:
            _, r, report = review(recipe, root, baseline)
            require(report["ok"], "preflight", "Resolve template preflight findings", review=report)
            result = produce(root, dest / "edition", design=patch)
            require(result["revision"] == r["revision"], "stale", "Book changed during proof")
            if idml or native:
                export_edition(root, handoff, patch, native=native, preserve_pages=preserve_pages)
                require(
                    compose_edition(root, patch)[1]["revision"] == r["revision"],
                    "stale",
                    "Book changed during handoff",
                )
        else:
            layout, report = build(recipe, sheet, root)
            pdf, checks = proof(layout)
            (dest / "sheet.pdf").write_bytes(pdf)
            write(dest / "sheet.json", sheet)
            write(dest / "document.json", layout.doc.model_dump())
            report.update(ok=True, pages=1, checks=checks)
            (dest / "sheet.png").write_bytes(raster(pdf, 1, 1 if report["pixel_size"] else 1.5))
            if idml or native:
                data, manifest = export(layout.doc, root)
                if native:
                    manifest["navigation"] = {"links": [], "bookmarks": []}
                package(data, manifest, handoff)
        if idml or native:
            report["handoff"] = verify(handoff)
        if native:
            from ..native import check_folder

            result = check_folder(handoff, dest / "adobe.pdf")
            require(result["ok"], "native", "InDesign proof needs attention", native=result)
            result["pdf"] = "adobe.pdf"
            report["native"] = result
        if extra:
            write(dest / "supplements.json", supplements)
            report["supplements"] = {}
            for name, (child, values) in extra.items():
                sub = publish(
                    child, root, dest / "supplements" / name, sheet=values, idml=idml, native=native
                )
                report["supplements"][name] = sub["report"]
            require(
                compose_edition(root, patch)[1]["revision"] == r["revision"],
                "stale",
                "Book changed while composing supplements",
            )
        write(dest / "impact.json", report)
        write(
            dest / "manifest.json",
            dict(
                recipe=recipe.revision(),
                files={
                    p.relative_to(dest).as_posix(): digest(p.read_bytes())
                    for p in sorted(dest.rglob("*"))
                    if p.is_file()
                },
            ),
        )
        require(
            not out.exists() and not out.is_symlink(), "exists", "Destination appeared during proof"
        )
        dest.rename(out)
    return dict(ok=True, path=str(out), report=report)


def check(path):
    root = Path(path).resolve()
    manifest = strict_load((root / "manifest.json").read_bytes())
    files = manifest["files"]
    require(
        isinstance(files, dict) and {"design.json", "impact.json"} <= files.keys(),
        "proof",
        "Incomplete manifest",
    )
    for name, sha in files.items():
        f = root / name
        require(
            f.resolve().is_relative_to(root)
            and not f.is_symlink()
            and f.is_file()
            and digest(f.read_bytes()) == sha,
            "proof",
            "Missing or modified proof file",
            file=name,
        )
    r = Plan.model_validate(strict_load((root / "design.json").read_bytes()))
    require(
        r.checksum == manifest["recipe"]
        and ("edition/interior.pdf" if r.template.parts else "sheet.pdf") in files,
        "proof",
        "Recipe or proof is missing",
    )
    candidate = library(r.template.version).get(r.template.key)
    return dict(
        ok=True,
        template=r.template.key,
        files=len(files),
        recipe=r.checksum,
        library_match=bool(candidate and not r.builder and candidate.sha() == r.template.sha()),
    )
