"""Portable style sheets for native editions. No manuscript paths or embedded fonts."""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..model import Model, digest, require, strict_load


def contrast(a, b):
    def y(hexcode):
        def lum(x):
            x /= 255
            return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

        return sum(lum(c) * w for c, w in zip(bytes.fromhex(hexcode[1:]), (0.2126, 0.7152, 0.0722)))

    lo, hi = sorted([y(a), y(b)])
    return round((hi + 0.05) / (lo + 0.05), 2)


class Style(Model):
    format: Literal["kernfinch.style/1"] = "kernfinch.style/1"

    @field_validator("format", mode="before")
    @classmethod
    def read_previous(cls, value):
        return "kernfinch.style/1" if value == "ilayout.style/1" else value

    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=320)
    # Semantic roles in reading order. Paper is the tint used behind panels.
    ink: str = Field(default="#231f1b", pattern=r"^#[0-9a-fA-F]{6}$")
    headings: str = Field(default="#836727", pattern=r"^#[0-9a-fA-F]{6}$")
    accent: str = Field(default="#8A3B2E", pattern=r"^#[0-9a-fA-F]{6}$")
    rule: str = Field(default="#B59A5C", pattern=r"^#[0-9a-fA-F]{6}$")
    paper: str = Field(default="#F9F5EB", pattern=r"^#[0-9a-fA-F]{6}$")
    layout: Literal["heritage", "nordic", "ember"] = "heritage"
    body_font: Literal["project", "spectral"] = "project"
    display_font: Literal["match", "body", "dm-serif", "dm-italic", "plex"] = "match"
    caption: Literal["classic", "small_caps", "rubric"] = "small_caps"
    figures: Literal["tabular", "oldstyle", "proportional"] = "tabular"
    title: float = Field(21, ge=16, le=30)
    scale: float = Field(1, ge=0.92, le=1.08)
    leading: float = Field(1, ge=0.96, le=1.08)
    measure: float = Field(0, ge=-12, le=15)
    banded: bool = False
    outside: bool = False
    initials: bool = True
    tabs: list[str] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def safe(self):
        import re

        if any(not re.fullmatch(r"#[a-fA-F0-9]{6}", x) for x in self.tabs):
            raise ValueError("Invalid tab color")
        if not self.name.strip():
            raise ValueError("Name the style")
        if min(self.contrasts().values()) < 3:
            raise ValueError("Increase text contrast on paper and white to at least 3:1")
        return self

    def contrasts(self):
        return {
            k: min(contrast(getattr(self, k), bg) for bg in (self.paper, "#FFFFFF"))
            for k in ("ink", "headings", "accent")
        }

    def display(self):
        if self.display_font != "match":
            return self.display_font
        return {"heritage": "body", "nordic": "plex", "ember": "dm-italic"}[self.layout]

    def settings(self, base):
        opts = dict(
            direction=self.layout,
            ink=self.ink,
            gilt=self.headings,
            accent=self.accent,
            rule=self.rule,
            pale=self.paper,
            title=self.title,
            band_rows=self.banded,
            outer_folios=self.outside,
            drop_caps=self.initials,
            caption_style=self.caption,
            tab_colors=self.tabs or [self.headings, self.accent],
            features={
                "kern": True,
                {"tabular": "tnum", "oldstyle": "onum", "proportional": "pnum"}[self.figures]: True,
            },
        )
        for attr in ("inner", "outer", "literary_inner", "literary_outer"):
            opts[attr] = getattr(base, attr) + self.measure
        for attr in ("body", "literary", "leading", "literary_leading"):
            opts[attr] = round(
                getattr(base, attr) * self.scale * (self.leading if "leading" in attr else 1), 4
            )
        return opts


