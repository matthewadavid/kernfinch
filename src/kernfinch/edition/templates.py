"""Versioned publication templates. No paths, expressions or executable plug-ins in a design."""

from typing import Literal

from pydantic import Field, model_validator

from ..model import Model, digest, require
from .brands import Brand
from .masters import Layout
from .spreadedit import Edits

COLLECTIONS = {
    "fiction": "Novels and literary fiction",
    "illustrated": "Illustrated children’s books",
    "adventure": "RPG adventures and sourcebooks",
    "profiles": "Bestiaries and character profiles",
    "reference": "Technical and reference books",
    "editorial": "Magazines and editorial",
    "covers": "Covers and dust jackets",
    "handouts": "Handouts and supplements",
    "campaign": "Marketing and Kickstarter",
}


def since2(**limits):
    """A part that version 2 added. Without it a layout looks as it did in version 1."""
    return Field(None, exclude_if=lambda v: v is None, **limits)


# A collection sets the catalog grouping only. The components below control composition.
class Components(Model):
    opener: Literal[
        "arch",
        "banner",
        "spine",
        "crest",
        "bar",
        "folio",
        "frame",
        "steps",
        "plain",
        "rail",
        "field",
        "label",
    ]
    alignment: Literal["left", "center", "right"]
    divider: Literal["split", "twin", "dash", "full", "gems", "none", "step"]
    running: Literal["outer", "center", "line", "quiet", "tab"]
    folio: Literal["outer", "middle", "wings", "bar", "lozenge", "box", "head"]
    title: Literal["classic", "frame", "stripe", "panel", "band", "field"]
    space: float = Field(ge=0, le=75)
    columns: Literal[1, 2] = 1
    gutter: float = Field(default=18, ge=12, le=32)
    # The size of chapter titles, as a factor of the size in the style.
    scale: float | None = since2(ge=0.8, le=2)
    headings: Literal["caps", "display", "rule", "bar", "tab", "center"] | None = since2()
    boxes: Literal["tint", "frame", "side", "band", "double", "corners", "solid"] | None = since2()
    tables: Literal["lines", "head", "open", "grid", "bands", "ledger"] | None = since2()
    stats: Literal["open", "card", "plate", "ledger", "side"] | None = since2()
    page: Literal["plain", "edge", "frame", "head"] | None = since2()


def part_choices():
    """The values each part can have, for the editors."""
    found = {}
    for name, rules in Components.model_json_schema()["properties"].items():
        listed = [rules, *rules.get("anyOf", [])]
        values = next((r["enum"] for r in listed if "enum" in r), None)
        found[name] = {**rules, **({"enum": values} if values else {})}
    return found


class Template(Model):
    format: Literal["kernfinch.template/1"] = "kernfinch.template/1"
    key: str = Field(pattern=r"^[a-z][a-z0-9-]{1,40}$")
    version: Literal[1, 2] = 1
    name: str = Field(min_length=1, max_length=58)
    collection: Literal[
        "fiction",
        "illustrated",
        "adventure",
        "profiles",
        "reference",
        "editorial",
        "covers",
        "handouts",
        "campaign",
    ]
    description: str = Field(min_length=1, max_length=240)
    requires: list[str]
    dimensions: str
    brand_roles: list[str]
    overflow: str
    parts: Components | None = None

    def sha(self):
        return digest(self.model_dump())


