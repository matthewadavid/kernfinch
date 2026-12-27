"""Portable imprint identities. One renderer for the CLI, MCP and local studio."""

import base64
import os
import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from PIL import Image
from pydantic import Field, model_validator

from ..model import Model, digest, require, strict_load
from .advice import piece, score
from .brandfonts import families, resolve, retype, supply
from .brandfonts import notes as font_notes
from .brief import COLORS as PIGMENTS
from .brief import read, recolor
from .identity import Hierarchy
from .styles import Style, contrast

COLORS = ("ink", "headings", "accent", "rule", "paper")
MODE = Literal["full", "palette"]


def decode_logo(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(BytesIO(raw)) as im:
            if im.format != "PNG" or im.width * im.height > 25_000_000 or im.is_animated:
                raise ValueError("Choose one PNG up to 25 megapixels")
            im.verify()
        with Image.open(BytesIO(raw)) as im:
            im.load()
        return raw
    except (OSError, SyntaxError, Image.DecompressionBombError, ValueError) as err:
        raise ValueError("Use a valid still PNG up to 25 megapixels") from err


class Mark(Model):
    png: str = Field(min_length=8, max_length=1_300_000)
    reverse: str | None = Field(None, max_length=1_300_000)
    minimum_pt: float = Field(18, ge=4, le=136)
    clear_pt: float = Field(5, ge=0, le=18)

    @model_validator(mode="after")
    def fit(self):
        for png in (self.png, self.reverse):
            if png is None:
                continue
            with Image.open(BytesIO(decode_logo(png))) as im:
                if min(136, 44 * im.width / im.height) < self.minimum_pt:
                    raise ValueError("The title-page logo would be below the minimum width")
        return self


class Brand(Model):
    format: Literal["kernfinch.brand/1"] = "kernfinch.brand/1"
    imprint: str = Field(min_length=1, max_length=64)
    version: int = Field(1, ge=1)
    style: Style
    ground: str = Field("#FFFFFF", pattern=r"^#[0-9a-fA-F]{6}$")
    frame: str = Field("#183337", pattern=r"^#[0-9a-fA-F]{6}$")
    logo: Mark | None = None
    preferred_body: str = Field("Spectral", max_length=80)
    preferred_display: str = Field("DM Serif Display", max_length=80)
    imagery: str = Field("", max_length=640)
    decoration: str = Field("", max_length=320)
    grid: str = Field("Single column with mirrored margins", max_length=240)
    ornament: str = Field("&", max_length=3)
    locks: list[str] = Field(default_factory=lambda: ["ink", "headings"], max_length=25)
    series: dict = Field(default_factory=dict)
    book: dict = Field(default_factory=dict)
    chapters: dict[str, dict] = Field(default_factory=dict)
    sheets: dict[str, dict] = Field(default_factory=dict)
    tables: dict[str, dict] = Field(default_factory=dict)
    approved: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")

    def fingerprint(self):
        return digest(self.model_dump(exclude={"approved"}))

    def hierarchy(self):
        h = Hierarchy(
            publisher=self.style,
            series=self.series,
            book=self.book,
            chapters=self.chapters,
            sheets=self.sheets,
            tables=self.tables,
        )
        if self.approved:
            h = Hierarchy.model_validate({**h.model_dump(), "approved": digest(h.snapshot())})
        return h

    @model_validator(mode="after")
    def valid(self):
        if not self.imprint.strip():
            raise ValueError("Give the imprint a name")
        if set(self.locks) - set(Style.model_fields):
            raise ValueError("Unknown locked property")
        h = self.hierarchy()
        for layer in [
            *h.layers(),
            *(h.chapter(k) for k in self.chapters),
            *(h.sheet(k) for k in self.sheets),
        ]:
            for key in self.locks:
                if getattr(layer, key) != getattr(self.style, key):
                    raise ValueError(f"Locked brand property {key} changed")
            if (
                min(contrast(layer.ink, self.ground), layer.contrasts()["ink"]) < 4.5
                or min(contrast(c, self.ground) for c in (layer.headings, layer.accent)) < 3
            ):
                raise ValueError("Increase text contrast on the selected paper")
        if "banded" in self.locks and any(
            grid.banded not in (None, self.style.banded) for grid in h.tables.values()
        ):
            raise ValueError("Locked brand property banded changed")
        if self.approved and self.approved != self.fingerprint():
            raise ValueError("Approved brand changed. Fork a new version and review the proof.")
        return self


class Selection(Model):
    brand: Brand
    mode: MODE = "full"

    def patch(self):
        return {"brand": self.brand.model_dump(), "mode": self.mode}


# What a file may say about a style beside the brand itself: where it is listed, what it suits,
# what it is not for, the words of a brief that speak for or against it (see advice.py), and the
# page and cover layouts that show it best.
FILE = Path(__file__).with_name("imprints.json")
DEFAULT = "lamplight"
ABOUT = ("group", "suits", "avoid", "words", "hints", "against", "template", "parts")
ABOUT += ("trim_mm", "type", "arrangement")


def personal():
    """The folder with a person's own styles, one JSON file each. It is never part of a project
    or of Kernfinch, so these styles stay on this computer."""
    return Path(os.environ.get("KERNFINCH_STYLES") or Path.home() / ".kernfinch/styles")


def records():
    """Every style by its key: those that come with Kernfinch, then a person's own. An own style
    with the key of a bundled one takes its place."""
    found = strict_load(FILE.read_bytes())
    folder = personal()
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,40}", path.stem):
            continue
        row = strict_load(path.read_bytes(), path.name)
        require(isinstance(row, dict), "brand", "A style is one JSON object", file=str(path))
        found[path.stem] = {**row, "group": "Your styles"}
    return found


