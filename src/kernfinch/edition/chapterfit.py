"""Search coordinated page turns across chapters without changing manuscript text."""

from collections import defaultdict
from dataclasses import dataclass

from .spreadedit import Edits


@dataclass
class Turn:
    chapter: str
    page: int
    code: str
    source: str
    before: str
    heading: bool
    leading: dict
    gentle: dict | None = None


def choices(book, report, review, plan):
    """Choose the first legal break and an alternative that recovers space above the turn."""
    locked = {int(n) + j for n in book.d.locks for j in (0, 1)}
    edits = plan.edits or Edits()
    locations = report["sources"]
    known = {b.src: (name, seq, i) for name, _, seq in book.s.chapters for i, b in enumerate(seq)}
    lines = defaultdict(lambda: defaultdict(list))
    for line in book.typography:
        lines[line["page"]][line["source"]].append(line["baseline"])
    groups = defaultdict(list)
    protected = set(book.d.keep_breaks) | set(book.d.breaks) | set(edits.heading_turns)
    for item in review["editorial"]["findings"]:
        key = item["source"]
        code = item["code"]
        if (
            code not in ("isolated_list_item", "detached_lead", "stranded_heading")
            or key not in known
        ):
            continue
        name, seq, i = known[key]
        trailing = code == "isolated_list_item" and i > 0 and seq[i - 1].kind == seq[i].kind
        n = item["page"] - int(trailing)
        if n < 1 or {n - 1, n, n + 1} & locked:
            continue
        if trailing:
            i -= 1
        if i and seq[i - 1].kind == "body" and seq[i - 1].text.rstrip("* ").endswith(":"):
            i -= 1
        while i and seq[i - 1].kind in ("h2", "h3"):
            i -= 1
        first = seq[i]
        # The same list may cross a heading or a short introductory paragraph.
        if first.src in protected or key in protected:
            continue
        prior = book.pages[n - 1]
        leading = {}
        gentle = {}
        for src, baselines in lines[n].items():
            if (
                src not in known
                or known[src][0] != name
                or src in protected
                or src in edits.paragraph_leading
                or locations.get(src) != [n]
                or src not in book.paragraph_args
            ):
                continue
            size = book.paragraph_args[src][2]
            step = (
                (baselines[1] - baselines[0])
                if len(baselines) > 1
                else (
                    prior.story_leading or book.d.leading * report["scales"].get(prior.section, 1)
                )
            )
            if not 11.1 < step <= 24:
                continue
            target = round(max(11.0, step * 0.955, size * 1.12 + 0.01), 3)
            if target < step - 0.02:
                leading[src] = target
                gentle[src] = round((step + target) / 2, 3)
        if first.kind not in ("body", "number", "bullet", "h2", "h3"):
            continue
        groups[name].append(
            Turn(name, n, code, key, first.src, first.kind in ("h2", "h3"), leading, gentle)
        )
    return groups


def propose(plan, group, mode):
    draft = plan.model_copy(deep=True)
    draft.edits = draft.edits or Edits()
    edits = draft.edits
    changes = []
    for turn in group:
        if mode in ("recover", "gentle"):
            if mode == "gentle" and not turn.gentle:
                continue
            if not turn.leading or len(set(edits.paragraph_leading) | turn.leading.keys()) > 512:
                continue
            edits.paragraph_leading.update(turn.gentle if mode == "gentle" else turn.leading)
            action = (
                "Recover up to 2.25% of line spacing"
                if mode == "gentle"
                else "Recover up to 4.5% of line spacing before the turn"
            )
        elif turn.heading:
            if turn.before in edits.heading_turns or len(edits.heading_turns) >= 128:
                continue
            edits.heading_turns.append(turn.before)
            action = "Carry the heading and its first entries together"
        else:
            if turn.before in edits.breaks or len(edits.breaks) >= 128:
                continue
            edits.breaks[turn.before] = 0
            action = "Turn before the full list introduction or final pair"
        changes.append(
            dict(
                source=turn.source,
                chapter=turn.chapter,
                code=turn.code,
                page=turn.page,
                action=action,
            )
        )
    return draft, changes


def split_entries(book, report):
    return {
        b.src
        for _, _, seq in book.s.chapters
        for b in seq
        if b.kind in ("bullet", "number") and len(report["sources"].get(b.src, [])) > 1
    }


def score(book, report, risk_count, notes, edits):
    """Compare continuity and facing text baselines before the cost of a change."""
    ends = defaultdict(float)
    for line in book.typography:
        n = line["page"]
        ends[n] = max(ends[n], line["baseline"])
    balance = sum(abs(ends[n] - ends[n + 1]) for n in ends if not n % 2 and n + 1 in ends)
    return (
        risk_count + notes,
        len(split_entries(book, report)),
        risk_count,
        sum(len(p) > 1 for p in report["sources"].values()),
        round(balance, 2),
        len(edits),
    )


def coordinate(current, attempt, budget=12, choose=None):
    """Recompose competing variants from the same base before accepting a winner."""
    book, report, review, base = current()
    groups = choices(book, report, review, base)
    turns = [t for group in groups.values() for t in group]
    result = dict(chapters=len(groups), turns=len(turns), tested=0, accepted=0, rounds=[])
    queue = [turns] if turns else []
    # With a selection callback, reserve trials for isolated turns. A rejected
    # heading in an unrelated chapter must not veto every possible solution.
    if choose and len(turns) > 1:
        queue.extend([[turn] for turn in reversed(turns)])
    seen = set()
    while queue and result["tested"] < budget:
        batch = queue.pop(0)
        book, report, review, base = current()
        live = {
            (t.source, t.code): t
            for seq in choices(book, report, review, base).values()
            for t in seq
        }
        batch = [live[t.source, t.code] for t in batch if (t.source, t.code) in live]
        if not batch:
            continue
        options = []
        for mode in ("gentle", "recover", "carry"):
            if result["tested"] >= budget:
                break
            draft, changes = propose(base, batch, mode)
            if not changes:
                continue
            key = draft.revision()
            if key in seen:
                continue
            seen.add(key)
            result["tested"] += 1
            option = attempt(draft, changes, "chapters-" + mode)
            if option is not None:
                options.append(option)
        if choose and options:
            result["rounds"].append(choose(options))
        if current()[3] is not base:
            result["accepted"] += 1
        if len(batch) > 1:
            mid = len(batch) // 2
            divisions = [
                i for i in range(1, len(batch)) if batch[i].chapter != batch[i - 1].chapter
            ]
            cut = min(divisions, key=lambda i: abs(i - mid), default=mid)
            queue.extend([batch[cut:], batch[:cut]])
    return result
