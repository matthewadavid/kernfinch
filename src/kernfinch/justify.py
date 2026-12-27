"""Line-quality rules shared by the edition's paragraph composer and the core one.

Word space is measured as a ratio of the font's natural space: 1 is natural, below 1
is tighter, above 1 looser. These functions score one line and the step between two
adjacent lines. Lower is better. Both composers add them along a path of breaks.
"""

LINE_COST = 8  # Every line costs something, so fewer lines win when all else is equal.
HYPHEN_COST = 9
SPACE_MIN = 0.84  # Tightest word space allowed, as a ratio of the natural space.
SPACE_MAX = 2.35  # Loosest before a line is left ragged instead.
HYPHEN_LIMIT = 1  # Consecutive hyphenated lines allowed.


def spacing_cost(ratio):
    """Tight spaces cost more than loose ones; very loose spaces cost more again."""
    cost = 34 * (ratio - 1) ** 2 if ratio >= 1 else 185 * (ratio - 1) ** 2
    return cost + 90 * max(0, ratio - 1.6) ** 2


def ending_cost(fill, gaps):
    """A paragraph's last line: a lone word or a very short line reads badly."""
    return (1200 if not gaps else 0) + max(0, 0.28 - fill) * 115


def lone_word_cost(fill):
    """A line holding one word that is not the paragraph's end."""
    return 400 + 500 * (1 - min(1, fill))


def fitness(ratio, end=False):
    """Tight (-1), normal (0) or loose (1). Adjacent lines should not jump two classes."""
    return -1 if ratio < 0.90 else 1 if ratio > 1.45 and not end else 0


def transition_cost(streak, fit, previous):
    """Consecutive hyphens and a jump from tight to loose between neighbouring lines."""
    return (60 if streak > 1 else 0) + (7 if abs(fit - previous) == 2 else 0)
