"""Render only the native display list. PDFs are never accepted as illustration data."""

import json
import unicodedata
from collections import Counter
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .. import __version__
from ..model import LayoutError, digest, require
from ..output import LOCK
from ..pictures import in_srgb, open_picture
from ..wording import wording
from .book import Edition
from .brandfonts import notes as font_notes
from .brandfonts import receipt as font_receipt
from .color import ink, with_clear_areas
from .critic import stock
from .paragraph import review, stats
from .pdfx import finish
from .proofing import hyphenation, spelling
from .source import Source
from .styles import receipt
from .type import Box, plain


def furniture(e, p):
    t = p.types
    d = t.d
    b = Box()
    t.role = "running head"
    if p.kind not in (
        "plate",
        "chapter",
        "continuation",
        "portrait",
        "statblock",
        "cast",
        "clock",
        "map",
    ):
        return b
    part = e.s.part[p.chapter]
    actual = p.story_width  # The column of this page, which can have a measure of its own.
    # The traditional layout sets page numbers and running heads in a brown of its own, until
    # the design names a heading colour.
    own = d.gilt.lower() != type(d).model_fields["gilt"].default
    if hasattr(e.s, "recipe"):
        from .components import furniture as compose_furniture
        from .templates import components

        if e.s.recipe.builder and e.s.recipe.builder.masters:
            from .masters import furniture as build_furniture

            return build_furniture(e, p, e.s.recipe.builder)
        return compose_furniture(e, p, components(e.s, p.section), actual)
    if p.kind == "plate" and d.direction == "legacy":
        return b
    if (
        part >= 0
        and d.direction != "nordic"
        and (d.direction == "legacy" or p.kind not in ("portrait", "map"))
    ):
        color = d.tab_colors[part % len(d.tab_colors)]
        b.rect(
            e.W - d.tab_width if p.number % 2 else -e.b,
            d.tab_start + part * d.tab_pitch,
            d.tab_width + e.b,
            min(72, d.tab_pitch),
            color,
        )
    if p.kind in ("continuation", "statblock"):
        m = e.s.meta
        head = m["chapters"][p.chapter].get("running", m["title"]) if p.number % 2 else m["title"]
        if d.direction == "nordic":
            align = "right" if p.number % 2 else "left"
            b.add(t.small(head, actual, 7.6, align, d.gilt), p.x, 32)
            b.rect(p.x, 49, actual, 0.65, d.rule)
        elif d.direction == "ember":
            b.add(t.text(head, actual, 9.5, 12, "i", "center", d.accent), p.x, 33)
        else:
            b.add(
                t.text(
                    head.upper(),
                    actual,
                    7.6,
                    12,
                    "r",
                    "center",
                    d.gilt if own else "#756447",
                    track=1.08,
                ),
                p.x,
                33,
            )
    if p.kind not in ("plate", "map", "clock", "cast"):
        align = ("right" if p.number % 2 else "left") if d.outer_folios else "center"
        if d.direction == "ember":
            for sign in (-1, 1):
                b.dot(p.x + actual / 2 + sign * 22, e.H - 44, 1.25, d.rule)
        t.role = "folio"
        b.add(
            t.text(
                str(p.number),
                actual,
                9.5,
                13,
                "b" if d.direction == "nordic" else "r",
                align,
                d.gilt if own or d.direction in ("ember", "nordic") else "#76603B",
            ),
            p.x,
            e.H - 51,
        )
    return b


def footnotes(e, p):
    """Stack a page's footnotes above the bottom margin under a short rule."""
    from .flow import FOOT_RULE

    b = Box()
    if p.notes:
        y = e.limit - p.foot
        b.rect(p.x, y + 4, 54, 0.5, p.types.d.rule)
        y += FOOT_RULE
        for x, box in p.notes:
            b.add(box, x, y)
            y += box.h
    return b


