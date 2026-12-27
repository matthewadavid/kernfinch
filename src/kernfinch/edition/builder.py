"""Constrained editorial briefs, reusable designs and reviewable publication sets."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..model import digest, require, strict_load
from .masters import Grid, Layout, Master, Part
from .templates import Components, Plan, library, part_choices, plan

# What the rules read in a brief, in lower case and with spaces for hyphens. A rule that is
# not in these tables is not read, and ignored() says so.
BOOKS = [
    (r"bestiary|monster", "bestiary"),
    (r"comic|superhero|urban|dossier", "nightfall"),
    (r"manual|technical|research|reference", "field-manual"),
    (r"adventure|rpg|dungeon", "expedition"),
    (r"illustrated|children|fairy|picture book", "storybook"),
    (r"gothic|historical", "gothic"),
    (r"magazine|editorial", "dispatch"),
    (r"pocket|minimal", "pocket"),
]
RUNNING = [
    ("quiet", r"quiet|\b(?:no|without)(?: any)? (?:running heads?|running|headers?)\b"),
    ("indexed", r"index(ed)?|tabs?\b"),
    ("editorial", r"editorial|imprint line"),
    ("classic", r"classic|traditional"),
]
PARTS = [
    ("columns", r"\b(two|2) columns?|\bcolumns:? (two|2)\b", 2),
    ("columns", r"\b(one|1|single) columns?|\bcolumns:? (one|1)\b", 1),
    ("alignment", r"cent(?:er|re)", "center"),
    ("alignment", "flush left|left align", "left"),
    ("alignment", "flush right|right align", "right"),
    ("divider", "no divider", "none"),
]
# "framed boxes", "banded tables", "card stat blocks": a form of a part before its name.
NOUNS = dict(
    opener=r"opening|opener|heading|chapter",
    headings=r"sub ?head(?:ing)?s?|section heading",
    boxes=r"box(?:es)?\b|panels?\b",
    tables=r"tables?\b",
    stats=r"stat(?:istics)? ?blocks?|stats\b",
    page=r"pages?\b",
)
FORMS = {
    name: {re.sub("s$", "", value): value for value in part_choices()[name]["enum"]}
    for name in NOUNS
}
NAMED = {name: rf"\b({'|'.join(FORMS[name])})(?:e?d|s)? (?:{noun})" for name, noun in NOUNS.items()}
SIZES = r"top|bottom|inner|outer|gutter|space|guides|step"
# "not two columns", "without an index", "no banner opening".
NEGATED = re.compile(r"\b(?:no|not|never|without)(?: (?:an?|any|the))? $")
UNITS = {"mm": 72 / 25.4, "cm": 720 / 25.4, "inch": 72, "in": 72, "pt": 1}
# "in" is a unit unless the sentence goes on: "0.9 in and", but not "guides 6 in each chapter".
UNIT = rf"mm|cm|inch(?:es)?|pt|in(?!\s+(?!(?:and|{SIZES})\b)\w)"
NUMBER = r"\d+(?:[.,]\d+)?(?!\s*/|[.,]?\d)"
# "gutter 14 pt", "gutter of 14 pt", "14 pt gutter" and "top and bottom margins 25 mm". Read
# from left to right, so that a number between two names belongs to the one it was written with.
# "the top 10 monsters" is no margin: a bare number after top or bottom needs "margin" or a colon.
MEASURE = re.compile(
    rf"\b(?:(?P<pair>{SIZES})(?: margins?)? and )?(?P<name>{SIZES})\b(?: margins?)?(?: of\b|\s*[=:])?"
    rf"\s*(?P<size>{NUMBER})\s*(?P<unit>{UNIT})\b"
    rf"|\b(?P<name4>inner|outer|gutter|space|guides|step|(?:top|bottom)(?= margin|\s*[=:]))\b"
    rf"(?: margins?)?(?: of\b|\s*[=:])?\s*(?P<size4>{NUMBER})(?!\s*\d)\b"
    rf"|\b(?P<size2>{NUMBER})\s*(?P<unit2>{UNIT})\s+(?P<name2>{SIZES})\b(?: margins?)?"
    r"|\b(?P<size3>\d+)\s+(?P<name3>guides)\b(?! (?:to|for|of)\b)"
)
# Words that ask for nothing by themselves.
LINKS = set("a an the and with but of for in on to that is it be".split())
PLAIN = LINKS | set(
    """please make me my this use using style styled book books novel novels story stories tale
    tales fiction literary layout design template page pages text interior opening opener heading
    headings heads headers aligned margin margins column columns
    folio folios""".split()
)


def geometry(root):
    from .source import Source

    d = Source(root).design
    w, h = (round(mm * 72 / 25.4, 4) for mm in d.trim_mm)
    return w, h, Grid(**{k: getattr(d, k) for k in Grid().settings()})


def parents(name, w, h, grid, style="classic"):
    require(
        style in ("classic", "indexed", "editorial", "quiet"), "master", "Choose a running style"
    )
    left = grid.inner
    width = w - left - grid.outer
    distance = round(h - grid.bottom * 0.53 - 8, 2)
    parts = {}
    groups = []

    def part(key, kind, x, y, dx, dy, **settings):
        parts[key] = Part(
            kind=kind, x=round(x, 3), y=round(y, 3), w=round(dx, 3), h=round(dy, 3), **settings
        )

    def group(name, scope, *keys):
        groups.append(Master(name=name, pages=scope, parts=list(keys)))

    center = style in ("quiet", "classic")
    mid = left + width / 2
    part(
        "number",
        "folio",
        mid - 21 if center else left + width - 40,
        distance,
        42 if center else 40,
        16,
        align="center" if center else "right",
        face="r" if center else "b",
        size=9.5,
    )
    group("Folio", "all", "number")
    if style == "classic":
        for key, offset in [("west", -63), ("east", 25)]:
            part(key, "rule", mid + offset, distance + 8, 38, 0.65, color="rule")
        group("Hairlines", "all", "west", "east")
    if style != "quiet":
        y = grid.top / 2 - 11
        part(
            "head",
            "running",
            left,
            y,
            width,
            19,
            face="i" if center else "b",
            align="center" if center else "right",
            size=8.75,
        )
        group("Reading pages", "continuation", "head")
    if style == "indexed":
        part("index", "rule", w - 31, grid.top / 2 - 7, 15, 11, color="accent")
        part("trail", "rule", left, distance + 8, width - 48, 0.65, color="rule")
        group("Index mark", "all", "index", "trail")
    if style == "editorial":
        part("line", "rule", left, grid.top - 11, width, 0.6, color="rule")
        part("publisher", "imprint", left, distance, width - 54, 16, align="left", size=8)
        group("Imprint line", "all", "line", "publisher")
    return Layout(name=name, grid=grid, components=parts, masters=groups)


def local_model(brief):
    require(
        sys.platform == "darwin" and shutil.which("swift"),
        "model",
        "Apple Intelligence requires a Mac with Swift",
    )
    options = {k: t.name for k, t in library().items() if t.parts}
    prompt = json.dumps(dict(catalog=options, editorial_brief=brief), ensure_ascii=False)
    try:
        result = subprocess.run(
            ["swift", str(Path(__file__).with_name("draft.swift"))],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=75,
            encoding="utf-8",
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The on-device model timed out. Use the local rules or retry.") from exc
    require(
        result.returncode == 0,
        "model",
        "The on-device model is unavailable. Choose local rules or enable Apple Intelligence.",
    )
    return json.loads(result.stdout)


def spoken(text):
    """A brief as the rules read it."""
    return text.casefold().replace("-", " ")


def called(template):
    return r"\b" + re.escape(spoken(template.name)) + r"\b"


def measures(b):
    """The sizes a brief gives, in points. The first of each name counts."""
    found = {}
    for m in MEASURE.finditer(b):
        unit = (m["unit"] or m["unit2"] or "pt").removesuffix("es")
        size = float((m["size"] or m["size2"] or m["size3"] or m["size4"]).replace(",", "."))
        for name in (m["pair"], m["name"] or m["name2"] or m["name3"] or m["name4"]):
            if name:
                found.setdefault(name, round(size * UNITS[unit], 3))
    for name, size in found.items():
        field = Grid.model_fields.get(name) or Components.model_fields[name]
        low, high = (
            next(getattr(v, k) for v in field.metadata if hasattr(v, k)) for k in ("ge", "le")
        )
        unit = "" if name == "guides" else " pt"
        require(
            low <= size <= high,
            "brief",
            f"The brief sets {name} to {size:g}{unit}. Use {low:g} to {high:g}{unit}",
            name=name,
        )
    return found


def asked(words, b):
    """The first place where a brief asks for something, not where it rules it out."""
    return next((m for m in re.finditer(words, b) if not NEGATED.search(b[: m.start()])), None)


def ignored(brief, engine="rules"):
    """The parts of a brief that the rules in draft do not read, in its own words. A model reads
    all of a brief in its own way, so nothing is known about what it left out."""
    if engine != "rules":
        return []
    b = spoken(brief)
    source = brief if len(b) == len(brief) else b
    rules = [words for words, _ in BOOKS] + [words for _, words in RUNNING]
    rules += [words for _, words, _ in PARTS] + [*NAMED.values(), MEASURE]
    rules += [called(t) for t in library().values() if t.parts]
    read = {
        i
        for words in rules
        for m in re.finditer(words, b)
        if not NEGATED.search(b[: m.start()])
        for i in range(*m.span())
    }
    # Runs of words that no rule touched, up to the next punctuation.
    runs, last = [], None
    for m in re.finditer(r"\w+(?:[.'’]\w+)*", b):
        if read.intersection(range(*m.span())):
            last = None
            continue
        if last is None or re.search(r"[^\s\"“”()/&]", b[last : m.start()]):
            runs.append([])
        runs[-1].append(m)
        last = m.end()
    result = []
    for run in runs:
        while run and run[0][0] in PLAIN:
            run.pop(0)
        while run and run[-1][0] in LINKS:
            run.pop()
        if run:
            result.append(source[run[0].start() : run[-1].end()])
    return result


def draft(root, brief, brand=None, key=None, engine="rules", name=None):
    require(
        isinstance(brief, str) and 0 < len(brief.strip()) <= 1800,
        "brief",
        "Give a short editorial brief",
    )
    require(engine in ("rules", "apple"), "model", "Choose rules or apple")
    choices = library()
    b = spoken(brief)
    spec = local_model(brief) if engine == "apple" else {}
    if not key:
        named = (k for k, t in choices.items() if t.parts and asked(called(t), b))
        kinds = (k for words, k in BOOKS if asked(words, b))
        key = spec.get("key") or next(named, None) or next(kinds, "hearth")
    stock = key.partition("@")[0]
    require(stock in choices and choices[stock].parts, "template", "Select a book template")
    theme = next((k for k, words in RUNNING if asked(words, b)), spec.get("style", "classic"))
    parts = {
        k: spec[k] for k in ("opener", "alignment", "divider", "columns", "space") if k in spec
    }
    parts.update({k: v for k, words, v in PARTS if asked(words, b)})
    for name, words in NAMED.items():
        for m in re.finditer(words, b):
            if not NEGATED.search(b[: m.start()]):
                parts[name] = FORMS[name][m[1]]
    w, h, grid = geometry(root)
    margins = grid.model_dump()
    for k, n in measures(b).items():
        if k in ("space", "gutter"):
            parts[k] = n
        else:
            margins[k] = int(n) if k == "guides" else n
            if k in ("inner", "outer"):
                margins["literary_" + k] = n
    if theme == "editorial" and not brand:
        theme = "classic"
    recipe = plan(key, brand, parts=parts)
    recipe.builder = parents(
        name or recipe.template.name, w, h, Grid.model_validate(margins), theme
    )
    return recipe


def revise(previous, candidate):
    require(
        previous.builder and candidate.builder, "version", "Both recipes must have a builder layout"
    )
    require(previous.checksum, "version", "Verify the previous design before revising")
    data = candidate.model_dump(exclude={"checksum"})
    data["builder"].update(version=previous.builder.version + 1, parent=previous.revision())
    return Plan.model_validate(data)


def share(recipe):
    """Detach manuscript assignments, brand payload and review lineage."""
    data = recipe.model_dump(exclude={"checksum"})
    data.update(brand=None, sections={})
    data.pop("edits", None)
    if data.get("builder"):
        data["builder"].update(version=1, parent=None)
        for part in data["builder"]["components"].values():
            if part["kind"] == "imprint":
                part["kind"] = "book"
    return Plan.model_validate(data)


def review_record(root, author):
    from .publication import check

    result = check(root)
    require(author.strip() and len(author) <= 96, "reviewer", "Enter a reviewer name")
    folder = Path(root)
    manifest = strict_load((folder / "manifest.json").read_bytes())
    require("impact.json" in manifest["files"], "review", "Rebuild a complete proof")
    return dict(
        format="kernfinch.review/1",
        reviewer=author,
        recipe=result["recipe"],
        manifest=digest(manifest),
        decision="approved",
    )


def validate_review(root, record):
    require(
        isinstance(record, dict) and isinstance(record.get("reviewer"), str),
        "review",
        "Provide a review record",
    )
    require(
        record == review_record(root, record["reviewer"]),
        "review",
        "This review belongs to a different proof or revision",
    )
    return dict(ok=True, **record)


def family(root, recipe):
    from .source import Source

    s = Source(root)
    require(recipe.brand and recipe.template.parts, "brand", "Choose an interior and imprint")
    m = s.meta
    imprint = recipe.brand.imprint
    title = m["title"]
    credit = m.get("author") or imprint
    copy = dict(title=title, credit=imprint, callout=m.get("series") or credit)
    cover = dict(
        title=title,
        credit=credit,
        width_mm=s.design.trim_mm[0],
        height_mm=s.design.trim_mm[1],
        bleed_mm=s.design.bleed_mm,
    )
    return {
        "cover": {"template": "front-cover", "sheet": cover},
        "hero": {"template": "kickstarter", "sheet": copy},
        "square": {"template": "launch", "sheet": copy},
    }
