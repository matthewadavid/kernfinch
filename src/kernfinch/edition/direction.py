"""Content-aware picture fitting and caption placement in trim coordinates."""

from math import ceil

from PIL import ImageFilter

from ..model import require
from ..pictures import open_picture
from .source import Picture

EDITABLE = {"half", "plate", "spread", "portrait", "frontispiece", "opener", "auto"}


def resolve(e):
    """Choose the page family before pagination. Keep the manuscript immutable."""
    e.layouts = {}
    e.choices = {}
    keys = {b.attr["slot"] for b in e.s.art if b.attr["layout"] in EDITABLE}
    require(
        not e.d.pictures.keys() - keys,
        "picture",
        "Unknown or fixed picture",
        keys=sorted(e.d.pictures.keys() - keys),
    )
    for b in e.s.art:
        key = b.attr["slot"]
        spec = e.d.pictures.get(key, Picture())
        kind = b.attr["layout"]
        if kind not in EDITABLE:
            continue
        requested = spec.placement
        if requested != "source":
            require(
                kind in ("auto", "half", "spread", "plate"),
                "placement",
                "Keep the structural art role",
                key=key,
            )
            kind = requested
        if kind == "auto":
            with open_picture(e.s.asset(key)) as image:
                aspect = image.width / image.height
                # Penalize loss of source area and weak effective resolution.
                choices = {}
                for role, w, h, cost in [
                    ("plate", e.w, e.H - 190, 0.06),
                    ("half", e.w, e.w * 0.62, 0.0),
                    ("spread", 2 * e.W + 2 * e.b, e.H + 2 * e.b, 0.04),
                ]:
                    ratio = w / h
                    fill = min(ratio / aspect, aspect / ratio)
                    ppi = 72 * (max if role == "plate" else min)(image.width / w, image.height / h)
                    if role == "spread" and (image.width < 2100 or b.attr.get("side") == "right"):
                        continue
                    choices[role] = round(1 - fill + cost + max(0, 230 - ppi) / 250, 4)
            kind = min(choices, key=choices.get)
            e.choices[b.src] = choices
        e.layouts[b.src] = kind


def scaled(e, key):
    with open_picture(e.s.asset(key), formats=("JPEG", "PNG")) as im:
        require(
            im.width * im.height < 36000000, "pixels", "Use a picture under 36 megapixels", key=key
        )
        iw, ih = im.size
        e.s.placements[key] = (iw, ih)
        im.thumbnail((256, 256))
        low = im.convert("RGB")
    white = e.d.paper_white.get(key)
    if white:
        low = low.point(
            [min(255, round(v * 255 / end)) for end in bytes.fromhex(white[1:]) for v in range(256)]
        )
    return low.convert("L"), iw, ih


def choose_focus(gray, w, h, focus, zoom, locked):
    """Rank crops by retained local contrast, with a preference for the supplied focus."""
    x, y = focus
    aspect = gray.width / gray.height
    fraction = (min(1, w / h / aspect) / zoom, min(1, aspect * h / w) / zoom)
    if min(gray.size) < 4:
        return (x, y), "Source too small for detail analysis"
    if locked or min(fraction) > 0.975:
        return (x, y), "Fixed focus" if locked else "Frame fits source"
    edges = gray.filter(ImageFilter.FIND_EDGES)
    detail = edges.crop((1, 1, edges.width - 1, edges.height - 1))

    def energy(im):
        return sum(i * n for i, n in enumerate(im.histogram()))

    total = max(1, energy(detail))
    best = -100
    for u in (
        [x]
        if fraction[0] > 0.975
        else sorted({x, 0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1})
    ):
        for v in (
            [y]
            if fraction[1] > 0.975
            else sorted({y, 0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1})
        ):
            a = (1 - fraction[0]) * u
            b = (1 - fraction[1]) * v
            area = (
                int(a * detail.width),
                int(b * detail.height),
                ceil((a + fraction[0]) * detail.width),
                ceil((b + fraction[1]) * detail.height),
            )
            quality = energy(detail.crop(area)) / total - 0.22 * ((u - x) ** 2 + (v - y) ** 2)
            if quality > best:
                best = quality
                result = (u, v)
    return result, "Highest detail retention with a focus preference"