def position(e, op):
    _, x, y, key, w, h, mode, focus, crop = op
    data = e.s.asset(key)
    if key not in e.s.placements:
        with open_picture(data, formats=["JPEG", "PNG"]) as im:
            require(
                im.width * im.height < 36000000,
                "pixels",
                "Use a picture under 36 megapixels",
                key=key,
            )
            e.s.placements[key] = im.size
    iw, ih = e.s.placements[key]
    if crop:
        iw *= crop[2]
        ih *= crop[3]
    if mode == "turned":
        iw, ih = ih, iw
    spread = mode in ("left", "right")
    frame = 2 * e.W + 2 * e.b if spread else w
    leaf = mode in ("leaf_left", "leaf_right")
    if leaf:
        frame -= e.b
        if mode == "leaf_right":
            x += e.b
    picture = e.d.pictures.get(key)
    bleed = picture.overscan_mm if picture and picture.overscan_mm is not None else e.d.overscan_mm
    if (
        spread
        and e.d.spread_overscan_mm is not None
        and (not picture or picture.overscan_mm is None)
    ):
        bleed = e.d.spread_overscan_mm
    guard = (
        bleed * 72 / 25.4
        if leaf or (spread and (len(focus) == 3 or e.d.spread_overscan_mm is not None))
        else 0
    )
    if leaf and len(focus) == 2:
        guard = e.d.map_overscan_mm * 72 / 25.4
    scale = (min if mode in ("contain", "turned") else max)(
        (frame + 2 * guard) / iw, (h + 2 * guard) / ih
    )
    if len(focus) == 3:
        scale *= focus[2]
    dx = x + (frame - iw * scale) * focus[0] - (e.W if mode == "right" else 0)
    dy = y + (h - ih * scale) * focus[1]
    return (dx, dy, iw * scale, ih * scale), round(72 / scale, 1)


def auto_counts(e):
    """How many times each automatic style matched in the manuscript, by rule."""
    from .boxes import BOXES, passages, rich
    from .source import auto_style

    rules = e.d.auto_styles
    if not rules:
        return []
    counts = {}
    for _, _, blocks in e.s.chapters:
        for b in blocks:
            if b.kind in ("body", "bullet", "number", "quote"):
                texts, place = [b.text], "text"
            elif b.kind == "table":
                texts, place = [c for row in b.body for c in row], "tables"
            elif b.kind == "tabs":
                texts, place = [f for line in b.body for f in line.split("\t")], "tabs"
            elif b.kind == "verse":
                texts, place = b.body, "text"
            elif b.kind in BOXES:
                texts, place = passages(b) if rich(b) else b.body, "boxes"
            elif b.kind == "footnote":
                texts, place = [b.text], "notes"
            else:
                continue
            for text in texts:
                auto_style(text, rules, place, counts)
    return [
        dict(rule=i, pattern=r.pattern or r.words, matches=counts.get(i, 0))
        for i, r in enumerate(rules)
    ]


