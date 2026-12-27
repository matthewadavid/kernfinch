"""Column optimization and indivisible row layout. No table is rasterized."""

from math import inf
from statistics import mean

from ..grid import MINIMUM, auto_alignment, natural, optimise, row_cost, seed, settle
from ..grid import score as grid_score
from ..model import LayoutError, require
from .type import Box, forced


def columns(t, rows, width, size):
    # Seed from the expected line length and the longest word. Move width
    # between neighbors if that lowers the row-height cost of the whole table.
    cols = list(zip(*rows, strict=True))
    padding = 8
    minimum = []
    weights = []
    for group in cols:
        longest = max(
            (t.width_of(word, size) for cell in group for word in cell.split()), default=0
        )
        typical = mean(t.width_of(s, size) for s in group)
        minimum.append(min(80, max(32, longest + padding)))
        weights.append(typical)
    widths, minimum = seed(minimum, weights, width)
    # On wide grids, preserve the measured width of short bold labels where
    # possible. A generic equal minimum can make a three-letter header overflow.
    if len(cols) > 10:
        natural = [
            max(
                20,
                padding
                + 0.1
                + max(
                    (
                        t.width_of(word, size if r else size * 0.92, "r" if r else "b")
                        for r, cell in enumerate(group)
                        for word in cell.split()
                    ),
                    default=0,
                ),
            )
            for group in cols
        ]
        if sum(natural) <= width:
            minimum = natural
            widths = [v + (width - sum(natural)) / len(cols) for v in natural]
    memo = {}

    def cost(trial):
        spans = []
        for index, w in enumerate(trial):
            k = (index, round(w, 4))
            if k not in memo:
                cells = [
                    t.wrap(
                        cell,
                        k[1] - padding,
                        size if r else size * 0.92,
                        "r" if r else "b",
                        0,
                        0,
                        "left",
                        0,
                        True,
                    )
                    for r, cell in enumerate(cols[index])
                ]
                # Any width that keeps such a word whole is better.
                memo[k] = [inf if forced(cell) else len(cell) for cell in cells]
            spans.append(memo[k])
        return sum(max(row) ** 1.12 + 0.10 * sum(row) for row in zip(*spans))

    score = cost(widths)
    for step in (12, 7, 4):
        for i in range(len(cols)):
            for j in range(len(cols)):
                if i == j or widths[i] - step < minimum[i]:
                    continue
                trial = widths[:]
                trial[i] -= step
                trial[j] += step
                try:
                    value = cost(trial)
                except LayoutError as error:
                    if error.detail["code"] != "measure":
                        raise
                    continue
                if value < score:
                    score = value
                    widths = trial
    return widths


def build_table(t, rows, w, size, striped):
    require(
        len(rows) > 1 and 1 <= len(rows[0]) <= 16 and len(set(map(len, rows))) == 1,
        "columns",
        "Rectangular data with a header required",
    )
    widths = columns(t, rows, w, size)
    result = []
    for r, cells in enumerate(rows):
        parts = []
        for text, width in zip(cells, widths):
            parts.append(
                t.text(
                    text,
                    width - 8,
                    size if r else size * 0.92,
                    size * 1.16,
                    "r" if r else "b",
                    "left",
                    t.d.ink if r else t.d.gilt,
                    hyphen=True,
                )
            )
        h = max(1, max(cell.h for cell in parts)) + 5
        box = Box(h)
        if r and striped and r % 2:
            box.rect(0, 0, w, h, t.d.pale)
        x = 0
        for part, width in zip(parts, widths):
            box.add(part, x + 4, 2.5)
            x += width
        box.rect(0, h - 0.4, w, 0.35 if r else 0.85, t.d.rule)
        result.append(box)
    return widths, result


def swatch(t, value, default):
    """A style colour: a hex value, a design colour name, or none."""
    if value is None:
        return default
    if value == "none":
        return None
    return value if value.startswith("#") else getattr(t.d, value)


def looks(t, look, rows):
    """Each cell's merged cell style, from the table style's groups, most specific last:
    header or body, then the column, the first column and the last row."""
    from .source import inherit

    count, last = len(rows[0]), len(rows) - 1
    columns = look.get("columns") or []
    require(len(columns) <= count, "table_style", "More column styles than columns", columns=count)
    plain = []
    for j in range(count):
        merged = {}
        for name in (look.get("body_cells"), columns[j] if j < len(columns) else None):
            if name:
                merged.update(inherit(t.d.cell_styles, name, "cell_style"))
        plain.append(merged)
    grid = []
    for r in range(len(rows)):
        line = []
        for j in range(count):
            if r == 0:
                names = [look.get("header_cells")]
            else:
                names = [
                    look.get("body_cells"),
                    columns[j] if j < len(columns) else None,
                    look.get("first_column") if j == 0 else None,
                    look.get("last_row") if r == last else None,
                ]
            merged = {}
            for name in names:
                if name:
                    merged.update(inherit(t.d.cell_styles, name, "cell_style"))
            line.append(merged)
        grid.append(line)
    return grid, plain


