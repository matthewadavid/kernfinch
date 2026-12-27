"""Choose heading spacing from measured gaps without rebreaking copy."""


def balance(e):
    from .direction import move_below

    if not e.d.page_balance:
        return
    for number, first, end, base, lit, flow in e.openings:
        page = e.pages[number - 1]
        ops = page.box.ops
        heading = [o for o in ops[first:end] if o[0] == "line"]
        if not heading or lit or flow or page.kind not in ("chapter", "portrait"):
            continue
        # Keep complex page families and placed images fixed. A portrait above
        # the title is safe because the entire live block below moves together.
        if any(o[0] == "art" for o in ops[end:]):
            continue
        start = min(o[2] - o[3] * 0.75 for o in heading)
        last = max(o[2] + o[3] * 0.23 for o in heading)
        body = [o for o in ops[end:] if o[0] == "line"]
        if not body:
            continue
        following = min(o[2] - o[3] * 0.75 for o in body)
        bottom = max(
            [o[2] + o[3] * 0.27 for o in body] + [o[2] + o[4] for o in ops[end:] if o[0] == "rect"]
        )
        space = min(e.limit - page.foot - bottom, e.limit - page.foot - page.y)
        gap = following - last
        if space < 3 or gap < 5 or any(o[0] == "art" for o in ops[first:end]):
            continue
        portrait = page.kind == "portrait"
        top = max([op[2] + op[5] for op in ops[:first] if op[0] == "art"], default=e.d.top)
        # Seek breathing room above the title after an illustration. In text
        # chapters use the existing grid and rebalance only crowded openings.
        lead = e.d.leading
        target = min(lead * 2.65, (e.H - e.d.bottom - bottom) * 0.52) if portrait else 0
        target = max(0, target - (start - top)) if portrait else 0
        preferred = lead * 1.25 if e.d.direction != "ember" else lead * 1.7
        crowd = max(0, preferred - gap)

        def cost(d, g):
            return (d - target) ** 2 + 1.2 * (g - crowd) ** 2 + 0.08 * (d + g) ** 2

        options = [
            (cost(d, g), d, g)
            for d in range(0, 25 if portrait else 1, 2)
            for g in range(0, 11, 2)
            if d + g <= space - 2
        ]
        score, d, g = min(options)
        if cost(0, 0) - score < 4:
            continue
        if g:
            move_below(e, page, end - 1, g, min(o[2] for o in ops[end:]))
        if d:
            move_below(e, page, first - 1, d, min(o[2] for o in ops[first:]))
        e.adjustments.append(
            dict(
                page=number,
                kind=page.kind,
                title_shift=d,
                extra_gap=g,
                free_before=round(space, 2),
                free_after=round(space - d - g, 2),
                candidates=len(options),
            )
        )