def library():
    return {
        "winter": Style(
            name="Winter Folio",
            description="Illustrated tales · gold labels, double portrait rules and red bestiary titles.",
            tabs=["#9A7B2D", "#31566E", "#8A3B2E", "#262422", "#31566E", "#9A7B2D"],
        ),
        "soundings": Style(
            name="Soundings",
            description="Field guides · ink-blue rules, technical headings and outside folios.",
            layout="nordic",
            headings="#205263",
            accent="#155568",
            rule="#729398",
            paper="#EAF3F5",
            title=19,
            banded=True,
            outside=True,
            caption="rubric",
        ),
        "copper": Style(
            name="Copperplate",
            description="Literary fiction · copper ornaments, italic titles and oldstyle figures.",
            layout="ember",
            headings="#75412C",
            accent="#842F29",
            rule="#AF7755",
            paper="#FDF1E2",
            figures="oldstyle",
        ),
        "night": Style(
            name="Night Edition",
            description="Graphic fiction · strong red chapter marks and a compact display serif.",
            layout="nordic",
            ink="#201D23",
            headings="#492D3D",
            accent="#962638",
            rule="#BD6254",
            paper="#F8EDE6",
            display_font="dm-serif",
            body_font="spectral",
            title=23,
            caption="rubric",
            outside=True,
            initials=False,
        ),
        "grove": Style(
            name="Orchard",
            description="Natural history · botanical greens, striped tables and wide margins.",
            headings="#27513C",
            accent="#805521",
            rule="#83976C",
            paper="#F0F3EA",
            display_font="dm-serif",
            figures="proportional",
            measure=5,
            banded=True,
        ),
        "press": Style(
            name="Newsprint",
            description="Essays · narrow side margins, restrained black typography and a red accent.",
            layout="nordic",
            display_font="body",
            headings="#292928",
            accent="#8C2F29",
            rule="#6F6B65",
            paper="#F5F3F1",
            measure=-4,
            caption="classic",
            initials=False,
            title=23,
        ),
    }


def project_style(design, name="Project design"):
    """Describe an unstyled design as a style, so editors start from the book's own values."""
    features = design.features
    figures = next(
        (
            f
            for f, k in (("tabular", "tnum"), ("oldstyle", "onum"), ("proportional", "pnum"))
            if features.get(k)
        ),
        "tabular",  # Matches the bundled faces' default figures when no feature is set.
    )
    return Style.model_construct(
        name=name,
        description="The book's current settings before any style is applied.",
        ink=design.ink,
        headings=design.gilt,
        accent=design.accent,
        rule=design.rule,
        paper=design.pale,
        layout=design.direction if design.direction != "legacy" else "heritage",
        body_font="project",
        display_font="match" if design.fonts.get("display") else "body",
        caption=design.caption_style,
        figures=figures,
        title=design.title,
        scale=1,
        leading=1,
        measure=0,
        banded=design.band_rows,
        outside=design.outer_folios,
        initials=design.drop_caps,
        tabs=list(design.tab_colors),
    )


def resolve(style):
    if isinstance(style, str):
        require(style in library(), "style", "Unknown style", choices=sorted(library()))
        return library()[style]
    return Style.model_validate(style)


def load_style(value):
    if value in library():
        return resolve(value)
    file = Path(value)
    require(file.is_file(), "style", "Choose a library key or a JSON file")
    return resolve(strict_load(file.read_bytes(), file.name))


# What a style scales or shifts from the project's own value.
SCALED = {
    *("inner", "outer", "literary_inner", "literary_outer"),
    *("body", "literary", "leading", "literary_leading"),
}


def receipt(e):
    s = e.d.style
    if not s:
        return None
    faces = e.t.face_info
    requested = s.settings(e.s.unstyled)
    # A style sets these outright, so what system.json says about them has no effect.
    replaced = {
        key: getattr(e.s.unstyled, key)
        for key in sorted((requested.keys() - SCALED) & e.s.written)
        if getattr(e.s.unstyled, key) != getattr(e.d, key)
    }
    recipe = getattr(e.s, "recipe", None)
    if recipe and recipe.builder and recipe.builder.grid:
        requested.update(recipe.builder.grid.settings())
    overrides = {
        key: getattr(e.d, key) for key, value in requested.items() if getattr(e.d, key) != value
    }
    ratios = s.contrasts()
    imprint = getattr(e.s, "imprint_fonts", None)
    own = imprint.files(s) if imprint else {}
    if "r" in e.d.fonts and s.body_font == "project":
        own.setdefault("r", e.d.fonts["r"])
    if "display" in e.d.fonts and s.display_font == "match":
        own.setdefault("display", e.d.fonts["display"])
    return dict(
        style=s.name,
        style_sha256=digest(s.model_dump()),
        faces=faces,
        contrast=ratios,
        caution=[k for k, v in ratios.items() if v < 4.5],
        overrides=overrides,
        **(dict(replaced=replaced) if replaced else {}),
        consistent=not overrides,
        display="project" if "display" in own else s.display(),
        body="project" if "r" in own else "spectral",
        measure_pt=round(e.W - e.d.inner - e.d.outer, 2),
        leading_ratio=round(e.d.leading / e.d.body, 3),
    )


