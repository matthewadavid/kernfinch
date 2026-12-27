"""Try alternate paragraph breaks against a stable book, then roll back unsafe changes."""

from collections import Counter
from itertools import groupby

from ..model import LayoutError, require
from .paragraph import describe, quality, stats


def groups(rows):
    block = []
    for row in rows:
        if row["line"] == 1 and block:
            yield block
            block = []
        block.append(row)
    if block:
        yield block


def single_lines(rows):
    """One-line fragments of split paragraphs. Repeated source IDs can hold multiple paragraphs."""
    result = []
    for block in groups(rows):
        portions = [(pg, len(list(lines))) for pg, lines in groupby(block, lambda r: r["page"])]
        if len(portions) < 2:
            continue
        for page, count in portions:
            if count == 1:
                result.append(
                    dict(
                        source=block[0]["source"],
                        page=page,
                        kind="orphan" if page == portions[0][0] else "widow",
                    )
                )
    return result


def measures(rows):
    data = stats(rows)
    return {**data, "single_lines": single_lines(rows)}


def moved(e):
    """Paragraphs of three lines that left a column for want of one line, with that page."""
    return {v["source"]: v["page"] for v in e.events if v["kind"] == "paragraph_moved"}


def proposals(e):
    paragraphs = list(groups(e.typography))
    repeated = Counter(p[0]["source"] for p in paragraphs)
    short = moved(e)
    choices = []
    for block in paragraphs:
        src = block[0]["source"]
        if src in e.d.keep_breaks or repeated[src] > 1 or len(block) < 2:
            continue
        singles = single_lines(block)
        flags = quality(block)[0]
        if not (singles or flags or src in short):
            continue
        args = e.paragraph_args[src]
        if args[5]:
            continue  # Drop-cap geometry depends on its line count.
        choices.append((not (singles or src in short), -flags, src, args, block))
    for _, __, src, args, block in sorted(choices)[: e.d.repair_limit]:
        types = getattr(e, "appearances", {}).get(src.partition(":")[0], e.t)
        alt, reason = types.paragraph(*args, True)
        if reason == "optimized" and len(alt) < len(block):
            rows = describe(types, alt, args[1], args[2], src, reason)
            if quality(rows)[0] <= quality(block)[0] and not any(
                "single_word_end" in r["flags"] for r in rows
            ):
                yield src, "shorten"
        singles = single_lines(block)
        if singles or src in short:
            for amount in (0.985, 0.97, 0.96):
                yield src, ("leading", short.get(src, block[0]["page"]), amount)
        if singles:
            yield src, "keep"


def repair(e):
    initial = measures(e.typography)
    require(
        not set(e.d.keep_breaks) - e.sources.keys(),
        "paragraph",
        "Unknown protected source",
        sources=sorted(set(e.d.keep_breaks) - e.sources.keys()),
    )
    result = e.repairs = dict(before=initial, trials=[], selected={}, after=initial)
    if not e.d.repair or e.d.composer == "legacy" or not e.d.repair_limit:
        return
    anchors = e.anchors.copy()
    pages = len(e.pages)
    tables = {k: v["placements"] for k, v in e.tables.items()}
    current = initial
    short = len(moved(e))
    for src, mode in list(proposals(e)):
        if src in e.changes:
            continue
        if len(result["trials"]) >= e.d.repair_limit:
            break
        if isinstance(mode, tuple) and mode[1] in e.tighten:
            continue
        trial = dict(source=src, action=mode, accepted=False)
        result["trials"].append(trial)
        if isinstance(mode, tuple):
            e.tighten[mode[1]] = mode[2]
        e.changes[src] = mode
        try:
            e.pass_once(anchors)
            after = measures(e.typography)
            trial.update(
                pages=len(e.pages),
                flagged=after["flagged_lines"],
                single_lines=len(after["single_lines"]),
            )
            if len(e.pages) != pages or e.anchors != anchors:
                trial["reason"] = "Page count or destination moved"
            elif tables != {k: v["placements"] for k, v in e.tables.items()}:
                trial["reason"] = "Table rows moved"
            elif any(r not in current["single_lines"] for r in after["single_lines"]):
                trial["reason"] = "New isolated line"
            elif len(moved(e)) > short:
                trial["reason"] = "Another short paragraph left its column"
            elif after["flagged_lines"] > current["flagged_lines"]:
                trial["reason"] = "Additional typography flags"
            elif (
                len(after["single_lines"]) == len(current["single_lines"])
                and after["flagged_lines"] == current["flagged_lines"]
            ):
                if len(moved(e)) < short:
                    trial.update(accepted=True, reason="A short paragraph fits its column")
                else:
                    trial["reason"] = "No improvement"
            else:
                trial.update(accepted=True, reason="Fewer isolated or poorly spaced lines")
            if trial["accepted"]:
                current, short = after, len(moved(e))
        except LayoutError as exc:
            trial["reason"] = exc.detail["message"]
        if not trial["accepted"]:
            del e.changes[src]
            if isinstance(mode, tuple):
                del e.tighten[mode[1]]
    if result["trials"] and not result["trials"][-1]["accepted"]:
        e.pass_once(anchors)
    result.update(selected=dict(e.changes), after=measures(e.typography))
    require(e.anchors == anchors and len(e.pages) == pages, "repair", "Final pagination changed")