def about(key=None):
    """What the files say about each style beside its brand."""
    rows = {k: {name: v[name] for name in ABOUT if name in v} for k, v in records().items()}
    return rows if key is None else rows.get(key, {})


def catalog():
    return {
        k: Brand.model_validate({name: x for name, x in v.items() if name not in ABOUT})
        for k, v in records().items()
    }


def default():
    """The style of a sheet that names none."""
    return catalog()[DEFAULT]


def listing():
    """The styles as a short list to choose from."""
    said = about()
    return {
        k: dict(
            name=b.imprint if said[k].get("group") == "Your styles" else b.style.name,
            group=said[k].get("group", ""),
            suits=said[k].get("suits", ""),
            avoid=said[k].get("avoid", ""),
            description=b.style.description,
            template=said[k].get("template", "hearth"),
            text=b.preferred_body,
            headings=b.preferred_display,
            colors=dict(
                ink=b.style.ink,
                headings=b.style.headings,
                accent=b.style.accent,
                rule=b.style.rule,
                paper=b.style.paper,
                ground=b.ground,
            ),
        )
        for k, b in catalog().items()
    }


def load(value):
    choices = catalog()
    if value in choices:
        return choices[value]
    path = Path(value)
    require(
        path.is_file(),
        "brand",
        "No style has this name, and there is no such file. The command brands lists the styles",
        brand=str(value),
        styles=sorted(choices),
    )
    row = strict_load(path.read_bytes(), path.name)
    if isinstance(row, dict):
        row = {k: v for k, v in row.items() if k not in ABOUT}
    return Brand.model_validate(row)


CLEAR = 2.5  # Points from which a brief says enough to choose a style by.
PLAIN = ("lamplight", "broadsheet", "gridline")  # What suits most texts when nothing points.


def rank(scores, said):
    """The keys of the styles, best first. The places that no word of the brief decides go to
    the neighbors of the best style, or to the plainest ones when the brief says nothing."""
    keys = list(scores)
    best = max(keys, key=lambda k: scores[k]["points"])
    if scores[best]["points"] > 0:
        near = [k for k in keys if said[k].get("group") == said[best].get("group")]
    else:
        near = [k for k in PLAIN if k in keys]
    return sorted(
        keys,
        key=lambda k: (
            -scores[k]["points"],
            near.index(k) if k in near else len(near),
            keys.index(k),
        ),
    )