def caption_position(e, p, gray, image, caption, width, spec):
    """Estimate ink contrast against the light and dark tails of each caption field."""
    xx, yy, ww, hh = image
    options = []
    # Prefer the foot of the page, away from the binding.
    order = ("se", "sw", "ne", "nw") if p.number % 2 else ("sw", "se", "nw", "ne")
    for rank, corner in enumerate(order):
        if spec.corner != "auto" and spec.corner != corner:
            continue
        # The binding is at the left of an odd page and at the right of an even one.
        west, east = (e.d.inner, e.d.outer) if p.number % 2 else (e.d.outer, e.d.inner)
        x = e.W - east - width if corner[1] == "e" else west
        y = e.H - 37 - caption.h if corner[0] == "s" else max(38, e.d.edge_mm * 72 / 25.4 + 6)
        region = gray.crop(
            (
                max(0, int((x - xx) / ww * gray.width)),
                max(0, int((y - yy) / hh * gray.height)),
                ceil((x + width - xx) / ww * gray.width),
                ceil((y + caption.h - yy) / hh * gray.height),
            )
        )
        hist = region.histogram()

        def quantile(f):
            goal = sum(hist) * f
            acc = 0
            for i, n in enumerate(hist):
                acc += n
                if acc >= goal:
                    return i
            return 255

        def luminance(n):
            c = n / 255
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        low, high = quantile(0.1), quantile(0.9)
        color = bytes.fromhex(e.d.ink[1:])
        ink = sum(luminance(i) * a for i, a in zip(color, (0.2126, 0.7152, 0.0722)))
        scores = dict(
            ink=(luminance(low) + 0.05) / (ink + 0.05), reverse=1.05 / (luminance(high) + 0.05)
        )
        mode = spec.caption
        if mode == "auto":
            mode = max(scores, key=scores.get)
            if scores[mode] < 4.5:
                mode = "panel"
        contrast = scores.get(mode)
        score = (min(6, contrast) if contrast else 3.3) - rank * 0.54 - (high - low) / 300
        options.append(
            (
                score,
                dict(
                    corner=corner,
                    style=mode,
                    x=x,
                    y=y,
                    w=width,
                    h=caption.h,
                    sides=[west, e.W - east - width],
                    contrast=round(contrast, 2) if contrast else None,
                ),
            )
        )
    return max(options, key=lambda q: q[0])[1]


def move_below(e, p, index, delta, y):
    if not delta:
        return
    for j in range(index + 1, len(p.box.ops)):
        k, u, v, *args = p.box.ops[j]
        if v >= y - 0.01:
            p.box.ops[j] = (k, u, v + delta, *args)
    for row in e.typography:
        if row["page"] == p.number and row["baseline"] > y:
            row["baseline"] = round(row["baseline"] + delta, 3)
    for table in e.tables.values():
        for region in table.get("regions", []):
            if region["page"] == p.number and region["y"] >= y - 0.01:
                region["y"] += delta
    p.paired = [
        part._replace(top=part.top + delta, bottom=part.bottom + delta)
        if part.top >= y - 0.01
        else part
        for part in p.paired
    ]
    p.y += delta
    p.box.h += delta


