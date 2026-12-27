"""Find text pages left mostly empty by a forced page break.

Pages are measured from the native display list, so the check needs no rendered
proof. A page counts when it carries running text, ends less than half full, and
the next page in the same chapter starts because the layout demanded a new page
(a spread, panel page, statblock, handout, new section or parity blank) rather
than because the text overflowed. A short last page of a chapter is ordinary and
is not reported, and neither is the book's last text page, back matter or an index,
where each section conventionally starts its own page.
"""

TEXT = ("chapter", "continuation")
THRESHOLD = 0.5


def extent(op):
    """Bottom edge of one drawing op, in page points."""
    kind, x, y, *data = op
    if kind in ("rect", "art"):
        return y + (data[1] if kind == "rect" else data[2])
    if kind == "dot":
        return y + data[0]
    return y


def fill(e, p):
    """Share of the type area, top to bottom limit, that the page's content reaches.

    Running heads sit above the type area and folios below it. Thumb tabs fall
    inside it vertically but sit at the page edge, outside the text column.
    """
    top, limit = e.d.top, e.limit
    right = e.W - e.d.tab_width - 1
    bottom = top
    for op in p.box.ops:
        kind, x, y = op[:3]
        if kind not in ("line", "rect", "art", "dot") or not 0 < x < right:
            continue
        if top - 6 <= y <= limit + 6:
            bottom = max(bottom, min(extent(op), limit))
    return (bottom - top) / (limit - top)


def sparse_pages(e, threshold=THRESHOLD):
    sections = {b.key: b.attr for _, b in e.s.headings}
    found = []
    for p, nxt in zip(e.pages, e.pages[1:]):
        if p.kind not in TEXT or nxt.kind == "continuation" or nxt.chapter != p.chapter:
            continue
        if nxt.kind == "blank" and nxt is e.pages[-1]:
            continue  # A blank that ends the book forces nothing.
        a = sections.get(p.section, {})
        if a.get("family") == "back" or a.get("cols") == "2":
            continue
        share = fill(e, p)
        if share < threshold:
            found.append(
                dict(
                    page=p.number,
                    kind=p.kind,
                    section=p.section,
                    fill_pct=round(100 * share, 1),
                    next_page=nxt.number,
                    next_kind=nxt.kind,
                    action=(
                        "Add material to this section, move a short section next to it, "
                        "or reorder so the forced page starts after fuller text."
                    ),
                )
            )
    return found


def light_turns(book):
    """Measure short continuations separately from the forced-break diagnostic."""
    from .templates import components

    art = {item["page"] for item in book.meta_art}
    locked = {int(n) + offset for n in book.d.locks for offset in (0, 1)}
    rows = {}
    for left, right in zip(book.pages, book.pages[1:]):
        if (
            left.kind not in TEXT
            or right.kind != "continuation"
            or left.section != right.section
            or left.chapter != right.chapter
            or {left.number, right.number} & (locked | art)
            or components(book.s, right.section).columns != 1
        ):
            continue
        share = fill(book, right)
        if share < THRESHOLD:
            rows[right.number] = round(share, 4)
    return rows


def candidates(book, report, plan, *, turns=None):
    """Carry complete paragraphs across a turn, respecting anchored material."""
    from collections import defaultdict

    from .spread import groups
    from .spreadedit import Edits

    fixed = {key for group in groups(book.s) for key in group[1:]}
    if turns is None:
        turns = light_turns(book)
    edits = plan.edits or Edits()
    blocked = set(book.d.keep_breaks) | set(book.d.breaks) | set(edits.heading_turns)
    starts = defaultdict(dict)
    for line in book.typography:
        if line["line"] == 1 and line["page"] + 1 in turns:
            starts[line["page"]][line["source"]] = line["baseline"]
    seqs = {b.src: (seq, i) for _, _, seq in book.s.chapters for i, b in enumerate(seq)}
    locations = report["sources"]
    offers = []
    for number, share in sorted(turns.items(), key=lambda row: (row[1], row[0])):
        left = book.pages[number - 2]
        height = left.story_height
        full = fill(book, left)
        # A one-line overrun can leave less than one page of total ink.
        # Reserve more than half for the continuation and allow a slightly
        # shorter opener, including its title, in that specific case.
        tiny = left.kind == "chapter" and share < 0.12
        if full + share < (0.95 if tiny else 1.07):
            continue
        # Across a page turn, protect the depth of the previous spread.
        goal = 0.46 if tiny else (full + share) / 2
        if left.kind == "continuation" and left.number % 2 and full >= 0.68:
            goal = max(goal, 0.735)
        options = []
        for source, baseline in starts[number - 1].items():
            if (
                source not in seqs
                or source not in book.paragraph_args
                or source in blocked
                or source in fixed
            ):
                continue
            seq, i = seqs[source]
            if seq[i].kind not in ("body", "bullet", "number") or not i:
                continue
            prior = seq[i - 1]
            if prior.kind in ("h2", "h3", "section") or prior.text.rstrip("* ").endswith(":"):
                continue
            if locations.get(source) not in ([number - 1], [number - 1, number]):
                continue
            # Leave fixed tables and anchored content in place.
            for b in seq[i:]:
                if number - 1 not in locations.get(b.src, ()):
                    break
                if b.kind in ("art", "table") or b.key or b.src in blocked:
                    break
            else:
                b = None
            if b and number - 1 in locations.get(b.src, ()):
                continue
            fraction = (baseline - left.story_top) / height
            if (0.44 if tiny else 0.51) <= fraction < min(0.93, full + share - 0.48):
                options.append((abs(goal - fraction), source))
        if options:
            offers.append((number, [src for _, src in sorted(options)[:2]]))
    return offers


def redistribute(current, attempt, budget=10):
    """Try groups first, then split failed groups to isolate a constrained turn."""
    from .spreadedit import Edits

    book, report, _, plan = current()
    initial = light_turns(book)
    choices = candidates(book, report, plan)
    queue = [[n for n, _ in choices]] if choices else []
    tested = 0
    while queue and tested < budget:
        book, report, _, base = current()
        live = dict(candidates(book, report, base))
        group = [n for n in queue.pop(0) if n in live]
        if not group:
            continue
        for index in range(1 if len(group) > 1 else len(live[group[0]])):
            draft = base.model_copy(deep=True)
            draft.edits = draft.edits or Edits()
            changes = []
            for n in group:
                if len(draft.edits.breaks) >= 128:
                    break
                key = live[n][index]
                draft.edits.breaks[key] = 0
                changes.append(
                    dict(
                        page=n,
                        source=key,
                        code="light_turn",
                        action="Move a complete paragraph to balance the two pages",
                    )
                )
            if not changes or tested >= budget:
                break
            tested += 1
            attempt(draft, changes, "redistribute")
            if current()[3] is not base:
                break
        if len(group) > 1 and current()[3] is base:
            mid = len(group) // 2
            queue.extend([group[:mid], group[mid:]])
    return dict(before=initial, after=light_turns(current()[0]), tested=tested)
