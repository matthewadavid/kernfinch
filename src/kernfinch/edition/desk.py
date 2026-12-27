"""Facing-page alternatives with verified output and reusable page locks."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdf

from kernfinch.branding import branded

from ..model import LayoutError, require
from ..output import LOCK
from .printpdf import compose_edition, draw
from .repair import measures


def candidates(e, n):
    require(
        2 <= n < len(e.pages),
        "spread",
        "Choose the first of two consecutive interior pages",
    )
    trial = next((t for t in e.spreads["trials"] if t["left"] == n and t["accepted"]), None)
    split = next((t for t in e.events if t["kind"] == "paragraph_split" and t["page"] == n), None)
    note = next(
        (t for t in e.spreads["review"] if t["page"] == n + 1 and n in e.sources[t["source"]]), None
    )
    if not (trial or split or note):
        return []
    source = (trial or split or note)["source"]
    lines = [r for r in e.typography if r["source"] == source]
    if not lines or source in e.d.keep_breaks:
        return []
    current = sum(r["page"] == n for r in lines)
    choices = [(-1, "Natural break") if trial else (0, "Keep paragraph together")]
    if len(lines) >= 4:
        candidates = sorted(
            {2, len(lines) // 2, len(lines) - 2}, key=lambda i: abs(i - len(lines) / 2)
        )
        choices.extend((c, f"After line {c}") for c in candidates if c != current)
    return [
        dict(
            label=label,
            source=source,
            lines=count,
            design={"breaks": {**e.d.breaks, source: count}},
        )
        for count, label in choices
    ]


def protected(a, b, n, old, new):
    require(
        not b["issues"]
        and a["anchor_pages"] == b["anchor_pages"]
        and a["page_count"] == b["page_count"],
        "spread",
        "Reflow changed destinations or page count",
    )
    require(
        all(v["placements"] == b["tables"][k]["placements"] for k, v in a["tables"].items()),
        "spread",
        "Table rows would move",
    )
    require(
        [(i["key"], i["page"]) for i in a["art"]] == [(i["key"], i["page"]) for i in b["art"]],
        "spread",
        "Art would move",
    )
    require(
        all(v == new.page_digests[k] for k, v in old.page_digests.items() if k not in (n, n + 1)),
        "spread",
        "Other spreads would change",
    )
    require(
        all(
            v == b["sources"][k] or set(v + b["sources"][k]) <= {n, n + 1}
            for k, v in a["sources"].items()
        ),
        "spread",
        "Text would leave this spread",
    )


def option(e, r, n, label, design, folder=None, index=0):
    counts = [sum(row["page"] == i for row in e.typography) for i in (n, n + 1)]
    split = [s for s, p in e.sources.items() if n in p and n + 1 in p and s in e.paragraph_args]
    row = dict(
        label=label,
        design=design,
        lines=counts,
        splits=len(split),
        fingerprint=e.pair_digests[str(n)],
        images=[],
    )
    from .critic import measure_page, stock
    from .pairing import leaf, rate

    leaves = []
    for number in (n, n + 1):
        buf = BytesIO()
        with TemporaryDirectory() as temp:
            draw(e, buf, Path(temp), only=number)
        filename = f"source-{n}-{index}-{number}.webp"
        with pdf.PdfDocument(buf.getvalue()) as doc:
            page = doc[0]
            leaves.append(leaf(e, number, measure_page(page, e.b, stock(e))))
            if folder:
                bitmap = page.render(scale=1.85)
                try:
                    bitmap.to_pil().convert("RGB").save(folder / filename, quality=94, method=2)
                finally:
                    bitmap.close()
            page.close()
        if folder:
            row["images"].append(filename)
    row["evaluation"] = rate(*leaves, len(split))
    return row


def explore(root, pages, folder=None, limit=2):
    with LOCK:
        e, r = compose_edition(root)
        result = dict(
            title=r["title"], revision=r["revision"], spreads={}, locks=e.d.locks, breaks=e.d.breaks
        )
        base_measures = measures(e.typography)
        for n in pages:
            tries = candidates(e, n)
            study = result["spreads"][n] = dict(
                options=[option(e, r, n, "Current edition", {}, folder)], rejected=[]
            )
            if str(n) in e.d.locks:
                continue
            for trial in tries:
                if len(study["options"]) > limit:
                    break
                try:
                    candidate, report = compose_edition(root, trial["design"])
                    protected(r, report, n, e, candidate)
                    require(
                        not any(
                            v not in base_measures["single_lines"]
                            for v in measures(candidate.typography)["single_lines"]
                        ),
                        "spread",
                        "New isolated line",
                    )
                    if any(
                        s["fingerprint"] == candidate.pair_digests[str(n)] for s in study["options"]
                    ):
                        continue
                    study["options"].append(
                        option(
                            candidate,
                            report,
                            n,
                            trial["label"],
                            trial["design"],
                            folder,
                            len(study["options"]),
                        )
                    )
                except LayoutError as exc:
                    study["rejected"].append(
                        dict(label=trial["label"], reason=exc.detail["message"])
                    )
        from .pairing import recommend

        for pair in result["spreads"].values():
            pair["recommended"] = recommend(pair["options"])
            pair["options"][pair["recommended"]]["preferred"] = True
        return result


def publish(folder, data):
    contents = json.dumps(data, indent=2)
    (folder / "choices.json").write_text(contents, encoding="utf-8", newline="\n")
    (folder / "index.html").write_text(
        branded(Path(__file__).with_name("desk.html")).replace(
            "/*DATA*/", contents.replace("<", "\\u003c")
        ),
        encoding="utf-8",
        newline="\n",
    )
    (folder / "revision.txt").write_text(data["revision"], encoding="utf-8", newline="\n")


def spread_desk(root, out, pages):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose an unused output folder")
    require(0 < len(pages) <= 16, "spreads", "Choose one to sixteen spreads")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "desk"
        folder.mkdir()
        data = explore(root, list(dict.fromkeys(pages)), folder)
        publish(folder, data)
        folder.rename(out)
    return dict(ok=True, choices={k: len(v["options"]) for k, v in data["spreads"].items()})