def direct(e):
    """Use free space after the final pagination pass, without displacing copy to a new page."""
    from copy import copy

    from .printpdf import position

    e = copy(e)
    seen = set()
    for block in e.s.art:
        e.t = e.appearances.get(block.src.partition(":")[0], e.primary)
        e.d = e.t.d
        kind = e.layouts.get(block.src)
        key = block.attr["slot"]
        if not kind or not (
            e.d.art_direction == "adaptive" or key in e.d.pictures or block.src in e.choices
        ):
            continue
        spec = e.d.pictures.get(key, Picture())
        pages = e.sources[block.src]
        gray, iw, ih = scaled(e, key)
        from .subjects import protect, salient

        subject = spec.subject or (salient(gray) if e.d.subject_focus else None)
        for number in pages:
            p = e.pages[number - 1]
            index = next(
                i
                for i, q in enumerate(p.box.ops)
                if q[0] == "art" and q[3] == key and (number, i) not in seen
            )
            seen.add((number, index))
            _, x, y, _, w, h, mode, focus, crop = p.box.ops[index]
            delta = 0
            edge = spec.edge
            if edge == "auto":
                edge = (
                    {"half": "soft", "portrait": "bottom"}.get(kind, "hard")
                    if e.d.soft_edges
                    else "hard"
                )
            require(
                edge == "hard" or kind in ("half", "portrait", "plate"),
                "edge",
                "Keep full bleed edges intact",
                key=key,
            )
            require(
                not spec.inset or kind in ("half", "plate"),
                "inset",
                "Inset needs a spot or plate",
                key=key,
            )
            if kind == "half":
                x += spec.inset + spec.offset_x
                w -= 2 * spec.inset
                if spec.offset_x:
                    inner = x if number % 2 else e.W - x - w
                    require(
                        inner >= e.d.binding_mm * 72 / 25.4
                        and min(x, e.W - x - w) >= e.d.edge_mm * 72 / 25.4,
                        "frame",
                        "Offset violates the picture margins",
                        key=key,
                    )
            else:
                require(
                    not spec.offset_x,
                    "frame",
                    "Only spot illustrations can move across the measure",
                    key=key,
                )
            if kind in ("half", "portrait"):
                natural = w * ih / iw
                # Leave the text grid and the original keeps intact.
                room = max(0, e.limit - p.foot - p.y - 2)
                target = min(natural, e.H * (0.35 if kind == "portrait" else 0.335))
                delta = round(min(room, max(0, target - h)), 3)
                move_below(e, p, index, delta, y + h)
                h += delta
            elif kind == "plate":
                w = min(e.W - 2 * max(e.d.binding_mm * 72 / 25.4 + 2, (e.W - w) / 2 - 6), w + 12)
                w -= 2 * spec.inset
                h = min(h, w * ih / iw, e.H * 0.70)
                w = min(w, h * iw / ih)
                x = (e.W - w) / 2
                cw = min(e.w, 322)
                caption = e.t.caption(e.sub(block.text), cw, 9.3, 12) if block.text else None
                reserve = caption.h + 12 if caption else 0
                y = min((e.H - h) / 2 - 19, e.H - e.d.bottom - reserve - h)
                require(
                    y >= e.d.edge_mm * 72 / 25.4,
                    "caption",
                    "Plate and caption exceed the page",
                    key=key,
                )
                if caption:
                    p.box.add(caption, (e.W - cw) / 2, y + h + 12)
            if spec.min_ppi:
                from .quality import fitted_frame

                x, y, w, h = fitted_frame(x, y, w, h, iw, ih, spec, kind)
            span = 2 * e.W + 2 * e.b if kind == "spread" else w
            if spec.focus is not None:
                focus = tuple(spec.focus)
            locked = spec.focus is not None or "focus" in block.attr
            (fx, fy), reason = choose_focus(gray, span, h, focus, spec.zoom, locked)
            if kind == "plate":
                mode = "cover"
            if kind == "portrait" and e.d.mirror_binding and e.b:
                mode = "leaf_left" if number % 2 == 0 else "leaf_right"
                span = w - e.b
            if kind in ("opener", "frontispiece") and e.b:
                # Size the art to the visible leaf, extending only the inner bleed.
                mode = "leaf_left" if number % 2 == 0 else "leaf_right"
                span = w - e.b
                guard = spec.overscan_mm if spec.overscan_mm is not None else e.d.overscan_mm
                scale = (
                    max(
                        (span + 2 * guard * 72 / 25.4) / iw,
                        (h + 2 * guard * 72 / 25.4) / ih,
                    )
                    * spec.zoom
                )
                if spec.focus is None and "focus" in block.attr and iw * scale > span:
                    fx = max(0, min(1, (fx * iw * scale - span / 2) / (iw * scale - span)))
                    reason = "Center subject on the visible leaf"
            op = ("art", x, y, key, w, h, mode, (fx, fy, spec.zoom), crop)
            protection = None
            if subject:
                (_, _, pw, ph), _ = position(e, op)
                prior = (fx, fy)
                (fx, fy), protection = protect(
                    subject,
                    (min(span / pw, 1), min(h / ph, 1)),
                    prior,
                    locked or (not spec.subject and min(span / pw, h / ph) > 0.975),
                )
                if e.d.proof_art:
                    from .subjects import guide

                    (fx, fy), protection["risk"] = guide(
                        subject,
                        (min(span / pw, 1), min(h / ph, 1)),
                        (fx, fy),
                        protection["locked"],
                        kind,
                        edge,
                        min(h * 0.3, span * 0.3, spec.feather_mm * 72 / 25.4),
                        e.d.fold_mm * 72 / 25.4,
                        span,
                        h,
                    )
                    protection["retained"] = round(1 - protection["risk"]["after"]["clipped"], 4)
                protection["method"] = "specified" if spec.subject else "saliency"
                if abs(prior[0] - fx) + abs(prior[1] - fy) > 1e-6:
                    reason = "Protect the subject during fitting"
                op = (*op[:7], (fx, fy, spec.zoom), crop)
            p.box.ops[index] = op
            (xx, yy, ww, hh), ppi = position(e, op)
            visible = min(1, span * h / (ww * hh))
            if edge != "hard":
                e.edges[number, index] = (
                    edge,
                    x - xx,
                    y - yy,
                    w,
                    h,
                    ww,
                    hh,
                    spec.feather_mm * 72 / 25.4,
                )
            record = dict(
                edge=edge,
                feather_mm=spec.feather_mm,
                inset=spec.inset,
                span=span,
                page=number,
                key=key,
                source=block.src,
                layout=kind,
                fit=mode,
                focus=[fx, fy],
                zoom=spec.zoom,
                reason=reason,
                subject=protection,
                added_height=delta,
                frame=[x, y, w, h],
                image=[xx, yy, ww, hh],
                retained=round(visible, 4),
                ppi=min(360, ppi),
                options=e.choices.get(block.src, {}),
            )
            text = (
                e.sub(e.caption_text(block))
                if mode == "right" or kind in ("opener", "frontispiece")
                else ""
            )
            if text:
                width = min(e.w - 12, 234)
                caption = e.t.caption(text, width, 9.15, 12, "right")
                data = caption_position(e, p, gray, (xx, yy, ww, hh), caption, width, spec)
                style = data["style"]
                col = "#ffffff" if style == "reverse" else e.d.ink
                align = "right" if data["corner"][1] == "e" else "left"
                caption = e.t.caption(
                    text, width, 9.15, 12, align, col if style != "panel" else None
                )
                cx, cy = data["x"], data["y"]
                if style == "panel":
                    p.box.rect(cx - 9, cy - 5, width + 18, caption.h + 10, e.d.pale)
                p.box.add(caption, cx, cy)
                record["caption"] = {**data, "text": text}
            e.meta_art.append(record)
    from .balance import balance

    e.t = e.primary
    e.d = e.t.d
    balance(e)
    require(
        not e.d.grids.keys() - {k for k, v in e.tables.items() if "widths" in v},
        "grid",
        "Unknown or specialized table",
        keys=sorted(e.d.grids.keys() - {k for k, v in e.tables.items() if "widths" in v}),
    )


def decisions(root, page=None, design=None):
    from ..output import LOCK
    from .printpdf import compose_edition

    require(root is not None, "edition", "Start the server with --edition-root")
    with LOCK:
        e, r = compose_edition(root, design)
        require(page is None or 1 <= page <= len(e.pages), "page", "Page outside the edition")
        return dict(
            ok=not r["issues"],
            revision=r["revision"],
            summary=r["composition"],
            pages=len(e.pages),
            wraps=[i for i in e.wraps if page is None or i["page"] == page],
            adjustments=[i for i in e.adjustments if page is None or i["page"] == page],
            opentype=e.t.opentype,
            pictures=[i for i in e.meta_art if page is None or i["page"] == page],
            tables={k: t for k, t in e.tables.items() if page is None or page in t["placements"]},
            issues=r["issues"],
        )
