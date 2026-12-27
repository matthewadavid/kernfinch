"""Detect a compact area of interest and measure wrap exclusions in source space."""

from math import ceil, floor, sqrt

from PIL import Image, ImageChops, ImageFilter, ImageStat

from ..model import require
from ..pictures import open_picture


def salient(gray):
    # Compare fine detail and broader tone against the perimeter. Use the
    # strongest connected area, so a small distant fleck won't widen the box.
    im = gray.copy()
    im.thumbnail((72, 72))
    w, h = im.size
    if min(w, h) < 6:
        return None
    border = Image.new("L", im.size, 255)
    border.paste(0, (2, 2, w - 2, h - 2))
    bg = ImageStat.Stat(im, border).median[0]
    relief = ImageChops.difference(im, im.filter(ImageFilter.GaussianBlur(2)))
    tone = ImageChops.difference(im, Image.new("L", im.size, bg))
    energy = ImageChops.add(relief, tone.point(lambda v: v * 0.32)).filter(
        ImageFilter.GaussianBlur(1.25)
    )
    vals = list(energy.tobytes())
    cut = max(12, sorted(vals)[int(len(vals) * 0.8)], max(vals) * 0.43)
    alive = {i for i, v in enumerate(vals) if v >= cut}
    best = 0
    result = None
    for seed in sorted(alive):
        if seed not in alive:
            continue
        alive.remove(seed)
        region = [seed]
        for j in region:
            for k in (j - w, j + w, j - 1, j + 1):
                if k in alive and abs(j % w - k % w) <= 1:
                    alive.remove(k)
                    region.append(k)
        if len(region) < 4:
            continue
        xs = [i % w for i in region]
        ys = [i // w for i in region]
        quality = sum(vals[i] for i in region) * (1 - 0.5 * abs(sum(xs) / len(xs) / w - 0.5))
        if quality > best:
            best = quality
            x, y = max(0, min(xs) - 1), max(0, min(ys) - 1)
            result = [x / w, y / h, (min(w, max(xs) + 2) - x) / w, (min(h, max(ys) + 2) - y) / h]
    return result


def protect(rect, visible, preference, fixed):
    """A normalized focus is a fraction of available pan, not an image coordinate."""

    def fraction(focus):
        value = 1
        for at, size, start, length in zip(focus, visible, rect[:2], rect[2:]):
            low = at * (1 - size)
            value *= max(0, min(low + size, start + length) - max(low, start)) / length
        return min(1, value)

    before = fraction(preference)
    pos = []
    for at, size, start, length in zip(preference, visible, rect[:2], rect[2:]):
        if fixed or size >= 0.999999:
            pos.append(at)
            continue
        # Nearest crop that includes both ends plus breathing space. Center
        # objects too large to fit rather than clipping only one edge.
        guard = min(0.035, max(0, (size - length) / 2))
        low = start + length + guard - size
        high = start - guard
        pan = max(low, min(high, at * (1 - size))) if low <= high else (low + high) / 2
        pos.append(max(0, min(1, pan / (1 - size))))
    if fraction(pos) + 1e-7 < before:
        pos = list(preference)
    return tuple(pos), dict(
        bounds=[round(v, 5) for v in rect],
        locked=fixed,
        before=round(before, 4),
        retained=round(fraction(pos), 4),
    )


def exclusions(source, key, mode, side, w, h, lead, top, gap, below=0):
    """Conservative silhouette over each entire line band, with clearance on both axes. Its
    caption takes the full width for the given depth below it."""
    require(
        side in ("left", "right") and mode in ("oval", "contour", "box"),
        "wrap",
        "Choose left/right and oval, contour or box",
    )
    if mode == "contour":
        with open_picture(source.asset(key), formats=("JPEG", "PNG")) as im:
            require(
                im.width * im.height < 36000000,
                "pixels",
                "Use a picture under 36 megapixels",
                key=key,
            )
            im.thumbnail((512, 512))
            alpha = im.convert("RGBA").getchannel("A")
            mask = ImageChops.multiply(ImageChops.invert(im.convert("L")), alpha).point(
                lambda i: 255 if i > 7 else 0
            )
        scale = min(w / mask.width, h / mask.height)
        ox, oy = (w - mask.width * scale) / 2, (h - mask.height * scale) / 2
    rows = []
    for i in range(max(0, ceil((h + below + gap - top) / lead))):
        a = top + i * lead - gap
        b = a + lead + gap * 2
        value = w
        if mode == "oval":
            distance = max(0, a - h / 2, h / 2 - b) / (h / 2 + 2)
            value = w / 2 + 2 + (w / 2 + 2) * sqrt(max(0, 1 - distance**2))
        elif mode == "contour":
            lo = max(0, floor((a - oy) / scale))
            hi = min(mask.height, ceil((b - oy) / scale))
            span = mask.crop((0, lo, mask.width, hi)).getbbox() if hi > lo else None
            value = (
                (ox + (span[2] if side == "left" else mask.width - span[0]) * scale) if span else 0
            )
        if below and b > h:
            value = w
        advance = round(value + gap + 3, 3) if value else 0
        rows.append((advance, 0) if side == "left" else (0, advance))
    return tuple(rows)


def exposure(rect, visible, focus, layout, edge, depth, fold, width, height):
    """Fraction of the subject at crop, binding and feather risks, as distinct areas."""
    x, y, w, h = rect
    fw, fh = visible

    def intersect(a, b, c, d):
        return max(0, min(b, d) - max(a, c))

    def score(pos):
        left, t = pos[0] * (1 - fw), pos[1] * (1 - fh)
        r, b = left + fw, t + fh

        def area(x0, y0, x1, y1):
            return intersect(x0, x1, x, x + w) * intersect(y0, y1, y, y + h) / (w * h)

        fx, fy = depth / width * fw, depth / height * fh
        covered = area(left, t, r, b)
        safe = (
            area(left + fx, t + fy, r - fx, b - fy)
            if edge == "soft"
            else area(left, t, r, b - fy)
            if edge == "bottom"
            else covered
        )
        mid = left + fw / 2
        gutter = (
            area(mid - fold * fw / width, t, mid + fold * fw / width, b)
            if layout == "spread"
            else 0
        )
        return dict(
            clipped=round(max(0, 1 - covered), 5),
            feather=round(max(0, covered - safe), 5),
            gutter=round(gutter, 5),
        )

    return score(focus)


def guide(rect, visible, focus, fixed, layout, edge, depth, fold, width, height):
    """Minimize subject loss without sacrificing source coverage or manual framing."""

    def risks(pos):
        return exposure(rect, visible, pos, layout, edge, depth, fold, width, height)

    base = risks(focus)
    best = focus
    if not fixed and (base["feather"] or base["gutter"]):

        def cost(pos):
            r = risks(pos)
            return (
                r["clipped"] * 10
                + 2 * r["gutter"]
                + r["feather"]
                + 0.035 * sum((a - b) ** 2 for a, b in zip(pos, focus))
            )

        xs, ys = [
            ([v] if extent > 0.975 else sorted({v, *[i / 20 for i in range(21)]}))
            for extent, v in zip(visible, focus)
        ]
        best = min(
            ((a, b) for a in xs for b in ys if risks((a, b))["clipped"] <= base["clipped"]),
            key=cost,
        )
    return best, dict(before=base, after=risks(best), fixed=fixed)
