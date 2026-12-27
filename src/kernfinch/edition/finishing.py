"""Single-column proof finishing. Try independent turns together and reject regressions."""

from collections import defaultdict

from ..model import LayoutError, require
from .quality import flow_review
from .sparse import candidates, fill, light_turns, sparse_pages
from .spread import fractures, groups


def review(book):
    return flow_review(
        book.s, dict(sources=book.sources, page_count=len(book.pages)), book.typography
    )


def signals(book):
    return {(r["source"], r["code"]) for r in review(book)["findings"]}


def proposals(book):
    from .chapterfit import choices

    plan = book.s.recipe
    layout = dict(sources=book.sources, scales=book.used_scale)
    observations = review(book)
    for turns in choices(book, layout, dict(editorial=observations), plan).values():
        for t in turns:
            yield t.page, t.before, 0, t.code, t.source
    lines = defaultdict(list)
    for row in book.typography:
        lines[row["source"]].append(row)
    for item in observations["findings"]:
        if item["code"] in {"widow", "orphan"}:
            key = item["source"]
            if lines[key]:
                yield lines[key][0]["page"], key, 0, item["code"], key

    # Unlike whole-paragraph moves, a measured interior break can also rescue a
    # short continuation when its previous page is one long paragraph.
    offers = dict(candidates(book, layout, plan))
    for n, share in sorted(light_turns(book).items()):
        if n in offers:
            yield n - 1, offers[n][0], 0, "rebalance", offers[n][0]
            continue
        left = book.pages[n - 2]
        target = (fill(book, left) + share) / 2
        possible = []
        for key, rows in lines.items():
            if rows[0]["page"] != n - 1 or rows[-1]["page"] > n or key not in book.paragraph_args:
                continue
            for cut, row in enumerate(rows[2:-1], 2):
                depth = (row["baseline"] - left.story_top) / left.story_height
                if row["page"] == n - 1 and 0.54 < depth < 2 * target - 0.5:
                    possible.append((abs(target - depth), key, cut))
        if possible:
            _, key, cut = min(possible)
            yield n - 1, key, cut, "rebalance", key


def invariants(book):
    return (
        len(book.pages),
        book.anchors,
        book.outline,
        book.refs,
        set(book.sources),
        {k: v["placements"] for k, v in book.tables.items()},
        [(p.number, op[3]) for p in book.pages for op in p.box.ops if op[0] == "art"],
        book.footnotes,
    )


def finish(book):
    log = book.finishing = dict(selected=[], trials=0)
    if not book.d.finish_pages or not hasattr(book.s, "recipe"):
        return
    from .intent import protected_sections

    reserved = protected_sections(book.s)
    fixed = (
        set(book.d.keep_breaks)
        | set(book.d.breaks)
        | set(book.changes)
        | book.turn_before
        | book.line_turns.keys()
    )
    groups_to_keep = list(groups(book.s))
    baseline = invariants(book)
    prior = book.anchors.copy()
    occupied = set()
    batch = []
    for page, key, cut, kind, target in proposals(book):
        if key in fixed or {page, page + 1} & occupied or page < 1 or page >= len(book.pages):
            continue
        if book.sources.get(key, [None])[0] != page:
            continue
        a, b = book.pages[page - 1 : page + 1]
        if a.section in reserved:
            continue
        if b.kind != "continuation" or a.section != b.section or a.chapter != b.chapter:
            continue
        from .templates import components

        if components(book.s, a.section).columns != 1 or any(p.notes for p in (a, b)):
            continue
        occupied.update((page, page + 1))
        batch.append(dict(page=page, source=key, cut=cut, kind=kind, target=target))
    queue = [batch] if batch else []
    while queue and log["trials"] < 8:
        changes = queue.pop(0)
        pages = {v["page"] + i for v in changes for i in (0, 1)}
        old = book.sources
        before = signals(book)
        prior_cuts = fractures(groups_to_keep, dict(sources=old))
        short = {r["page"] for r in sparse_pages(book)}
        light = light_turns(book)
        flags = sum(bool(r["flags"]) for r in book.typography)
        log["trials"] += 1
        for change in changes:
            if change["cut"]:
                book.line_turns[change["source"]] = change["cut"]
            else:
                book.turn_before.add(change["source"])
        try:
            book.pass_once(prior)
            require(invariants(book) == baseline, "finish", "Navigation or fixed content changed")
            require(
                all(
                    loc == old[src] or (set(loc) | set(old[src])) <= pages
                    for src, loc in book.sources.items()
                ),
                "finish",
                "Other pages moved",
            )
            require(
                not fractures(groups_to_keep, dict(sources=book.sources)) - prior_cuts,
                "finish",
                "Group split",
            )
            after = signals(book)
            sparse = {r["page"] for r in sparse_pages(book)}
            now = light_turns(book)
            require(
                after <= before
                and sparse <= short
                and now.keys() <= light.keys()
                and sum(bool(r["flags"]) for r in book.typography) <= flags,
                "finish",
                "New page or type concern",
            )
            require(
                all(
                    (
                        v["page"] + 1 not in now
                        if v["kind"] == "rebalance"
                        else (v["target"], v["kind"]) in before - after
                    )
                    for v in changes
                ),
                "finish",
                "Keep only measured improvements",
            )
            log["selected"].extend(changes)
        except LayoutError:
            for v in changes:
                book.turn_before.discard(v["source"])
                book.line_turns.pop(v["source"], None)
            book.pass_once(prior)
            if len(changes) > 1:
                split = len(changes) // 2
                queue.extend((changes[:split], changes[split:]))

    from .pagination import carry, coordinate

    coordinate(book)
    carry(book)
