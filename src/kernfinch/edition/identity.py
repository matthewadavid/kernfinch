"""Resolve a publisher identity into an explicit edition and local chapter exceptions."""

from copy import copy
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..model import Model, digest, require
from .styles import Style, resolve


class Grid(Model):
    balance: bool = False
    widths: list[float] | None = Field(default=None, min_length=1, max_length=16)
    align: list[Literal["left", "right", "center", "decimal"]] | None = None
    banded: bool | None = None
    header: Literal["caps", "plain"] = "caps"
    padding: float = Field(default=2.5, ge=1, le=8)

    @model_validator(mode="after")
    def check_columns(self):
        if self.widths and not all(0 < v <= 10000 for v in self.widths):
            raise ValueError("Use positive relative column widths")
        return self


Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Hierarchy(Model):
    publisher: Style | str
    series: dict = Field(default_factory=dict)
    book: dict = Field(default_factory=dict)
    chapters: dict[str, dict] = Field(default_factory=dict, max_length=256)

    tables: dict[str, Grid] = Field(
        default_factory=dict, max_length=512, exclude_if=lambda v: not v
    )
    sheets: dict[str, dict] = Field(
        default_factory=dict, max_length=512, exclude_if=lambda v: not v
    )
    approved: Hash | None = Field(None, exclude_if=lambda v: v is None)

    def layers(self):
        publisher = resolve(self.publisher)
        series = Style.model_validate({**publisher.model_dump(), **self.series})
        book = Style.model_validate({**series.model_dump(), **self.book})
        return publisher, series, book

    def chapter(self, key):
        return Style.model_validate({**self.layers()[-1].model_dump(), **self.chapters[key]})

    def sheet(self, key):
        chapter = key.split(":")[0]
        parent = self.chapter(chapter) if chapter in self.chapters else self.layers()[-1]
        return Style.model_validate({**parent.model_dump(), **self.sheets[key]})

    def snapshot(self):
        return dict(
            zip(("publisher", "series", "book"), [s.model_dump() for s in self.layers()]),
            chapters={k: self.chapter(k).model_dump() for k in self.chapters},
            tables={k: v.model_dump() for k, v in self.tables.items()},
            sheets={k: self.sheet(k).model_dump() for k in self.sheets},
        )

    @model_validator(mode="after")
    def valid(self):
        self.layers()
        for key in self.chapters:
            self.chapter(key)
        for key, opts in self.sheets.items():
            if set(opts) - {"ink", "headings", "accent", "rule", "paper", "body_font", "figures"}:
                raise ValueError("Use sheet colors, body_font or figures")
            self.sheet(key)
        if self.approved and self.approved != digest(self.snapshot()):
            raise ValueError(
                "Approved style changed. Review the style diff before updating the approval hash."
            )
        return self

    def audit(self):
        def entry(style):
            return dict(
                name=style.name, sha256=digest(style.model_dump()), contrast=style.contrasts()
            )

        return dict(
            **(
                dict(
                    tables={k: v.model_dump() for k, v in self.tables.items()},
                    sheets={k: entry(self.sheet(k)) for k in self.sheets},
                    approved=self.approved,
                )
                if self.tables or self.sheets or self.approved
                else {}
            ),
            layers={
                name: entry(style)
                for name, style in zip(["publisher", "series", "book"], self.layers())
            },
            overrides={"series": sorted(self.series), "book": sorted(self.book)},
            chapters={
                k: dict(**entry(self.chapter(k)), overrides=sorted(values))
                for k, values in self.chapters.items()
            },
        )


def changes(before, after):
    """Produce an ordered value-by-value log from two portable style files or hierarchy patches."""

    def tree(obj):
        require(isinstance(obj, dict), "style", "Use a style, hierarchy or design file")
        if "hierarchy" in obj:
            obj = obj["hierarchy"]
        elif "publisher" not in obj:
            obj = {"publisher": obj.get("style", obj)}
        return Hierarchy.model_validate(obj).snapshot()

    def compare(a, b, path):
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                yield from compare(a.get(key), b.get(key), [*path, key])
        elif a != b:
            yield dict(path=path, before=a, after=b)

    left, right = tree(before), tree(after)
    return dict(before=digest(left), after=digest(right), changes=list(compare(left, right, [])))


def prepare(e):
    from .source import Design
    from .type import Type

    e.appearances = {}
    e.sheet_types = {}
    spec = e.d.hierarchy
    if spec:
        require(
            set(spec.chapters) <= set(e.s.meta["chapters"]),
            "chapter",
            "Unknown chapter in style hierarchy",
        )
        sheets = {
            b.src
            for _, _, blocks in e.s.chapters
            for b in blocks
            if b.kind == "statblock" or (b.kind == "section" and b.attr.get("family") == "handout")
        }
        require(
            set(spec.sheets) <= sheets,
            "sheet",
            "Choose a stat block or handout source ID",
            invalid=sorted(set(spec.sheets) - sheets),
        )
        require(
            all(e.d.grids.get(k) == v for k, v in spec.tables.items()),
            "table",
            "Revise the inherited table exception in the hierarchy",
        )
        for key in [*spec.chapters, *spec.sheets]:
            local = spec.sheet(key) if key in spec.sheets else spec.chapter(key)
            orig = spec.layers()[-1].settings(e.s.unstyled)
            changes = {k: v for k, v in local.settings(e.s.unstyled).items() if v != orig[k]}
            source = copy(e.s)
            source.design = Design.model_validate(
                {**e.d.model_dump(), **changes, "style": local.model_dump()}
            )
            (e.sheet_types if key in spec.sheets else e.appearances)[key] = Type(source)


def fingerprint(e, p):
    """Hash the actual composed page, including linked art, fonts and final positions."""
    faces = p.types.face_info
    images = {op[3]: digest(e.s.asset(op[3]).read_bytes()) for op in p.box.ops if op[0] == "art"}
    edges = {str(i): edge for (n, i), edge in e.edges.items() if n == p.number}
    from .printpdf import position

    placements = [position(e, op) for op in p.box.ops if op[0] == "art"]
    factors = [getattr(op[6], "factor", 1) for op in p.box.ops if op[0] == "line"]
    return digest(
        [
            p.number,
            p.kind,
            p.anchors,
            p.box.ops,
            placements,
            factors,
            faces,
            images,
            edges,
            e.W,
            e.H,
            e.b,
            {k: e.d.paper_white.get(k) for k in images},
            e.d.mirror_binding,
            p.types.d.gilt,
            p.types.d.direction,
        ]
    )


def locks(e):
    pages = {p.number: fingerprint(e, p) for p in e.pages}
    e.page_digests = pages
    e.pair_digests = {str(n): digest([pages[n], pages[n + 1]]) for n in range(2, len(e.pages))}
    prints = {k: v for k, v in e.pair_digests.items() if int(k) % 2 == 0 or k in e.d.locks}
    changed = [int(n) for n, h in e.d.locks.items() if prints.get(n) != h]
    require(
        not changed,
        "spread_lock",
        "Approved spreads would change. Keep the previous design or explicitly remove those locks.",
        pages=changed,
    )
    return prints
