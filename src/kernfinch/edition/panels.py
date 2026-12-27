"""A sequence of illustrated panels, with live dialogue below each source image."""

from ..model import require
from ..pictures import open_picture
from .lettering import caption as letter_copy
from .lettering import place


def panels(e, b):
    dialogue = {}
    require(1 <= len(b.body) <= 6, "panels", "A panel page holds one to six images")
    p = e.new("panels")
    e.mark(b.key)
    e.note(b)
    x, y, w = p.x, e.d.top, e.w
    title = e.t.small(e.sub(b.attr.get("title", "")), w - 36, 8.5, color=e.d.accent)
    p.box.add(title, x, y)
    p.box.add(e.t.text(str(p.number), 34, 10, 12, "b", "right", e.d.accent), x + w - 34, y)
    y += max(12, title.h) + 5
    p.box.rect(x, y, w, 1.4, e.d.accent)
    y += 9
    cells = []
    for row in b.body:
        key, sep, caption = row.partition("|")
        key = key.strip()
        require(sep, "panels", "Separate image ID and dialogue with a vertical bar")
        if key not in e.s.placements:
            with open_picture(e.s.asset(key), formats=("JPEG", "PNG")) as im:
                require(
                    im.width * im.height < 36000000,
                    "pixels",
                    "Use a picture under 36 megapixels",
                    key=key,
                )
                e.s.placements[key] = im.size
        iw, ih = e.s.placements[key]
        cells.append((key, iw / ih, e.sub(caption.strip())))
        dialogue[key] = cells[-1][-1]

    plan = e.d.panel_plans.get(b.src)
    if plan:
        by_key = {c[0]: c for c in cells}
        require(
            len(by_key) == len(cells) and set(plan.order) == set(by_key),
            "order",
            "Keep every panel exactly once",
            source=b.src,
        )
        cells = [by_key[k] for k in plan.order]
    if plan and plan.frames:
        for key, _, text in cells:
            u, v, a, d = plan.frames[key]
            width = w * a
            caption = letter_copy(e, key, width, text)
            height = (e.limit - y) * d - caption.h - 5
            require(width >= 70 and height >= 58, "panel", "Panel too small for dialogue", key=key)
            frame = (x + w * u, y + (e.limit - y) * v, width, height)
            p.box.art(key, *frame, "contain")
            place(e, p, key, text, frame, caption, b.src, (x, y, w, e.limit - y))
        e.seal()
        return

    # Search contiguous one- and two-panel rows. Avoid cropping published artwork.
    def layouts(i):
        if i == len(cells):
            yield []
        for n in [1, 2]:
            if i + n <= len(cells):
                for tail in layouts(i + n):
                    yield [cells[i : i + n], *tail]

    best = None
    for layout in layouts(0):
        rows = []
        for group in layout:
            h = (w - 9 * (len(group) - 1)) / sum(c[1] for c in group)
            if min(h * c[1] for c in group) < 92:
                break
            cols = [
                (key, h * ratio, letter_copy(e, key, h * ratio, text)) for key, ratio, text in group
            ]
            rows.append((h, max(box.h for _, _, box in cols), cols))
        if len(rows) != len(layout):
            continue
        available = e.limit - y - sum(ch + 5 for _, ch, _ in rows) - 10 * (len(rows) - 1)
        natural = sum(h for h, _, _ in rows)
        if available <= 0:
            continue
        scale = min(1, available / natural)
        # Reward large area and legible small panels, avoiding one dominant image.
        size = min(h * scale for h, _, _ in rows)
        score = scale**2 * natural * w + size * 180
        if best is None or score > best[0]:
            best = (score, scale, rows)
    require(
        best and min(q[0] * best[1] for q in best[2]) >= 58,
        "panels",
        "Split this sequence over more pages",
        source=b.src,
    )
    _, scale, rows = best
    height = sum(h * scale + ch + 5 for h, ch, _ in rows) + 10 * (len(rows) - 1)
    area = (x, y, w, e.limit - y)
    y += (e.limit - y - height) * 0.35
    for h, ch, cols in rows:
        start = x
        for key, width, caption in cols:
            p.box.art(key, start, y, width, h * scale, "contain")
            if e.d.lettering or plan:
                place(e, p, key, dialogue[key], (start, y, width, h * scale), caption, b.src, area)
            else:
                p.box.add(caption, start, y + h * scale + 5)
            start += width + 9
        y += h * scale + ch + 15
    e.seal()
