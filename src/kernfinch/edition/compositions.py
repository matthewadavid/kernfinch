"""Local, explainable art direction across complete branded editions."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from ..model import digest, require
from ..output import LOCK
from .brandbook import write
from .printpdf import compose_edition, draw
from .publication import impact
from .remedy import heading_pairs, separated
from .source import Picture
from .spreadedit import Edits


def directions(plan, source, model=None):
    yield "Original", plan
    for name, opener, alignment, divider, space in [
        ("Story", "plain", "center", "dash", 16),
        ("Guide", "rail", "left", "step", -14),
    ]:
        option = plan.model_copy(deep=True)
        parts = option.template.parts
        parts.opener, parts.alignment, parts.divider = opener, alignment, divider
        parts.space = max(0.0, min(75.0, parts.space + space))
        parts.title = "frame" if name == "Story" else "stripe"
        # Keep image authorship, sequence and hand-set crops. Protect the full
        # frame in the reading treatment, including labels and map borders.
        if name == "Story":
            for b in source.art:
                key = b.attr["slot"]
                if b.attr["layout"] == "auto" and key not in source.design.pictures:
                    option.edits = option.edits or Edits()
                    option.edits.pictures.setdefault(key, Picture(placement="plate", edge="hard"))
        yield name, option
    if model:
        # Only component geometry and ornament choices may come from a model.
        # It cannot replace the imprint, modify the manuscript or remove a lock.
        from .templates import Components

        option = plan.model_copy(deep=True)
        parts = option.template.parts.model_dump()
        parts.update({key: model[key] for key in ("opener", "alignment", "divider", "space")})
        option.template.parts = Components.model_validate(parts)
        yield "Model", option


def risks(report):
    problems = []
    for art in report["direction"]:
        subject = art.get("subject") or {}
        risk = (subject.get("risk") or {}).get("after", {})
        if subject.get("retained", 1) < 0.985 or any(
            risk.get(k, 0) > 0.015 for k in ("clipped", "gutter", "feather")
        ):
            problems.append(art["key"])
    return sorted(set(problems))


def score(name, plan, brief, prior, report, pairs):
    brand = plan.brand
    # Text signals are deliberately small relative to measurable defects.
    voice = (brand.grid + " " + brand.decoration + " " + brief).casefold()
    reading = len(
        re.findall(
            r"\b(?:quiet|story|literary|novel|fairy|centered|mirrored|breathing|engraved)\b", voice
        )
    )
    reference = len(
        re.findall(
            r"\b(?:reference|technical|navigation|tabletop|grid|guide|aligned|tables|rules|index)\b",
            voice,
        )
    )
    alignment = {"Story": reading, "Guide": reference, "Original": 1, "Model": 2}[name]
    faults = risks(report)
    detached = separated(pairs, report)
    diff = impact(plan, prior, report)
    holds = []
    if not diff["ok"] or report["inputs"] != prior["inputs"]:
        holds.append("Source, imprint or preflight")
    if (
        report["outline"] != prior["outline"]
        or report["reference_targets"] != prior["reference_targets"]
        or {k: len(v["placements"]) for k, v in prior["tables"].items()}
        != {k: len(v["placements"]) for k, v in report["tables"].items()}
        or [x["key"] for x in prior["art"]] != [x["key"] for x in report["art"]]
    ):
        holds.append("Story, table or illustration sequence")
    if set(faults) - set(risks(prior)) or detached - separated(pairs, prior):
        holds.append("New crop or separated heading")
    if diff["flags"] > diff["flags_before"] or len(report["below_300_ppi"]) > len(
        prior["below_300_ppi"]
    ):
        holds.append("New typography or resolution risk")
    delta = report["page_count"] - prior["page_count"]
    cost = dict(
        typography=8 * diff["flags"],
        crop=10 * len(faults),
        sparse=3 * len(report["sparse_pages"]),
        separation=7 * len(detached),
        low=5 * len(report["below_300_ppi"]),
        growth=2 * max(delta, 0),
        moved=round(len(diff["moved"]) * 0.15, 2),
        language=-min(alignment, 5),
    )
    return dict(
        name=name,
        eligible=not holds,
        holds=holds,
        cost=round(sum(cost.values()), 2),
        terms=cost,
        pages=report["page_count"],
        moved=len(diff["moved"]),
        flags=diff["flags"],
        crop_review=faults,
        imprint_check=diff["brand"]["ok"],
        revision=report["revision"],
    )


def study(root, plan, brief="", out=None, *, engine="rules"):
    """Reuse identical paragraph solutions across the three complete page layouts."""
    from .paragraph import repair_cache

    token = repair_cache.set({})
    try:
        return _study(root, plan, brief, out, engine)
    finally:
        repair_cache.reset(token)


def _study(root, plan, brief, out, engine):
    """Score whole books. Optional proof pages and recipes go in a fresh directory."""
    require(
        plan.brand and plan.mode == "full" and plan.template.parts,
        "brand",
        "Choose a full imprint recipe",
    )
    require(
        engine in ("rules", "apple") and len(brief) <= 1800,
        "brief",
        "Use rules or apple with up to 1800 characters",
    )
    model = None
    if engine == "apple":
        from .builder import local_model

        prompt = " ".join(
            (plan.brand.imprint, plan.brand.grid, plan.brand.decoration, plan.brand.imagery, brief)
        )
        model = local_model(prompt)
        require(
            isinstance(model, dict)
            and all(k in model for k in ("opener", "alignment", "divider", "space")),
            "model",
            "Incomplete art direction from the on-device model",
        )
    if out is not None:
        out = Path(out)
        require(
            not out.exists()
            and not out.is_symlink()
            and not out.resolve().is_relative_to(Path(root).resolve()),
            "path",
            "Use a new study directory outside the source",
        )
        out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent if out else None) as tmp:
        folder = Path(tmp) / "study"
        folder.mkdir()
        edition, prior = compose_edition(root, plan.patch())
        pairs = heading_pairs(edition.s)
        choices = []
        patches = {}
        for name, option in directions(plan, edition.s, model):
            patch = option.patch()
            try:
                e, r = (edition, prior) if name == "Original" else compose_edition(root, patch)
                row = score(name, option, brief, prior, r, pairs)
                if out:
                    page = next((p.number for p in e.pages if p.kind == "chapter"), 1)
                    row["sample"] = name + ".pdf"
                    row["page"] = page
                    draw(e, folder / row["sample"], Path(tmp), only=page)
                    write(folder / (name + ".json"), patch)
                patches[name] = patch
            except ValueError as error:
                row = dict(name=name, eligible=False, holds=[str(error)[:300]])
            choices.append(row)
        best = min((c for c in choices if c["eligible"]), key=lambda c: c["cost"], default=None)
        result = dict(
            engine=engine,
            imprint=plan.brand.imprint,
            brief=brief,
            original=prior["revision"],
            options=choices,
            selected=best["name"] if best else None,
            design=patches[best["name"]] if best else None,
            source=digest(prior["inputs"]),
            method="Lower cost wins among eligible layouts. Ties keep the earlier option.",
        )
        if out:
            write(folder / "study.json", result)
            folder.rename(out)
        return result


def review_rendered(study_dir, original, candidate):
    """A geometric recommendation is provisional until both rendered proofs are checked."""
    from .publishing import read, verified
    from .templates import Plan

    folder = Path(study_dir)
    proposal = read(folder / "study.json")
    prior, after = verified(Path(original)), verified(Path(candidate))
    choice = next((x for x in proposal["options"] if x["name"] == proposal["selected"]), None)
    require(
        choice
        and choice["eligible"]
        and proposal["original"] == prior["revision"]
        and choice["revision"] == after["revision"]
        and prior["inputs"] == after["inputs"]
        and digest(prior["inputs"]) == proposal["source"],
        "stale",
        "Render the exact proposed and original editions",
    )
    plan = Plan.model_validate(proposal["design"])
    require(
        plan.patch() == read(folder / (choice["name"] + ".json")),
        "stale",
        "Review the original study recipe",
    )

    def counts(r):
        return dict(
            visual=sum(r["critique"]["counts"].values()),
            editorial=sum(r["critique"]["editorial"]["counts"].values()),
            typography=r["typography"]["flagged_lines"],
            low_resolution=len(r["below_300_ppi"]),
            issues=len(r["issues"]),
        )

    a, b = counts(prior), counts(after)
    holds = [key for key, n in b.items() if n > a[key]]
    if not impact(plan, prior, after)["ok"]:
        holds.append("preflight")
    return dict(
        proposed=choice["name"],
        before=a,
        after=b,
        holds=holds,
        original_pdf=prior["pdf_sha256"],
        proposed_pdf=after["pdf_sha256"],
        keep="Original" if holds else choice["name"],
        scope="Comparative review only. Inspect changed pages before accepting a design.",
    )
