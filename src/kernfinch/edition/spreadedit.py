"""Publication-specific edits are distinct from the reusable template and brand."""

from typing import Annotated

from pydantic import Field, model_validator

from ..model import ID, Model, digest, require
from .identity import Hash
from .masters import Part, Rect
from .source import Design, Picture

PageKey = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,3}$")]
Slot = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,140}$")]


class Replacement(Model):
    asset: Slot
    sha256: Hash


class Story(Rect):
    """The x offset is measured from the binding, mirrored on left pages."""

    scale: float | None = Field(None, ge=0.89, le=1.1, exclude_if=lambda x: x is None)
    leading: float | None = Field(None, ge=11, le=24)

    shift: float = Field(0, ge=-32, le=32, exclude_if=lambda x: not x)

    def settings(self, e):
        d = e.t.d
        outer = e.W - self.x - self.w
        bottom = e.H - self.y - self.h
        require(
            min(self.x, outer) - abs(self.shift) >= 24
            and self.w >= 195
            and self.y >= d.top - 0.01
            and bottom >= d.bottom - 0.01
            and self.h >= 200,
            "story",
            "Keep a readable story frame between the header and footer, with 24 pt side margins",
        )
        from .templates import components

        if components(e.s, e.section).columns == 2:
            require(self.w >= 300, "story", "Allow 300 pt for two columns")
        if self.leading is not None:
            require(
                self.leading >= 1.12 * (d.literary if e.literary else d.body),
                "leading",
                "Increase line spacing for this face",
            )
        return d.model_copy(
            update=dict(
                inner=self.x,
                literary_inner=self.x,
                outer=outer,
                literary_outer=outer,
                top=self.y,
                bottom=bottom,
            )
        )


class Edits(Model):
    polish: list[str] = Field(default_factory=list, max_length=512, exclude_if=lambda x: not x)
    heading_turns: list[str] = Field(
        default_factory=list, max_length=128, exclude_if=lambda x: not x
    )
    paragraph_leading: dict[str, Annotated[float, Field(ge=11, le=24)]] = Field(
        default_factory=dict, max_length=512, exclude_if=lambda x: not x
    )
    stories: dict[str, Story] = Field(
        default_factory=dict, max_length=256, exclude_if=lambda x: not x
    )
    toc_pt: float | None = Field(None, ge=7, le=10, exclude_if=lambda x: x is None)
    balance_stats: list[int] = Field(
        default_factory=list, max_length=256, exclude_if=lambda x: not x
    )

    # Absolute trim coordinates are evaluated after recto/verso mirroring.
    pages: dict[PageKey, dict[ID, Part | None]] = Field(default_factory=dict, max_length=1024)
    links: dict[Slot, Replacement] = Field(default_factory=dict, max_length=200)
    pictures: dict[Slot, Picture] = Field(default_factory=dict, max_length=200)
    locks: dict[PageKey, Hash] = Field(default_factory=dict, max_length=512)
    breaks: dict[str, int] = Field(default_factory=dict, max_length=128)

    @model_validator(mode="after")
    def bounded(self):
        require(all(len(v) <= 40 for v in self.pages.values()), "frames", "Too many page overrides")
        return self

    def apply(self, source):
        require(
            set(self.polish)
            <= {
                b.src
                for _, _, seq in source.chapters
                for b in seq
                if b.kind in ("body", "quote", "number", "bullet")
            }
            and not set(self.polish).intersection(source.design.keep_breaks),
            "polish",
            "Choose unlocked paragraphs for optical fitting",
        )
        require(
            set(self.heading_turns)
            <= {b.src for _, _, seq in source.chapters for b in seq if b.kind in ("h2", "h3")},
            "heading",
            "Choose a subheading in this project",
        )
        require(
            set(self.stories) <= story_keys(source),
            "story",
            "Use a standalone flowing text section",
        )
        slots = {b.attr["slot"] for b in source.art}
        require(set(self.links) <= slots, "asset", "Choose a manuscript illustration slot")
        require(
            all(
                k not in source.design.locks or source.design.locks[k] == value
                for k, value in self.locks.items()
            ),
            "spread_lock",
            "Keep manuscript spread locks",
        )
        for swap in self.links.values():
            require(swap.asset != "logo", "asset", "Choose a project illustration")
            require(
                digest(source.asset(swap.asset).read_bytes()) == swap.sha256,
                "stale",
                "Replacement art changed",
                asset=swap.asset,
            )
        source.relinked = {k: v.asset for k, v in self.links.items()}
        d = source.design.model_dump()
        for key, story in self.stories.items():
            if story.scale is not None:
                require(
                    key not in d["scale"] or d["scale"][key] == story.scale,
                    "scale",
                    "Keep the source scale",
                )
                d["scale"][key] = story.scale
        for k in ("locks", "breaks"):
            d[k].update(getattr(self, k))
        d["pictures"].update({k: q.model_dump() for k, q in self.pictures.items()})
        source.design = Design.model_validate(d)


def apply_page(e, p, items):
    edits = e.s.recipe.edits
    if not edits or str(p.number) not in edits.pages:
        return items
    for key, part in edits.pages[str(p.number)].items():
        if part is None:
            require(key in items, "frame", "Choose a placed component", key=key)
            del items[key]
        else:
            require(
                part.x + part.w <= e.W + 0.01
                and part.y + part.h <= e.H + 0.01
                and (part.y + part.h <= e.d.top - 3 or part.y >= e.H - e.d.bottom + 3),
                "frame",
                "Place page furniture inside a margin",
                page=p.number,
            )
            items[key] = part
    for k, q in items.items():
        require(
            not any(q.intersects(t) for name, t in items.items() if name != k),
            "overlap",
            "Separate the page components",
            page=p.number,
            key=k,
        )
    return items


def validate_pages(e):
    edits = e.s.recipe.edits
    if not edits:
        return
    require(
        set(edits.paragraph_leading) <= set(e.paragraph_args),
        "paragraph",
        "Choose a placed paragraph",
    )
    require(
        set(edits.balance_stats)
        <= {p.number for p in e.pages if any("-stats" in a for a in p.anchors)},
        "stats",
        "Choose a page with a stat block",
    )
    require(
        set(edits.stories) <= {p.section for p in e.pages if p.kind in ("chapter", "continuation")},
        "story",
        "Choose a section with flowing pages",
    )
    eligible = {
        str(p.number)
        for p in e.pages
        if p.kind in ("continuation", "chapter", "statblock", "portrait")
    }
    require(set(edits.pages) <= eligible, "page", "Page override no longer has an eligible page")


def story_keys(source):
    return {
        b.key
        for _, b in source.headings
        if b.attr.get("family", "reference") in {"literary", "reference", "back"}
        and not any(b.attr.get(k) for k in ("layout", "cols", "flow", "heading"))
    }


def story_page(e, p):
    if p.kind not in ("chapter", "continuation") or p.section not in story_keys(e.s):
        return None
    edits = e.s.recipe.edits
    frame = edits.stories.get(p.section) if edits else None
    return dict(
        section=p.section,
        **({"shift": frame.shift} if frame and frame.shift else {}),
        x=p.story_x,
        y=p.story_top,
        w=p.story_width,
        h=p.story_height,
        leading=p.story_leading,
    )
