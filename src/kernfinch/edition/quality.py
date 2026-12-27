"""Source-aware reading checks and pre-pagination illustration budgets."""

from collections import Counter
from math import ceil

from ..model import digest, require
from ..output import LOCK
from ..pictures import open_picture, whole
from .book import Edition
from .repair import single_lines
from .source import Picture, Source
from .templates import bind


def read_cue(block):
    text = block.text.casefold().strip(" *_:").replace("-", " ")
    return block.kind in {"body", "quote"} and text in {
        "read aloud",
        "read or paraphrase",
        "read aloud to the players",
        "read to the players",
    }


def flow_review(source, report, lines):
    """Count affected pages once. Keep each independent observation and its source ID."""
    locations = report["sources"]
    items = []

    def add(page, code, src, reason, action):
        items.append(
            dict(page=page, code=code, source=src, reason=reason, action=action, level="review")
        )

    for _, _, blocks in source.chapters:
        for i, b in enumerate(blocks):
            pp = locations.get(b.src)
            if not pp:
                continue
            after = blocks[i + 1] if i + 1 < len(blocks) else None
            if (
                read_cue(b)
                and after
                and after.kind in {"body", "quote", "read-aloud"}
                and (other := locations.get(after.src))
                and pp[-1] != other[0]
            ):
                add(
                    pp[-1],
                    "detached_cue",
                    b.src,
                    "A reading cue is separated from its passage.",
                    "Keep the cue with the opening lines.",
                )
            if b.kind in ("section", "h2", "h3"):
                if not after or after.kind == "section":
                    if b.kind != "section" or b.attr.get("family", "") in ("", "literary"):
                        add(
                            pp[-1],
                            "empty_heading",
                            b.src,
                            "This heading has no following body block.",
                            "Confirm a deliberate divider or supply the missing material.",
                        )
                elif (
                    b.kind != "section"
                    and (other := locations.get(after.src))
                    and pp[-1] != other[0]
                ):
                    add(
                        pp[-1],
                        "stranded_heading",
                        b.src,
                        "The next block begins on a different page.",
                        "Keep the heading with the first paragraph.",
                    )
            if b.kind not in ("bullet", "number") or (i and blocks[i - 1].kind == b.kind):
                continue
            group = []
            for a in blocks[i:]:
                if a.kind != b.kind:
                    break
                group.append(a)
            if len(group) < 2:
                continue
            if b.kind == "number":
                for c in group[1:]:
                    if "typed" in c.attr:
                        add(
                            locations.get(c.src, pp)[0],
                            "list_sequence",
                            c.src,
                            f"Written as {c.attr['typed']}, printed as {c.attr.get('label')}",
                            "Correct the numbers, or put <!-- new list --> above the item to "
                            "start a new list with its own number.",
                        )
            if len(group) >= 3:
                for edge, other, first in [
                    (group[0], group[1], True),
                    (group[-1], group[-2], False),
                ]:
                    pages = locations.get(edge.src, [])
                    adjacent = locations.get(other.src, [])
                    if len(pages) == 1 and adjacent and pages[0] != adjacent[0 if first else -1]:
                        add(
                            pages[0],
                            "isolated_list_item",
                            edge.src,
                            "The list leaves one item alone across a page turn.",
                            "Keep two complete entries together where space allows.",
                        )
        for a, b in zip(blocks, blocks[1:]):
            if (
                a.kind == "body"
                and a.text.rstrip("* ").endswith(":")
                and b.kind in ("bullet", "number", "table")
            ):
                if (
                    locations.get(a.src)
                    and locations.get(b.src)
                    and locations[a.src][-1] != locations[b.src][0]
                ):
                    add(
                        locations[a.src][-1],
                        "detached_lead",
                        a.src,
                        "A list or table starts after the page turn.",
                        "Keep the introduction with the first entry.",
                    )
    for row in single_lines(lines):
        add(
            row["page"],
            row["kind"],
            row["source"],
            "A single line of a paragraph sits across a page turn.",
            "Review the paragraph break on both pages.",
        )
    affected = sorted({x["page"] for x in items})
    return dict(
        checked_pages=report["page_count"],
        clear_pages=report["page_count"] - len(affected),
        clear_percent=round(100 * (1 - len(affected) / report["page_count"]), 1),
        pages=affected,
        counts=dict(Counter(x["code"] for x in items)),
        findings=items,
    )