def inspect(e):
    report = {
        "version": __version__,
        "title": e.s.meta["title"],
        "design": {**e.d.model_dump(), **e.asked},
        "profile": "native-rgb",
        "page_count": len(e.pages),
        "passes": e.history,
        "anchor_pages": e.anchors,
        "outline": e.outline,
        "tables": e.tables,
        "auto_styles": auto_counts(e),
        "spelling": spelling(e),
        "hyphenation": hyphenation(e),
        "sources": e.sources,
        "chapters": len(e.s.chapters),
        "sections": len(e.s.headings),
        "blocks": len(e.sources),
        "typography": stats(e.typography),
        "references": len(e.s.refs),
        "reference_targets": sorted(e.refs),
        "repairs": e.repairs,
        "balancing": dict(chosen=e.fitted, trials=e.trials),
        "floats": e.floated,
        "footnotes": e.footnotes,
        "scales": e.used_scale,
        "events": e.events,
        "direction": e.meta_art,
        "wraps": e.wraps,
        "opentype": e.t.opentype,
        "style_check": receipt(e),
        "spreads": e.spreads,
        "finishing": getattr(e, "finishing", {}),
        "adjustments": e.adjustments,
        "art": [],
        "pages": [],
        "issues": [],
        "inputs": e.s.hashes,
        "packages": {
            pkg: version(pkg)
            for pkg in ("reportlab", "pillow", "pyphen", "uharfbuzz", "pypdfium2", "pypdf")
        },
    }
    for p in e.pages:
        details = dict(
            number=p.number,
            kind=p.kind,
            chapter=p.chapter,
            section=p.section,
            anchors=p.anchors,
            lines=0,
        )
        report["pages"].append(details)
        if not p.furnished:
            p.box.add(furniture(e, p), 0, 0)
            p.box.add(footnotes(e, p), 0, 0)
            p.furnished = True
        spans = []
        for op in p.box.ops:
            k, x, y, *d = op
            if k == "art":
                loc, ppi = position(e, op)
                report["art"].append(
                    dict(
                        key=d[0],
                        page=p.number,
                        ppi=min(360, ppi),
                        source_ppi=ppi,
                        frame=[round(q, 3) for q in [x, y, d[1], d[2]]],
                        fit=d[3],
                    )
                )
            elif k == "line":
                size, track, col, runs, length = d
                details["lines"] += 1
                inside = x if p.number % 2 else e.W - x - length
                edge = min(
                    e.W - x - length if p.number % 2 else x, y - size * 0.76, e.H - y - size * 0.25
                )
                if (
                    edge < e.d.edge_mm * 72 / 25.4 - 0.2
                    or inside < e.d.binding_mm * 72 / 25.4 - 0.2
                ):
                    report["issues"].append(
                        dict(
                            page=p.number,
                            code="unsafe",
                            edge=round(edge, 2),
                            inside=round(inside, 2),
                            text=runs[0][2],
                        )
                    )
                u, word = x, runs[0][2]
                if size > 30 and len(runs) == 1 and len(word) == 1:
                    # An initial is fitted by its ink; its side bearings may overlap text.
                    font = e.t.faces[runs[0][1]]
                    ink = font.get_glyph_extents(font.get_nominal_glyph(ord(word)))
                    if ink and ink.width > 0:
                        u += ink.x_bearing * size / font.face.upem
                        length = ink.width * size / font.face.upem
                spans.append((u, y, length, size, word))
        # Overlapping baseline bands across independent text objects are an error.
        for i, (x, y, length, size, word) in enumerate(spans):
            for u, v, width, s, z in spans[:i]:
                if abs(y - v) < 0.67 * min(size, s) and min(u + width, x + length) - max(u, x) > 1:
                    report["issues"].append(
                        dict(
                            page=p.number, code="collision", text=[word, z], y=[round(y), round(v)]
                        )
                    )

    for row in e.overruns:
        # Lines set for a wider column than the page they are on.
        if not any(
            v["code"] == "column" and v["source"] == row["source"] for v in report["issues"]
        ):
            report["issues"].append(dict(code="column", **row))

    # A placed illustration alone does not establish caption coverage.
    def normalized(text):
        return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())

    captions = {}
    for b in e.s.art:
        kind = e.layouts.get(b.src, b.attr["layout"])
        caption = b.body[0] if kind == "mapspread" and b.body else e.caption_text(b)
        if not caption:
            continue
        number = e.sources[b.src][-1]
        drawn = "".join(
            word for op in e.pages[number - 1].box.ops if op[0] == "line" for _, _, word in op[6]
        )
        if normalized(e.sub(caption)) not in normalized(drawn):
            report["issues"].append(dict(code="caption", source=b.src, page=number))
        else:
            captions[b.src] = number
    report["captions"] = captions
    from .identity import locks

    if hasattr(e.s, "recipe") and e.s.recipe.edits:
        from .spreadedit import validate_pages

        validate_pages(e)
    report["spread_fingerprints"] = locks(e)
    report["hierarchy"] = e.d.hierarchy.audit() if e.d.hierarchy else None
    if report["hierarchy"]:
        for key, types in e.appearances.items():
            report["hierarchy"]["chapters"][key]["faces"] = types.face_info
    require(
        set(e.d.panel_plans) <= {r["source"] for r in e.lettering}, "panels", "Unknown panel page"
    )
    require(
        set(e.d.balloons)
        <= {f"{r['key']}/{i + 1}" for r in e.lettering for i in range(len(r["items"]))},
        "balloon",
        "Unknown balloon or lettering is disabled",
    )
    report["lettering"] = e.lettering
    require(set(e.d.writing) <= set(e.writing), "writing", "Unknown handout or fixed form")
    report["writing"] = e.writing
    report["baseline_fits"] = e.grid_fits
    report["optical_fits"] = e.fit_log
    report["below_300_ppi"] = [i for i in report["art"] if i["ppi"] < 300]
    from .intent import classify
    from .sparse import sparse_pages

    report["sparse_pages"] = sparse_pages(e)
    report["page_intent"] = classify(e, report)
    measured = [t for t in e.tables.values() if "before" in t]
    report["composition"] = dict(
        pictures=len({r["source"] for r in e.meta_art}),
        auto=len(e.choices),
        expanded=sum(r["added_height"] > 0 for r in e.meta_art),
        grids=len(measured),
        table_hyphens={k: sum(t[k]["hyphens"] for t in measured) for k in ("before", "after")},
        table_short={k: sum(t[k]["short"] for t in measured) for k in ("before", "after")},
    )
    report["revision"] = digest(
        [report["inputs"], report["design"], report["packages"], __version__]
    )
    return report


