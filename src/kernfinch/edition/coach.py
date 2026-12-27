"""Score page revisions from native renders. Reference pixels are used only to measure differences."""

import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from ..comparison import render, sha
from ..model import require
from ..output import LOCK
from .printpdf import compose_edition, draw
from .registration import compatible, difference


def proof(e, n):
    with TemporaryDirectory() as cache:
        buf = BytesIO()
        draw(e, buf, Path(cache), only=n)
        with pdfium.PdfDocument(buf.getvalue()) as d:
            return render(d, 0)


def edge_error(image, marks, scale):
    """Measure paper seams in bright border pixels of contained art, excluding full-bleed edges."""
    image = image.convert("RGB")
    samples = []
    for x, y, w, h in marks:
        x0, y0, x1, y1 = [round(v * scale) for v in (x, y, x + w, y + h)]
        if min(x0, y0, image.width - x1, image.height - y1) < 4:
            continue
        for i in range(1, 40):
            x = x0 + (x1 - x0) * i // 40
            y = y0 + (y1 - y0) * i // 40
            for u, v, s, t in [
                (x, y0 + 2, x, y0 - 3),
                (x, y1 - 3, x, y1 + 2),
                (x0 + 2, y, x0 - 3, y),
                (x1 - 3, y, x1 + 2, y),
            ]:
                a = image.getpixel((u, v))
                b = image.getpixel((s, t))
                if min(a) > 211 and min(b) > 246:
                    samples.append(sum(abs(j - k) for j, k in zip(a, b)) / 3)
    return round(sum(samples) / len(samples), 3) if len(samples) >= 12 else None


def choose(before, options):
    best = before
    winner = None
    for key, scores in options:
        if any(v is None for v in scores + before):
            continue
        if all(a <= b + 0.001 for a, b in zip(scores, before)) and sum(best) - sum(
            scores
        ) > 0.05 * len(scores):
            best = scores
            winner = key
    return winner, best


def tune(root, out, reference=None, limit=64):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh study folder")
    from contextlib import nullcontext

    reference = Path(reference) if reference else None
    refsha = sha(reference) if reference else None
    with LOCK, pdfium.PdfDocument(reference) if reference else nullcontext() as ref:
        e, r = compose_edition(root)
        require(
            ref is None or len(ref) == len(e.pages),
            "reference",
            "Provide an edition with the same page count",
        )
        require(not r["issues"], "preflight", "Resolve composition errors before tuning")
        rules = e.d.paper_white
        eligible = {a["key"] for a in r["art"] if a["frame"][2] * a["frame"][3] > 0.14 * e.W * e.H}
        groups = defaultdict(lambda: defaultdict(list))
        locked = {n for k in e.d.locks for n in (int(k), int(k) + 1)}
        for a in r["art"]:
            if a["key"] in eligible:
                x, y, w, h = a["frame"]
                groups[a["key"]][a["page"]].append((e.b + x, e.b + y, w, h))
        selected = {}
        audit = []
        verified = {}

        def score(engine, n, marks):
            img, media = proof(engine, n)
            if ref is not None:
                aim, boxes = render(ref, n - 1)
                require(
                    boxes == media and img.size == aim.size,
                    "geometry",
                    "Different page geometry",
                    page=n,
                )
                return difference(aim, img)
            return edge_error(img, marks, img.width / (engine.W + 2 * engine.b))

        for key, pages in list(groups.items())[:limit]:
            if locked.intersection(pages):
                continue
            base = rules.get(key)

            def evaluate(value):
                if value:
                    rules[key] = value
                else:
                    rules.pop(key, None)
                return [score(e, n, frames) for n, frames in pages.items()]

            initial = evaluate(base)
            if all(v is None or v < 0.1 for v in initial):
                continue
            variants = [k for k in [None, "#F7F2EA", "#FAF8F4"] if k != base]
            trials = [(str(i), evaluate(color)) for i, color in enumerate(variants)]
            chosen, result = choose(initial, trials)
            if chosen is not None:
                selected[key] = variants[int(chosen)]
                verified.update(zip(pages, result))
            if chosen is not None and selected[key]:
                rules[key] = selected[key]
            elif chosen is not None or base is None:
                rules.pop(key, None)
            else:
                rules[key] = base
            audit.append(
                dict(
                    asset=key,
                    pages=list(pages),
                    original=base,
                    before=initial,
                    after=result,
                    selected=chosen is not None,
                    treatment=rules.get(key),
                    candidates=[
                        dict(white=variants[int(i)], scores=values) for i, values in trials
                    ],
                )
            )
        patch = dict(base_revision=r["revision"], paper_white=dict(rules))
        end, final = compose_edition(root, patch)
        compatible(r, final)
        require(
            r["inputs"] == final["inputs"] and (not reference or refsha == sha(reference)),
            "changed",
            "Study inputs changed",
        )
        for key in selected:
            for n, marks in groups[key].items():
                require(
                    score(end, n, marks) <= verified[n] + 0.001,
                    "regression",
                    "Combined result was worse",
                    page=n,
                )
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            folder = Path(tmp) / "tuning"
            folder.mkdir()
            report = dict(
                metric="changed_pixel_percent" if reference else "bright_edge_difference",
                reference=refsha,
                revision=r["revision"],
                decisions=audit,
                selected=selected,
            )
            for name, data in [("study", report), ("revision", patch)]:
                (folder / (name + ".json")).write_text(
                    json.dumps(data, indent=2), encoding="utf-8", newline="\n"
                )
            folder.rename(out)
    return dict(ok=True, selected=selected, evaluated=len(audit), changed_pages=sorted(verified))