def recommend(key, row, kind=None):
    """The page size that suits the job and the command that makes it."""
    if kind:
        from .pieces import KINDS

        size = KINDS[kind][0]
        steps = [
            f"kernfinch start {kind} --out {kind}.md",
            f"kernfinch make {kind}.md --style {key} --out My{kind.title()}",
        ]
    else:
        size = row.get("trim_mm") or (152.4, 228.6)
        steps = [f"kernfinch make story.docx --style {key} --out MyBook"]
    return dict(size_mm=list(size), commands=steps)


def propose(brief, name=None, logo=None, reference=None, root=None):
    """Rank editorial directions locally. Agents can further refine any unlocked field."""
    import unicodedata

    require(isinstance(brief, str), "brief", "Give the brief as text")
    terms = set(re.findall(r"[a-z]+", unicodedata.normalize("NFKD", brief).lower()))
    asked = read(brief, families(root))
    require(
        terms or asked["colors"] or logo or reference,
        "brief",
        "Describe the product, provide a logo or choose a reference PDF",
    )
    choices = catalog()
    rows = about()
    # In "navy and gold headings", gold is a color and not a gold rush.
    scores = score(brief, rows, set(PIGMENTS) if asked["colors"] else ())
    clear = max(row["points"] for row in scores.values()) >= CLEAR
    order = rank(scores, rows)
    kind = piece(brief)
    evidence = {}
    named = {k: asked[k] for k in ("colors", "fonts") if asked[k]}
    if reference:
        from .extract import infer

        style, evidence = infer(reference, root=root)
        choices["reference"] = Brand(
            imprint=name or style.name,
            style=style,
            ground=evidence["ground"],
            locks=[],
            preferred_body=evidence["body"],
            preferred_display=evidence["display"] or evidence["body"],
        )
    if logo:
        with Image.open(BytesIO(decode_logo(logo.png))) as im:
            image = im.convert("RGBA")
            image.thumbnail((180, 180))
            pixels = [
                (r, g, b)
                for r, g, b, a in (
                    image.get_flattened_data()
                    if hasattr(image, "get_flattened_data")
                    else image.getdata()
                )
                if a >= 160 and min(r, g, b) < 215
            ]
            require(pixels, "logo", "Choose a primary mark with visible dark ink")
            from collections import Counter

            rgb = Counter(pixels).most_common(1)[0][0]
            evidence["logo_ink"] = "#%02X%02X%02X" % rgb
    if named:
        evidence["brief"] = named
    ranking = []
    for key, choice in choices.items():
        found = scores.get(key, dict(points=0, hits=[], against=[]))
        hits = found["hits"]
        style = choice.style
        why = []
        if key == "reference":
            why.append("Matched the supplied publication")
        if hits:
            why.append("Brief matches " + ", ".join(hits))
        if found["against"]:
            why.append("Speaks against it: " + ", ".join(found["against"]))
        if logo and "headings" in asked["colors"]:
            why.append("The brief names the heading color, so the mark's is not used")
        elif logo:
            tint = evidence["logo_ink"]
            if min(contrast(tint, c) for c in (choice.ground, style.paper, "#FFFFFF")) >= 3:
                style = Style.model_validate({**style.model_dump(), "headings": tint})
                why.append("Heading color sampled from the primary mark")
            else:
                style = Style.model_validate({**style.model_dump(), "rule": tint})
                why.append("Logo pigment reserved for rules to protect contrast")
        props = choice.model_dump()
        props.update(
            imprint=name or "New imprint",
            style=style.model_dump(),
            logo=logo.model_dump() if logo else None,
        )
        if asked["colors"]:
            props["style"], props["ground"], props["frame"], said = recolor(
                props["style"], choice.ground, choice.frame, asked["colors"]
            )
            props["style"]["description"] = f"The {style.name} layout in the colors of a brief."
            why += said
        if asked["fonts"]:
            props = retype(props, asked["fonts"])
            parts = dict(body="text", display="headings")
            said = ", ".join(f"{parts[k]} in {v}" for k, v in asked["fonts"].items())
            why.append(f"Typefaces from the brief: {said}")
        if terms and not hits and key != "reference":
            why.append(f"Nothing {'else ' if named else ''}in the brief points here")
        ranking.append(
            (
                -1 if key == "reference" else order.index(key),
                dict(
                    direction=key,
                    reason=why + [props["style"]["description"]],
                    avoid=rows.get(key, {}).get("avoid", ""),
                    make=recommend(key, rows[key], kind) if key in rows else None,
                    brand=Brand.model_validate(props).model_dump(),
                ),
            )
        )
    return dict(
        clear=clear or bool(reference),
        piece=kind,
        directions=[v for place, v in sorted(ranking, key=lambda pair: pair[0])[:3]],
        evidence=evidence,
        notes=asked["notes"] + supply(asked["fonts"], root),
    )