def preflight(source, plan=None, ppi=300):
    """Use native layout selection and source pixels without paginating or drawing pages."""
    require(type(ppi) is int and 72 <= ppi <= 600, "resolution", "Use 72 to 600 ppi")
    with LOCK:
        s = Source(source)
        if plan:
            bind(s, plan)
        e = Edition(s)
        items = []
        for b in s.art:
            key = b.attr["slot"]
            src = s.asset(key)
            with open_picture(src, formats=["JPEG", "PNG"]) as im:
                iw, ih = im.size
                require(iw * ih < 36000000, "pixels", "Use a picture under 36 megapixels", key=key)
            whole(src)
            role = e.layouts.get(b.src, b.attr["layout"])
            pic = e.d.pictures.get(key, Picture())
            w, h = e.w, e.H - e.d.top - e.d.bottom
            known = True
            if role == "half":
                w -= 2 * pic.inset
                h = max(182, min(e.H * 0.335, w * ih / iw))
            elif role == "plate":
                w = (
                    min(e.W - 2 * max(e.d.binding_mm * 72 / 25.4 + 2, (e.W - w) / 2 - 6), w + 12)
                    - 2 * pic.inset
                )
                h = min(w * ih / iw, e.H * 0.70, e.H - 173)
                w = min(w, h * iw / ih)
            elif role in ("spread", "opener", "frontispiece"):
                guard = pic.overscan_mm
                if guard is None:
                    guard = (
                        e.d.spread_overscan_mm
                        if role == "spread" and e.d.spread_overscan_mm is not None
                        else e.d.overscan_mm
                    )
                w = (2 * e.W + 2 * e.b if role == "spread" else e.W + e.b) + 2 * guard * 72 / 25.4
                h = e.H + 2 * e.b + 2 * guard * 72 / 25.4
            elif role == "portrait":
                w = e.W + 2 * e.b
                h = max(222 + e.b, min(e.H * 0.35, w * ih / iw))
            else:
                known = False
            estimate = min(iw / w, ih / h) * 72 / pic.zoom
            needs = known and estimate < ppi
            required = [ceil(side * ppi * pic.zoom / 72) for side in (w, h)]
            action = "Verify at final placement."
            if needs:
                action = (
                    f"Supply at least {required[0]} × {required[1]} pixels at the proposed crop."
                )
                if role in ("half", "plate"):
                    action += f" Alternatively reduce both frame dimensions to {estimate / ppi:.1%} or less."
            if not known:
                action = (
                    "This role needs a composed frame. Check effective resolution in the proof."
                )
            items.append(
                dict(
                    slot=key,
                    source=b.src,
                    role=role,
                    pixels=[iw, ih],
                    sha256=digest(src.read_bytes()),
                    max_mm=[round(x * 25.4 / ppi, 2) for x in (iw, ih)],
                    estimated_ppi=round(estimate, 1) if known else None,
                    required_pixels=required if known else None,
                    warning=needs,
                    action=action,
                )
            )
        return dict(
            target_ppi=ppi,
            placements=len(items),
            warnings=sum(i["warning"] for i in items),
            unknown=sum(i["estimated_ppi"] is None for i in items),
            items=items,
            scope="Source artwork before pagination. Final cropping, captions and selected frames can change effective resolution.",
        )


def fitted_frame(x, y, w, h, iw, ih, spec, role):
    if not spec.min_ppi:
        return x, y, w, h
    require(role in ("half", "plate"), "resolution", "Keep bleed and structural artwork full size")
    ratio = min(1, 72 * min(iw / w, ih / h) / spec.zoom / spec.min_ppi)
    require(
        ratio >= 0.70, "resolution", "Replace the original image before reducing the frame further"
    )
    return x + w * (1 - ratio) / 2, y + h * (1 - ratio) / 2, w * ratio, h * ratio