def backing(e, p, index):
    """The colour behind a page's picture: the last panel drawn under all of it, or the paper."""
    _, x, y, _, w, h, *_ = p.box.ops[index]
    for op in reversed(p.box.ops[:index]):
        if op[0] == "rect":
            _, left, top, across, down, color = op
            if (
                left <= x + 0.01
                and top <= y + 0.01
                and left + across >= x + w - 0.01
                and top + down >= y + h - 0.01
            ):
                return color
    return stock(e)


class Raster:
    def __init__(self, s, folder, profile=None):
        self.profile = profile
        self.s = s
        self.folder = folder
        self.paths = {}

    def get(self, key, crop, ww, hh, edge=None, paper="#FFFFFF"):
        """The picture as it prints. Its clear areas and soft edges take the paper colour."""
        target = (round(ww * 5), round(hh * 5))
        made = (key, crop, target, edge, paper)
        if made not in self.paths:
            path = self.folder / (str(len(self.paths)) + ".jpg")
            with open_picture(self.s.asset(key)) as im:
                if self.profile:
                    require(
                        im.mode in ("RGB", "RGBA", "L", "LA", "P", "1"),
                        "source_icc",
                        "Supply RGB or grayscale artwork for CMYK export",
                        key=key,
                    )
                icc = im.info.get("icc_profile")
                im = with_clear_areas(im)
                if not self.profile:
                    im = in_srgb(im)
                gray = im.mode in ("L", "LA", "1")
                if crop:
                    x, y, w, h = crop
                    im = im.crop(
                        tuple(
                            round(z)
                            for z in (
                                x * im.width,
                                y * im.height,
                                (x + w) * im.width,
                                (y + h) * im.height,
                            )
                        )
                    )
                im.thumbnail(target, Image.Resampling.LANCZOS)
                rgb = im.convert("RGB")
                if self.profile:
                    rgb = self.profile.working_rgb(rgb, icc, key, gray)
                white = self.s.design.paper_white.get(key)
                if white:
                    # Three independent transfer curves for printed RGB output.
                    # Do this on the rendered copy. Never alter linked art.
                    # The picture's own paper becomes the paper of the page, and the picture
                    # is tinted with it, as ink on that paper would be. On dark paper such
                    # ink would not show, so there the picture keeps white paper of its own.
                    page = bytes.fromhex(paper[1:])
                    if sum(page) < 3 * 128:
                        page = b"\xff\xff\xff"
                    curves = [
                        min(ground, round(v * ground / end))
                        for end, ground in zip(bytes.fromhex(white[1:]), page)
                        for v in range(256)
                    ]
                    rgb = rgb.point(curves)
                # Flatten last, so no colour correction shifts the paper around the picture.
                if "A" in im.getbands():
                    flat = Image.new("RGB", rgb.size, paper)
                    flat.paste(rgb, mask=im.getchannel("A"))
                    rgb = flat
                if edge:
                    from .edges import feather

                    rgb = feather(rgb, edge, paper)
                if self.profile:
                    self.profile.separate(rgb).save(path, quality=94, subsampling=0)
                else:
                    rgb.save(path, quality=92, subsampling=1)
            self.paths[made] = str(path)
        return self.paths[made]


def page_links(e, p):
    """The clickable areas of a page: (target, x, y, width, height), from the trim corner."""
    targets = {number: key for key, number in e.s.targets.items()}
    for op in p.box.ops:
        if op[0] != "line":
            continue
        _, x, y, size, track, _, runs, _ = op
        top, height = y - size * 0.85 - 1, size * 1.15 + 2
        if getattr(runs, "link", None):
            key, width = runs.link
            yield key, x, top, width, height
            continue
        factor = getattr(runs, "factor", 1)
        for offset, face, word in runs:
            for start, end, number in getattr(word, "links", ()):
                left, right = (
                    factor * p.types.width(((face, word[:n]),), size, track) if n else 0
                    for n in (start, end)
                )
                yield targets[number], x + offset + left - 1.5, top, right - left + 3, height


def web_links(p):
    for op in p.box.ops:
        if op[0] != "line":
            continue
        _, x, y, size, _, _, runs, width = op
        url = getattr(getattr(runs, "origin", None), "url", None)
        if url:
            yield url, (x, y - size * 0.85, x + width, y + size * 0.3)