# The compact records make alternatives in a collection easy to compare side by side.
# key, title, editorial intent, opener, alignment, divider, running head, folio, title page, inset, columns
BOOKS = {
    "fiction": [
        (
            "hearth",
            "Hearth",
            "A formal chapter with a high centered heading and twin rules.",
            "arch center twin center wings frame 54 1",
        ),
        (
            "pocket",
            "Pocket novel",
            "A compact opening with generous uninterrupted reading space.",
            "plain left dash quiet middle classic 15 1",
        ),
        (
            "serial",
            "The serial",
            "Strong chapter starts and a running index for episodic fiction.",
            "spine left step line outer stripe 19 1",
        ),
        (
            "gothic",
            "Gothic library",
            "An inset initial chapter and a framed title for historical fiction.",
            "crest center split center lozenge frame 44 1",
        ),
        (
            "letters",
            "Selected letters",
            "Right-aligned headings and spare folios for personal essays.",
            "folio right none outer bar classic 30 1",
        ),
    ],
    "illustrated": [
        (
            "storybook",
            "Winter storybook",
            "An ornamental opening, generous space for narrative and framed title.",
            "arch center gems center wings frame 36 1",
        ),
        (
            "bedtime",
            "Bedtime tale",
            "A low centered title with quiet running pages for read-aloud stories.",
            "plain center split quiet middle classic 58 1",
        ),
        (
            "picture-trail",
            "Picture trail",
            "A color band above the story and an outer page marker.",
            "banner left dash tab bar band 10 1",
        ),
        (
            "fable",
            "Book of fables",
            "A short stepped opening beneath an illustrated plate.",
            "steps center twin line lozenge panel 25 1",
        ),
        (
            "wonder",
            "Cabinet of wonders",
            "Art, boxed titles and a discreet running index.",
            "frame center none outer wings frame 12 1",
        ),
    ],
    "adventure": [
        (
            "expedition",
            "Two-column adventure",
            "Full-width chapter introductions followed by paired columns of narrative and lists.",
            "bar left step tab bar stripe 0 2",
        ),
        (
            "nightfall",
            "Urban dossier",
            "A dark typographic spine, indexed pages and tight scene openings.",
            "spine left full tab bar band 12 1",
        ),
        (
            "quest",
            "Quest journal",
            "A centered crest and split rule for a story-led quest.",
            "crest center split outer wings classic 12 1",
        ),
        (
            "gazetteer",
            "Regional gazetteer",
            "Two-column location entries with framed section titles.",
            "frame left none line outer panel 5 2",
        ),
        (
            "encounter",
            "Encounter file",
            "Economical encounter openings and a prominent outside folio.",
            "rail left dash outer lozenge stripe 2 1",
        ),
        (
            "campaign",
            "Campaign chronicle",
            "Clear transitions between acts with centered display headings.",
            "banner center twin center middle frame 14 1",
        ),
        (
            "rules",
            "Rules compendium",
            "Two columns for ordinary prose and wide pages for complex tables.",
            "steps left step line bar stripe 3 2",
        ),
        (
            "investigation",
            "Casebook",
            "Asymmetric scene openers and indexed clues for mysteries.",
            "folio right full tab outer band 8 1",
        ),
    ],
    "profiles": [
        (
            "bestiary",
            "Illustrated bestiary",
            "A framed heading for each entry and separate stat block pages.",
            "frame center dash tab lozenge frame 8 1",
        ),
        (
            "field-notes",
            "Naturalist’s notes",
            "Sparse labels that leave room for specimen art and observations.",
            "rail right twin line outer classic 16 1",
        ),
        (
            "portraits",
            "Character portraits",
            "A formal centered heading with an ornament for character biographies.",
            "arch center split quiet wings panel 29 1",
        ),
        (
            "roster",
            "Party roster",
            "Paired columns for player descriptions and a stepped divider.",
            "steps left full outer bar band 6 2",
        ),
        (
            "adversary",
            "Adversary file",
            "A boxed character introduction and outer folio for quick consultation.",
            "banner left step line bar stripe 4 1",
        ),
    ],
    "reference": [
        (
            "field-manual",
            "Field manual",
            "A numbered-page index, ruled headers and open space for wide tables.",
            "bar left full tab bar band 5 1",
        ),
        (
            "handbook",
            "Compact handbook",
            "A compact opening for technical chapters and tabular material.",
            "rail left twin line outer panel 1 1",
        ),
        (
            "dictionary",
            "Desk dictionary",
            "Alphabetical entries in narrow measures with paired columns.",
            "spine left dash outer bar stripe 4 2",
        ),
        (
            "atlas",
            "Atlas notes",
            "Quiet captions and right-aligned titles for maps and plates.",
            "plain right step center wings frame 10 1",
        ),
    ],
    "editorial": [
        (
            "feature",
            "Feature article",
            "A generous inset, prominent deck and asymmetric title page.",
            "folio left twin outer middle panel 48 1",
        ),
        (
            "journal",
            "Quarterly journal",
            "A formal masthead and two columns of editorial body copy.",
            "banner center full line outer band 9 2",
        ),
        (
            "dispatch",
            "Dispatch",
            "A compact two-column news layout with a stepped heading.",
            "steps right dash tab bar stripe 6 2",
        ),
        (
            "portfolio",
            "Photo essay",
            "A restrained gallery opening and minimal running matter.",
            "plain center none quiet outer frame 30 1",
        ),
    ],
}
# What version 2 changes and adds. No two layouts of a collection share an opening, and no two
# layouts share all of the others.
# opener, alignment, divider, running head, folio, title page
# title size, section headings, boxes, tables, stat blocks, page
LOOKS = {
    "hearth": "arch center twin center wings frame / 1.4 center double open ledger plain",
    "pocket": "plain left none quiet middle classic / 1 caps side lines open plain",
    "serial": "label left none line outer stripe / 1.35 bar solid head card edge",
    "gothic": "crest center split center lozenge frame / 1.55 center frame grid ledger frame",
    "letters": "folio right none outer bar classic / 1.15 rule side open open plain",
    "storybook": "arch center gems center wings frame / 1.6 center corners open ledger frame",
    "bedtime": "plain center split quiet middle classic / 1.8 display double lines open plain",
    "picture-trail": "field left none quiet box band / 1.5 display band bands card plain",
    "fable": "steps center twin line lozenge panel / 1.25 rule frame ledger plate plain",
    "wonder": "frame center none outer wings frame / 1.35 bar tint grid side edge",
    "expedition": "bar left step tab bar stripe / 1.6 display corners head card plain",
    "nightfall": "field left none line box field / 1.7 tab solid head card edge",
    "quest": "crest center split outer wings classic / 1.4 center double open ledger frame",
    "gazetteer": "frame left none line head panel / 1.3 rule frame grid plate plain",
    "encounter": "label left none quiet box stripe / 1.1 bar band bands side plain",
    "campaign": "banner center twin center middle frame / 1.5 display tint ledger plate plain",
    "rules": "steps left step outer head field / 1.2 caps side lines open head",
    "investigation": "folio right full tab outer band / 1.45 rule band open side plain",
    "bestiary": "frame center dash tab lozenge frame / 1.65 display corners bands plate plain",
    "field-notes": "rail left twin line outer classic / 1.15 rule side open side plain",
    "portraits": "arch center split quiet wings panel / 1.55 center double ledger ledger frame",
    "roster": "label left none outer box band / 1.25 tab band head card plain",
    "adversary": "field left none line bar field / 1.4 bar solid grid plate head",
    "field-manual": "bar left full tab bar band / 1.25 tab band bands side plain",
    "handbook": "rail left twin line head panel / 0.95 caps side grid open plain",
    "dictionary": "spine left dash outer box stripe / 1.1 rule tint lines card plain",
    "atlas": "plain right step center wings frame / 1.6 display frame ledger ledger frame",
    "feature": "folio left twin outer middle field / 1.95 display double open open plain",
    "journal": "banner center full line outer band / 1.45 center tint ledger ledger plain",
    "dispatch": "steps left full line head stripe / 1.75 bar solid head card head",
    "portfolio": "plain center none quiet outer frame / 1.3 caps corners lines side plain",
}
SHEETS = {
    "covers": [
        (
            "front-cover",
            "Front cover",
            "Standalone front with a framed title and an author credit.",
        ),
        ("wrap", "Paperback wrap", "Back copy, barcode reserve, measured spine and front."),
        ("jacket", "Dust jacket", "Two flaps, a back panel, the spine and a front cover."),
    ],
    "handouts": [
        ("player", "Player handout", "A detachable clue with a reading area and ruled note space."),
        ("record", "Character record", "An identity panel with fields for traits and writing."),
        (
            "briefing",
            "Mission brief",
            "A split briefing with reference fields for use at the table.",
        ),
    ],
    "campaign": [
        (
            "kickstarter",
            "Campaign hero",
            "A wide Kickstarter introduction with a high-contrast title field.",
        ),
        ("launch", "Launch square", "A centered square announcement with a short call to action."),
        ("reward", "Reward spotlight", "A portrait campaign card with a prominent reward line."),
    ],
}


