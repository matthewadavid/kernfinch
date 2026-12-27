"""Coordinate paragraph and table turns. A trial can move complete rows locally."""

from collections import Counter

from ..model import LayoutError, require
from .finishing import invariants, review, signals
from .sparse import fill, light_turns, sparse_pages
from .spread import fractures, groups
from .templates import components


def candidates(book):
    """Try to recover the last line first, then balance short table continuations."""
    for item in review(book)["findings"]:
        key, kind = item["source"], item["code"]
        if kind not in {"widow", "orphan", "detached_lead", "isolated_list_item"}:
            continue
        n = book.sources[key][0]
        if kind == "isolated_list_item":
            yield n - 1, key, kind, None
        yield n, key, kind, None
    light = light_turns(book)
    for key, table in book.tables.items():
        if table.get("split_rows") or table.get("balance"):
            continue
        for first, last in zip(table["regions"], table["regions"][1:]):
            n = first["page"]
            if last["page"] != n + 1 or n + 1 not in light or first["last"] - first["first"] < 2:
                continue
            # Use measured heights rather than assuming equal rows.
            a, b = book.pages[n - 1 : n + 1]
            delta = (fill(book, a) - fill(book, b)) * a.story_height / 2
            sizes = first["heights"][1:]
            distance, take = min(
                (abs(delta - sum(sizes[-j:])), j) for j in range(1, len(sizes) - 1)
            )
            if distance < delta:
                yield n, key, "table_balance", first["last"] - take + 1


def fixed(book):
    n, anchors, outline, refs, blocks, _, art, notes = invariants(book)
    return n, anchors, outline, refs, blocks, art, notes


def row_moves(before, after, area):
    require(before.keys() == after.keys(), "row", "Table removed")
    changes = []
    for key, t in before.items():
        u = after[key]
        a, b = t["placements"], u["placements"]
        require(
            t["headers"] == u["headers"]
            and len(a) == len(b) == t["rows"]
            and b == sorted(b)
            and t.get("split_rows") == u.get("split_rows"),
            "row",
            "Table headers, count, order or split rows changed",
        )
        if a == b:
            continue
        # Do not touch tall, cut rows. Every segment must retain two data rows.
        require(
            not t.get("split_rows") and min(Counter(b).values()) >= 2,
            "row",
            "Unsafe table continuation",
        )
        for i, (left, right) in enumerate(zip(a, b, strict=True), 1):
            if left != right:
                require(
                    {left, right} <= area and abs(left - right) == 1, "row", "Distant row moved"
                )
                changes.append(dict(source=key, row=i, before=left, after=right))
    return changes


def fence(book, n, protected):
    """Hold the next continuation at its previous paragraph or line break."""
    if n + 2 > len(book.pages) or book.pages[n + 1].kind != "continuation":
        return None
    key = next((k for k, v in book.sources.items() if n + 2 in v), None)
    if (
        key not in book.paragraph_args
        or key in protected
        or key in book.turn_before
        or key in book.line_turns
        or key in book.changes
    ):
        return None
    seen = book.sources[key]
    if seen[0] == n + 2:
        return (key, 0)
    if seen == [n + 1, n + 2]:
        lines = [r for r in book.typography if r["source"] == key]
        count = sum(r["page"] == n + 1 for r in lines)
        if 2 <= count <= len(lines) - 2:
            return (key, count)
    return None


def coordinate(book):
    """Search disjoint windows in batches, with rollback on any new defect."""
    log = book.finishing
    log["joint_trials"] = 0
    log["rejected"] = []
    protected = set(book.d.keep_breaks) | set(book.d.breaks)
    edits = book.s.recipe.edits
    if edits:
        protected.update(edits.heading_turns)
        protected.update(edits.paragraph_leading)
    blocked = {n for key in protected for n in book.sources.get(key, [])}
    blocked.update(
        p.number for p in book.pages if p.notes or any(op[0] == "art" for op in p.box.ops)
    )
    from .intent import protected_sections

    reserved = protected_sections(book.s)
    planned = []
    occupied = set()
    for n, source, kind, turn in sorted(
        candidates(book), key=lambda a: a[2] not in {"widow", "orphan"}
    ):
        if n <= 0 or n >= len(book.pages) or n in occupied or source in protected:
            continue
        a = book.pages[n - 1]
        if a.kind not in ("chapter", "continuation") or components(book.s, a.section).columns != 1:
            continue
        if a.section in reserved:
            continue
        area = {n}
        for p in book.pages[n : n + 4]:
            if p.chapter != a.chapter or p.section != a.section or p.kind != "continuation":
                break
            area.add(p.number)
        if len(area) < 2 or area & (blocked | occupied):
            continue
        occupied.update(area)
        guard = fence(book, n, protected) if not turn and n + 2 in area else None
        planned.append(
            dict(page=n, source=source, kind=kind, turn=turn, window=sorted(area), fence=guard)
        )
    if not planned:
        return
    batches = [planned]
    anchors = book.anchors.copy()
    spans = list(groups(book.s))
    while batches and log["joint_trials"] < 8:
        batch = batches.pop(0)
        area = {n for change in batch for n in change["window"]}
        original = fixed(book)
        before = signals(book)
        sources, tables = book.sources, book.tables
        cuts = fractures(spans, dict(sources=sources))
        light = light_turns(book)
        sparse = {r["page"] for r in sparse_pages(book)}
        flags = Counter(r["source"] for r in book.typography if r["flags"])
        log["joint_trials"] += 1
        for move in batch:
            if move["turn"]:
                book.table_turns[move["source"], move["page"]] = move["turn"]
            else:
                book.recover_space.add(move["page"])
                if move["fence"]:
                    key, cut = move["fence"]
                    if cut:
                        book.line_turns[key] = cut
                    else:
                        book.turn_before.add(key)
        try:
            book.pass_once(anchors)
            require(
                fixed(book) == original, "joint", "Navigation, art, notes or pagination changed"
            )
            require(
                all(
                    loc == sources[key] or (set(loc) | set(sources[key])) <= area
                    for key, loc in book.sources.items()
                ),
                "joint",
                "A change left its window",
            )
            moved = row_moves(tables, book.tables, area)
            require(fractures(spans, dict(sources=book.sources)) <= cuts, "joint", "A group split")
            new = signals(book)
            now = light_turns(book)
            require(
                new <= before
                and now.keys() <= light.keys()
                and {r["page"] for r in sparse_pages(book)} <= sparse
                and Counter(r["source"] for r in book.typography if r["flags"]) <= flags,
                "joint",
                "New layout or editorial finding",
            )
            for move in batch:
                gain = (
                    move["page"] + 1 not in now
                    if move["turn"]
                    else (move["source"], move["kind"]) in before - new
                )
                require(gain, "joint", "No measured gain")
                move["row_moves"] = [r for r in moved if r["before"] in move["window"]]
                move["method"] = "table_break" if move["turn"] else "recover_space"
            log["selected"].extend(batch)
        except LayoutError as err:
            log["rejected"].append(
                dict(pages=[v["page"] for v in batch], reason=err.detail["message"])
            )
            for move in batch:
                book.table_turns.pop((move["source"], move["page"]), None)
                book.recover_space.discard(move["page"])
                if move["fence"]:
                    key = move["fence"][0]
                    book.turn_before.discard(key)
                    book.line_turns.pop(key, None)
            book.pass_once(anchors)
            if len(batch) > 1:
                half = len(batch) // 2
                batches.extend([batch[:half], batch[half:]])


