"""Propose reversible typography repairs, accepting only fully recomposed improvements."""

from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from ..model import LayoutError, require
from ..output import LOCK
from .builder import revise
from .chapterfit import coordinate, score, split_entries
from .critic import analyze
from .printpdf import compose_edition, draw
from .publication import impact
from .repair import single_lines
from .source import Picture
from .sparse import fill, light_turns, redistribute
from .spread import fractures, groups, improves
from .spread import rebalance as balance_facing
from .spreadedit import Edits, Story, story_keys


def findings(critique):
    return [(row["page"], note["code"]) for row in critique["pages"] for note in row["notes"]]


def evaluate(root, recipe):
    return rendered(*compose_edition(root, recipe.patch()))


def rendered(e, r):
    with TemporaryDirectory() as cache:
        data = BytesIO()
        draw(e, data, Path(cache))
        review = analyze(e, r, data.getvalue())
    return e, r, review


def heading_pairs(source):
    return {
        (a.src, b.src)
        for _, _, blocks in source.chapters
        for a, b in zip(blocks, blocks[1:])
        if a.kind in ("h2", "h3")
    }


def separated(pairs, report):
    pages = report["sources"]
    return {
        (a, b) for a, b in pairs if pages.get(a) and pages.get(b) and pages[a][-1] != pages[b][0]
    }


def options(e, r, critique, recipe, variant):
    """Use existing block IDs and geometry only. Never edit or import manuscript text."""
    d = recipe.model_copy(deep=True)
    d.edits = d.edits or Edits()
    edits = d.edits
    protected = {int(n) + j for n in e.d.locks for j in (0, 1)}
    eligible = story_keys(e.s)
    keep = {b for _, b in heading_pairs(e.s)}
    keep.update(key for cluster in groups(e.s) for key in cluster[1:])
    from .templates import components

    lengths = Counter(p.section for p in e.pages)
    literary = {b.key for _, b in e.s.headings if b.attr.get("family") == "literary"}
    changes = []
    for n, code in findings(critique):
        if n in protected:
            continue
        p = e.pages[n - 1]
        key = p.section
        operation = None
        prefer_spacing = (
            variant
            and key in eligible
            and (components(e.s, key).columns == 2 or (key in literary and lengths[key] > 2))
        )
        if code == "small_type" and p.kind == "toc" and not edits.toc_pt:
            edits.toc_pt = 7.3
            operation = "Enlarge chapter numbers in the contents"
        elif code == "feather":
            for art in r["direction"]:
                if art["page"] != n:
                    continue
                risk = (art.get("subject") or {}).get("risk", {}).get("after", {})
                if risk.get("feather", 0) <= 0.025:
                    continue
                slot = art["key"]
                pic = e.d.pictures.get(slot, Picture())
                edits.pictures[slot] = pic.model_copy(update={"edge": "hard"})
                operation = "Protect the illustration subject with a clean edge"
        elif code == "balance" and any(a.endswith("-stats") or "-stats-" in a for a in p.anchors):
            if n not in edits.balance_stats:
                edits.balance_stats.append(n)
                operation = "Repartition the two stat columns at a complete entry"
        elif (
            code == "short_page" and not prefer_spacing and n >= 2 and e.pages[n - 2].section == key
        ):
            previous = [
                t
                for t in e.typography
                if t["page"] == n - 1 and t["section"] == key and t["line"] == 1
            ]
            current = [t for t in e.typography if t["page"] == n]
            if previous:
                row = previous[-1]
                # Carry a whole paragraph when the opening fragment or closing line is very short.
                if (
                    len(previous) > 1
                    and (
                        row["baseline"] > e.limit - 65
                        or (
                            key in literary
                            and len(current) <= 4
                            and len(
                                [
                                    q
                                    for q in e.typography
                                    if q["page"] == n - 1 and q["source"] == row["source"]
                                ]
                            )
                            <= 3
                            and previous[-2]["baseline"] > p.story_top + p.story_height * 0.55
                        )
                    )
                    and current
                    and current[0]["source"] != row["source"]
                ):
                    row = previous[-2]
                src = row["source"]
                if (
                    src not in keep
                    and src not in e.d.keep_breaks
                    and src not in e.d.breaks
                    and row["baseline"] > p.story_top + 50
                ):
                    edits.breaks[src] = 0
                    operation = "Keep the final paragraph with the continuation"
                    if current and row["baseline"] > e.limit - 72 and len(current) <= 11:
                        for q in current:
                            name = q["source"]
                            if name not in e.d.keep_breaks:
                                edits.paragraph_leading[name] = min(
                                    22, round(max(e.d.leading * 1.15, 16.2), 1)
                                )
        if (
            code in ("density", "short_page")
            and not operation
            and key in eligible
            and variant
            and key not in edits.stories
        ):
            # Give the story more room between baselines. Preserve the original text measure
            # except for tightly fitted sections that can trade a few points of margin.
            lit = key in literary
            nominal = e.d.literary_leading if lit else e.d.leading
            scale = r["scales"].get(key, 1)
            increase = (0.4, 0.05, 0.8)[variant - 1] if lit else (2, 1, 2.5)[variant - 1]
            widen = 8 if lit and scale < 0.99 and variant == 1 and p.story_x >= 30 else 0
            offset = (
                12
                if not lit
                and any(
                    "-stats" in a
                    for prior in e.pages
                    if prior.section == key
                    for a in prior.anchors
                )
                else 0
            )
            edits.stories[key] = Story(
                x=p.story_x - widen / 2,
                y=p.story_top + offset,
                w=p.story_width + widen,
                h=p.story_height - offset,
                leading=round(min(24, nominal if widen else (nominal + increase) * scale), 4),
                scale=scale if widen else None,
            )
            operation = "Reflow the section with more line spacing"
        if operation:
            changes.append(dict(page=n, code=code, action=operation, section=key))
    return d, changes