def align_art(root, reference, out):
    """Infer small horizontal offsets from reference frames, keeping editable native geometry."""
    from pypdfium2.raw import FPDF_PAGEOBJ_IMAGE

    from .registration import proof_score

    reference = Path(reference)
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh folder")
    stamp = sha(reference)
    with LOCK, pdfium.PdfDocument(reference) as ref:
        e, r = compose_edition(root)
        require(len(ref) == len(e.pages), "count", "Different page counts")
        fixed = {n for k in e.d.locks for n in (int(k), int(k) + 1)}
        occupied = defaultdict(list)
        for art in r["art"]:
            occupied[art["key"]].append(art["page"])
        results = []
        patch = {"pictures": {}, "base_revision": r["revision"]}
        for item in r["direction"]:
            n = item["page"]
            key = item["key"]
            if item["layout"] != "half" or n in fixed or len(occupied[key]) != 1:
                continue
            page = ref[n - 1]
            boxes = []
            try:
                for obj in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE]):
                    left, bottom, right, top = obj.get_bounds()
                    if (
                        abs(right - left - item["image"][2]) <= 2
                        and abs(top - bottom - item["image"][3]) <= 2
                    ):
                        boxes.append(left)
            finally:
                page.close()
            if len(boxes) != 1:
                continue
            delta = round(boxes[0] - e.b - item["image"][0], 2)
            if not 0.05 < abs(delta) <= 18:
                continue
            p = e.pages[n - 1]
            idx = next(i for i, o in enumerate(p.box.ops) if o[0] == "art" and o[3] == key)
            op = p.box.ops[idx]
            x = op[1] + delta
            inside = x if n % 2 else e.W - x - op[4]
            offset = delta + getattr(e.d.pictures.get(key), "offset_x", 0)
            if (
                min(x, e.W - x - op[4]) < e.d.edge_mm * 72 / 25.4
                or inside < e.d.binding_mm * 72 / 25.4
                or abs(offset) > 24
            ):
                continue
            before = proof_score(e, n, ref)
            p.box.ops[idx] = (op[0], x, *op[2:])
            try:
                after = proof_score(e, n, ref)
            finally:
                p.box.ops[idx] = op
            results.append(
                dict(
                    key=key,
                    page=n,
                    offset=offset,
                    before=before,
                    after=after,
                    selected=after < before - 0.05,
                )
            )
            if after < before - 0.05:
                patch["pictures"][key] = {"offset_x": offset}
        handouts = [
            p.number
            for p in e.pages
            if p.kind == "handout" and any(q[0] == "art" and q[6] == "cover" for q in p.box.ops)
        ]
        if handouts and not fixed.intersection(handouts):
            alt, report = compose_edition(root, {"handout_binding": True})
            compatible(r, report)
            before = [proof_score(e, n, ref) for n in handouts]
            after = [proof_score(alt, n, ref) for n in handouts]
            use = sum(after) < sum(before) - 0.1 and all(
                a <= b + 0.05 for a, b in zip(after, before)
            )
            results.append(dict(pages=handouts, before=before, after=after, selected=use))
            if use:
                patch["handout_binding"] = True
        final, checked = compose_edition(root, patch)
        compatible(r, checked)
        require(
            r["inputs"] == checked["inputs"] and sha(reference) == stamp,
            "changed",
            "Project changed",
        )
        for i in results:
            if i["selected"] and "page" in i:
                require(
                    proof_score(final, i["page"], ref) <= i["after"] + 0.01,
                    "regression",
                    "Spot placement did not reproduce",
                )
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as tmp:
            study = Path(tmp) / "art"
            study.mkdir()
            (study / "decisions.json").write_text(
                json.dumps(dict(reference=stamp, trials=results), indent=2),
                encoding="utf-8",
                newline="\n",
            )
            (study / "revision.json").write_text(
                json.dumps(patch, indent=2), encoding="utf-8", newline="\n"
            )
            study.rename(out)
        return dict(ok=True, trials=len(results), selected=sum(t["selected"] for t in results))
