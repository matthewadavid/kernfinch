"""Table column fitting shared by the edition and the core compositor.

A table is scored by how tall its rows are: for each row, its tallest cell plus a share
of every cell's lines, with small costs for hyphenated cell lines and short last words.
Column widths move between neighbours, in shrinking steps, while the score improves.
"""

import re

NUMERIC = re.compile(r"[-+−]?\d[\d,]*(?:\.\d+)?%?$")
STEPS = (9, 5, 3, 1.5)
MINIMUM = 29  # Narrowest column the search may produce, in points.


def auto_alignment(values):
    """Numbers align right, or on the decimal point when any has one; text aligns left."""
    values = [v for v in values if v]
    if values and all(NUMERIC.fullmatch(v) for v in values):
        return "decimal" if any("." in v for v in values) else "right"
    return "left"


def rule_weight(row):
    """Points, for the line under a row: heavier under the header."""
    return 0.85 if row == 0 else 0.32


def seed(minimum, typical, width):
    """Starting widths: each column's minimum (its longest word), plus a share of the rest
    weighted by its typical cell width. Returns (widths, minimum): when the minimums
    cannot all fit, every column's minimum becomes an equal share."""
    weights = [max(1, t) ** 0.55 for t in typical]
    if sum(minimum) > width * 0.94:
        minimum = [width * 0.66 / len(minimum)] * len(minimum)
    space = width - sum(minimum)
    widths = [base + space * weight / sum(weights) for base, weight in zip(minimum, weights)]
    return widths, minimum


def row_cost(occupancy):
    """occupancy: per row, the line count of each cell."""
    return sum(max(row) + 0.20 * sum(row) for row in occupancy)


def score(cost, excess, broken, short):
    return (cost + excess * 10000 + broken * 2.75 + short * 0.85, broken, short)


def natural(needs, width):
    """Each column as wide as its longest text needs, while there is room. Columns that need
    more than an even share of the rest divide it, and any width left over goes to all."""
    widths = [0.0] * len(needs)
    waiting = sorted(range(len(needs)), key=lambda j: needs[j])
    while waiting and needs[waiting[0]] <= width / len(waiting):
        j = waiting.pop(0)
        widths[j] = needs[j]
        width -= needs[j]
    for j in waiting or range(len(needs)):
        widths[j] += width / len(waiting or needs)
    return widths


def settle(widths, best, trial_score):
    """Optimise until no step in any size helps. Returns (best, widths)."""
    for _ in range(12):
        prior = best
        best, widths = optimise(widths, best, trial_score)
        if best == prior:
            break
    return best, widths


def optimise(widths, best, trial_score, minimum=MINIMUM, steps=STEPS):
    """Move width between columns while trial_score improves. Returns (best, widths)."""
    count = len(widths)
    for step in steps:
        candidates = [(best, widths)]
        for i in range(count):
            for j in range(count):
                if i == j or widths[i] - step < minimum:
                    continue
                trial = widths[:]
                trial[i] -= step
                trial[j] += step
                candidates.append((trial_score(trial), trial))
        best, widths = min(candidates, key=lambda pair: pair[0])
    return best, widths