def library(version=2):
    """The stock layouts by key. Version 1 has the look they had until Kernfinch 3.5."""
    items = {}
    for group, entries in BOOKS.items():
        for key, name, desc, components in entries:
            opening, align, rule, head, folio, title, space, cols = components.split()
            look = {}
            if version == 2:
                first, second = LOOKS[key].split(" / ")
                opening, align, rule, head, folio, title = first.split()
                look = dict(
                    zip(("scale", "headings", "boxes", "tables", "stats", "page"), second.split())
                )
                look["scale"] = float(look["scale"])
            parts = Components(
                opener=opening,
                alignment=align,
                divider=rule,
                running=head,
                folio=folio,
                title=title,
                space=float(space),
                columns=int(cols),
                gutter=12 if key == "expedition" else 18,
                **look,
            )
            items[key] = Template(
                key=key,
                version=version,
                name=name,
                collection=group,
                description=desc,
                parts=parts,
                requires=["Edition with a named section"]
                + (["Illustration block"] if group == "illustrated" else []),
                dimensions="Portrait 127–235 × 178–310 mm. Minimum text width "
                + ("300" if cols == "2" else "195")
                + " pt.",
                brand_roles=[
                    "ink",
                    "headings",
                    "accent",
                    "paper",
                    "rule",
                    "ground",
                    "type",
                    "title logo",
                ],
                overflow="Flow onto additional pages. Stop on overset or collision."
                + (
                    " Wide blocks, notes and special layouts use one column." if cols == "2" else ""
                ),
            )
    for group, entries in SHEETS.items():
        for key, name, desc in entries:
            sizes = {
                "kickstarter": "1280 × 720 px",
                "launch": "1080 × 1080 px",
                "reward": "1080 × 1350 px",
            }
            req = ["title", "credit"]
            if key in ("jacket", "wrap"):
                req += ["body", "spine_mm"]
            if key == "jacket":
                req += ["flap_mm", "flap_copy"]
            if group == "handouts":
                req += ["body"]
            if group == "campaign":
                req += ["callout"]
            items[key] = Template(
                key=key,
                version=version,
                name=name,
                description=desc,
                collection=group,
                requires=req,
                dimensions=sizes.get(
                    key,
                    "Portrait 127–216 × 178–305 mm"
                    + (
                        " plus spine and flaps"
                        if key == "jacket"
                        else " plus spine"
                        if key == "wrap"
                        else ""
                    ),
                ),
                brand_roles=["ink", "headings", "rule", "paper", "ground", "display type"],
                overflow="Fit within bounded type sizes. Stop when a field cannot fit.",
            )
    return items


