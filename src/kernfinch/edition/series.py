"""One vote per independent reference book. Keep disagreement visible to the designer."""

import json
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from ..model import require
from .extract import family, infer
from .styles import Style, resolve


def consensus(samples, name, parent="winter"):
    require(2 <= len(samples) <= 20, "sample", "Select two to twenty different books")
    require(
        len({r["pdf_sha256"] for _, r in samples}) == len(samples),
        "duplicate",
        "Each reference PDF must be different",
    )
    values = {}
    audit = {}
    notes = []
    base = resolve(parent)
    for field in (
        "ink",
        "headings",
        "accent",
        "paper",
        "rule",
        "body_font",
        "display_font",
        "layout",
        "title",
        "scale",
        "measure",
        "leading",
    ):
        raw = [getattr(s, field) for s, _ in samples]
        if field in ("measure", "leading", "scale", "title"):
            v = median(raw)
            margin = {"measure": 1.5, "leading": 0.015, "scale": 0.015, "title": 1}[field]
            agree = sum(abs(x - v) <= margin for x in raw)
        else:
            v, agree = Counter(raw).most_common(1)[0]
        reliable = agree > len(raw) / 2
        if field == "body_font":
            reliable = (
                reliable
                and len({family(r["body"]) for _, r in samples}) == 1
                and all(r["family_match"] for _, r in samples)
            )
        if field == "display_font":
            reliable = (
                reliable
                and len({family(r["display"]) for _, r in samples}) == 1
                and all(not any("Display family" in n for n in r["notes"]) for _, r in samples)
            )
        if field in ("measure", "scale", "leading"):
            reliable = (
                reliable
                and len({tuple(r["trim_pt"]) for _, r in samples}) == 1
                and all(r["median_line_pt"] and r["leading_pt"] for _, r in samples)
            )
        audit[field] = dict(
            values=raw,
            support=agree,
            adopted=reliable,
            choice=v if reliable else getattr(base, field),
        )
        if reliable:
            values[field] = v
        else:
            notes.append(field)
    full = Style.model_validate(
        {
            **base.model_dump(),
            **values,
            "name": name,
            "description": f"Derived from {len(samples)} independent references. Review type, trim and contrast before use.",
        }
    )
    # Only apply stable colors by default. An explicit full style is available for reflow studies.
    layer = {k: v for k, v in values.items() if k in ("ink", "headings", "accent", "paper", "rule")}
    safe = Style.model_validate({**base.model_dump(), **layer, "name": name})
    return (
        full,
        dict(hierarchy=dict(publisher=base.model_dump(), series=dict(name=name, **layer))),
        dict(
            fields=audit,
            retained_defaults=notes,
            contrast=safe.contrasts(),
            evidence=[r for _, r in samples],
        ),
    )


def design_system(full, report, root=None):
    """Produce a portable design patch. Never copy fonts, paths or page placements."""
    from .identity import Hierarchy
    from .source import Design, Source

    base = Source(root).unstyled if root else Design()
    refs = report["evidence"]
    fields = report["fields"]
    outline = {}

    def vote(name, values, tolerance=None):
        candidates = [v for v in values if v is not None]
        if not candidates:
            return None
        v = (
            median(candidates)
            if tolerance is not None
            else Counter(candidates).most_common(1)[0][0]
        )
        votes = sum(
            abs(t - v) <= tolerance if tolerance is not None else t == v for t in candidates
        )
        outline[name] = dict(samples=values, choice=v, adopted=votes > len(refs) / 2)
        return v if votes > len(refs) / 2 else None

    metrics = [r["composition"] for r in refs]
    outside = vote(
        "outside",
        [
            x["outside_votes"] > x["folio_samples"] * 0.6 if x["folio_samples"] >= 5 else None
            for x in metrics
        ],
    )
    initials = vote(
        "initials", [x["initial_pages"] >= 2 if x["dense_pages"] >= 8 else None for x in metrics]
    )
    small = vote("small_pt", [x["small_pt"] for x in metrics], 0.5)
    leading = vote("baseline_step", [r["leading_pt"] for r in refs], 0.45)
    trim = vote("trim_mm", [tuple(round(pt * 25.4 / 72, 1) for pt in r["trim_pt"]) for r in refs])
    size = vote("body_pt", [r["size_pt"] for r in refs], 0.5)
    settings = full.model_dump()
    if outside is not None:
        settings["outside"] = outside
    if initials is not None:
        settings["initials"] = initials
    settings["tabs"] = list(dict.fromkeys(settings[k] for k in ("headings", "accent", "rule")))
    publisher = Style.model_validate(settings)
    # Retain the book scope when applied to its source project.
    active = base.hierarchy
    hierarchy = Hierarchy(
        publisher=publisher,
        series=dict(name=full.name),
        book=active.book if active else {},
        chapters=active.chapters if active else {},
        sheets=active.sheets if active else {},
        tables=active.tables if active else {},
    )
    patch = {"hierarchy": hierarchy.model_dump(), "band_rows": publisher.banded}
    if small is not None and 8 <= small <= 12:
        patch["table"] = small
    if leading and 4 <= leading <= 26 and fields["leading"]["adopted"]:
        patch["baseline_step"] = leading
    # Physical trim and absolute sizes are proposed for a fresh project only.
    portable = Hierarchy(publisher=publisher, series=dict(name=full.name)).model_dump()
    fresh = {**patch, "version": "1.1", "hierarchy": portable}
    if active and active.approved:
        # Keep the existing approval until the book owner explicitly reviews a change.
        patch["hierarchy"]["approved"] = active.approved
        report["retained_defaults"].append(
            "Existing approval retained. Review changes before applying design.json."
        )
    if trim:
        fresh["trim_mm"] = list(trim)
    if size and leading and 9 <= size <= 14 and max(11, 1.12 * size) <= leading <= 22:
        fresh.update(body=size, leading=leading)
        fresh["hierarchy"] = {
            **portable,
            "publisher": {**settings, "scale": 1, "leading": 1},
        }
    try:
        Design.model_validate(fresh)
    except ValueError:
        fresh = {**patch, "hierarchy": portable, "version": "1.1"}
        report["retained_defaults"].append("geometry outside supported range")
    report["system"] = dict(
        decisions=outline,
        defaults=["table banding", "caption style", "tab order", "binding", "bleed"],
        use="Apply design.json as an override. Use system.json to start a project with the suggested physical trim.",
    )
    return patch, fresh


def learn(inputs, out, name, root=None, parent="winter"):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Use a fresh style directory")
    require(2 <= len(inputs) <= 20, "sample", "Choose two to twenty reference books")
    samples = [infer(f, root) for f in inputs]
    full, safe, report = consensus(samples, name, parent)
    patch, fresh = design_system(full, report, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder) / "identity"
        stage.mkdir()
        for key, obj in [
            ("style", full.model_dump()),
            ("series", safe),
            ("design", patch),
            ("system", fresh),
            ("evidence", report),
        ]:
            (stage / (key + ".json")).write_text(
                json.dumps(obj, indent=2), encoding="utf-8", newline="\n"
            )
        stage.rename(out)
    return dict(
        ok=True,
        books=len(samples),
        name=name,
        retained=report["retained_defaults"],
        colors=safe["hierarchy"]["series"],
    )
