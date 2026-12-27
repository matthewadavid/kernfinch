"""Local paperback geometry proofs. Never infer vendor acceptance from a PDF box check."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.lib.units import mm

from ..model import digest, require
from ..pictures import open_picture
from .printpdf import draw, position

PROFILES = {
    "bookvault": dict(
        name="BookVault",
        bleed_mm=3.0,
        gutter_bleed=True,
        spine_min=None,
        guide="https://help.bookvault.app/hubfs/Guide%20To%20PDFs%20-%20Digital%20Version%20.pdf?hsLang=en#page=5",
    ),
    "kdp": dict(
        name="KDP · premium color",
        bleed_mm=3.175,
        gutter_bleed=False,
        spine_min=80,
        guide="https://kdp.amazon.com/en_US/help/topic/G201953020",
    ),
    "ingram": dict(
        name="IngramSpark · perfect bound",
        bleed_mm=3.175,
        gutter_bleed=False,
        spine_min=48,
        guide="https://www.ingramspark.com/hubfs/downloads/file-creation-guide.pdf",
    ),
}


def media(trim, bleed, gutter, n):
    left = bleed if gutter or n % 2 == 0 else 0
    right = bleed if gutter or n % 2 else 0
    return [float(x) + v for x, v in zip(trim, [-left, -bleed, right, bleed], strict=True)]


def contains(outer, inner):
    return all(
        (a - b) * sign <= 0.01 for a, b, sign in zip(outer, inner, [1, 1, -1, -1], strict=True)
    )


def within(a, b):
    return all(abs(float(x) - float(y)) < 0.01 for x, y in zip(a, b, strict=True))


def sheet_pdf(source, trim, count, profile):
    """Keep tagged trim coordinates and original content. Clip only *outside* trim."""
    doc = PdfReader(BytesIO(source))
    require(len(doc.pages) == count, "printer", "Interior page count changed")
    result = PdfWriter()
    for n, pg in enumerate(doc.pages, 1):
        box = pg.trimbox
        require(
            not pg.rotation and within([box.width, box.height], [v * mm for v in trim]),
            "printer",
            "Check page trim",
            page=n,
        )
        bounds = media(box, profile["bleed_mm"] * mm, profile["gutter_bleed"], n)
        require(
            all(contains(v, bounds) for v in (pg.mediabox, pg.cropbox, pg.bleedbox)),
            "printer",
            "Insufficient bleed",
            page=n,
        )
        page = result.add_page(pg, excluded_keys=["/Annots"])
        page.mediabox = page.cropbox = page.bleedbox = RectangleObject(bounds)
    buf = BytesIO()
    result.write(buf)
    data = buf.getvalue()
    check = PdfReader(BytesIO(data))
    require(len(check.pages) == count, "printer", "Missing pages")
    for n, page in enumerate(check.pages, 1):
        target = media(
            doc.pages[n - 1].trimbox, profile["bleed_mm"] * mm, profile["gutter_bleed"], n
        )
        require(
            not page.get("/Annots")
            and within(page.trimbox, doc.pages[n - 1].trimbox)
            and all(within(box, target) for box in (page.mediabox, page.cropbox, page.bleedbox)),
            "printer",
            "Exported page geometry changed",
            page=n,
        )
    return data


def art_bleed(e, profile):
    """Widen clipping paths only where the placed image already covers the new cut."""
    b = profile["bleed_mm"] * mm
    clips = {}
    checks = []
    blocked = set()
    for page in e.pages:
        n = page.number
        for index, op in enumerate(page.box.ops):
            if op[0] != "art":
                continue
            _, x, y, key, w, h, mode, *_ = op
            # Read trim-relative positions with the ORIGINAL composition bleed.
            # The gutter is removed for three-edge printers, never manufactured.
            left = profile["gutter_bleed"] or n % 2 == 0
            right = profile["gutter_bleed"] or n % 2 == 1
            sides = [
                left and x <= 0.001,
                y <= 0.001,
                right and x + w >= e.W - 0.001,
                y + h >= e.H - 0.001,
            ]
            if not any(sides):
                continue
            if b <= e.b + 0.001 and all(
                not used or depth >= b - 0.001
                for used, depth in zip(sides, [-x, -y, x + w - e.W, y + h - e.H], strict=True)
            ):
                continue
            (u, v, iw, ih), ppi = position(e, op)
            available = [-u, -v, u + iw - e.W, v + ih - e.H]
            mask = (page.number, index) in e.edges and e.edges[page.number, index]
            supported = mode in ("leaf_left", "leaf_right", "cover", "left", "right") and not mask
            if supported:
                # A transparent perimeter is not proof of printable coverage.
                with open_picture(e.s.asset(key)) as im:
                    if "A" in im.getbands() or "transparency" in im.info:
                        supported = im.convert("RGBA").getchannel("A").getextrema()[0] == 255
            # Keep the original inner bleed geometry out of the outside-only proof.
            if profile["gutter_bleed"] and mode.startswith("leaf_"):
                supported = False
            depths = {
                side: round(value / mm, 4)
                for side, used, value in zip(
                    ["left", "top", "right", "bottom"], sides, available, strict=True
                )
                if used
            }
            ok = supported and all(
                not used or free >= b - 0.001 for used, free in zip(sides, available, strict=True)
            )
            checks.append(
                dict(
                    page=n,
                    asset=key,
                    available_mm=depths,
                    required_mm=profile["bleed_mm"],
                    source_ppi=ppi,
                    status="clip extended" if ok else "withheld",
                )
            )
            if not ok:
                blocked.add(n)
                continue
            cx, cy, right_edge, bottom = [
                target if used else original
                for target, used, original in zip(
                    [-b, -b, e.W + b, e.H + b], sides, [x, y, x + w, y + h], strict=True
                )
            ]
            clips[n, index] = (cx, cy, right_edge - cx, bottom - cy)
    return clips, checks, sorted(blocked)


def margin_pages(e):
    # The exterior margin in KDP's with-bleed table includes the 9 pt bleed.
    inside = next(
        v
        for limit, v in ((150, 27), (300, 36), (500, 45), (700, 54), (1024, 63))
        if len(e.pages) <= limit
    )
    pages = []
    for pg in e.pages:
        for op in pg.box.ops:
            if op[0] != "line":
                continue
            _, x, y, size, _, _, _, width = op
            inner, outer = (x, e.W - x - width) if pg.number % 2 else (e.W - x - width, x)
            if inner < inside - 0.01 or min(outer, y - 0.76 * size, e.H - y - 0.25 * size) < 17.99:
                pages.append(pg.number)
                break
    return pages


def proofs(e, r, interior, out, binding, image):
    from .production import cover
    from .samples import identify, ticket, verify_pair

    result = {}
    count = len(e.pages)
    trim = e.d.trim_mm
    sheets = {}
    for key in dict.fromkeys(binding.profiles):
        spec = PROFILES[key]
        folder = out / "printers" / key
        folder.mkdir(parents=True)
        bleed = spec["bleed_mm"]
        issues = []
        if count % 2:
            issues.append("Check the odd page count. No blanks were inserted.")
        if r.get("below_300_ppi"):
            issues.append("Review interior art under 300 ppi.")
        params = binding.model_copy(update={"bleed_mm": bleed})
        if key == "kdp":
            params.spine_mm = round(count * 0.002347 * 25.4, 4)
            if not 24 <= count <= 828:
                issues.append("Outside the 24–828 page range. Confirm the trim-specific limit.")
            margins = margin_pages(e)
            if margins:
                issues.append(
                    "Review live text near trim or gutter on pages " + ", ".join(map(str, margins))
                )
        d = params.dimensions("paperback", trim, count)
        d["allow_spine"] = not spec["spine_min"] or count >= spec["spine_min"]
        if d["estimated"]:
            issues.append("Enter the printer’s spine width for this stock.")
        face, ppi = cover(e, "paperback", d, params, image)
        if ppi and ppi < 300:
            issues.append("Cover below 300 ppi.")
        (folder / "wrap.pdf").write_bytes(face)
        row = dict(
            **spec,
            trim_mm=trim,
            geometry=d,
            wrap_sha256=digest(face),
            pages=count,
            checked_pages=0,
            issues=issues,
            status="Proof only",
            review="Confirm custom trim, extent, stock, spine, color conversion and barcode against the vendor template.",
        )
        clips, checks, shortage = art_bleed(e, spec)
        row["art_bleed"] = checks
        if shortage:
            issues.append(
                "Interior withheld. Extend original full-bleed art on pages "
                + ", ".join(map(str, shortage))
                + " and rebuild with "
                + str(bleed)
                + " mm bleed."
            )
        else:
            pair = bleed, spec["gutter_bleed"]
            if pair not in sheets:
                raw = interior
                if clips or bleed * mm > e.b + 0.001:
                    # Repaint the stock with the wider bleed at source. No scaling or stretching.
                    with TemporaryDirectory() as tmp:
                        buf = BytesIO()
                        draw(e, buf, Path(tmp), export_bleed=max(e.b, bleed * mm), clips=clips)
                        raw = buf.getvalue()
                sheets[pair] = sheet_pdf(raw, trim, count, spec)
            data = sheets[pair]
            (folder / "interior.pdf").write_bytes(data)
            row.update(checked_pages=count, interior_sha256=digest(data))
            row["proof_id"] = identify(key, row, r["revision"])
            row["inspect_pages"] = sorted(
                {
                    1,
                    count,
                    *(item["page"] for item in r["art"]),
                    *r.get("critique", {}).get("review_pages", []),
                }
            )
            (folder / "ticket.pdf").write_bytes(ticket(r["title"], row))
        row["verification"] = verify_pair(key, row, folder, r["revision"])
        result[key] = row
    return result


def fit_axis(start, size, frame_size, focus, minimum, maximum):
    """Slide within existing overscan. No enlargement, interpolation or new artwork."""
    slack = size - frame_size
    if start <= minimum and start + size >= maximum:
        return focus
    if slack <= 0 or size < maximum - minimum:
        return None
    # Move the near edge toward the feasible interval, keeping 0.001 mm of rounding room.
    gap = min(0.001 * mm, (size - (maximum - minimum)) / 2)
    target = min(minimum - gap, max(maximum + gap - size, start))
    return min(1.0, max(0.0, focus + (start - target) / slack))


def bleed_fit(root, plan, profile):
    """Opt-in proof proposal. Restrict changes to unlocked, single-use, single-leaf art."""
    from collections import Counter

    from ..output import LOCK
    from .builder import revise
    from .remedy import evaluate, findings, safe
    from .source import Picture
    from .spreadedit import Edits

    require(
        profile in PROFILES and not PROFILES[profile]["gutter_bleed"],
        "printer",
        "Choose a three-edge profile",
    )
    require(plan.builder and plan.template.parts, "template", "Choose a built interior")
    spec = PROFILES[profile]
    b = spec["bleed_mm"] * mm
    plan = type(plan).model_validate(plan.patch())
    with LOCK:
        book, baseline, critique = evaluate(root, plan)
        _, checks, blocked = art_bleed(book, spec)
        result = dict(
            profile=profile,
            original=plan.patch(),
            design=plan.patch(),
            before=checks,
            after=checks,
            blocked=blocked,
            changes=[],
        )
        if not blocked:
            return result
        protected = {int(n) + j for n in book.d.locks for j in (0, 1)}
        frequency = Counter(a["key"] for a in baseline["art"])
        draft = plan.model_copy(deep=True)
        draft.edits = draft.edits or Edits()
        changes = []
        for n in blocked:
            if n in protected:
                continue
            for i, op in enumerate(book.pages[n - 1].box.ops):
                if op[0] != "art":
                    continue
                _, x, y, key, w, h, mode, focus, crop = op
                pic = book.d.pictures.get(key, Picture())
                if (
                    mode != ("leaf_right" if n % 2 else "leaf_left")
                    or len(focus) != 3
                    or crop
                    or focus[2] != 1
                    or book.edges.get((n, i))
                    or pic.focus is not None
                    or key in draft.edits.pictures
                    or frequency[key] != 1
                ):
                    continue
                (u, v, iw, ih), ppi = position(book, op)
                fx = fit_axis(
                    u, iw, w - book.b, focus[0], 0 if n % 2 else -b, book.W + (b if n % 2 else 0)
                )
                fy = fit_axis(v, ih, h, focus[1], -b, book.H + b)
                if None in (fx, fy) or [fx, fy] == list(focus[:2]):
                    continue
                draft.edits.pictures[key] = pic.model_copy(update={"focus": [fx, fy]})
                changes.append(
                    dict(
                        page=n,
                        asset=key,
                        original=list(focus[:2]),
                        proposed=[fx, fy],
                        ppi=ppi,
                        shift_mm=[
                            round((focus[0] - fx) * (iw - w + book.b) / mm, 5),
                            round((focus[1] - fy) * (ih - h) / mm, 5),
                        ],
                    )
                )
        if not changes:
            return result
        proposal = revise(plan, draft)
        new, report, review = evaluate(root, proposal)
        _, after, withheld = art_bleed(new, spec)
        if withheld or Counter(findings(review)) - Counter(findings(critique)):
            return result
        safe(baseline, report, book.typography, new.typography, proposal)
        require(report["art"] == baseline["art"], "art", "Art frames or resolution changed")
        return dict(result, design=proposal.patch(), after=after, blocked=[], changes=changes)