def draw(e, path, temp, only=None, profile=None, *, export_bleed=None, clips=None, tags=None):
    # Keep the trim, scale and image transforms from the layout. Only the output canvas
    # and explicitly verified outside-bleed clipping paths may be wider.
    b = e.b if export_bleed is None else export_bleed
    width, height = e.W + 2 * b, e.H + 2 * b
    art = Raster(e.s, temp, profile)
    c = Canvas(
        str(path) if isinstance(path, Path) else path,
        pagesize=(width, height),
        invariant=1,
        pageCompression=1,
        initialFontName=e.t.names["r"],
        lang=e.d.hyphen_language.replace("_", "-"),
        trimBox=(b, b, b + e.W, b + e.H),
        bleedBox=(0, 0, width, height),
        pdfVersion=(1, 7),
    )
    c.setTitle(e.s.meta["title"])
    c.setAuthor(e.s.meta.get("author", ""))
    c.setCreator("Kernfinch " + __version__)
    # A single page has nowhere to link to, and PDF/X allows no links inside the page.
    links = {} if only or profile else {p.number: list(page_links(e, p)) for p in e.pages}
    words = wording(e.d.hyphen_language)
    linked = {key for rows in links.values() for key, *_ in rows}
    for p in e.pages:
        if only and p.number != only:
            continue
        for key in p.anchors:
            if key in e.outline or key in linked:
                c.bookmarkPage(key)
            if key in e.outline:
                c.addOutlineEntry(plain(e.outline[key]), key)
        c.translate(b, b)
        if hasattr(e.s, "selection"):
            if tags:
                c.addLiteral("/Artifact BMC")
            c.setFillColor(ink(profile, e.s.selection.brand.ground))
            c.rect(-b, -b, width, height, stroke=0, fill=1)
            if tags:
                c.addLiteral("EMC")
        types = p.types
        for index, op in tags.operations(c, p) if tags else enumerate(p.box.ops):
            k, x, y, *d = op
            if k == "line":
                size, track, color, runs, length = d
                c.setFillColor(
                    ink(
                        profile,
                        color,
                        color.lower() == types.d.ink.lower()
                        and color.lower() in ("#231f1b", "#1f1d1a"),
                    )
                )
                obj = c.beginText()
                obj.setCharSpace(track)
                factor = getattr(runs, "factor", 1)
                if factor != 1:
                    obj.setHorizScale(100 * factor)
                font = None
                for offset, face, word in runs:
                    if font != face:
                        obj.setFont(types.names[face], size)
                        font = face
                    obj.setTextOrigin(x + offset, e.H - y)
                    glyphs = types.metrics(face, word)[1]
                    if tags and getattr(word, "added", False):
                        tags.divided(obj, glyphs)
                    else:
                        obj.textOut(glyphs)
                if factor != 1:
                    obj.setHorizScale(100)
                c.drawText(obj)
            elif k == "balloon":
                from .lettering import draw as draw_balloon

                draw_balloon(c, profile, e.H, x, y, *d)
            elif k == "rect":
                w, h, color = d
                c.setFillColor(ink(profile, color))
                c.rect(x, e.H - y - h, w, h, stroke=0, fill=1)
            elif k == "dot":
                r, color = d
                c.setFillColor(ink(profile, color))
                c.circle(x, e.H - y, r, fill=1, stroke=0)
            elif k == "art":
                key, w, h, mode, focus, crop = d
                (xx, yy, ww, hh), _ = position(e, op)
                c.saveState()
                clip = c.beginPath()
                if mode == "medallion":
                    c.setStrokeColor(ink(profile, types.d.gilt))
                    c.setLineWidth(0.65)
                    c.ellipse(x - 2, e.H - y - h - 2, x + w + 2, e.H - y + 2, stroke=1, fill=0)
                    if types.d.direction == "heritage":
                        c.setLineWidth(0.35)
                        c.ellipse(x - 4, e.H - y - h - 4, x + w + 4, e.H - y + 4, stroke=1, fill=0)
                    clip.ellipse(x, e.H - y - h, w, h)
                else:
                    cx, cy, cw, ch = (clips or {}).get((p.number, index), (x, y, w, h))
                    clip.rect(cx, e.H - cy - ch, cw, ch)
                c.clipPath(clip, stroke=0, fill=0)
                paper = backing(e, p, index)
                if mode == "turned":
                    # A quarter turn to the left: the picture's top is at the page's left.
                    pic = ImageReader(art.get(key, crop, hh, ww, None, paper))
                    c.translate(xx + ww, e.H - yy - hh)
                    c.rotate(90)
                    c.drawImage(pic, 0, 0, hh, ww)
                    c.restoreState()
                    continue
                edge = e.edges.get((p.number, index))
                pic = ImageReader(art.get(key, crop, ww, hh, edge, paper))
                c.drawImage(pic, xx, e.H - yy - hh, ww, hh)
                if mode in ("leaf_left", "leaf_right") or (
                    mode in ("left", "right")
                    and e.d.direction != "legacy"
                    and e.d.mirror_binding
                    and b
                ):
                    # The mirrored strip is strictly outside trim in the spine bleed.
                    spine = e.W if mode in ("leaf_left", "left") else 0
                    inner = c.beginPath()
                    inner.rect(spine if spine else -e.b, e.H - y - h, e.b, h)
                    c.clipPath(inner, stroke=0, fill=0)
                    c.translate(2 * spine, 0)
                    c.scale(-1, 1)
                    c.drawImage(pic, xx, e.H - yy - hh, ww, hh)
                c.restoreState()
        for key, x, y, w, h in links.get(p.number, ()):
            c.linkRect(
                f"{words.page} {e.anchors[key]}",
                key,
                (x, e.H - y - h, x + w, e.H - y),
                relative=1,
                thickness=0,
                Border="[0 0 0]",
            )
        if links and e.s.web_sources:
            for url, (left, top, right, bottom) in web_links(p):
                c.linkURL(url, (left, e.H - bottom, right, e.H - top), relative=1, thickness=0)
        c.showPage()
    c.save()


