"""Agent and editor review. Measure the entire layout, including indirect reflow."""

from copy import deepcopy
from itertools import zip_longest

from ..model import LayoutError, digest, require
from ..output import LOCK
from .printpdf import compose_edition, position


def fingerprint(e, p):
    """Account for font scaling, final crops, feathering and all furniture."""
    lines = []
    for i, item in enumerate(p.box.ops):
        if item[0] == "line":
            lines.append([item, getattr(item[6], "factor", 1)])
        elif item[0] == "art":
            lines.append(
                [
                    item,
                    e.edges.get((p.number, i)),
                    position(e, item)[0],
                    e.d.paper_white.get(item[3]),
                ]
            )
        else:
            lines.append(item)
    return digest(lines)


def snapshot(e, report):
    return dict(pages=[fingerprint(e, p) for p in e.pages], report=report)


def compare(base, candidate, patch):
    original = base["report"]
    after = candidate["report"]
    require(original["inputs"] == after["inputs"], "stale", "Source changed during review")
    changed = [
        n for n, (a, b) in enumerate(zip_longest(base["pages"], candidate["pages"]), 1) if a != b
    ]
    targets = set()
    for data in (original, after):
        targets.update(a["page"] for a in data["art"] if a["key"] in patch.get("pictures", {}))
        for k, v in data["tables"].items():
            if k in patch.get("grids", {}):
                targets.update(v["placements"])
    implicit = (
        sorted(set(changed) - targets)
        if not patch.keys() - {"pictures", "grids", "base_revision"}
        else []
    )
    old = original["anchor_pages"]
    new = after["anchor_pages"]
    moved = [k for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
    tables = [
        k
        for k, t in original["tables"].items()
        if t["placements"] != after["tables"][k]["placements"]
    ]
    fixes = []
    low = {(t["key"], t["page"]): t["ppi"] for t in original["below_300_ppi"]}
    for a in after["below_300_ppi"]:
        if a["ppi"] < low.get((a["key"], a["page"]), 300):
            fixes.append(dict(kind="resolution", key=a["key"], page=a["page"], ppi=a["ppi"]))
    for a in after["direction"]:
        c = a.get("caption")
        if c and c["contrast"] is not None and c["contrast"] < 4.5:
            fixes.append(
                dict(kind="contrast", key=a["key"], page=a["page"], contrast=c["contrast"])
            )
    before = original["repairs"]["after"]
    now = after["repairs"]["after"]
    singles = [a for a in now["single_lines"] if a not in before["single_lines"]]
    flags = now["flagged_lines"] - before["flagged_lines"]
    clean = not (
        implicit
        or moved
        or tables
        or fixes
        or singles
        or flags > 0
        or after["issues"]
        or original["page_count"] != after["page_count"]
    )
    return dict(
        clear=clean,
        changed=changed,
        indirect=implicit,
        anchors=moved,
        tables=tables,
        page_count=after["page_count"],
        revision=after["revision"],
        flags_delta=flags,
        isolated_lines=singles,
        pictures=fixes,
        issues=after["issues"],
    )


def propose(original, after, design, findings):
    trial = deepcopy(design)
    reasons = []
    for issue in findings["pictures"]:
        key = issue["key"]
        if key not in trial.get("pictures", {}):
            continue
        controls = trial["pictures"][key]
        if issue["kind"] == "contrast" and controls.get("caption") != "panel":
            controls["caption"] = "panel"
            reasons.append(f"Put the caption for {key} on a panel to restore contrast.")
        if issue["kind"] == "resolution" and controls.get("zoom", 1) > 1:
            controls["zoom"] = original["design"]["pictures"].get(key, {}).get("zoom", 1)
            reasons.append(f"Restore the original zoom for {key} to protect image resolution.")
    if (
        findings["indirect"]
        or findings["tables"]
        or findings["anchors"]
        or findings["isolated_lines"]
    ):
        for key, grid in trial.get("grids", {}).items():
            a, b = original["tables"][key], after["tables"][key]
            if not a.get("regions") or len(a["regions"]) != len(b["regions"]):
                continue
            extra = max(
                (y["h"] - x["h"]) / (2 * len(y["heights"]))
                for x, y in zip(a["regions"], b["regions"])
            )
            if extra > 0:
                value = max(1.0, round(b["padding"] - extra - 0.005, 2))
                if value < b["padding"]:
                    grid["padding"] = value
                    reasons.append(
                        f"Reduce vertical padding on {key} to {value:g} pt to contain reflow."
                    )
    return trial, reasons


def review_revision(root, design=None):
    require(root is not None, "edition", "Start the server with --edition-root")
    require(design is None or isinstance(design, dict), "design", "Provide design overrides")
    with LOCK:
        base = snapshot(*compose_edition(root))
        initial = base["report"]
        result = dict(
            ok=not initial["issues"],
            revision=initial["revision"],
            pages=initial["page_count"],
            repairs=initial["repairs"],
            issues=initial["issues"],
            proposal=None,
        )
        if not design:
            return result
        patch = deepcopy(design)
        patch.setdefault("base_revision", initial["revision"])
        candidate = snapshot(*compose_edition(root, patch))
        check = result["check"] = compare(base, candidate, patch)
        result["ok"] = check["clear"]
        if not check["clear"]:
            trial, reasons = propose(initial, candidate["report"], patch, check)
            if reasons:
                try:
                    revised = snapshot(*compose_edition(root, trial))
                    retried = result["retry"] = compare(base, revised, trial)
                    if retried["clear"]:
                        result["proposal"] = dict(design=trial, reasons=reasons)
                except LayoutError as err:
                    result["retry_error"] = err.detail
        return result
