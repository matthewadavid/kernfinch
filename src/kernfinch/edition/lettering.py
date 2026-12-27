"""Vector comic lettering with optional speaker coordinates in normalized panel space."""

import re
from itertools import product

from PIL import ImageFilter, ImageStat

from ..model import require
from ..pictures import open_picture
from .type import Box


def pieces(text, voices):
    if not voices:
        return [("cap", text)] if text else []
    lines = re.split(r"\s+·\s+", text, maxsplit=len(voices) - 1)
    require(
        len(lines) == len(voices),
        "lettering",
        "Supply one dialogue fragment per voice, separated by a spaced middle dot",
    )
    return list(zip(voices, lines))


def caption(e, key, width, text):
    voices = e.d.voices.get(key) if e.d.lettering else None
    if not voices:
        return e.t.text(text, width, 9, 11.8, "r", hyphen=False)
    box = Box()
    for kind, words in pieces(text, voices):
        face = {"bal": "b", "cap": "i", "card": "b", "sfx": "bi", "off": "i", "shout": "b"}[kind]
        box.add(
            e.t.text(
                words,
                width,
                9,
                11.8,
                face,
                color=e.d.accent if kind in ("shout", "sfx") else e.d.ink,
                hyphen=False,
            )
        )
    return box


def plan(e, key, text, w, h):
    """Fit compact speech, with a measured caption fallback when artwork would be crowded."""
    voices = e.d.voices.get(key, []) if e.d.lettering else []
    if not voices or len(voices) > 3:
        return []
    contents = pieces(text, voices)
    with open_picture(e.s.asset(key)) as im:
        im.thumbnail((120, 120))
        gray = im.convert("L")
        details = gray.filter(ImageFilter.FIND_EDGES)
    subject = e.d.pictures.get(key)
    avoid = subject.subject if subject else None

    def cost(x, y, width, height):
        a, b, c, d = x / w, y / h, (x + width) / w, (y + height) / h
        if avoid:
            u, v, sw, sh = avoid
            if a < u + sw and b < v + sh and c > u and d > v:
                return 10000
        coords = (
            int(a * gray.width),
            int(b * gray.height),
            max(int(a * gray.width) + 1, int(c * gray.width)),
            max(int(b * gray.height) + 1, int(d * gray.height)),
        )
        return ImageStat.Stat(details.crop(coords)).mean[0] + width * height / (w * h) * 75

    groups = []
    for i, (kind, words) in enumerate(contents):
        from .source import Balloon

        spec = e.d.balloons.get(f"{key}/{i + 1}", Balloon())
        speech = kind in ("bal", "shout")
        size = 9.6 if kind in ("shout", "sfx") else 8.7
        face = "b" if speech or kind in ("card", "sfx") else "i"
        best = None
        for ratio in [spec.width] if spec.width else (0.34, 0.42, 0.50, 0.60, 0.70, 0.82, 0.92):
            tw = (w * ratio if spec.width else min(w * ratio, 180)) - 16
            if tw < 36:
                continue
            try:
                box = e.t.text(
                    words, tw, size, size * 1.16, face, "center", color=e.d.ink, hyphen=False
                )
            except ValueError:
                continue
            if not box.ops or any(q[0] == "line" and q[-1] > tw + 0.1 for q in box.ops):
                continue
            bw, bh = tw + 16, box.h + (14 if speech else 9)
            if bh > h * 0.43 or bw + 8 > w:
                continue
            score = (bw * bh) * (1 + 0.18 * abs(bw / bh - 2.4))
            if best is None or score < best[0]:
                best = score, bw, bh, box
        if not best:
            return []
        _, bw, bh, box = best
        options = []
        for side in [0, 1]:
            for fraction in [0.0, 0.5, 1.0]:
                x = 4 + fraction * (w - 8 - bw)
                y = 4 if not side else h - 4 - bh
                if spec.position:
                    x, y = spec.position[0] * w, spec.position[1] * h
                    if x + bw > w - 1 or y + bh > h - 1 or min(x, y) < 1:
                        continue
                weight = cost(x, y, bw, bh) + side * 6
                if weight >= 10000:
                    continue
                target = e.d.speakers.get(f"{key}/{i + 1}", e.d.speakers.get(key))
                anchor = (
                    (target[0] * w, target[1] * h)
                    if target
                    else ((0.68 if fraction <= 0.5 else 0.32) * w, 0.55 * h)
                )
                tip = None
                if spec.tail:
                    tx, ty = spec.tail[0] * w, spec.tail[1] * h
                    if not (ty < y - 2 or ty > y + bh + 2):
                        continue
                    tip = [x + bw / 2, y if ty < y else y + bh, tx, ty]
                elif speech and not spec.hide_tail:
                    if target and (
                        (not side and anchor[1] < y + bh + 5) or (side and anchor[1] > y - 5)
                    ):
                        continue
                    tail_y = y if side else y + bh
                    tail_x = x + bw * (0.35 if anchor[0] < x + bw / 2 else 0.65)
                    dy = anchor[1] - tail_y
                    if abs(dy) < 5:
                        continue
                    ratio = min(0.67, 18 / max(abs(dy), abs(anchor[0] - tail_x)))
                    tip = [
                        tail_x,
                        tail_y,
                        tail_x + ratio * (anchor[0] - tail_x),
                        tail_y + dy * ratio,
                    ]
                    if target:
                        weight += abs(anchor[0] - tail_x) / w * 24
                options.append(
                    dict(
                        x=x,
                        y=y,
                        w=bw,
                        h=bh,
                        tip=tip,
                        kind=kind,
                        shape=spec.shape,
                        score=weight,
                        box=box,
                        speaker="specified" if target else "estimated" if speech else None,
                    )
                )
        groups.append(options)
    best = None
    for seq in product(*groups):
        if sum(row["w"] * row["h"] for row in seq) > w * h * 0.33:
            continue
        safe = True
        for i, a in enumerate(seq):
            for b in seq[i + 1 :]:
                if a["x"] + a["w"] + 3 <= b["x"] and abs(a["y"] - b["y"]) < h * 0.3:
                    continue
                if a["y"] + a["h"] + 24 <= b["y"]:
                    continue
                safe = False
        if not safe:
            continue
        score = sum(d["score"] for d in seq)
        if best is None or score < best[0]:
            best = score, seq
    return list(best[1]) if best else []