def check_links(e, reader):
    """Every link in the PDF must lead to its target's page. Returns how many there are."""
    pages = {page.indirect_reference.idnum: n for n, page in enumerate(reader.pages, 1)}
    count = 0
    for p, page in zip(e.pages, reader.pages):
        notes = [a.get_object() for a in page.get("/Annots") or []]
        active = [a for a in notes if a["/Subtype"] == "/Link"]
        got = [pages.get(a["/Dest"][0].idnum) for a in active if "/Dest" in a]
        web = [
            a["/A"].get("/URI") if "/A" in a and a["/A"].get("/S") == "/URI" else None
            for a in active
            if "/Dest" not in a
        ]
        require(
            web == [url for url, _ in web_links(p)], "links", "Source link changed", page=p.number
        )
        require(
            got == [e.anchors[key] for key, *_ in page_links(e, p)],
            "links",
            "A link is missing or leads to the wrong page",
            page=p.number,
        )
        count += len(got) + len(web)
    return count


def verify(e, path, links=True):
    reader = PdfReader(path)
    require(len(reader.pages) == len(e.pages), "readback", "Page count changed")
    expected = [(plain(v), e.anchors[k]) for k, v in e.outline.items()]
    actual = [(v.title, 1 + reader.get_destination_page_number(v)) for v in reader.outline]
    require(expected == actual, "bookmarks", "Bookmark titles or destinations changed")
    fonts = set()
    for page in reader.pages:
        for ref in page["/Resources"]["/Font"].get_object().values():
            font = ref.get_object()
            require(
                "/FontFile2" in font["/FontDescriptor"] and "/ToUnicode" in font,
                "font",
                "Expected embedded Unicode font",
            )
            fonts.add(str(font["/BaseFont"]))
    counts = []
    with pdfium.PdfDocument(path) as doc:
        for i, p in enumerate(e.pages):
            pg = doc[i]
            for box, goal in [
                (pg.get_mediabox(), [0, 0, e.W + 2 * e.b, e.H + 2 * e.b]),
                (pg.get_bleedbox(), [0, 0, e.W + 2 * e.b, e.H + 2 * e.b]),
                (pg.get_trimbox(), [e.b, e.b, e.W + e.b, e.H + e.b]),
            ]:
                require(
                    max(abs(a - b) for a, b in zip(box, goal, strict=True)) < 0.002,
                    "geometry",
                    "Page geometry changed",
                    page=i + 1,
                )
            text = pg.get_textpage()
            seen = text.get_text_bounded().replace(chr(2), "-").replace("\u00ad", "-")
            got = "".join(seen.split())
            # A no-break join is drawn as a space inside a word; extraction drops spaces.
            expected = "".join(
                word for op in p.box.ops if op[0] == "line" for _, _, word in op[6]
            ).replace(" ", "")
            # PDFium uses control code 2 for a hyphen at the end of a line, and keeps a soft
            # hyphen at the end of a page.
            # PDFium can change reading order in a table. Check the complete
            # character inventory on each page instead of trusting word count.
            if Counter(got) != Counter(expected):
                raise ValueError(
                    f"Page {p.number} character mismatch {Counter(expected) - Counter(got)} / {Counter(got) - Counter(expected)}"
                )
            counts.append(len(got))
            text.close()
            pg.close()
    evidence = {}
    if "/StructTreeRoot" in reader.root_object and links:
        from .tagged import verify_structure

        evidence["structure"] = verify_structure(reader)
    return dict(
        **evidence,
        fonts=sorted(fonts),
        character_inventory=counts,
        bookmarks=len(actual),
        links=check_links(e, reader) if links else 0,
        pages=len(counts),
    )


