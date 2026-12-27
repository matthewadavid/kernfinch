"""Turn one plain-text manuscript into explicit, independently editable pages."""

from .compose import compose
from .model import Document, Style, require
from .typography import breaks, check_copy, clean, measure


def flow(text: str, title: str, design="book", style=None):
    """Create a one-column book or two-column journal. Preserve every nonempty input line."""
    require(design in ("book", "journal"), "design", "Choose book or journal")
    require(
        0 < len(title) <= 120 and len(text) <= 160000,
        "input_limit",
        "Use a title up to 120 and manuscript up to 160,000 characters",
    )
    check_copy(title, "title")
    lines = [p for p in clean(text).split("\n") if p]
    require(
        0 < len(lines) <= 1000, "paragraphs", "Use 1 to 1,000 nonempty paragraphs, one per line"
    )
    for i, p in enumerate(lines, 1):
        check_copy(p, i)
    book = design == "book"
    w, h = (432, 648) if book else (540, 720)
    margin = 50 if book else 40
    if style:
        margin += style.measure
    width = w - 2 * margin
    cols = 1 if book else 2
    size = 12 if book else 11
    leading = 17 if book else 15
    footer = h - 48
    bottom = footer - 29
    opening = 78 if book else 63
    headline = 44 if book else 53
    styles = {
        "title": dict(font="display", size=headline, leading=headline * 1.18, color="ink"),
        "body": dict(font="roman", size=size, leading=leading, color="ink", after=7),
        "number": dict(
            font="mono", size=9, leading=14, color="accent", align="center", tracking=0.8
        ),
    }
    colors = {"ink": "#192934" if book else "#0A333C", "accent": "#AE391B"}
    if style:
        from .edition.styles import decorate

        decorate(colors, styles, style)
        if style.layout == "ember":
            styles["title"]["align"] = "center"
        leading = styles["body"]["leading"]
    title_style = Style.model_validate(styles["title"])
    words = title.split(" ")
    ends = breaks(words, title_style, width)
    pos = title_lines = 0
    while pos < len(words):
        pos = ends[pos]
        require(
            pos is not None and title_lines < 3,
            "headline_fit",
            "Title exceeds three lines or contains a word wider than the frame",
        )
        title_lines += 1
    title_h = title_lines * title_style.leading
    first_y = opening + title_h + 26
    colwidth = (width - 22 * (cols - 1)) / cols
    body_style = Style.model_validate(styles["body"])
    for p in lines:
        for word in p.split(" "):
            require(
                measure(word, body_style).width <= colwidth + 0.001,
                "unbreakable_word",
                "A manuscript word exceeds the column width",
                width=colwidth,
            )

    raw = dict(
        version="0.1",
        title=title,
        width=w,
        height=h,
        bleed=0,
        colors=colors,
        styles=styles,
        stories={
            "head": {"paragraphs": [dict(text=title, style="title")]},
            "copy": {"paragraphs": [dict(text=p, style="body") for p in lines]},
        },
        parents={
            "text": [
                dict(
                    id="folio",
                    kind="label",
                    style="number",
                    text="{page}",
                    x=margin,
                    y=footer,
                    w=width,
                    h=15,
                ),
                dict(
                    id="keyline",
                    kind="rect",
                    fill="rule" if style else "accent",
                    x=margin,
                    y=35,
                    w=width,
                    h=0.75,
                ),
            ]
        },
        pages=[],
    )
    for n in range(1, 65):
        items = []
        y = first_y if n == 1 else 57
        if n == 1:
            items.append(
                dict(
                    kind="frame",
                    id="headline",
                    story="head",
                    x=margin,
                    y=opening,
                    w=width,
                    h=title_h,
                )
            )
        items.append(
            dict(
                kind="frame",
                id=f"body-{n}",
                story="copy",
                order=n,
                x=margin,
                y=y,
                w=width,
                h=bottom - y,
                columns=cols,
                gutter=22,
            )
        )
        raw["pages"].append(dict(id=f"page-{n}", parent="text", items=items))
        # Exponential probes cap full recompositions even for longer works.
        if n & (n - 1):
            continue
        plan = compose(Document.model_validate(raw))
        if not plan.stories["copy"]["unplaced"]:
            break
    require(
        not plan.stories["copy"]["unplaced"],
        "page_limit",
        "Manuscript exceeds 64-page proof capacity",
    )
    last = max(
        pn for (pn, key), contents in plan.lines.items() if key.startswith("body-") and contents
    )
    raw["pages"] = raw["pages"][:last]
    if last > 1 and len(plan.lines[last, f"body-{last}"]) < 4:
        # Pull a few lines forward to avoid a near-empty last page.
        prior = raw["pages"][-2]["items"][-1]
        previous_h = prior["h"]
        prior["h"] -= 3 * leading
        if not compose(Document.model_validate(raw)).ok:
            prior["h"] = previous_h
    if cols == 2:
        # Try progressively taller last-page columns, including paragraph space.
        target = raw["pages"][-1]["items"][-1]
        full = target["h"]
        nlines = len(compose(Document.model_validate(raw)).lines[last, f"body-{last}"])
        lower = ((nlines + 1) // 2) * leading
        # Frame height is continuous. Score both actual baselines and copy split.
        candidates = []
        trial = lower
        while trial <= full + 1e-6:
            target["h"] = round(trial, 3)
            probe = compose(Document.model_validate(raw))
            if probe.ok:
                rows = probe.lines[last, f"body-{last}"]
                left = [r for r in rows if r.x < w / 2]
                right = [r for r in rows if r.x >= w / 2]
                if right and left:
                    difference = abs(left[-1].baseline - right[-1].baseline)
                    fragments = int(min(len(left), len(right)) == 1 and len(rows) > 3)
                    score = (
                        difference + fragments * leading * 2 + abs(len(left) - len(right)) * 0.25
                    )
                    candidates.append((score, trial))
                    if difference < 0.1 or len(candidates) >= 6:
                        break
            trial += leading / 4
        target["h"] = round(min(candidates)[1], 3) if candidates else full
    result = Document.model_validate(raw)
    issues = [i for i in compose(result).issues if i["severity"] == "error"]
    require(
        not issues,
        "flow_failed",
        "Automatic layout could not satisfy all constraints",
        issues=issues,
    )
    return result
