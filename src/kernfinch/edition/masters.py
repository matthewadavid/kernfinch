"""Editable parent pages in trim-relative points. Templates carry no executable content."""

from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from ..model import ID, Model, require
from .type import Box


class Grid(Model):
    model_config = ConfigDict(validate_assignment=True)
    inner: float = Field(70, ge=20, le=130)
    outer: float = Field(63, ge=20, le=130)
    literary_inner: float = Field(76, ge=20, le=130)
    literary_outer: float = Field(91, ge=20, le=130)
    top: float = Field(68, ge=48, le=128)
    bottom: float = Field(68, ge=52, le=128)
    step: float = Field(4, ge=0.5, le=24)
    guides: int = Field(6, ge=1, le=24)

    def settings(self):
        return self.model_dump(exclude={"step", "guides"})


class Rect(Model):
    model_config = ConfigDict(validate_assignment=True)
    x: float = Field(ge=0, le=5000)
    y: float = Field(ge=0, le=5000)
    w: float = Field(ge=0.25, le=5000)
    h: float = Field(ge=0.25, le=5000)

    def intersects(self, b):
        return (
            min(self.x + self.w, b.x + b.w) > max(self.x, b.x) + 0.01
            and min(self.y + self.h, b.y + b.h) > max(self.y, b.y) + 0.01
        )


class Part(Rect):
    kind: Literal["rule", "folio", "book", "running", "section", "imprint", "label"]
    text: str = Field("", max_length=100, pattern=r"^[^\x00-\x1f]*$")
    color: Literal["ink", "gilt", "rule", "accent", "pale"] = "gilt"
    face: Literal["r", "b", "i"] = "r"
    size: float = Field(9, ge=7, le=26)
    align: Literal["left", "right", "center"] = "center"
    mirror: bool = True

    @model_validator(mode="after")
    def validate_copy(self):
        if self.kind == "label":
            require(self.text.strip(), "component", "Supply label text")
        if self.kind != "rule":
            require(
                self.h >= self.size * 1.15 and self.w >= self.size,
                "component",
                "Increase text frame size",
            )
        return self


class Master(Model):
    name: str = Field(min_length=1, max_length=54)
    pages: Literal["all", "recto", "verso", "chapter", "continuation"] = "all"
    parts: list[ID] = Field(min_length=1, max_length=40)


class Layout(Model):
    format: Literal["kernfinch.builder/1"] = "kernfinch.builder/1"
    name: str = Field(min_length=1, max_length=72)
    version: int = Field(1, ge=1, le=1000000)
    parent: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    grid: Grid | None = None
    components: dict[ID, Part] = Field(default_factory=dict, max_length=80)
    masters: list[Master] = Field(default_factory=list, max_length=16)
    frames: dict[ID, Rect] = Field(default_factory=dict, max_length=80)

    @model_validator(mode="after")
    def validate_members(self):
        require(
            (self.version == 1) == (self.parent is None),
            "version",
            "A revision must name its previous checksum",
        )
        require(
            len({m.name for m in self.masters}) == len(self.masters),
            "master",
            "Use unique parent names",
        )
        for m in self.masters:
            require(
                len(set(m.parts)) == len(m.parts) and all(k in self.components for k in m.parts),
                "master",
                "Parent refers to a missing or repeated component",
            )
        return self

    def placed(self, n, kind, width, height, grid):
        result = {}
        for m in self.masters:
            if m.pages not in {"all", "recto" if n % 2 else "verso", kind}:
                continue
            for key in m.parts:
                if key in result:
                    continue
                item = self.components[key]
                q = item.model_copy()
                if n % 2 == 0 and item.mirror:
                    q.x = width - item.x - item.w
                    q.align = {"left": "right", "right": "left", "center": "center"}[q.align]
                require(
                    q.x >= -0.01 and q.x + q.w <= width + 0.01 and q.y + q.h <= height + 0.01,
                    "bounds",
                    "Move the component inside the page",
                    component=key,
                )
                require(
                    q.y + q.h <= grid.top - 3 or q.y >= height - grid.bottom + 3,
                    "body",
                    "Keep parent components outside the story area",
                    component=key,
                )
                for other, prev in result.items():
                    require(
                        not prev.intersects(q),
                        "overlap",
                        "Separate parent components",
                        components=[other, key],
                    )
                result[key] = q
        return result


def apply_grid(source, layout):
    from .source import Design

    if layout.grid:
        source.design = Design.model_validate(
            {**source.design.model_dump(), **layout.grid.settings()}
        )
    d = source.design
    w, h = (mm * 72 / 25.4 for mm in d.trim_mm)
    for kind in ("chapter", "continuation"):
        for n in (1, 2):
            layout.placed(n, kind, w, h, d)


def furniture(e, p, layout):
    result = Box()
    t = p.types
    if p.kind not in ("continuation", "chapter", "statblock", "portrait"):
        return result
    meta = e.s.meta
    from .components import edging
    from .spreadedit import apply_page
    from .templates import components

    result.add(edging(e, p, components(e.s, p.section)), 0, 0)
    for k, q in apply_page(e, p, layout.placed(p.number, p.kind, e.W, e.H, e.d)).items():
        color = getattr(t.d, q.color)
        if q.kind == "rule":
            # A band that touches the edge of the page runs on into the bleed.
            left, top = (-e.b if v < 0.01 else v for v in (q.x, q.y))
            right, bottom = (
                full + e.b if v > full - 0.01 else v
                for v, full in ((q.x + q.w, e.W), (q.y + q.h, e.H))
            )
            result.rect(left, top, right - left, bottom - top, color)
            continue
        source = {
            "book": meta["title"],
            "running": meta["chapters"].get(p.chapter, {}).get("running", meta["title"]),
            "section": e.outline.get(p.section, meta["title"]),
            "imprint": e.s.recipe.brand.imprint if e.s.recipe.brand else meta.get("publisher", ""),
            "folio": str(p.number),
            "label": q.text,
        }[q.kind]
        require(source, "component", "No content for parent component", component=k)
        t.role = "folio" if q.kind == "folio" else "running head"
        block = t.text(source, q.w, q.size, q.size * 1.15, q.face, q.align, color)
        require(
            block.h <= q.h + 0.01, "overset", "Parent text overflows", page=p.number, component=k
        )
        result.add(block, q.x, q.y + (q.h - block.h) / 2)
    return result


def arrange(items, frames, width, height):
    """Named overrides use the same item IDs as the editable sheet document."""
    slots = {i["id"]: i for i in items if i["kind"] in ("frame", "image")}
    require(set(frames) <= slots.keys(), "frame", "Unknown sheet frame", available=list(slots))
    for key, r in frames.items():
        require(
            r.w >= 10 and r.h >= 9 and r.x + r.w <= width and r.y + r.h <= height,
            "bounds",
            "Frame outside sheet",
            frame=key,
        )
        slots[key].update(r.model_dump())
    boxes = {}
    for key, i in slots.items():
        box = Rect(**{k: i[k] for k in ("x", "y", "w", "h")})
        for other, prev in boxes.items():
            require(
                not box.intersects(prev), "overlap", "Separate sheet frames", frames=[other, key]
            )
        boxes[key] = box
