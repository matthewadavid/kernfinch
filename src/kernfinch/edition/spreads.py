"""Bounded search over facing page breaks, respecting existing publication locks."""

from ..model import LayoutError, require
from .flow import HEADINGS, TAGLINE, is_label
from .repair import measures


def optimize(e):
    before = measures(e.typography)
    stats = e.spreads = dict(enabled=e.d.facing, trials=[], selected=[], review=[])
    if not e.d.facing:
        return
    anchors = dict(e.anchors)
    tables = {k: v["placements"][:] for k, v in e.tables.items()}
    images = [(p.number, q[3]) for p in e.pages for q in p.box.ops if q[0] == "art"]
    count = len(e.pages)
    quotes = []
    body = set()
    headed = []
    for _, _, blocks in e.s.chapters:
        for over, a, b in zip([None, *blocks], blocks, blocks[1:]):
            text = a.text.strip()
            tagline = over and over.kind in HEADINGS and TAGLINE.fullmatch(text)
            leads_in = a.kind in ("body", "quote") and (text.endswith(":") or tagline)
            if a.kind in HEADINGS or is_label(a) or leads_in:
                headed.append((a.src, b.src))
            if a.kind != "body":
                continue
            body.add(a.src)
            if b.kind in ("read-aloud", "quote", "dm"):
                quotes.append((a.src, b.src))

    def split():
        return {(a, b) for a, b in quotes if e.sources[a][-1] != e.sources[b][0]}

    def parted():
        """Headings that end a page while the block after them starts the next."""
        return {
            (a, b)
            for a, b in headed
            if a in e.sources and b in e.sources and e.sources[a][-1] != e.sources[b][0]
        }

    def fill(n):
        p = e.pages[n - 1]
        return max(0, min(1, (p.y - e.d.top) / (e.limit - e.d.top)))

    def penalty(n):
        # Favor complete paragraphs, then even feet on facing text pages.
        subjects = [s for s in body if n in e.sources[s] and n + 1 in e.sources[s]]
        return round(
            abs(fill(n) - fill(n + 1)) * 100
            + len(subjects) * 9
            + sum(80 for a, b in split() if e.sources[b][0] == n + 1),
            3,
        )

    def paired(n):
        return (
            1 <= n < count
            and n % 2 == 0
            and all(
                p.kind in ("chapter", "continuation", "portrait")
                # In two columns a paragraph sent on ends its column early, not its page.
                and not p.paired
                for p in e.pages[n - 1 : n + 1]
            )
        )

    block_ids = set(e.sources)
    candidates = []
    for a, b in quotes:
        n = e.sources[b][0] - 1
        if (a, b) in split() and paired(n):
            candidates.append((n, a, "keep quotation or note"))
    for event in e.events:
        if event["kind"] != "paragraph_split":
            continue
        n, src = event["page"], event["source"]
        if paired(n) and src in body and fill(n) - fill(n + 1) > 0.20:
            candidates.append((n, src, "balance paragraph"))
    stats["before"] = [dict(source=a, following=b) for a, b in sorted(split())]
    for n, src, goal in candidates[:12]:
        if src in getattr(e.d, "breaks", {}) or src in e.d.keep_breaks or src in e.turn_before:
            continue
        original = penalty(n)
        outside = {s: p for s, p in e.sources.items() if set(p) - {n, n + 1}}
        separated = split()
        orphans = parted()
        trial = dict(left=n, right=n + 1, source=src, goal=goal, before=original, accepted=False)
        stats["trials"].append(trial)
        e.turn_before.add(src)
        try:
            e.pass_once(anchors)
            require(
                len(e.pages) == count and e.anchors == anchors,
                "spread",
                "Pagination or location changed",
            )
            require(
                {k: v["placements"] for k, v in e.tables.items()} == tables,
                "spread",
                "Table rows moved",
            )
            require(
                [(p.number, q[3]) for p in e.pages for q in p.box.ops if q[0] == "art"] == images,
                "spread",
                "Picture placement changed",
            )
            require(
                set(e.sources) == block_ids
                and all(e.sources.get(k) == v for k, v in outside.items())
                and all(set(p) <= {n, n + 1} for k, p in e.sources.items() if k not in outside),
                "spread",
                "Changed another spread",
            )
            require(not split() - separated, "spread", "New detached quotation or note")
            require(not parted() - orphans, "spread", "A heading would be left at a page foot")
            after = measures(e.typography)
            require(
                not any(i not in before["single_lines"] for i in after["single_lines"])
                and after["flagged_lines"] <= before["flagged_lines"],
                "spread",
                "Type quality regressed",
            )
            trial["after"] = penalty(n)
            require(trial["after"] + 2 < original, "spread", "Insufficient improvement")
            trial["accepted"] = True
            stats["selected"].append(src)
            before = after
        except LayoutError as exc:
            e.turn_before.remove(src)
            trial["reason"] = exc.detail["message"]
            e.pass_once(anchors)
    stats["review"] = [
        dict(source=a, following=b, page=e.sources[b][0]) for a, b in sorted(split())
    ]
    stats["after"] = before
