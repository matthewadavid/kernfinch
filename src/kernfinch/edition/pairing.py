"""Rank concrete, safe page-break alternatives by editorial and visual measurements."""

from statistics import median


def leaf(engine, n, pixels):
    p = engine.pages[n - 1]
    ops = [
        op for op in p.box.ops if op[0] == "line" and engine.d.top - 6 <= op[2] <= engine.limit + 6
    ]
    rows = [r for r in engine.typography if r["page"] == n]
    scale = max([o[3] for o in ops] or [0]) / engine.d.body
    return dict(
        page=n,
        kind=p.kind,
        heading_ratio=round(scale, 2),
        paper=pixels["paper_pct"],
        vertical_center=(pixels["center"] or [0.5, 0.5])[1],
        illustrated=any(o[0] == "art" for o in p.box.ops),
        text_lines=len(rows),
        baseline_end=round(max([r["baseline"] for r in rows] or [0]), 2),
        last_line_words=rows[-1]["words"] if rows else 0,
        flagged=sum(bool(r["flags"]) for r in rows),
        space_deviation=round(
            median([abs(r["space_ratio"] - 1) for r in rows if not r["last"]] or [0]), 3
        ),
    )


def rate(left, right, splits=0):
    """Avoid rewarding equal fill on an illustrated or intentionally sparse opening."""
    a, b = left, right
    plain = all(
        t["kind"] in ("chapter", "continuation") and t["text_lines"] >= 5 and not t["illustrated"]
        for t in (a, b)
    )
    white = abs(a["paper"] - b["paper"])
    centers = abs(a["vertical_center"] - b["vertical_center"])
    ends = abs(a["baseline_end"] - b["baseline_end"])
    hierarchy = sum(
        t["kind"] == "chapter" and t["text_lines"] >= 5 and t["heading_ratio"] < 1.25
        for t in (a, b)
    )
    flags = a["flagged"] + b["flagged"]
    reasons = []
    if hierarchy:
        reasons.append("Increase contrast between the heading and body.")
    if flags:
        reasons.append("Review loose or crowded lines.")
    if plain and white > 12:
        reasons.append("Check unequal whitespace on the two pages.")
    if plain and ends > 54:
        reasons.append("Inspect the last baselines and any kept paragraphs.")
    if plain and centers > 0.13:
        reasons.append("Check the vertical distribution of text.")
    if splits:
        reasons.append("Check the paragraph across the break.")
    costs = dict(
        hierarchy=12 * hierarchy,
        spacing=8 * flags,
        split=3 * splits,
        whitespace=round(max(0, white - 4) * 0.6, 2) if plain else 0,
        center=round(max(0, centers - 0.05) * 65, 2) if plain else 0,
        baseline=round(min(20, max(0, ends - 14) * 0.1), 2) if plain else 0,
    )
    return dict(
        pages=[a["page"], b["page"]],
        type="facing" if a["page"] % 2 == 0 else "turn",
        comparable_text=plain,
        penalty=round(sum(costs.values()), 2),
        costs=costs,
        paper_gap=round(white, 2),
        baseline_gap_pt=round(ends, 2) if plain else None,
        notes=reasons,
        leaves=[a, b],
    )


def evaluate(engine, leaves):
    index = {leaf["page"]: leaf for leaf in leaves}
    return [
        rate(
            index[n],
            index[n + 1],
            sum(
                n in nums and n + 1 in nums
                for key, nums in engine.sources.items()
                if key in engine.paragraph_args
            ),
        )
        for n in index
        if n % 2 == 0 and n + 1 in index
    ]


def recommend(options):
    before = options[0]["evaluation"]
    ranked = [
        (opt["evaluation"]["penalty"], i)
        for i, opt in enumerate(options)
        if all(
            opt["evaluation"]["costs"][k] <= before["costs"][k] for k in ("hierarchy", "spacing")
        )
    ]
    penalty, i = min(ranked)
    return i if before["penalty"] - penalty >= 1 else 0
