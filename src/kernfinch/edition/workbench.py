"""Offline visual template workspace and bounded loopback actions."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..branding import branded
from ..model import require
from ..output import LOCK
from .brands import Brand, catalog
from .builder import draft, geometry, ignored, parents, revise, share
from .library import live as preview
from .masters import Layout
from .printpdf import compose_edition
from .sheets import build, sample, sheet_choices
from .templates import Plan, library, part_choices, plan


def sheet_frames(recipe, sheet, root):
    """The frames of a sheet, and where the layout itself puts them."""
    frames = placed_frames(recipe, sheet, root)
    moved = recipe.builder and recipe.builder.frames
    if moved:
        own = recipe.model_copy(deep=True)
        own.builder.frames, own.checksum = {}, None
        return dict(**frames, auto=placed_frames(own, sheet, root)["frames"])
    return dict(**frames, auto=frames["frames"])


def placed_frames(recipe, sheet, root):
    result, _ = build(recipe, sheet, root)
    d = result.doc

    def inside(i):
        """The part of a picture on the page itself. Its bleed follows from that."""
        x, y = max(0, i.x), max(0, i.y)
        return dict(x=x, y=y, w=min(d.width, i.x + i.w) - x, h=min(d.height, i.y + i.h) - y)

    return dict(
        bleed=d.bleed,
        width=d.width,
        height=d.height,
        frames={
            i.id: inside(i) if i.kind == "image" else dict(x=i.x, y=i.y, w=i.w, h=i.h)
            for i in d.pages[0].items
            if i.kind in ("image", "frame")
        },
    )


def workspace(root, out, recipe=None, sheet=None, brands=None, page=None):
    dest = Path(out)
    require(not dest.exists() and not dest.is_symlink(), "exists", "Choose a new workspace")
    with LOCK:
        w, h, g = geometry(root)
        _, report = compose_edition(root)
        choices = list(brands or catalog().values())
        if recipe is None:
            recipe = draft(root, "A classic literary book", choices[0], "hearth")
        if recipe.brand:
            choices = [recipe.brand] + [b for b in choices if b.imprint != recipe.brand.imprint]
        book = bool(recipe.template.parts)
        require(not book or sheet is None, "sheet", "Choose sheet data only for a sheet")
        if not recipe.builder:
            recipe = recipe.model_copy(deep=True)
            recipe.builder = (
                parents(recipe.template.name, w, h, g)
                if book
                else Layout(name=recipe.template.name)
            )
            recipe.checksum = None
        if not book:
            sheet = sheet or sample(recipe.template)
        if not page:
            page = (
                next((p["number"] for p in report["pages"] if p["kind"] == "chapter"), 1)
                if book
                else 1
            )
        rev = report["revision"]
        patch = recipe.patch()
        initial = json.loads(
            preview(
                root, rev, dict(action="proof", design=patch, revision=rev, sheet=sheet, page=page)
            )[1]
        )
        designs = {}
        for k, t in library().items():
            obj = dict(template=t.model_dump())
            if not t.parts:
                q = plan(k, choices[0])
                obj.update(sheet=sample(t), **sheet_frames(q, sample(t), root))
            designs[k] = obj
        data = dict(
            bleed=report["design"]["bleed_mm"] * 72 / 25.4,
            edge=report["design"]["edge_mm"] * 72 / 25.4,
            kinds=[p["kind"] for p in report["pages"]],
            title=report["title"],
            revision=rev,
            width=w,
            height=h,
            grid=g.model_dump(),
            sections=report["outline"],
            brands=[b.model_dump() for b in choices],
            designs=designs,
            styles=part_choices() | sheet_choices(),
            themes={
                t: parents(t, w, h, g, t).model_dump()
                for t in ("classic", "indexed", "editorial", "quiet")
            },
            initial=initial,
            sheet=sheet,
            surface=None if book else sheet_frames(recipe, sheet, root),
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            folder = Path(tmp) / "builder"
            folder.mkdir()
            payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
            html = branded(Path(__file__).with_name("builder.html"))
            (folder / "index.html").write_text(
                html.replace("/*DATA*/", payload), encoding="utf-8", newline="\n"
            )
            (folder / "revision.txt").write_text(rev, encoding="utf-8", newline="\n")
            (folder / "builder.json").write_text(
                json.dumps(dict(revision=rev)), encoding="utf-8", newline="\n"
            )
            require(not dest.exists() and not dest.is_symlink(), "exists", "Destination changed")
            folder.rename(dest)
    return dict(ok=True, path=str(dest / "index.html"), project=data["title"], revision=rev)


def live(root, revision, body):
    require(body.get("revision") == revision, "stale", "Reopen this workspace")
    action = body["action"]
    if action in ("proof", "export"):
        with LOCK:
            kind, payload = preview(root, revision, body)
            if action == "proof" and not body["design"]["template"].get("parts"):
                obj = json.loads(payload)
                obj["surface"] = sheet_frames(
                    Plan.model_validate(obj["design"]), body["sheet"], root
                )
                payload = json.dumps(obj).encode()
            return kind, payload
    if action == "draft":
        b = Brand.model_validate(body["brand"]) if body.get("brand") else None
        engine = body.get("engine", "rules")
        recipe = draft(root, body["brief"], b, key=body.get("key"), engine=engine)
        value = dict(design=recipe.patch(), ignored=ignored(body["brief"], engine))
    else:
        recipe = Plan.model_validate(body["design"])
        if action == "revise":
            value = revise(Plan.model_validate(body["previous"]), recipe).patch()
        elif action == "share":
            value = share(recipe).patch()
        elif action == "validate":
            value = dict(
                design=recipe.patch(),
                surface=None
                if recipe.template.parts
                else sheet_frames(recipe, body["sheet"], root),
            )
        else:
            raise ValueError("Unknown builder action")
    return "application/json", json.dumps(value).encode()
