"""Turn one imprint brief into measured choices, retaining book-specific work."""

from pydantic import ValidationError

from ..failures import unfit
from ..model import require
from .builder import draft, geometry, ignored, parents
from .printpdf import compose_edition
from .publication import impact


def propose(root, current, brief, engine="rules", key=None):
    require(current.brand and current.template.parts, "brand", "Choose an imprint and interior")
    edition, prior = compose_edition(root, current.patch())
    base = draft(root, brief, current.brand, key, engine)
    base.sections = current.sections
    base.edits = current.edits
    base.mode = current.mode
    w, h, _ = geometry(root)
    left = ignored(brief, engine)
    unread = f" Not understood: {', '.join(left)}." if left else ""
    options = []
    for name, style, opener, divider in [
        ("Brief", None, None, None),
        ("Reading", "quiet", "plain", "dash"),
        ("Reference", "indexed", "rail", "step"),
    ]:
        choice = base.model_copy(deep=True)
        parts = choice.template.parts
        if style:
            choice.builder = parents(name, w, h, choice.builder.grid, style)
            parts.opener = opener
            parts.divider = divider
            parts.alignment = "left" if style == "indexed" else "center"
        reason = dict(
            Brief="Uses the brief’s hierarchy and imprint typography." + unread,
            Reading="A centered folio and short rule keep attention on the text.",
            Reference="Outer tabs and left headings help readers scan sections.",
        )[name]
        assets = [b.attr["slot"] for b in edition.s.art]
        hero = next(
            (a for a in assets if a.lower() in brief.lower()), assets[0] if assets else None
        )
        motif = (
            "type"
            if style == "quiet"
            else "orbit"
            if style == "indexed"
            else "plate"
            if hero
            else "drawing"
        )
        cover = dict(motif=motif, artwork=hero if motif == "plate" else None)
        row = dict(name=name, reason=reason, engine=engine, design=choice.patch(), cover=cover)
        try:
            _, r = compose_edition(root, choice.patch())
            change = impact(choice, prior, r)
            row.update(
                ok=change["ok"],
                pages=change["pages"],
                flags=change["flags"],
                moved=len(change["moved"]),
                low=len(change["low_resolution"]),
                issues=r["issues"],
                first=next((p["number"] for p in r["pages"] if p["kind"] == "chapter"), 1),
            )
            if not row["ok"]:
                row["error"] = "Source, identity or preflight checks failed"
        except ValueError as error:
            reason = unfit(error) if isinstance(error, ValidationError) else str(error)
            row.update(ok=False, error=reason[:300])
        options.append(row)
    valid = [x for x in options if x["ok"]]
    if valid:
        best = min(
            valid,
            key=lambda x: (x["flags"], x["low"], x["moved"], abs(x["pages"] - prior["page_count"])),
        )
        best["recommended"] = True
    return options