def carry(book):
    """After spacing trials, move a stranded introduction and fit the receiving page."""
    from .chapterfit import choices
    from .intent import protected_sections

    layout = dict(sources=book.sources, scales=book.used_scale)
    options = choices(book, layout, dict(editorial=review(book)), book.s.recipe)
    log = book.finishing
    log["carry_trials"] = 0
    protected = protected_sections(book.s)
    blocked = set(book.d.keep_breaks) | set(book.d.breaks) | set(book.changes)
    edits = book.s.recipe.edits
    if edits:
        blocked.update(edits.heading_turns)
        blocked.update(edits.paragraph_leading)
    fences = {v["fence"][0]: v for v in log["selected"] if v.get("fence") and not v["fence"][1]}
    for group in options.values():
        for t in group:
            n = t.page
            if n < 1 or n >= len(book.pages) or t.before in blocked or t.before in book.line_turns:
                continue
            area = {n, n + 1}
            a, b = book.pages[n - 1 : n + 1]
            if (
                a.section != b.section
                or a.chapter != b.chapter
                or b.kind != "continuation"
                or a.section in protected
                or components(book.s, a.section).columns != 1
                or any(p.notes or any(op[0] == "art" for op in p.box.ops) for p in (a, b))
                or any(area.intersection(book.sources.get(k, [])) for k in blocked)
            ):
                continue
            old = book.sources
            if old[t.before] != [n] or (t.source, t.code) not in signals(book):
                continue
            # A previous automatic fence may itself start at the first bullet.
            # Move only our own fence, never a requested break.
            first = next((k for k, v in old.items() if n + 1 in v), None)
            lift = first if first in fences and first in book.turn_before else None
            turns, space = book.turn_before.copy(), book.recover_space.copy()
            before = invariants(book)
            issues = signals(book)
            spans = list(groups(book.s))
            cuts = fractures(spans, dict(sources=old))

            def risks():
                return (
                    set(light_turns(book)),
                    {v["page"] for v in sparse_pages(book)},
                    Counter(v["source"] for v in book.typography if v["flags"]),
                )

            prior = risks()
            for tighten in (False, True):
                if log["carry_trials"] >= 8:
                    return
                if tighten and n + 1 in space:
                    continue
                log["carry_trials"] += 1
                book.turn_before.discard(lift)
                book.turn_before.add(t.before)
                if tighten:
                    book.recover_space.add(n + 1)
                try:
                    book.pass_once(before[1].copy())
                    now = signals(book)
                    require(
                        invariants(book) == before
                        and now < issues
                        and (t.source, t.code) not in now
                        and all(
                            loc == old[k] or (set(loc) | set(old[k])) <= area
                            for k, loc in book.sources.items()
                        )
                        and fractures(spans, dict(sources=book.sources)) <= cuts
                        and all(x <= y for x, y in zip(risks(), prior, strict=True)),
                        "carry",
                        "Could not keep this group on the same two pages",
                    )
                except LayoutError:
                    book.turn_before = turns.copy()
                    book.recover_space = space.copy()
                    book.pass_once(before[1].copy())
                    continue
                if lift:
                    fences[lift]["fence"] = (t.before, 0)
                log["selected"].append(
                    dict(
                        page=n,
                        source=t.before,
                        target=t.source,
                        kind=t.code,
                        method="carry",
                        recover=tighten,
                        cut=0,
                    )
                )
                break
