"""Evaluate facing continuations and keep compact action sequences intact."""

import re

from ..model import require
from .sparse import fill

ACTION = re.compile(
    r"(?:(?:bonus|legendary|lair|villain|mythic) )?(?:actions?|reactions?|traits)(?:\s*\([^)]*\))?[.:]?",
    re.I,
)


def groups(source):
    """Group explicit stat blocks, and adjacent actions under their own label."""
    for _, _, seq in source.chapters:
        for i, block in enumerate(seq):
            if block.kind == "statblock":
                yield (block.src,)
            if block.kind not in {"h2", "h3", "body"} or not ACTION.fullmatch(
                getattr(block, "text", "").strip("* ")
            ):
                continue
            cluster = [block.src]
            for b in seq[i + 1 :]:
                if b.kind not in ("bullet", "number", "body", "quote") or ACTION.fullmatch(
                    getattr(b, "text", "").strip("* ")
                ):
                    break
                if (
                    b.kind == "body"
                    and not getattr(b, "text", "").startswith(("*", "_"))
                    and len(cluster) > 1
                ):
                    break
                cluster.append(b.src)
            if len(cluster) > 1:
                yield tuple(cluster)


def fractures(clusters, report):
    pages = report["sources"]
    cuts = set()
    for group in clusters:
        for key in group:
            if len(pages.get(key, ())) > 1:
                cuts.add((key, key))
        for x, y in zip(group, group[1:]):
            if pages.get(x) and pages.get(y) and pages[x][-1] != pages[y][0]:
                cuts.add((x, y))
    return cuts


def signature(book):
    """Use measured text depth on eligible pages only. Open feet are costly."""
    from .templates import components

    fixed = {n for i in book.d.locks for n in (int(i), int(i) + 1)}
    fixed.update(v["page"] for v in book.meta_art)
    depths = {
        p.number: fill(book, p)
        for p in book.pages
        if p.kind == "continuation"
        and p.number not in fixed
        and components(book.s, p.section).columns == 1
    }
    facing = {}
    open_feet = set()
    for left, right in zip(book.pages, book.pages[1:]):
        n = left.number
        if (
            n not in depths
            or n + 1 not in depths
            or left.chapter != right.chapter
            or left.section != right.section
        ):
            continue
        if depths[n] < 0.68:
            open_feet.add(n)
        if not n % 2:
            facing[n] = round(abs(depths[n] - depths[n + 1]), 4)
    return dict(
        facing=facing,
        open_feet=sorted(open_feet),
        imbalance=round(sum(max(0, v - 0.16) for v in facing.values()), 4),
    )


def improves(book, updated, edits, *, paired=False):
    before, after = signature(book), signature(updated)
    a, b = before["facing"], after["facing"]
    # Two balanced half pages can be a better result than a full left and
    # a few lines on the right. Across a turn, require a substantial
    # improvement to the shorter page and check both actual spreads below.
    turns = {edit["page"] - 1 for edit in edits}

    for n in set(after["open_feet"]) - set(before["open_feet"]):
        require(
            (
                (n in b and b[n] + 0.06 < a.get(n, 0))
                or (
                    not paired
                    and n % 2
                    and n in turns
                    and fill(updated, updated.pages[n]) > fill(book, book.pages[n]) + 0.12
                )
            )
            and min(fill(updated, updated.pages[i]) for i in (n - 1, n)) >= 0.5,
            "spread",
            "New open foot without a fuller facing page",
        )
    require(
        all(gap <= max(0.27, a.get(n, 0) + 0.001) for n, gap in b.items()),
        "spread",
        "Increased facing-page gap",
    )
    if paired:
        require(
            after["imbalance"] < before["imbalance"]
            and all(b.get(e["page"] - 1, 1) < a.get(e["page"] - 1, 0) - 0.06 for e in edits),
            "spread",
            "No clear facing-page improvement",
        )


def rebalance(current, attempt):
    """Consider whole groups across the gutter even above the short-page threshold."""
    from .sparse import candidates
    from .spreadedit import Edits

    book, report, _, base = current()
    before = signature(book)
    tested = 0
    for alternative in (0, 1):
        book, report, _, base = current()
        sig = signature(book)
        turns = {
            n + 1: fill(book, book.pages[n])
            for n, gap in sig["facing"].items()
            if gap > 0.24 and 0.5 <= fill(book, book.pages[n]) < fill(book, book.pages[n - 1])
        }
        if not turns:
            break
        choices = candidates(book, report, base, turns=turns)
        draft = base.model_copy(deep=True)
        draft.edits = draft.edits or Edits()
        changes = []
        for n, sources in choices:
            if len(draft.edits.breaks) >= 128:
                break
            if alternative >= len(sources):
                continue
            key = sources[alternative]
            draft.edits.breaks[key] = 0
            changes.append(
                dict(
                    page=n,
                    source=key,
                    code="facing_turn",
                    action="Balance facing text without separating action entries",
                )
            )
        if changes:
            tested += 1
            attempt(draft, changes, "facing")
    return dict(before=before, after=signature(current()[0]), tested=tested)
