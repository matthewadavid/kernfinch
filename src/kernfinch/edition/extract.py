"""Infer a portable style from aggregate PDF measurements, without importing page content."""

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from pypdf import PdfReader

from ..comparison import sha
from ..model import require
from .look import ground
from .styles import contrast, library, resolve


def family(name):
    return (
        re.sub(
            r"[-_ ]?(regular|italic|semibold|bold|medium|light|roman|book|oblique)",
            "",
            re.sub("^[A-Z]{6}\\+", "", name),
            flags=re.I,
        )
        .replace(" ", "")
        .casefold()
    )


def infer(path, root=None, name=None):
    path = Path(path).resolve()
    require(shutil.which("pdftohtml"), "poppler", "Install Poppler to inspect PDF typography")
    run = subprocess.run(
        [
            "pdftohtml",
            "-xml",
            "-fontfullname",
            "-noroundcoord",
            "-zoom",
            "1",
            "-i",
            "-stdout",
            str(path),
        ],
        capture_output=True,
    )
    require(run.returncode == 0, "reference", "Could not read the reference PDF")
    try:
        tree = ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", run.stdout))
    except ET.ParseError as err:
        raise ValueError("Unreadable PDF text markup") from err
    faces = {}
    runs = []
    fonts = Counter()
    folios = []
    initials = set()
    paints = Counter()
    for page in tree.findall("page"):
        n = int(page.get("number"))
        for f in page.findall("fontspec"):
            faces[f.get("id")] = (
                re.sub("^[A-Z]{6}\\+", "", f.get("family", "")),
                round(float(f.get("size"))),
                f.get("color", "#000000").upper(),
            )
        for t in page.findall("text"):
            f, pt, color = faces[t.get("font")]
            letters = sum(c.isalnum() for fragment in t.itertext() for c in fragment)
            height = float(page.get("height"))
            if float(t.get("top")) > height * 0.87 and "".join(t.itertext()).strip() == str(n):
                mid = (float(t.get("left")) + float(t.get("width")) / 2) / float(page.get("width"))
                folios.append(mid > 0.68 if n % 2 else mid < 0.32)
            if letters == 1 and pt >= 29 and "".join(t.itertext()).strip().isalpha():
                initials.add(n)
            if letters < 2 or pt <= 0:
                continue
            fonts[(f, pt)] += letters
            runs.append(
                (
                    n,
                    float(t.get("left")),
                    float(t.get("top")),
                    float(t.get("width")),
                    float(page.get("width")),
                    f,
                    pt,
                    color,
                    letters,
                )
            )
    require(runs, "style", "No measurable live type. Use a text PDF or supply a style manually.")
    reader = PdfReader(path)
    for page in reader.pages:
        stream = page.get_contents()
        if stream is not None:
            for triple in re.findall(
                rb"(?<![.\d-])([.\d]+)\s+([.\d]+)\s+([.\d]+)\s+(?:rg|RG)\b", stream.get_data()
            ):
                try:
                    c = [float(v) for v in triple]
                except ValueError:
                    continue
                if all(0 <= x <= 1 for x in c):
                    paints["#" + "".join(f"{round(x * 255):02X}" for x in c)] += 1
    body, size = fonts.most_common(1)[0][0]
    display = Counter()
    colors = Counter()
    heads = Counter()
    baselines = {}
    spans = []
    margins = []
    for n, x, y, w, W, f, pt, c, chars in runs:
        if f == body and pt == size:
            colors[c] += chars
            if w > W * 0.38:
                baselines.setdefault(n, set()).add(round(y, 1))
                margins.append(x)
                spans.append(w)
        if max(16, size * 1.6) <= pt <= size * 3 and chars >= 4:
            display[f, pt] += 1
            heads[c] += chars
    face, title = display.most_common(1)[0][0] if display else (body, round(size * 1.9))
    steps = Counter(
        round(b - a, 1)
        for series in baselines.values()
        for a, b in zip(sorted(series), sorted(series)[1:])
        if size * 1.05 < b - a < size * 1.9
    )
    role = "body"
    if "plex" in family(face):
        role = "plex"
    if "dmserif" in family(face):
        role = "dm-italic" if "italic" in face.lower() else "dm-serif"
    layout = "nordic" if role == "plex" else "ember" if role == "dm-italic" else "heritage"
    st = library()[dict(heritage="winter", nordic="soundings", ember="copper")[layout]]

    def rgb(c):
        return bytes.fromhex(c[1:])

    def pigments(test):
        return [c for c, n in paints.most_common() if test(*rgb(c))]

    # Text on a dark page needs colors of its own, so such a page stays white.
    measured = ground(path, sorted(baselines) or sorted({r[0] for r in runs}))
    dark = measured and contrast(measured, "#FFFFFF") > 2.2
    sheet = "#FFFFFF" if dark or not measured else measured

    def snap(c):
        return next((v for v in paints if max(abs(x - y) for x, y in zip(rgb(v), rgb(c))) <= 2), c)

    body_color = snap(colors.most_common(1)[0][0])
    tints = pigments(lambda r, g, b: min(r, g, b) > 200 and max(r, g, b) - min(r, g, b) > 6)
    tints = [c for c in tints if max(abs(x - y) for x, y in zip(rgb(c), rgb(sheet))) > 2]
    if tints:
        paper = tints[0]
    elif sheet == "#FFFFFF":
        paper = st.paper
    else:  # No box has a color of its own. Take one a little darker than the page.
        paper = "#" + "".join(f"{round(v * 0.95):02X}" for v in rgb(sheet))

    def visible(c, least=3):
        return contrast(c, sheet) >= least and min(contrast(c, paper), contrast(c, "#FFFFFF")) >= 3

    palette = [c for c in pigments(lambda r, g, b: max(r, g, b) - min(r, g, b) >= 30) if visible(c)]
    special = [
        snap(c) for c, _ in heads.most_common() if visible(snap(c)) and snap(c) != body_color
    ]
    heading = (special + palette + [body_color])[0]
    accent = next(
        (
            c
            for c in palette
            if c != heading and max(abs(x - y) for x, y in zip(rgb(c), rgb(heading))) > 36
        ),
        heading,
    )
    rules = pigments(lambda r, g, b: 115 < max(r, g, b) < 220 and max(r, g, b) - min(r, g, b) > 60)
    notes = []
    overrides = dict(
        name=(name or path.stem)[:64],
        description="Inferred from PDF type and color frequencies. Review font choices and trim before use.",
        body_font="spectral" if family(body) == "spectral" else "project",
        display_font=role,
        layout=layout,
        ink=body_color if visible(body_color, 4.5) else "#202020",
        headings=heading if visible(heading) else "#333333",
        accent=accent if visible(accent) else "#444444",
        paper=paper,
        rule=rules[0] if rules else heading,
        title=max(16, min(title, 30)),
        tabs=[],
    )
    project = None
    if root:
        from .source import Source
        from .type import Type

        s = Source(root)
        project = Type(s).face_info["r"]["name"]
        if s.unstyled.fonts and "r" in s.unstyled.fonts:
            project = Path(s.unstyled.fonts["r"]).stem
        if family(project) == family(body):
            overrides["body_font"] = "project"
        base = s.unstyled.body
        if abs(base - size) > 0.55:
            overrides["scale"] = round(max(0.92, min(1.08, size / base)), 3)
        if steps:
            ratio = steps.most_common(1)[0][0] / (s.unstyled.leading * overrides.get("scale", 1))
            overrides["leading"] = round(max(0.96, min(1.08, ratio)), 3)
        if spans:
            width = s.unstyled.trim_mm[0] * 72 / 25.4 - s.unstyled.inner - s.unstyled.outer
            typical = sorted(spans)[int(len(spans) * 0.85)]
            if abs(width - typical) > 2:
                overrides["measure"] = round(max(-12, min(15, (width - typical) / 2)), 1)
    matched = family(body) == family(project or "Spectral") or family(body) == "spectral"
    if not matched:
        notes.append(
            "Body family unavailable or unverified. Supply local project fonts before approving."
        )
    if family(face) != family(body) and role == "body":
        notes.append("Display family unavailable. Using the body family for headings.")
    if not display:
        notes.append("No clear display sample. Title size estimated.")
    if dark:
        notes.append(f"The pages are dark ({measured}). The copy has white pages and dark text.")
    if not spans:
        notes.append("Too few long lines to estimate the measure.")
    style = resolve({**st.model_dump(), **overrides})
    evidence = dict(
        pdf_sha256=sha(path),
        pages=len(reader.pages),
        trim_pt=[
            round(float(v), 2)
            for v in (reader.pages[0].trimbox.width, reader.pages[0].trimbox.height)
        ],
        body=body,
        size_pt=size,
        display=face,
        title_pt=title,
        project_face=project,
        family_match=matched,
        leading_pt=steps.most_common(1)[0][0] if steps else None,
        median_line_pt=round(median(spans), 2) if spans else None,
        median_left_pt=round(median(margins), 2) if margins else None,
        top_fonts=[
            dict(face=f, size=pt, characters=chars) for (f, pt), chars in fonts.most_common(12)
        ],
        paints=dict(paints.most_common(16)),
        ground=sheet,
        notes=notes,
        composition=dict(
            folio_samples=len(folios),
            outside_votes=sum(folios),
            initial_pages=len(initials),
            dense_pages=len(baselines),
            body_start_pt=round(median([min(rows) for rows in baselines.values()]), 2)
            if baselines
            else None,
            small_pt=next(
                (pt for (f, pt), count in fonts.most_common() if 7.5 <= pt < size and count > 80),
                None,
            ),
        ),
        defaults=[
            "layout family heuristic",
            "captions",
            "figure style",
            "initials",
            "folios",
            "table bands",
        ],
        contrast=style.contrasts(),
    )
    return style, evidence


def extract_style(path, out, root=None, name=None):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh style folder")
    style, report = infer(path, root, name)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "study"
        stage.mkdir()
        (stage / "style.json").write_text(
            style.model_dump_json(indent=2), encoding="utf-8", newline="\n"
        )
        (stage / "evidence.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8", newline="\n"
        )
        stage.rename(out)
    return dict(ok=True, style=style.model_dump(), evidence=report)