def protect_groups(source, prior, after):
    clusters = list(groups(source))
    require(
        not fractures(clusters, after) - fractures(clusters, prior),
        "spread",
        "New split inside a stat block or action group",
    )


def safe(prior, after, old_rows, new_rows, plan, pairs=()):
    require(
        not separated(pairs, after) - separated(pairs, prior),
        "heading",
        "A heading lost its following block",
    )
    check = impact(plan, prior, after)
    require(
        check["ok"]
        and prior["inputs"] == after["inputs"]
        and prior["page_count"] == after["page_count"]
        and prior["anchor_pages"] == after["anchor_pages"]
        and prior["outline"] == after["outline"]
        and prior["references"] == after["references"]
        and prior["reference_targets"] == after["reference_targets"]
        and all(item in prior["below_300_ppi"] for item in after["below_300_ppi"])
        and set(prior["sources"]) == set(after["sources"]),
        "reflow",
        "Content, extent, navigation or preflight changed",
    )
    require(
        prior["tables"].keys() == after["tables"].keys()
        and all(
            t["placements"] == after["tables"][k]["placements"] for k, t in prior["tables"].items()
        ),
        "table",
        "Table rows moved",
    )
    require(
        [(a["key"], a["page"]) for a in prior["art"]]
        == [(a["key"], a["page"]) for a in after["art"]],
        "art",
        "Art moved",
    )
    require(
        check["flags"] <= check["flags_before"]
        and not any(x not in single_lines(old_rows) for x in single_lines(new_rows)),
        "quality",
        "New typography problem",
    )