def compose_edition(root, design=None, *, session=None):
    from .source import Design

    require(design is None or isinstance(design, dict), "design", "Provide a JSON design object")
    patch = dict(design or {})
    base = patch.pop("base_revision", None)
    require(
        "fonts" not in patch and "hand_font" not in patch,
        "fonts",
        "Font sources are selected by the project owner",
    )
    source = Source(root)
    original = source.design.model_dump()
    if "brand" in patch or "template" in patch:
        if "template" in patch:
            from .templates import Plan as Selection
            from .templates import bind
        else:
            from .brands import Selection, bind

        # A full identity can replace the title mark. Check the inputs of the
        # original project before resolving any different assets for the proof.
        if base is not None:
            require(
                base == compose_edition(root)[1]["revision"],
                "stale",
                "Source changed. Rebuild Brand Studio.",
            )
            base = None
        bind(source, Selection.model_validate(patch))
        patch = {}
        current = source.design.model_dump()
    else:
        current = original
    if "hierarchy" in patch:
        from .identity import Hierarchy

        require("style" not in patch, "style", "Use a hierarchy or a single style")
        h = Hierarchy.model_validate(patch.pop("hierarchy"))
        patch = {**source.styled(h.layers()[-1], h).model_dump(), **patch}
    current = source.styled(patch.pop("style")).model_dump() if "style" in patch else current
    for key in ("pictures", "grids"):
        if key in patch:
            require(isinstance(patch[key], dict), "design", "Expected mapping", key=key)
            settings = {**original[key]}
            for slot, values in patch[key].items():
                require(isinstance(values, dict), "design", "Expected settings", key=slot)
                settings[slot] = {**settings.get(slot, {}), **values}
            patch[key] = settings
    if patch or current != original:
        source.design = Design.model_validate({**current, **patch})

    def compose(**asked):
        e = Edition(source)
        e.asked = asked
        if session is not None:
            session.start(e, design)
        e.build()
        if session is not None:
            session.finish()
        return e, inspect(e)

    try:
        e, report = compose()
    except LayoutError as exc:
        if exc.detail["code"] != "spread_lock" or not source.design.finish_pages:
            raise
        # Up to version 3.4.0 a lock turned page finishing off for the whole book. Spreads
        # approved that way are kept that way.
        source.design = source.design.model_copy(update=dict(finish_pages=False))
        try:
            e, report = compose(finish_pages=True)
        except LayoutError:
            raise exc from None
        report["finishing"]["held"] = sorted(source.design.locks, key=int)
    if hasattr(source, "selection"):
        selection = source.selection
        b = selection.brand
        report["brand"] = dict(
            imprint=b.imprint,
            version=b.version,
            sha256=b.fingerprint(),
            mode=selection.mode,
            ground=b.ground,
            approved=bool(b.approved),
            logo=bool(
                b.logo
                and selection.mode == "full"
                and any(x["key"] == "logo" for x in report["art"])
            ),
        )
        if hasattr(source, "imprint_fonts"):
            report["brand"]["fonts"] = font_receipt(e)
        report["revision"] = digest([report["revision"], report["brand"]])
    if hasattr(source, "recipe"):
        from .templates import receipt as template_receipt

        report["template"] = template_receipt(e)
        report["revision"] = digest([report["revision"], report["template"]])
    if base is not None:
        revision = digest([report["inputs"], original, report["packages"], __version__])
        require(
            base == revision,
            "stale",
            "The project has changed. Regenerate the editor before applying this revision.",
        )
    return e, report