def find(key):
    """A stock layout. "hearth@1" is the first version of "hearth"."""
    name, _, version = str(key).partition("@")
    require(version in ("", "1", "2"), "template", "A layout has versions 1 and 2", key=key)
    t = library(int(version or 2)).get(name)
    require(t is not None, "template", "Choose a template in the library", key=key)
    return t


def catalog(query="", group=None):
    import re

    terms = set(re.findall(r"\w+", query.casefold()))

    def rank(t):
        name = set(re.findall(r"\w+", (t.name + " " + t.key).casefold()))
        text = set(re.findall(r"\w+", (t.description + " " + COLLECTIONS[t.collection]).casefold()))
        return len(terms & name) * 3 + len(terms & text)

    require(group is None or group in COLLECTIONS, "template", "Unknown collection")
    rows = [
        t
        for t in library().values()
        if (not group or t.collection == group) and (not terms or rank(t))
    ]
    return [
        dict(**t.model_dump(), sha256=t.sha(), score=rank(t))
        for t in sorted(rows, key=rank, reverse=True)
    ]


class Plan(Model):
    """A portable recipe pins layout and identity independently."""

    template: Template
    sections: dict[str, Template] = Field(default_factory=dict, max_length=128)
    brand: Brand | None = None
    mode: Literal["full", "palette"] = "full"
    builder: Layout | None = Field(None, exclude_if=lambda v: v is None)
    edits: Edits | None = Field(None, exclude_if=lambda v: v is None)
    checksum: str | None = Field(None, pattern="^[0-9a-f]{64}$")

    def revision(self):
        return digest(self.model_dump(exclude={"checksum"}))

    def patch(self):
        return dict(**self.model_dump(exclude={"checksum"}), checksum=self.revision())

    @model_validator(mode="after")
    def validate_plan(self):
        for t in [self.template, *self.sections.values()]:
            require(
                t.parts is not None if t.collection in BOOKS else t.parts is None,
                "template",
                "Template kind mismatch",
            )
        require(
            all(t.parts for t in self.sections.values())
            and (self.template.parts or not self.sections),
            "template",
            "Only interior layouts can be combined",
        )
        if self.template.parts is None:
            known = library(self.template.version).get(self.template.key)
            require(known == self.template, "template", "Use a supported sheet definition")
        if self.edits:
            require(self.template.parts, "template", "Spread edits require an interior")
            require(
                not self.edits.pages or (self.builder and self.builder.masters),
                "master",
                "Apply a page parent first",
            )
        if self.builder:
            if self.template.parts:
                require(not self.builder.frames, "template", "Sheet frames require a sheet")
            else:
                require(
                    not (self.builder.grid or self.builder.components or self.builder.masters),
                    "template",
                    "Page masters require a book",
                )
        if self.checksum and self.checksum != self.revision():
            raise ValueError("Template or brand changed. Review a new recipe.")
        return self


