"""Search design settings for a book that meets a goal, without writing anything.

The core's fit tries frame heights and ranks the smallest clean change. This does the
same for a book: it composes every combination of the candidate values in memory and
ranks those that meet the goal by how little they change."""

from itertools import product

from ..model import LayoutError, Model, require
from .printpdf import compose_edition
from .source import Source

LIMIT = 48


class Goal(Model):
    pages: int | None = None  # exactly this many pages
    max_pages: int | None = None
    min_pages: int | None = None
    clean: bool = False  # no composition issues and no flagged lines


def measure(root, design):
    e, report = compose_edition(root, design)
    return {
        "pages": len(e.pages),
        "issues": len(report["issues"]),
        "flagged_lines": report["typography"]["flagged_lines"],
    }


def meets(goal, result):
    return (
        (goal.pages is None or result["pages"] == goal.pages)
        and (goal.max_pages is None or result["pages"] <= goal.max_pages)
        and (goal.min_pages is None or result["pages"] >= goal.min_pages)
        and (not goal.clean or (result["issues"] == 0 and result["flagged_lines"] == 0))
    )


def fit(root, goal, settings):
    """goal: {pages|max_pages|min_pages, clean}. settings: {name: [values]} from the design
    schema, at most 48 combinations. Returns the current result and ranked candidates."""
    goal = Goal.model_validate(goal)
    require(
        any(v is not None for v in (goal.pages, goal.max_pages, goal.min_pages)) or goal.clean,
        "goal",
        "Give pages, max_pages, min_pages or clean",
    )
    require(isinstance(settings, dict) and settings, "settings", "Give {setting: [values]}")
    require(
        all(isinstance(v, list) and v for v in settings.values()),
        "settings",
        "Each setting needs a list of values to try",
    )
    require(
        not {"fonts", "hand_font", "style", "hierarchy"} & set(settings),
        "settings",
        "Try numeric or on/off settings here; choose styles with layout_edition_styles",
    )
    names = sorted(settings)
    combos = list(product(*(settings[k] for k in names)))
    require(len(combos) <= LIMIT, "settings", f"At most {LIMIT} combinations", given=len(combos))
    now = Source(root).design.model_dump()
    unknown = [k for k in names if k not in now]
    require(not unknown, "settings", "Unknown design settings", unknown=unknown)
    current = measure(root, None)
    ranked = []
    for values in combos:
        change = {k: v for k, v in zip(names, values) if v != now[k]}
        try:
            result = measure(root, change)
        except LayoutError as exc:
            ranked.append({"change": change, "error": exc.detail["code"]})
            continue
        except ValueError as exc:  # A value the design does not allow.
            ranked.append({"change": change, "error": str(exc).splitlines()[-2].strip()})
            continue
        size = sum(
            abs(v - now[k]) / max(abs(now[k]), 1)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and now[k] is not None
            else 1
            for k, v in change.items()
        )
        ranked.append(
            {"change": change, "meets": meets(goal, result), **result, "size": round(size, 4)}
        )
    ranked.sort(
        key=lambda r: (
            "error" in r,
            not r.get("meets"),
            len(r["change"]),
            r.get("size", 0),
            r.get("flagged_lines", 0),
        )
    )
    best = next((r for r in ranked if r.get("meets")), None)
    return {
        "current": {**current, "meets": meets(goal, current)},
        "best": best,
        "candidates": ranked[:12],
        "tried": len(combos),
        "apply": "Nothing was written. Set the best change in system.json with "
        "layout_edition_write to keep it.",
    }