def place(e, p, key, text, frame, caption_box, source=None, area=None):
    x, y, w, h = frame
    iw, ih = e.s.placements[key]
    factor = min(w / iw, h / ih)
    dx, dy = x + (w - factor * iw) / 2, y + (h - factor * ih) / 2
    if not hasattr(e, "lettering_cache"):
        e.lettering_cache = {}
    ident = (id(e.t), key, text, round(iw * factor, 4), round(ih * factor, 4))
    if ident not in e.lettering_cache:
        e.lettering_cache[ident] = plan(e, key, text, iw * factor, ih * factor)
    fitted = e.lettering_cache[ident]
    record = dict(
        page=p.number,
        key=key,
        source=source,
        area=area,
        cell=[x, y, w, h + caption_box.h + 5],
        art=[dx, dy, iw * factor, ih * factor],
        mode="overlay" if fitted else "caption" if text else "silent",
        items=[],
    )
    e.lettering.append(record)
    if not fitted:
        require(
            not any(k.startswith(key + "/") for k in e.d.balloons),
            "balloon",
            "Balloon would overlap or leave its panel",
            panel=key,
        )
        p.box.add(caption_box, x, y + h + 5)
        return
    for a in fitted:
        u, v = dx + a["x"], dy + a["y"]
        tip = a["tip"]
        if tip:
            tip = [t + (dx if i % 2 == 0 else dy) for i, t in enumerate(tip)]
        p.box.ops.append(
            ("balloon", u, v, a["w"], a["h"], tip, a["kind"], e.d.ink, e.d.accent, a["shape"])
        )
        p.box.add(a["box"], u + 8, v + (a["h"] - a["box"].h) / 2)
        record["items"].append(
            dict(
                kind=a["kind"],
                shape=a["shape"],
                frame=[round(t, 2) for t in (u, v, a["w"], a["h"])],
                speaker=a["speaker"],
                tail=tip,
            )
        )


def draw(c, profile, H, x, y, w, h, tip, kind, stroke, accent, shape="auto"):
    from .color import ink

    c.saveState()
    c.setLineWidth(1.1 if kind == "shout" else 0.76)
    c.setStrokeColor(ink(profile, stroke if tip else accent))
    c.setFillColor(ink(profile, "#FFFFFF"))
    if shape in ("burst", "cloud"):
        path = c.beginPath()
        path.moveTo(x, H - y)
        for u, v, du, dv in [
            (x, H - y, w, 0),
            (x + w, H - y, 0, -h),
            (x + w, H - y - h, -w, 0),
            (x, H - y - h, 0, h),
        ]:
            count = max(3, round(abs(du + dv) / 10))
            for i in range(count):
                a, b = u + du * i / count, v + dv * i / count
                dx, dy = du / count, dv / count
                if shape == "burst":
                    path.lineTo(a + 0.5 * dx + dy * 0.23, b + 0.5 * dy - dx * 0.23)
                    path.lineTo(a + dx, b + dy)
                else:
                    path.curveTo(
                        a + dx * 0.33 + dy * 0.22,
                        b + dy * 0.33 - dx * 0.22,
                        a + dx * 0.66 + dy * 0.22,
                        b + dy * 0.66 - dx * 0.22,
                        a + dx,
                        b + dy,
                    )
        path.close()
        c.drawPath(path, stroke=1, fill=1)
    else:
        radius = (
            0 if shape == "box" else min(w * 0.28, h * 0.43) if tip or shape == "rounded" else 1.2
        )
        c.roundRect(x, H - y - h, w, h, radius, stroke=1, fill=1)
    if tip:
        u, v, tx, ty = tip
        u = max(x + w * 0.3, min(u, x + w * 0.7))
        base = H - v + (0.8 if ty > v else -0.8)
        q = c.beginPath()
        q.moveTo(u - 3.3, base)
        q.lineTo(tx, H - ty)
        q.lineTo(u + 3.3, base)
        c.drawPath(q, fill=1, stroke=1)
    c.restoreState()