def plan(key, brand=None, sections=None, mode="full", parts=None):
    t = find(key)
    if parts:
        require(t.parts is not None, "template", "Choose an interior layout to edit components")
        t.parts = Components.model_validate({**t.parts.model_dump(), **parts})
    return Plan(
        template=t,
        brand=brand,
        mode=mode,
        sections={k: find(v) for k, v in (sections or {}).items()},
    )


def bind(source, recipe):
    from .brands import Selection
    from .brands import bind as apply_brand

    require(recipe.template.parts, "template", "Use a single sheet project for this template")
    if recipe.brand:
        apply_brand(source, Selection(brand=recipe.brand, mode=recipe.mode))
    if recipe.builder:
        from .masters import apply_grid

        apply_grid(source, recipe.builder)
    if recipe.edits:
        recipe.edits.apply(source)
    d = source.design
    w, h = d.trim_mm
    require(
        127 <= w <= 235 and 177.8 <= h <= 310 and w <= h,
        "trim",
        "Use a supported portrait trim",
        trim=d.trim_mm,
    )
    names = {b.key for _, b in source.headings}
    require(
        names and set(recipe.sections) <= names,
        "template",
        "Choose existing section anchors",
        available=sorted(names),
    )
    for t in [recipe.template, *recipe.sections.values()]:
        if t.collection == "illustrated":
            require(source.art, "template", "This layout needs manuscript artwork")
        require(
            min(
                w * 72 / 25.4 - a - b
                for a, b in [(d.inner, d.outer), (d.literary_inner, d.literary_outer)]
            )
            >= (300 if t.parts.columns == 2 else 195),
            "trim",
            "The text area is too narrow for this layout",
        )
    source.recipe = recipe


def components(source, key):
    recipe = getattr(source, "recipe", None)
    return recipe.sections.get(key, recipe.template).parts if recipe else None


def receipt(e):
    r = e.s.recipe
    paired = {part.section for p in e.pages for part in p.paired}
    return dict(
        key=r.template.key,
        version=r.template.version,
        sha256=r.template.sha(),
        recipe=r.revision(),
        sections={k: v.key for k, v in r.sections.items()},
        parts=r.template.parts.model_dump(),
        two_column_pages=[p.number for p in e.pages if p.paired],
        wide_sections=sorted(e.wide_sections - paired),
        **({"builder": r.builder.model_dump()} if r.builder else {}),
    )