def local_edits(e, report, original, base, remaining, refocus, step, skip, critique):
    """Try local paragraph changes when a whole-story adjustment would disturb the book."""
    draft = base.model_copy(deep=True)
    draft.edits = draft.edits or Edits()
    edits = draft.edits
    protected = {int(n) + j for n in e.d.locks for j in (0, 1)}
    changes = []
    locked = original.edits or Edits()
    keep = {b for _, b in heading_pairs(e.s)}
    keep.update(key for cluster in groups(e.s) for key in cluster[1:])
    for n, code in remaining:
        p = e.pages[n - 1]
        if n in protected or p.section in skip:
            continue
        key = p.section
        action = None
        if code == "balance" and key not in edits.stories and key in story_keys(e.s):
            # A repeated run of short, ragged lines can have too much white space
            # on one side on both recto and verso. Keep the line measure intact.
            group = {page.number for page in e.pages if page.section == key}
            offsets = [
                0.5 - critique["pages"][index - 1]["center"][0]
                for index, c in remaining
                if c == "balance" and index in group
            ]
            if (
                len(offsets) < 2
                or min(offsets) * max(offsets) <= 0
                or group & protected
                or any(a["page"] in group for a in report["art"])
            ):
                continue
            # Reserve an extra 3 pt at the binding and a 35 pt outside margin.
            inner = p.story_x - max(36, e.d.binding_mm * 72 / 25.4 + 3)
            outer = e.W - p.story_x - p.story_width - max(35, e.d.edge_mm * 72 / 25.4 + 3)
            if min(inner, outer) < 1:
                continue
            target = min(32, abs(sum(offsets) / len(offsets)) * e.W / 2)
            sign = 1 if offsets[0] > 0 else -1
            toward = min(target, inner)
            away = min(target, outer)
            shift = round(sign * (toward + away) / 2, 2)
            edits.stories[key] = Story(
                x=round(p.story_x + (away - toward) / 2, 2),
                y=p.story_top,
                w=p.story_width,
                h=p.story_height,
                leading=p.story_leading,
                shift=shift,
            )
            action = (
                "Optically align the short lines while preserving the measure and binding margin"
            )
        elif code == "crop" and refocus:
            for item in report["direction"]:
                if item["page"] != n or (item.get("subject") or {}).get("retained", 1) >= 0.97:
                    continue
                slot = item["key"]
                if slot in locked.pictures:
                    continue
                pic = e.d.pictures.get(slot, Picture())
                if pic.focus is not None:
                    continue
                # A proposed override only. Re-centering is opt-in even if the source has a focus.
                edits.pictures[slot] = pic.model_copy(update={"focus": [0.5, 0.5]})
                action = "Preview a centered crop against the original illustration"
        elif code in ("short_page", "sparse_page") and n >= 2 and n - 1 not in protected:
            previous = [
                t
                for t in e.typography
                if t["page"] == n - 1
                and t["section"] == key
                and t["line"] == 1
                and t["source"] not in keep
                and t["source"] not in e.d.keep_breaks
                and t["source"] not in e.d.breaks
                and t["baseline"] > p.story_top + p.story_height * 0.40
            ]
            if previous:
                share = 0.51 if code == "sparse_page" else 0.65
                row = min(
                    previous,
                    key=lambda t: abs(t["baseline"] - p.story_top - p.story_height * share),
                )
                # Replace only our own earlier attempt for this boundary.
                for prev in previous:
                    edits.breaks.pop(prev["source"], None)
                edits.breaks[row["source"]] = 0
                action = "Keep more complete paragraphs on the closing page"
        elif code == "density" and key not in locked.stories:
            lines = [t for t in e.typography if t["page"] == n]

            for t in lines:
                src = t["source"]
                if t["line"] != 1 or src in e.d.keep_breaks or src in locked.paragraph_leading:
                    continue
                lit = any(
                    b.attr.get("family") == "literary" and b.key == key for _, b in e.s.headings
                )
                nominal = p.story_leading or (
                    e.d.literary_leading if lit else e.d.leading
                ) * report["scales"].get(key, 1)
                edits.paragraph_leading[src] = round(min(24, nominal + step), 3)
                action = "Open the line spacing for paragraphs starting here"
        if action:
            changes.append(dict(page=n, code=code, action=action, section=key))
    return draft, changes