def face(cell, header):
    bold = cell.get("weight", "bold" if header else "regular") == "bold"
    italic = cell.get("italic", False)
    return ("b" if bold else "") + ("i" if italic else "") or "r"


def typeset(t, rows, w, size, source, hints, style=None, layout=None):
    """Solve the grid using measured fragments and available row heights.

    style names a table style; without one the design's table_style applies, if any, and
    without that the look that a page layout gives its tables. A grid set for this table's
    source line overrides the style field by field.
    """

    from .source import Grid, inherit
    from .type import plain

    name = style or t.d.table_style
    form = layout if layout and not name else {}
    look = inherit(t.d.table_styles, name, "table_style") if name else form.get("look", {})
    old, original = build_table(t, rows, w, size, t.d.band_rows)
    if t.d.table_mode == "legacy" and source not in t.d.grids and not look:
        return old, original, {}
    explicit = t.d.grids.get(source)
    grid = Grid(
        **{
            **{k: look[k] for k in ("header", "padding", "banded", "balance") if k in look},
            **({k: getattr(explicit, k) for k in explicit.model_fields_set} if explicit else {}),
        }
    )
    cells, columns = looks(t, look, rows)
    if form:
        cells[0] = [form["head"]] * len(rows[0])
    faces = [[face(c, not r) for c in row] for r, row in enumerate(cells)]
    cols = list(zip(*rows, strict=True))
    count = len(cols)
    require(
        not grid.widths or len(grid.widths) == count, "grid", "One width per column", source=source
    )
    require(
        grid.align is None or len(grid.align) == count,
        "grid",
        "One alignment per column",
        source=source,
    )
    alignment = []
    for j, group in enumerate(cols):
        values = [plain(s).strip() for s in group[1:] if s.strip()]
        # The body or column style sets a column's alignment unless the grid pins one.
        styled = columns[j].get("align")
        kind = grid.align[j] if grid.align else styled or hints[j]
        if kind == "auto":
            kind = auto_alignment(values)
        alignment.append(kind)
    pinned = grid.widths is not None
    preserve = (
        t.d.table_mode == "preserve" and not pinned and not grid.balance and grid.padding == 2.5
    )
    lead = size * 1.16
    limits = [round((b.h - 5) / lead) for b in original]
    memo = {}

    def suffix(cell):
        """The width of a number from its decimal point on."""
        _, sep, tail = plain(cell).partition(".")
        return t.width_of(sep + tail, size) if sep else 0

    # A decimal column holds its longest whole part and its longest fraction side by side.
    decimal = {}
    for j, group in enumerate(cols):
        if alignment[j] == "decimal" and len(group) > 1:
            most = max(suffix(cell) for cell in group[1:])
            decimal[j] = 8 + max(
                t.width_of(cell, size, faces[r][j]) + most - suffix(cell)
                for r, cell in enumerate(group[1:], 1)
            )

    def measure(j, span, cap):
        key = j, round(span, 4), cap
        if key in memo:
            return memo[key]
        breaks = short = 0
        cuts = 10 if span + 0.001 < decimal.get(j, 0) else 0
        heights = []
        for r, cell in enumerate(cols[j]):
            if not r and cap:
                cell = cell.upper()
            pts = size if r else size * (0.83 if cap else 0.92)
            track = 0.048 * size if not r and cap else 0
            layout = t.wrap(cell, round(span - 8, 4), pts, faces[r][j], 0, 0, "left", track, True)
            # Words cut at no syllable, that a wider column could keep whole.
            cuts += forced(layout)
            heights.append(len(layout))
            for parts, *_ in layout[:-1]:
                if parts[-1][-1][1].endswith("-"):
                    breaks += 1
            if len(layout) > 1 and len(layout[-1][0]) == 1:
                short += int(t.width(layout[-1][0][0], pts) < 0.36 * (span - 8))
        memo[key] = (heights, breaks, short, cuts)
        return memo[key]

    def score(ws, cap):
        try:
            metrics = [measure(j, length, cap) for j, length in enumerate(ws)]
        except LayoutError as exc:
            if exc.detail["code"] == "measure":
                return (1e12, 0, 0)
            raise
        occupancy = list(zip(*(m[0] for m in metrics)))
        excess = sum(max(0, max(a) - b) for a, b in zip(occupancy, limits)) if preserve else 0
        broken = sum(m[1] for m in metrics)
        short = sum(m[2] for m in metrics)
        cost = row_cost(occupancy) + 1e5 * sum(m[3] for m in metrics)
        if grid.balance:
            cost += 0.025 * sum((v - w / count) ** 2 for v in ws)
        return grid_score(cost, excess, broken, short)

    widths = [w * k / sum(grid.widths) for k in grid.widths] if pinned else old
    require(
        not pinned or min(widths) >= 26, "grid", "Column narrower than 26 points", source=source
    )
    cap = grid.header == "caps"
    initial = score(old, False)
    if grid.balance and not pinned:
        widths = [w / count] * count
    best = score(widths, cap)
    if not pinned:
        best, widths = optimise(widths, best, lambda trial: score(trial, cap))
        if t.d.table_mode == "flow" and not grid.balance:
            # Start again from the widths that the text needs. The steps above are small, and
            # a narrow column of numbers can be far from the width it began with.
            needs = [
                0.1
                + max(
                    decimal.get(j, 0),
                    *(
                        8 + t.width_of(cell.upper(), size * 0.83, faces[r][j], 0.048 * size)
                        if not r and cap
                        else 8 + t.width_of(cell, size if r else size * 0.92, faces[r][j])
                        for r, cell in enumerate(group)
                    ),
                )
                for j, group in enumerate(cols)
            ]
            start = natural([max(MINIMUM, need) for need in needs], w)
            again = settle(start, score(start, cap), lambda trial: score(trial, cap))
            # As good is better: the narrow columns take no more than they need.
            if again[0][0] < best[0] + (0.01 if sum(needs) > w else -0.01):
                best, widths = again
        if preserve and best[0] > initial[0] + 0.01:
            widths = old
            cap = False
            best = initial
    require(best[0] < 1e12, "grid", "Cannot fit these columns", source=source)
    for j, need in decimal.items():
        # Nobody asked for the points to align, so numbers without the room are set flush right.
        if hints[j] == "auto" and not (grid.align or columns[j].get("align")):
            if widths[j] + 0.001 < need:
                alignment[j] = "right"
    striped = grid.banded if grid.banded is not None else t.d.band_rows
    band = swatch(t, look.get("band"), t.d.pale)
    rule = swatch(t, look.get("rule"), t.d.rule)
    weights = (look.get("header_rule_weight", 0.85), look.get("rule_weight", 0.32))
    between = look.get("column_rule_weight") or 0
    result = []
    for r, row in enumerate(rows):
        parts = []
        for j, (cell, width) in enumerate(zip(row, widths)):
            align = alignment[j]
            # First-column, last-row and header styles can align their own cells.
            own = cells[r][j].get("align")
            if own and own != "decimal" and own != columns[j].get("align"):
                align = own
            end = 0
            if align == "decimal":
                align = "right"
                if r:
                    end = max(suffix(s) for s in cols[j][1:]) - suffix(cell)
                    require(
                        t.width_of(cell, size, faces[r][j]) + end <= width - 8 + 0.001,
                        "grid",
                        "Decimal data needs a wider column",
                        source=source,
                        column=j + 1,
                    )
            part = t.text(
                cell.upper() if not r and cap else cell,
                width - 8 - end,
                size if r else size * (0.83 if cap else 0.92),
                lead,
                faces[r][j],
                align,
                swatch(t, cells[r][j].get("color"), t.d.ink if r else t.d.gilt),
                track=0.048 * size if not r and cap else 0,
                hyphen=True,
            )
            parts.append(part)
        required = max(1, max(a.h for a in parts)) + 2 * grid.padding
        h = max(original[r].h, required) if preserve else required
        box = Box(h)
        if r and striped and r % 2 and band:
            box.rect(0, 0, w, h, band)
        if not r and form.get("fill"):
            box.rect(0, 0, w, h, form["fill"])
        x = 0
        for j, width in enumerate(widths):
            fill = swatch(t, cells[r][j].get("fill"), None)
            if fill:
                box.rect(x, 0, width, h, fill)
            x += width
        if between and rule:
            # Rules between columns run the full height of every row, header included.
            x = 0
            for width in widths[:-1]:
                x += width
                box.rect(x - between / 2, 0, between, h, rule)
        x = 0
        baseline = (h - max(item.h for item in parts)) / 2
        for cell, width in zip(parts, widths):
            box.add(cell, x + 4, baseline if r else h - cell.h - grid.padding)
            x += width
        weight = weights[1] if r else weights[0]
        if form:
            if not r and form.get("top"):
                box.rect(0, 0, w, form["top"], form["line"])
            if form.get("sides"):
                for x in (0, w - form["sides"]):
                    box.rect(x, 0, form["sides"], h, rule)
            last = r == len(rows) - 1
            weight = form.get("close", weight) if last else weight
            if weight:
                color = rule if r and not last else form["line"]
                box.rect(0, h - max(0.5, weight), w, weight, color)
        elif weight and rule:
            box.rect(0, h - 0.5, w, weight, rule)
        result.append(box)
    return (
        widths,
        result,
        dict(
            alignment=alignment,
            banded=striped,
            heading="caps" if cap else "plain",
            labels=rows[0],
            padding=grid.padding,
            balance=grid.balance,
            strategy="custom" if pinned else t.d.table_mode,
            before=dict(hyphens=initial[1], short=initial[2]),
            after=dict(hyphens=best[1], short=best[2]),
            candidates=len(memo),
            style=name,
            regions=[],
        ),
    )