def compare_checks(report, baseline=None):
    """Check effective settings, including actual font binaries, across related volumes."""
    require(
        all(isinstance(r, dict) for r in (report, {} if baseline is None else baseline)),
        "style",
        "Give the report.json of a built edition",
    )
    check = report.get("style_check")
    require(check, "style", "Build the edition with a style first")
    issues = []
    if not check["consistent"]:
        issues.append("overrides")
    if baseline is not None:
        base = baseline.get("style_check")
        require(base, "style", "The baseline has no applied style")
        if not base["consistent"]:
            issues.append("baseline overrides")
        if check["style_sha256"] != base["style_sha256"]:
            issues.append("style")

        def hashes(c):
            return {k: v["sha256"] for k, v in c["faces"].items()}

        if hashes(base) != hashes(check):
            issues.append("fonts")
        for key in ("body", "literary", "leading", "literary_leading", "title"):
            if baseline["design"][key] != report["design"][key]:
                issues.append(key)
    return dict(ok=not issues, issues=issues, check=check)


def decorate(colors, styles, style, roles=None, scale=True):
    """Apply semantic roles in the fixed-frame and chapter document engines."""
    names = {
        "title": "display",
        "chapter": "display",
        "head": "display",
        "mast": "display",
        "body": "body",
        "quotation": "body",
        "aside": "body",
        "heading": "heading",
        "kicker": "accent",
        "folio": "accent",
        "number": "accent",
        "caption": "heading",
    }
    names.update(roles or {})
    colors.update(
        ink=style.ink,
        accent=style.accent,
        headings=style.headings,
        rule=style.rule,
        paper=style.paper,
    )
    if "secondary" in colors:
        colors["secondary"] = style.headings
    display = {
        "body": "semibold",
        "dm-serif": "display",
        "dm-italic": "displayItalic",
        "plex": "mono",
    }[style.display()]
    for key, st in styles.items():
        role = names.get(key)
        if not role:
            continue
        require(
            role in ("display", "body", "accent", "heading", "keep"),
            "role",
            "Unknown semantic role",
            role=role,
        )
        if role == "keep":
            continue
        if role == "display":
            st.update(font=display, color="headings")
            if scale:
                factor = style.title / 21
                st.update(
                    size=round(st["size"] * factor, 3), leading=round(st["leading"] * factor, 3)
                )
        elif role == "body":
            st["color"] = "ink"
            if scale:
                st["size"] = round(st["size"] * style.scale, 3)
                st["leading"] = round(st["leading"] * style.scale * style.leading, 3)
        else:
            st["color"] = "accent" if role == "accent" else "headings"


def restyle(doc, style, roles=None, root=None):
    from ..compose import compose
    from ..model import Document

    require(
        doc.book is None, "book", "Recompile this title with book --style to preserve references"
    )
    require(
        isinstance(roles or {}, dict) and set(roles or {}) <= set(doc.styles),
        "role",
        "Map existing named styles only",
    )
    raw = doc.model_dump()
    decorate(raw["colors"], raw["styles"], style, roles)
    candidate = Document.model_validate(raw)
    plan = compose(candidate, root)
    require(
        plan.ok,
        "style_fit",
        "Resolve frame fit before applying this style",
        issues=plan.issues[:12],
    )
    return candidate
