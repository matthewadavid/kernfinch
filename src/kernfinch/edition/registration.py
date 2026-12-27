"""Optimize tolerances on the native artwork. No reference pixels enter the edition."""

import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import ImageChops

from ..comparison import render, sha
from ..model import require
from ..output import LOCK
from .direction import direct
from .printpdf import compose_edition, draw, inspect
from .source import Design


def difference(a, b):
    r, g, blue = ImageChops.difference(a, b).split()
    delta = ImageChops.lighter(ImageChops.lighter(r, g), blue)
    return round(sum(delta.histogram()[13:]) * 100 / (a.width * a.height), 4)


def proof_score(e, number, ref):
    with TemporaryDirectory() as temp:
        data = BytesIO()
        draw(e, data, Path(temp), only=number)
        with pdfium.PdfDocument(data.getvalue()) as doc:
            page, boxes = render(doc, 0)
    original, reference_boxes = render(ref, number - 1)
    require(
        boxes == reference_boxes and page.size == original.size,
        "geometry",
        "Different page geometry",
        page=number,
    )
    return difference(original, page)


def compatible(first, after):
    require(
        not after["issues"]
        and first["anchor_pages"] == after["anchor_pages"]
        and first["page_count"] == after["page_count"]
        and first["sources"] == after["sources"]
        and first["tables"] == after["tables"],
        "registration",
        "Artwork adjustment changed composition",
    )


def register(root, reference, out):
    """Try small changes to overdraw. A spread or repeated asset must improve as one unit."""
    require(
        not out.exists() and not out.is_symlink(), "exists", "Use an unused registration directory"
    )
    with LOCK, pdfium.PdfDocument(reference) as ref:
        e, base = compose_edition(root)
        compatible(base, base)
        require(len(ref) == len(e.pages), "pages", "Choose a reference with the same page count")
        stamp = sha(reference)
        initial = e.d.model_dump()
        groups = defaultdict(set)
        for item in e.meta_art:
            if item["fit"] in ("left", "right", "leaf_left", "leaf_right"):
                groups["picture", item["key"]].add(item["page"])
        if e.d.mirror_binding and e.b:
            for p in e.pages:
                if p.kind == "map":
                    groups["maps", ""].add(p.number)
        require(groups, "pictures", "No eligible full-bleed pictures in this project")
        numbers = sorted(set.union(*groups.values()))

        def overrides(options):
            change = {"pictures": {}}
            for (kind, key), amount in options.items():
                if kind == "maps":
                    change["map_overscan_mm"] = amount
                else:
                    change["pictures"][key] = {"overscan_mm": amount}
            return change

        def evaluate(options):
            patch = overrides(options)
            merged = {**initial["pictures"]}
            for k, v in patch["pictures"].items():
                merged[k] = {**merged.get(k, {}), **v}
            e.d = e.s.design = Design.model_validate({**initial, **patch, "pictures": merged})
            e.t.d = e.d
            e.pass_once(base["anchor_pages"])
            direct(e)
            r = inspect(e)
            compatible(base, r)
            return r

        before = {n: proof_score(e, n, ref) for n in numbers}
        best = dict(before)
        selected = {}
        trials = []
        # All adjustments are physical distances in mm. Never relax print resolution to gain a match.
        ppi = {(a["key"], a["page"]): a["ppi"] for a in base["art"]}
        for amount in (0.0, 0.18, 0.26, 0.32, 0.36, 0.44):
            r = evaluate(dict.fromkeys(groups, amount))
            scores = {n: proof_score(e, n, ref) for n in numbers}
            for key, group in groups.items():
                safe = all(
                    a["ppi"] >= ppi[a["key"], a["page"]] - 0.5
                    for a in r["art"]
                    if a["page"] in group
                )
                if any(
                    a["page"] in group
                    and a.get("caption", {}).get("contrast") is not None
                    and a["caption"]["contrast"] < 4.5
                    for a in r["direction"]
                ):
                    safe = False
                gain = sum(best[n] - scores[n] for n in group) / len(group)
                if safe and gain > 0.05 and all(scores[n] <= best[n] for n in group):
                    selected[key] = amount
                    for n in group:
                        best[n] = scores[n]
            trials.append(dict(overscan_mm=amount, scores=scores))
        patch = overrides(selected)
        patch["base_revision"] = base["revision"]
        # Compose afresh via the public path, then measure the combined patch.
        final, checked = compose_edition(root, patch)
        compatible(base, checked)
        after = {n: proof_score(final, n, ref) for n in numbers}
        require(
            all(after[n] <= before[n] for n in numbers),
            "regression",
            "Combined settings made a page worse",
        )
        require(sha(reference) == stamp, "changed", "Reference changed during review")
        report = dict(
            ok=True,
            reference_sha256=stamp,
            revision=base["revision"],
            candidate=checked["revision"],
            pages=numbers,
            improved=sum(after[n] < before[n] for n in numbers),
            before=before,
            after=after,
            selected=len(selected),
            trials=trials,
            design=patch,
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temp:
            stage = Path(temp) / "registration"
            stage.mkdir()
            for name, data in [("design", patch), ("report", report)]:
                (stage / (name + ".json")).write_text(
                    json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n"
                )
            stage.rename(out)
        return {k: v for k, v in report.items() if k not in ("trials", "before", "after")}