def rebalance(e, draft, review, added, allowed):
    """Respond to an off-center page introduced by moving a list or a short paragraph."""
    changed = []
    for n, code in added:
        page = e.pages[n - 1]
        key = page.section
        if code != "balance" or key not in allowed or key in (draft.edits.stories or {}):
            continue
        if key not in story_keys(e.s):
            continue
        center = review["pages"][n - 1]["center"][0]
        inset = round(min(32, page.story_width * 0.09, abs(center - 0.5) * e.W * 0.5), 1)
        if page.story_width - inset < 225:
            continue
        dx = inset if (center < 0.5) == bool(n % 2) else 0
        draft.edits.stories[key] = Story(
            x=page.story_x + dx,
            y=page.story_top,
            w=page.story_width - inset,
            h=page.story_height,
            leading=page.story_leading,
        )
        changed.append(
            dict(
                page=n,
                code=code,
                section=key,
                action="Rebalance the measure of a short-line section",
            )
        )
    return changed


def visual_pass(root, plan, *, refocus=False, remember=None):
    """No writes. The caller decides whether to apply the measured proposal."""
    require(plan.builder and plan.template.parts, "template", "Choose a book with page parents")
    plan = type(plan).model_validate(plan.patch())
    with LOCK:
        e, baseline, critique = evaluate(root, plan)
        if remember is not None:
            remember((e, baseline, critique))
        pairs = heading_pairs(e.s)
        before = Counter(findings(critique))
        result = dict(
            applied=False,
            original=plan.patch(),
            design=plan.patch(),
            before=sum(before.values()),
            after=sum(before.values()),
            trials=[],
            changes=[],
        )
        if not before:
            return result
        tested = set()
        best = None
        for variant in (1, 2, 4, 3, 0):
            # Prioritize local refinement if only one page still needs work.
            if variant == 2 and result["after"] == 1 and best and best[0].edits.stories:
                continue
            if variant == 4:
                # Without moving any locked pages, refine only the sections that still need air.
                if best is None:
                    continue
                draft, unresolved = best
                changes = list(result["changes"])
                for key in {
                    e.pages[n - 1].section
                    for n, code in unresolved
                    if code in ("density", "short_page")
                }:
                    if plan.edits and key in plan.edits.stories:
                        continue
                    frame = draft.edits.stories.get(key)
                    if not frame or not frame.leading:
                        continue
                    scale = baseline["scales"].get(key, 1)
                    current = frame.leading / scale
                    nominal = e.d.literary_leading
                    frame.leading = round(
                        min(
                            24,
                            scale * (nominal + 0.4 if current < nominal + 0.3 else current + 0.4),
                        ),
                        4,
                    )
            else:
                try:
                    draft, changes = options(e, baseline, critique, plan, variant)
                except (ValueError, LayoutError) as err:
                    result["trials"].append(dict(variant=variant, rejected=str(err)[:240]))
                    continue
            if not changes or draft.revision() in tested:
                continue
            tested.add(draft.revision())
            trial = dict(variant=variant)
            result["trials"].append(trial)
            try:
                new = revise(plan, draft)
                book, after, check = evaluate(root, new)
                safe(baseline, after, e.typography, book.typography, new, pairs)
                protect_groups(e.s, baseline, after)
                require(
                    not split_entries(book, after) - split_entries(e, baseline),
                    "quality",
                    "New split list entry",
                )
                remaining = Counter(findings(check))
                require(not remaining - before, "quality", "A new visual suggestion appeared")
                trial["remaining"] = sum(remaining.values())
                if trial["remaining"] < result["after"]:
                    best = (draft, remaining)
                    result.update(
                        applied=True,
                        design=new.patch(),
                        after=trial["remaining"],
                        changes=changes,
                        resolved=[dict(page=n, code=c) for n, c in (before - remaining).elements()],
                    )
                    if not remaining:
                        break
            except (ValueError, LayoutError) as err:
                trial["rejected"] = str(err)[:240]
        # A failed book-wide change should not prevent independent improvements.
        if not result["after"]:
            return result
        base, pending = best or (plan, before)
        skip = set()
        for step in (0.15, 0.05):
            trial = dict(variant="paragraphs", leading_increment=step)
            try:
                draft, extra = local_edits(
                    e, baseline, plan, base, pending, refocus, step, skip, critique
                )
                if not extra or draft.revision() in tested:
                    continue
                tested.add(draft.revision())
                result["trials"].append(trial)
                allowed = {edit["section"] for edit in extra}
                new = revise(plan, draft)
                book, after, check = evaluate(root, new)
                remaining = Counter(findings(check))
                if remaining - before:
                    fix = rebalance(book, draft, check, remaining - before, allowed)
                    if fix:
                        extra.extend(fix)
                        new = revise(plan, draft)
                        book, after, check = evaluate(root, new)
                        remaining = Counter(findings(check))
                if remaining - before:
                    skip.update(book.pages[n - 1].section for n, _ in remaining - before)
                    # Revert the whole offending section, preserving the other local fixes.
                    draft, extra = local_edits(
                        e, baseline, plan, base, pending, refocus, step, skip, critique
                    )
                    require(extra, "quality", "No independent improvement")
                    new = revise(plan, draft)
                    book, after, check = evaluate(root, new)
                    remaining = Counter(findings(check))
                safe(baseline, after, e.typography, book.typography, new, pairs)
                protect_groups(e.s, baseline, after)
                require(
                    not split_entries(book, after) - split_entries(e, baseline),
                    "quality",
                    "New split list entry",
                )
                require(not remaining - before, "quality", "A new visual suggestion appeared")
                trial["remaining"] = sum(remaining.values())
                if trial["remaining"] < result["after"]:
                    # Do not describe a break that has been superseded by a new one.
                    changes = [
                        a
                        for a in result["changes"]
                        if a["section"]
                        not in {
                            q["section"]
                            for q in extra
                            if q["code"] in ("sparse_page", "short_page")
                        }
                        or a["code"] != "short_page"
                    ]
                    result.update(
                        applied=True,
                        design=new.patch(),
                        after=trial["remaining"],
                        changes=changes + extra,
                        resolved=[dict(page=n, code=c) for n, c in (before - remaining).elements()],
                    )
                    base, pending = draft, remaining
                    if not remaining:
                        break
            except ValueError as err:
                trial["rejected"] = str(err)[:240]
        return result