def bind(source, selection):
    """Apply a validated snapshot in memory and keep the source project intact."""
    b = selection.brand
    h = b.hierarchy()
    style = h.layers()[-1]
    if selection.mode == "palette":
        # Preserve the exact geometry, type, features and chapter-specific metrics.
        from .source import Design

        d = source.design.model_dump()
        opts = style.settings(source.unstyled)
        d.update({k: opts[k] for k in ("ink", "gilt", "accent", "rule", "pale", "tab_colors")})
        if source.design.style:
            d["style"].update({k: getattr(style, k) for k in (*COLORS, "tabs")})
        if source.design.hierarchy:
            require(
                not source.design.hierarchy.approved,
                "brand",
                "Review the approved hierarchy before recoloring",
            )
            colors = {k: getattr(style, k) for k in (*COLORS, "tabs")}
            d["hierarchy"]["book"].update(colors)
            for group in ("chapters", "sheets"):
                for layer in d["hierarchy"].get(group, {}).values():
                    layer.update({k: v for k, v in colors.items() if k in layer})
        source.design = Design.model_validate(d)
    else:
        from .source import Design

        source.design = Design.model_validate(
            {**source.styled(style, h).model_dump(), "ornament": b.ornament}
        )
        source.imprint_fonts = resolve(b, source.root)
        if not b.logo:
            source.meta.pop("logo", None)
        if b.logo:
            source.brand_assets = TemporaryDirectory(prefix="kf-brand-")
            source.brand_logo = Path(source.brand_assets.name) / "logo.png"
            source.brand_logo.write_bytes(decode_logo(b.logo.png))
            source.meta["logo"] = True
    source.selection = selection


def audit(report, brand, mode="full"):
    b = brand
    st = b.hierarchy().layers()[-1]
    d = report["design"]
    errors = []
    for key, role in zip(COLORS, ("ink", "gilt", "accent", "rule", "pale")):
        if getattr(st, key).lower() != d[role].lower():
            errors.append(role)
    if mode == "full":
        if d.get("style") != st.model_dump():
            errors.append("typography or layout")
        if not (report.get("style_check") or {}).get("consistent"):
            errors.append("style overrides")
        if d.get("ornament") != b.ornament:
            errors.append("ornament")
        if d.get("hierarchy") != b.hierarchy().model_dump():
            errors.append("hierarchy")
    receipt = report.get("brand", {})
    if receipt.get("ground") != b.ground:
        errors.append("page color")
    if (
        receipt.get("approved") != bool(b.approved)
        or receipt.get("version") != b.version
        or receipt.get("imprint") != b.imprint
    ):
        errors.append("imprint or approval")
    if receipt.get("sha256") != b.fingerprint() or receipt.get("mode") != mode:
        errors.append("brand revision or application mode")
    ratios = {k: min(v, contrast(getattr(st, k), b.ground)) for k, v in st.contrasts().items()}
    return dict(
        ok=not errors,
        drift=errors,
        imprint=b.imprint,
        version=b.version,
        mode=mode,
        contrast=ratios,
        warnings=[role for role, v in ratios.items() if v < 4.5],
        fonts=font_notes(report),
        production_issues=report.get("issues", []),
        flags=report["typography"]["flagged_lines"],
    )
