"""Recover reusable geometry and typography from live pages, never their manuscript."""

import json
import math
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from ..comparison import sha
from ..model import require
from .brands import Brand
from .builder import parents
from .extract import infer
from .look import match, observe
from .masters import Grid, Layout
from .styles import Style, contrast
from .templates import plan


def number(x, default=0):
    try:
        return float(x)
    except (ValueError, TypeError):
        return default


def measure(w, h, rows, notes):
    # Collect repeated edges rather than the bounding box of an isolated short line.
    inner = []
    outer = []
    tops = []
    gaps = []
    full = 0
    for n, rr in rows.items():
        body = [
            (x, y, dx)
            for x, y, dx in rr
            if 0.12 * w < dx < 0.95 * w and 0.04 * w < x and x + dx <= w and 45 < y < h - 56
        ]
        if not body:
            continue
        left = min(i[0] for i in body)
        right = max(i[0] + i[2] for i in body)
        if right - left < 0.45 * w:
            continue
        (inner if n % 2 else outer).append(left)
        (outer if n % 2 else inner).append(w - right)
        tops.append(min(i[1] for i in body))
        first = [
            x + v
            for x, y, v in body
            if x < w * 0.38 and 0.22 * w < v < 0.465 * w and x + v < w * 0.52
        ]
        second = [x for x, y, v in body if w * 0.45 < x < w * 0.68 and v > 0.2 * w]
        # A line can hang past the edge of its column, so no single line decides.
        gap = (
            sorted(second)[len(second) // 5] - sorted(first)[-1 - len(first) // 5]
            if (first and second)
            else 0
        )
        if 6 < gap < 40:
            gaps.append(gap)
        elif any(v > w * 0.51 for x, y, v in body):
            full += 1
    if not inner:
        notes.append("No consistent story edges. Used default margins.")

    def value(values, low, high, default):
        if not values:
            return default
        return round(min(high, max(low, median(values))), 1)

    a = value(inner, 25, 95, 70)
    b = value(outer, 25, 95, 63)
    columns = 2 if gaps and len(gaps) >= max(1, full * 0.35) and w - a - b >= 300 else 1
    if w - a - b < 195:
        a = b = round((w - 205) / 2, 1)
    top = value(sorted(tops)[: max(1, len(tops) // 2)], 54, 84, 68)
    return (
        Grid(inner=a, outer=b, literary_inner=a, literary_outer=b, top=top),
        columns,
        value(gaps, 12, 32, 18),
        len(tops),
    )


def pdf_info(path):
    style, e = infer(path, name="Reference study")
    proc = subprocess.run(
        [
            "pdftohtml",
            "-f",
            "1",
            "-l",
            "64",
            "-xml",
            "-i",
            "-noroundcoord",
            "-zoom",
            "1",
            "-stdout",
            str(path),
        ],
        capture_output=True,
        check=True,
    )
    tree = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", proc.stdout))
    w, h = e["trim_pt"]
    rows = {}
    fonts = {}
    for pg in tree.findall("page"):
        n = int(pg.get("number"))
        ox = (float(pg.get("width")) - w) / 2
        oy = (float(pg.get("height")) - h) / 2
        fonts.update({f.get("id"): number(f.get("size")) for f in pg.findall("fontspec")})
        rows[n] = [
            (number(t.get("left")) - ox, number(t.get("top")) - oy, number(t.get("width")))
            for t in pg.findall("text")
            if abs(fonts[t.get("font")] - e["size_pt"]) < 1.2
        ]
    return style, e, rows


def idml_info(path):
    notes = []
    with ZipFile(path) as z:
        require(
            len(z.infolist()) <= 12000 and sum(i.file_size for i in z.infolist()) < 384_000_000,
            "reference",
            "IDML exceeds inspection limits",
        )

        def xml(name):
            require(
                name in z.namelist() and z.getinfo(name).file_size < 20_000_000,
                "reference",
                "Required IDML part unavailable",
                part=name,
            )
            value = z.read(name)
            require(b"<!ENTITY" not in value.upper(), "reference", "Use plain IDML XML")
            return ET.fromstring(value)

        prefs = xml("Resources/Preferences.xml").find(".//DocumentPreference")
        require(prefs is not None, "reference", "No document preferences")
        w, h = [number(prefs.get(k)) for k in ("PageWidth", "PageHeight")]
        colors = {}
        if "Resources/Graphic.xml" in z.namelist():
            for c in xml("Resources/Graphic.xml").iter("Color"):
                nums = [number(x) for x in c.get("ColorValue", "").split()]
                if c.get("Space") == "CMYK" and len(nums) == 4:
                    nums = [255 * (1 - v / 100) * (1 - nums[3] / 100) for v in nums[:3]]
                elif c.get("Space") != "RGB":
                    continue
                if len(nums) == 3:
                    colors[c.get("Self")] = "#" + "".join(
                        f"{min(255, max(0, round(x))):02X}" for x in nums
                    )
        styles = [
            s
            for s in xml("Resources/Styles.xml").iter("ParagraphStyle")
            if 6 <= number(s.get("PointSize")) <= 200
        ]

        def choose(pattern, pt):
            return (
                min(
                    styles,
                    key=lambda s: (
                        not re.search(pattern, s.get("Name", ""), re.I),
                        abs(number(s.get("PointSize")) - pt),
                    ),
                )
                if styles
                else ET.Element("ParagraphStyle")
            )

        body = choose(r"^body|normal|prose", 11)
        head = choose(r"chapter title|heading 1|headline", 22)

        def paint(s, fallback):
            col = colors.get(s.get("FillColor"), fallback)
            return col if contrast(col, "#FFFFFF") >= 4.5 else fallback

        def face(s):
            return s.findtext("Properties/AppliedFont") or s.get("AppliedFont", "Unknown")

        display = face(head).lower()
        sf = "plex" if "plex" in display else "dm-serif" if "dm serif" in display else "body"
        st = Style(
            name="Reference study",
            ink=paint(body, "#252220"),
            headings=paint(head, "#3B4542"),
            display_font=sf,
            title=max(16, min(30, number(head.get("PointSize"), 21))),
        )
        if not styles:
            notes.append("No explicit point sizes. Confirm inherited paragraph settings manually.")
        rows = {}
        count = 0
        multi = Counter()
        spreads = [
            x.get("src")
            for x in xml("designmap.xml")
            if x.tag.split("}")[-1] == "Spread" and x.get("src")
        ]
        for n in spreads[:64]:
            root = xml(n)

            def offset(a):
                v = [float(x) for x in a.get("ItemTransform", "1 0 0 1 0 0").split()]
                return v[4:] if len(v) == 6 and v[:4] == [1, 0, 0, 1] else None

            pages = []
            for pg in root.iter("Page"):
                count += 1
                rows[count] = []
                if offset(pg):
                    pages.append((count, *offset(pg)))
            for frame in root.iter("TextFrame"):
                trans = offset(frame)
                if not trans:
                    continue
                points = [
                    list(map(float, i.get("Anchor", "").split()))
                    for i in frame.iter("PathPointType")
                ]
                if not points or any(len(pt) != 2 for pt in points):
                    continue
                x = min(i[0] for i in points) + trans[0]
                y = min(i[1] for i in points) + trans[1]
                dx = max(i[0] for i in points) + trans[0] - x
                for ident, px, py in pages:
                    if px <= x + dx / 2 < px + w:
                        rows[ident].append((x - px, y - py, dx))
                        pref = frame.find("TextFramePreference")
                        if pref is not None and number(pref.get("TextColumnCount")) == 2:
                            multi[number(pref.get("TextColumnGutter"), 18)] += 1
        require(count, "reference", "No pages in the IDML")
        e = dict(
            trim_pt=[w, h],
            body=face(body),
            display=face(head),
            size_pt=number(body.get("PointSize"), 10.5),
            leading_pt=number(body.findtext("Properties/Leading")),
            notes=notes,
            spreads=len(spreads),
            sampled_pages=count,
            explicit_gutter=multi.most_common()[0][0] if multi else None,
            swatches=len(colors),
            paragraph_styles=len(styles),
        )
        return st, e, rows


def convert(path, tmp):
    from ..native import APPLE

    require(sys.platform == "darwin", "native", "Use an IDML export or InDesign on macOS")
    copy = Path(tmp) / "reference.indd"
    shutil.copyfile(path, copy)
    script = copy.with_suffix(".jsx")
    script.write_text(
        """(function(){var old=app.scriptPreferences.userInteractionLevel,d;
    try{app.scriptPreferences.userInteractionLevel=UserInteractionLevels.NEVER_INTERACT;
    d=app.open(File(%s),false);d.exportFile(ExportFormat.INDESIGN_MARKUP,File(%s),false);}
    finally{try{if(d&&d.isValid)d.close(SaveOptions.NO);}finally{app.scriptPreferences.userInteractionLevel=old;}}})();"""
        % (json.dumps(str(copy)), json.dumps(str(copy.with_suffix(".idml")))),
        encoding="utf-8",
        newline="\n",
    )
    for attempt in range(2):
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", APPLE, str(script)], capture_output=True, timeout=250
        )
        if result.returncode == 0 or copy.with_suffix(".idml").exists():
            break
        if not attempt:
            from time import sleep

            sleep(1)
    require(
        result.returncode == 0 and copy.with_suffix(".idml").is_file(),
        "native",
        "Could not export a copy. Supply an IDML file.",
    )
    return copy.with_suffix(".idml")


def plain(seen):
    """Parts for a layout that is not in the library: what the pages show, and nothing drawn
    where they show nothing."""
    if "opener" not in seen:
        return seen
    return {**dict(alignment="left", divider="none", title="classic", space=0), **seen}


def arrangement(path, e, columns, style, art):
    """The layout of a PDF: its key, the parts that the pages show, and the style with the size
    of its titles. The key is None if no stock layout has all of these parts."""
    parts, title, pages = observe(path, e["size_pt"], e["trim_pt"], e["ground"])
    key = match(parts, title, columns, art)
    if key:
        scale = plan(key).template.parts.scale or 1
    else:
        scale = min(2, max(0.8, (title or 25) / 25))
        if title and abs(scale - 1) > 0.12:
            parts["scale"] = round(scale, 2)
        else:
            scale = 1
    if title and style:
        # A title in a novel is set 3 points larger than the style says.
        size = min(30, max(16, title / scale - 3))
        style = Style.model_validate({**style.model_dump(), "title": round(size, 1)})
    e["layout"] = dict(match=key, parts=parts, title_pt=title, **pages)
    return key, parts, style


def trace(path, key=None, brand=None, root=None):
    path = Path(path).resolve()
    kind = path.suffix.lower()
    require(
        kind in (".pdf", ".idml", ".indd") and path.is_file(),
        "reference",
        "Choose a PDF, IDML or INDD reference",
    )
    with TemporaryDirectory() as tmp:
        try:
            st, e, rows = (
                pdf_info(path)
                if kind == ".pdf"
                else idml_info(convert(path, tmp) if kind == ".indd" else path)
            )
        except (BadZipFile, ET.ParseError, subprocess.SubprocessError) as ex:
            raise ValueError("Reference could not be measured") from ex
    w, h = e["trim_pt"]
    require(
        w >= 350 and h >= 490 and w <= h,
        "reference",
        "Choose a portrait book saved as single pages",
    )
    grid, columns, gutter, samples = measure(w, h, rows, e["notes"])
    if e.get("explicit_gutter") is not None:
        columns = 2
        gutter = min(32, max(12, e["explicit_gutter"]))
    from .source import Source

    target = Source(root).design if root else None
    if target:
        w, h = [mm * 72 / 25.4 for mm in target.trim_mm]
    # Letters can hang 3 points into the margin and must stay clear of the binding.
    inner = max(20, math.ceil((target.binding_mm if target else 17) * 72 / 25.4 * 10) / 10 + 3)
    outer = max(20, math.ceil((target.edge_mm if target else 5) * 72 / 25.4 * 10) / 10)
    usable = math.floor(w * 10) / 10
    if columns == 2 and usable - inner - outer < 300:
        columns = 1
        e["notes"].append("Two columns would violate the binding clearance. Using one column.")
    maximum = usable - (300 if columns == 2 else 255)
    require(
        maximum >= inner + outer and h >= 476, "trim", "Target trim is too small for this binding"
    )
    inside = max(inner, min(grid.inner, maximum - outer))
    outside = max(outer, min(grid.outer, maximum - inside))
    top = max(48, min(grid.top, math.floor(h - 360 - grid.bottom)))
    if (inside, outside, top) != (grid.inner, grid.outer, grid.top):
        e["notes"].append("Margins adapted to the target book and binding allowance.")
        grid.inner = grid.literary_inner = inside
        grid.outer = grid.literary_outer = outside
        grid.top = top
    found, seen = None, {}
    if kind == ".pdf" and key is None:
        art = target is None or bool(Source(root).art)
        found, seen, st = arrangement(path, e, columns, st, art)
        if not found:
            e["notes"].append(
                "No stock layout has the same parts. Used the parts that the pages show."
                if seen
                else "The parts of the layout could not be recognized. Used the default layout."
            )
    use = brand or Brand(
        imprint="Reference study",
        style=st,
        ground=e.get("ground", "#FFFFFF"),
        preferred_body=e["body"][:80],
        preferred_display=e["display"][:80],
    )
    t = plan(
        # The first version has no decoration that the reference would not have.
        key or found or ("expedition@1" if columns == 2 else "hearth@1"),
        use,
        parts={**({} if found else plain(seen)), "columns": columns, "gutter": gutter},
    )
    require(t.template.parts, "template", "Choose an interior for extraction")
    if seen.keys() >= {"running", "folio"}:
        # The layout draws the head and the number as the reference has them.
        t.builder = Layout(name="Reference study", grid=grid)
    else:
        style = "indexed" if columns == 2 else "classic"
        t.builder = parents("Reference study", w, h, grid, style)
    e.update(
        reference_sha256=sha(path),
        source=kind[1:],
        target_pt=[w, h],
        columns=columns,
        gutter_pt=gutter,
        measured_pages=samples,
        brand_override=bool(brand),
    )
    e["notes"].append(
        "Estimated parent style and margins. Verify fonts, geometry, image crops and all page breaks."
    )
    return t, e