def editorial_pass(root, plan, result, refocus, initial=None):
    """Try independent frame and story changes. Keep only measured improvements."""
    if result["applied"]:
        base = type(plan).model_validate(result["design"])
    else:
        base = plan
    book, prior, review = evaluate(root, base) if result["applied"] or not initial else initial
    seen = set()
    result["repeated_trials_skipped"] = 0
    result["editorial_before"] = review["editorial"]["counts"]
    result["editorial_after"] = result["editorial_before"]
    protected = {int(n) + i for n in book.d.locks for i in (0, 1)}
    pairs = heading_pairs(book.s)

    def risks(review):
        return Counter((x["code"], x["source"]) for x in review["editorial"]["findings"])

    def attempt(draft, edits, variant):
        nonlocal book, prior, review, base
        if not edits:
            return
        key = (base.revision(), draft.revision())
        if key in seen:
            result["repeated_trials_skipped"] += 1
            return
        seen.add(key)
        trial = dict(variant=variant)
        result["trials"].append(trial)
        try:
            new = revise(plan, draft)
            updated, after = compose_edition(root, new.patch())
            safe(prior, after, book.typography, updated.typography, new, pairs)
            require(
                not split_entries(updated, after) - split_entries(book, prior),
                "quality",
                "The change splits a previously intact list item",
            )
            from .quality import flow_review

            flow = flow_review(updated.s, after, updated.typography)
            require(
                not risks({"editorial": flow}) - risks(review), "quality", "New editorial problem"
            )
            protect_groups(book.s, prior, after)
            lighter = variant == "redistribute"
            if lighter or variant == "facing":
                improves(book, updated, edits, paired=variant == "facing")
            if variant == "facing":
                require(
                    light_turns(updated).keys() <= light_turns(book).keys(),
                    "spread",
                    "New short continuation",
                )
            if lighter:
                old, proposed = light_turns(book), light_turns(updated)
                require(
                    proposed.keys() < old.keys()
                    and all(proposed[n] >= old[n] for n in proposed)
                    and all(change["page"] not in proposed for change in edits)
                    and all(
                        fill(updated, updated.pages[change["page"] - 2])
                        >= (
                            0.42
                            if old[change["page"]] < 0.12
                            and updated.pages[change["page"] - 2].kind == "chapter"
                            else 0.5
                        )
                        for change in edits
                    ),
                    "quality",
                    "A short turn remains or moved to the preceding page",
                )
            updated, after, check = rendered(updated, after)
            remaining = Counter(findings(check))
            removed = Counter(findings(review)) - remaining
            require(
                not remaining - Counter(findings(review)) and not risks(check) - risks(review),
                "quality",
                "The proposal creates another review item",
            )
            require(
                lighter or variant == "facing" or removed or risks(review) - risks(check),
                "quality",
                "No measurable improvement",
            )
            require(
                all(after["sources"].get(key) == value for key, value in prior["sources"].items())
                if variant == "artwork"
                else True,
                "quality",
                "An illustration displaced copy",
            )
            trial["rank"] = score(
                updated, after, sum(risks(check).values()), sum(remaining.values()), edits
            )

            def commit():
                nonlocal book, prior, review, base
                trial["selected"] = True
                result.setdefault("resolved", []).extend(
                    dict(page=n, code=c) for n, c in removed.elements()
                )
                result["changes"].extend(edits)
                result.update(
                    applied=True,
                    design=new.patch(),
                    after=sum(remaining.values()),
                    editorial_after=check["editorial"]["counts"],
                )
                trial["remaining"] = result["after"]
                book, prior, review, base = updated, after, check, new

            if variant.startswith("chapters-"):
                trial["selected"] = False
                return trial, commit
            commit()
        except ValueError as err:
            trial["rejected"] = str(err)[:240]

    blocks = {b.src: (seq, n) for _, _, seq in book.s.chapters for n, b in enumerate(seq)}
    draft = base.model_copy(deep=True)
    draft.edits = draft.edits or Edits()
    optical = []
    for line in book.typography:
        if len(draft.edits.polish) >= 512:
            break
        key = line["source"]
        if (
            not line["flags"]
            or line["page"] in protected
            or key not in blocks
            or key in draft.edits.polish
            or key in book.d.keep_breaks
        ):
            continue
        seq, i = blocks[key]
        if seq[i].kind not in {"body", "number", "bullet", "quote"}:
            continue
        draft.edits.polish.append(key)
        optical.append(
            dict(
                code="spacing",
                page=line["page"],
                source=key,
                action="Refit compound words and rebalance tracking at the original line grid",
            )
        )
    attempt(draft, optical, "optical")
    if refocus:
        draft = base.model_copy(deep=True)
        draft.edits = draft.edits or Edits()
        edits = []
        count = Counter(a["key"] for a in prior["art"])
        for item in prior["direction"]:
            key = item["key"]
            if (
                not 210 <= item["ppi"] < 300
                or item["layout"] not in ("half", "plate")
                or item["page"] in protected
                or count[key] != 1
                or (plan.edits and key in plan.edits.pictures)
                or key in book.s.unstyled.pictures
            ):
                continue
            pic = draft.edits.pictures.get(key, book.d.pictures.get(key, Picture()))
            draft.edits.pictures[key] = pic.model_copy(update={"min_ppi": 300})
            edits.append(
                dict(
                    code="resolution",
                    page=item["page"],
                    asset=key,
                    action="Reduce the frame to 300 ppi using the original pixels",
                )
            )
        attempt(draft, edits, "artwork")

    def choose(options):
        winner, commit = min(options, key=lambda pair: pair[0]["rank"])
        commit()
        return dict(winner=winner["variant"], valid=len(options), rank=winner["rank"])

    for category in ("stranded_heading", "detached_lead", "isolated_list_item"):
        draft = base.model_copy(deep=True)
        draft.edits = draft.edits or Edits()
        edits = []
        for item in review["editorial"]["findings"]:
            if item["code"] != category or any(item["page"] + j in protected for j in (-1, 0, 1)):
                continue
            seq, i = blocks[item["source"]]
            if category == "isolated_list_item" and i and seq[i - 1].kind == seq[i].kind:
                i -= 1
            if i and seq[i - 1].kind == "body" and seq[i - 1].text.rstrip("* ").endswith(":"):
                i -= 1
            while i and seq[i - 1].kind in ("h2", "h3"):
                i -= 1
            b = seq[i]
            if (
                not i
                or seq[i - 1].kind == "section"
                or b.src in book.d.keep_breaks
                or b.src in book.d.breaks
            ):
                continue
            if b.kind in ("h2", "h3"):
                if b.src in draft.edits.heading_turns:
                    continue
                draft.edits.heading_turns.append(b.src)
            elif b.kind in ("body", "number", "bullet"):
                draft.edits.breaks[b.src] = 0
            else:
                continue
            edits.append(
                dict(
                    code=category,
                    page=item["page"],
                    source=b.src,
                    action="Keep the introduction or adjacent entries together at the page turn",
                )
            )
        prior_base = base
        attempt(draft, edits, category)
        if base is prior_base and len(edits) > 1:
            # A forced turn early in a chapter can invalidate every subsequent
            # edit. Retry isolated page turns from the back, bounding full proofs.
            by_key = {x["source"]: x for x in edits}
            candidates = list(reversed(list(by_key.values())))
            if len(candidates) > 5:
                candidates = [candidates[round(i * (len(candidates) - 1) / 4)] for i in range(5)]
            for change in candidates:
                key = change["source"]
                if not any(
                    r["page"] == change["page"] and r["code"] == category
                    for r in review["editorial"]["findings"]
                ):
                    continue
                local = base.model_copy(deep=True)
                local.edits = local.edits or Edits()
                if key in draft.edits.heading_turns:
                    if key in local.edits.heading_turns:
                        continue
                    local.edits.heading_turns.append(key)
                else:
                    if key in local.edits.breaks:
                        continue
                    local.edits.breaks[key] = 0
                attempt(local, [change], category + "-single")
    result["chapter_search"] = coordinate(
        lambda: (book, prior, review, base), attempt, budget=24, choose=choose
    )
    result["light_turns"] = redistribute(lambda: (book, prior, review, base), attempt)
    result["spread_balance"] = balance_facing(lambda: (book, prior, review, base), attempt)
    result["spread_balance"]["action_breaks"] = sorted(fractures(groups(book.s), prior))
    return result


def repair_plan(root, plan, *, refocus=False):
    from .paragraph import repair_cache

    with LOCK:
        token = repair_cache.set({})
        try:
            plan = type(plan).model_validate(plan.patch())
            snapshots = []
            result = visual_pass(root, plan, refocus=refocus, remember=snapshots.append)
            return editorial_pass(root, plan, result, refocus, initial=snapshots.pop())
        finally:
            repair_cache.reset(token)