def produce(root, out=None, profile=None, design=None):
    with LOCK:
        e, report = compose_edition(root, design)
        if profile:
            require(out is not None, "destination", "Print output needs a directory")
            report["profile"] = "CMYK"
            report["revision"] = digest([report["revision"], profile.sha, profile.standard])
        summary = dict(
            ok=not report["issues"],
            revision=report["revision"],
            pages=len(e.pages),
            anchors=len(e.anchors),
            passes=len(e.history),
            tables=len(e.tables),
            rows=sum(e.s.table_rows.values()),
            art=len(report["art"]),
            issues=report["issues"],
            below_300_ppi=len(report["below_300_ppi"]),
            sparse_pages=[row["page"] for row in report["sparse_pages"]],
            direction=report["composition"],
        )
        if noted := font_notes(report):
            summary["font_notes"] = noted
        if out is None:
            return {**summary, "report": report}
        require(
            not out.exists() and not out.is_symlink(), "exists", "Choose an unused output directory"
        )
        require(
            not report["issues"],
            "preflight",
            "Resolve edition preflight",
            issues=report["issues"][:20],
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temp, TemporaryDirectory() as cache:
            staging = Path(temp) / "edition"
            staging.mkdir()
            pdf = staging / "interior.pdf"
            from .tagged import Tags

            tags = None if profile else Tags(e)
            draw(e, pdf, Path(cache), profile=profile, tags=tags)
            if tags:
                if design:
                    material = json.dumps(design, ensure_ascii=False, indent=2).encode()
                    (staging / "design.json").write_bytes(material)
                    report["rebuild_sha256"] = digest(material)
                tags.save(pdf)
                from .logical import transcript

                order = transcript(PdfReader(pdf), tags.lines)
                data = json.dumps(order, ensure_ascii=False, separators=(",", ":")).encode()
                (staging / "reading-order.json").write_bytes(data)
                report["reading_order"] = dict(sha256=digest(data), headings=tags.adjusted)
            if profile:
                report["color"] = profile.report()
                summary["pdfx"] = report["pdfx"] = finish(pdf, profile)
            report["verification"] = verify(e, pdf, links=not profile)
            from .artreview import review as review_art
            from .critic import analyze

            report["illustration_review"] = review_art(e.s, report)
            critique = analyze(e, report, pdf)
            report["critique"] = {k: v for k, v in critique.items() if k not in ("pages", "pairs")}
            (staging / "critique.json").write_text(
                json.dumps(critique, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            (staging / "typography.json").write_text(
                json.dumps(
                    {**review(e, report), "lines": e.typography}, ensure_ascii=False, indent=2
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
            for name, sha in e.s.hashes.items():
                require(
                    digest(e.s.path(name).read_bytes()) == sha,
                    "changed",
                    "Source changed during production",
                    path=name,
                )
            report["pdf_sha256"] = digest(pdf.read_bytes())
            (staging / "report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            try:
                staging.rename(out)
            except OSError:
                require(not out.exists(), "exists", "Another build took this folder", out=str(out))
                raise
            return {**summary, "output": str(out.resolve()), "pdf_sha256": report["pdf_sha256"]}


def agent_view(root, page, design, preview, diagnose=False):
    from ..output import raster

    require(root is not None, "edition", "Start the server with --edition-root")
    with LOCK:
        e, report = compose_edition(root, design)
        source = e.s
        if diagnose:
            return review(e, report, page)
        summary = dict(
            typography=report["typography"],
            composition=report["composition"],
            revision=report["revision"],
            ok=not report["issues"],
            pages=len(e.pages),
            issues=report["issues"],
            anchors=e.anchors,
            balancing=report["balancing"],
            style_check=report["style_check"],
            spreads=report["spreads"],
            spread_fingerprints=report["spread_fingerprints"],
            hierarchy=report["hierarchy"],
            lettering=report["lettering"],
            tables=len(e.tables),
            rows=sum(source.table_rows.values()),
            art=len(report["art"]),
            sparse_pages=report["sparse_pages"],
        )
        if noted := font_notes(report):
            summary["font_notes"] = noted
        if page is None:
            return summary
        require(1 <= page <= len(e.pages), "page", "Choose a physical page within the book")
        if preview:
            with TemporaryDirectory() as folder:
                stream = BytesIO()
                draw(e, stream, Path(folder), only=page)
                return raster(stream.getvalue(), 1)
        return {
            **summary,
            "page": report["pages"][page - 1],
            "direction": [i for i in e.meta_art if i["page"] == page],
            "sources": [src for src, rows in e.sources.items() if page in rows],
            "artwork": [row for row in report["art"] if row["page"] == page],
            "table_details": {
                src: row for src, row in e.tables.items() if page in row["placements"]
            },
            "lines": [
                dict(x=round(q[1], 2), baseline=round(q[2], 2), size=q[3], runs=q[6])
                for q in e.pages[page - 1].box.ops
                if q[0] == "line"
            ],
        }
