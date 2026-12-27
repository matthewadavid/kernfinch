"""Edits are proposed against a source hash, never applied to the input."""

from math import isfinite
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from .compose import compose
from .model import ID, Document, Frame, LayoutError, Model, require


class Edit(Model):
    """One change. "set" updates properties; "add", "remove" and "move" change structure.

    Positions: pages and items go before or after a sibling ID, or at the end when neither
    is given. Items live "in" a page ID or a parent ID. A document edit sets title, size,
    bleed or language and takes no ID. A font is {"file": "Name.ttf", "italic": key}: list the files
    with layout_fonts, then set a style's font to the font's ID. A char_style is {"font",
    "color"}; apply it with a paragraph's spans: [{"start", "end", "style"}]."""

    op: Literal["set", "add", "remove", "move"] = "set"
    kind: Literal[
        "item", "story", "style", "char_style", "page", "color", "font", "parent", "document"
    ]
    id: ID | None = None
    set: dict | None = Field(default=None, min_length=1, max_length=32)
    value: dict | list | str | None = None
    into: ID | None = None
    before: ID | None = None
    after: ID | None = None

    @model_validator(mode="before")
    @classmethod
    def set_from_value(cls, data):
        # A set edit sometimes arrives with its properties under value. Accept them there.
        if (
            isinstance(data, dict)
            and data.get("op", "set") == "set"
            and not data.get("set")
            and isinstance(data.get("value"), dict)
        ):
            data = {k: v for k, v in data.items() if k != "value"} | {"set": data["value"]}
        return data

    @model_validator(mode="before")
    @classmethod
    def id_from_value(cls, data):
        # Agents naturally put a new page's or item's ID inside its value. Accept it there.
        if (
            isinstance(data, dict)
            and data.get("op") == "add"
            and data.get("id") is None
            and isinstance(data.get("value"), dict)
            and data["value"].get("id")
        ):
            data = {**data, "id": data["value"]["id"]}
        return data

    @model_validator(mode="after")
    def shape(self):
        need = {
            "set": {"set"},
            "add": {"value"},
            "remove": set(),
            "move": set(),
        }[self.op]
        allowed = need | {"into", "before", "after"} if self.op in ("add", "move") else need
        given = {k for k in ("set", "value", "into", "before", "after") if getattr(self, k)}
        if need - given or given - allowed:
            raise ValueError(
                f"A {self.op} edit uses {', '.join(sorted(allowed)) or 'only kind and id'}"
            )
        if self.before and self.after:
            raise ValueError("Choose before or after, not both")
        if self.kind == "document":
            if self.op != "set" or self.id is not None:
                raise ValueError("A document edit is a set without an ID")
            if set(self.set) - DOCUMENT_FIELDS:
                raise ValueError(
                    "Document edits change only "
                    + ", ".join(sorted(DOCUMENT_FIELDS))
                    + ". Colours, styles, stories, parents, pages and items have their own kind,"
                    " e.g. {op: add, kind: color, id: grey, value: '#CCCCCC'}"
                )
        elif self.id is None:
            raise ValueError("This edit needs an ID")
        if self.op == "move" and self.kind not in ("page", "item"):
            raise ValueError("Only pages and items move")
        if self.op == "move" and not (self.into or self.before or self.after):
            raise ValueError("Say where to move it: into, before or after")
        if (self.into or self.before or self.after) and self.kind not in ("page", "item"):
            raise ValueError("Only pages and items take a position")
        if self.kind == "page" and self.into:
            raise ValueError("Pages take before or after, not into")
        if self.op == "add" and self.kind == "item" and not self.into:
            raise ValueError("Say which page or parent the item goes into")
        return self


DOCUMENT_FIELDS = {"title", "width", "height", "bleed", "language"}


class Batch(Model):
    revision: str | None = Field(
        default=None,
        pattern="^[0-9a-f]{64}$",
        description="Revision the edits were written against. Omit to use the document given",
    )
    edits: list[Edit] = Field(min_length=1, max_length=128)


def place(seq, entry, before=None, after=None, what="sibling"):
    """Insert entry into a list of dicts by sibling ID."""
    anchor = before or after
    if anchor is None:
        seq.append(entry)
        return
    index = next((i for i, e in enumerate(seq) if e["id"] == anchor), None)
    require(index is not None, "unknown_target", f"No {what} {anchor!r} here", target=anchor)
    seq.insert(index + (after is not None), entry)


def edit(doc, batch):
    require(
        batch.revision is None or doc.revision == batch.revision,
        "stale_revision",
        "Inspect the current document first",
        actual=doc.revision,
    )
    obj = doc.model_dump()
    touched = set()

    def containers():
        return {
            **{("parent", k): v for k, v in obj["parents"].items()},
            **{("page", p["id"]): p["items"] for p in obj["pages"]},
        }

    def container(name):
        found = [v for (kind, k), v in containers().items() if k == name]
        require(found, "unknown_target", "No page or parent with this ID", target=name)
        require(len(found) == 1, "ambiguous", "A page and a parent share this ID", target=name)
        return found[0]

    def holder(item_id):
        for seq in containers().values():
            for i, it in enumerate(seq):
                if it["id"] == item_id:
                    return seq, i
        raise LayoutError("unknown_target", "Edit target not found", target=item_id)

    def pages_index(page_id):
        index = next((i for i, p in enumerate(obj["pages"]) if p["id"] == page_id), None)
        require(index is not None, "unknown_target", "Edit target not found", target=page_id)
        return index

    catalogs = {
        "style": "styles",
        "story": "stories",
        "color": "colors",
        "font": "fonts",
        "char_style": "char_styles",
        "parent": "parents",
    }
    for n, change in enumerate(batch.edits):
        try:
            apply(change, obj, touched, container, holder, pages_index, catalogs)
        except LayoutError as exc:
            exc.detail.setdefault("edit", n)
            raise
    try:
        return Document.model_validate(obj)
    except ValidationError as exc:
        raise LayoutError(
            "edit_result",
            "These edits would produce an invalid document",
            issues=exc.errors(include_input=False, include_url=False, include_context=False),
        ) from None


def continue_story(obj, item, pending=()):
    """A new frame without an order continues its story: it takes the next free position.
    Pending items are frames of the same new page, numbered in the order given."""
    if isinstance(item, dict) and item.get("kind") == "frame" and "order" not in item:
        used = [
            i.get("order", 1)
            for i in [*(i for p in obj["pages"] for i in p["items"]), *pending]
            if isinstance(i, dict)
            and i.get("kind") == "frame"
            and i.get("story") == item.get("story")
        ]
        item["order"] = max(used, default=0) + 1


def apply(change, obj, touched, container, holder, pages_index, catalogs):
    kind, key = change.kind, change.id
    if change.op == "set":
        if kind == "document":
            target = obj
        elif kind == "page":
            target = obj["pages"][pages_index(key)]
        elif kind == "item":
            seq, i = holder(key)
            target = seq[i]
        else:
            catalog = obj.setdefault(catalogs[kind], {})
            require(key in catalog, "unknown_target", "Edit target not found", target=key)
            target = catalog[key]
        require(
            not {"id", "kind", "items"}.intersection(change.set),
            "identity",
            "Identity and collection replacement are disabled. Use add, remove or move",
        )
        for field in change.set:
            address = (kind, key, field)
            require(
                address not in touched,
                "duplicate_edit",
                "Two edits address the same property",
                field=field,
            )
            touched.add(address)
        if kind == "color":
            require(list(change.set) == ["value"], "color", "A color edit requires value")
            catalog[key] = change.set["value"]
        elif kind == "parent":
            raise LayoutError("parent", "Edit a parent's items with item edits")
        else:
            target.update(change.set)
        return
    if change.op == "add":
        value = change.value
        if kind in ("page", "item"):
            require(isinstance(value, dict), "value", "Give the new object as JSON")
            require(value.get("id", key) == key, "identity", "The value's id must match id")
            value = {**value, "id": key}
            if kind == "page":
                value.setdefault("items", [])
                require(
                    all(p["id"] != key for p in obj["pages"]), "exists", "Page exists", target=key
                )
                value["items"] = [dict(i) if isinstance(i, dict) else i for i in value["items"]]
                for n, item in enumerate(value["items"]):
                    continue_story(obj, item, value["items"][:n])
                place(obj["pages"], value, change.before, change.after, "page")
            else:
                continue_story(obj, value)
                place(container(change.into), value, change.before, change.after, "item")
            return
        catalog = obj.setdefault(catalogs[kind], {})
        require(key not in catalog, "exists", f"This {kind} already exists", target=key)
        expected = {"color": str, "parent": list}.get(kind, dict)
        require(isinstance(value, expected), "value", f"A {kind} value is a {expected.__name__}")
        catalog[key] = value
        return
    if change.op == "remove":
        if kind == "page":
            require(len(obj["pages"]) > 1, "last_page", "A document keeps at least one page")
            obj["pages"].pop(pages_index(key))
        elif kind == "item":
            seq, i = holder(key)
            seq.pop(i)
        else:
            catalog = obj.setdefault(catalogs[kind], {})
            require(key in catalog, "unknown_target", "Edit target not found", target=key)
            del catalog[key]
        return
    # move
    if kind == "page":
        page = obj["pages"].pop(pages_index(key))
        require(
            key not in (change.before, change.after), "position", "Move relative to another page"
        )
        place(obj["pages"], page, change.before, change.after, "page")
    else:
        seq, i = holder(key)
        item = seq.pop(i)
        target = container(change.into) if change.into else seq
        place(target, item, change.before, change.after, "item")


def fit(doc, frame_id, heights, root=None):
    """Rank only supplied heights. Fonts, text, pages and all other boxes stay fixed."""
    require(1 <= len(heights) <= 20, "fit_limit", "Supply 1–20 heights")
    require(all(map(isfinite, heights)), "fit_limit", "Each height must be a number of points")
    frame = next(
        (it for p in doc.pages for it in p.items if it.id == frame_id and isinstance(it, Frame)),
        None,
    )
    require(frame, "unknown_frame", "Choose one story frame", target=frame_id)
    revision = doc.revision
    choices = []
    for h in sorted(set(heights)):
        change = Batch(revision=revision, edits=[Edit(kind="item", id=frame_id, set={"h": h})])
        try:
            candidate = edit(doc, change)
        except LayoutError as exc:
            # An impossible height is a rejected candidate, not a failed request.
            if exc.detail["code"] != "edit_result":
                raise
            reason = exc.detail["issues"]
            choices.append(
                {
                    "height": h,
                    "ok": False,
                    "unplaced": None,
                    "issues": [{"code": "schema", "severity": "error", "detail": reason[:3]}],
                    "delta_pt": round(abs(frame.h - h), 4),
                    "batch": None,
                }
            )
            continue
        plan = compose(candidate, root)
        choices.append(
            {
                "height": h,
                "ok": plan.ok,
                "unplaced": sum(s["unplaced"] for s in plan.stories.values()),
                "issues": plan.issues,
                "delta_pt": round(abs(frame.h - h), 4),
                "batch": change.model_dump(),
            }
        )
    choices.sort(
        key=lambda c: (
            not c["ok"],
            c["unplaced"] is None,
            c["unplaced"] or 0,
            len(c["issues"]),
            c["delta_pt"],
        )
    )
    return {
        "ok": choices[0]["ok"],
        "revision": revision,
        "frame": frame_id,
        "recommendation": choices[0]["batch"] if choices[0]["ok"] else None,
        "candidates": choices,
    }


def starter():
    return {
        "version": "0.1",
        "title": "First edition",
        "width": 432,
        "height": 648,
        "bleed": 9,
        "colors": {"ink": "#102E38", "accent": "#B64222"},
        "styles": {
            "title": {"font": "display", "size": 42, "leading": 54, "color": "ink"},
            "body": {"font": "roman", "size": 12, "leading": 17, "color": "ink", "after": 8},
            "folio": {
                "font": "mono",
                "size": 9,
                "leading": 14,
                "color": "accent",
                "align": "right",
            },
        },
        "parents": {
            "chapter": [
                {
                    "kind": "label",
                    "id": "folio",
                    "style": "folio",
                    "text": "{page} / {pages}",
                    "x": 320,
                    "y": 600,
                    "w": 70,
                    "h": 16,
                }
            ]
        },
        "stories": {
            "main": {
                "paragraphs": [
                    {"style": "body", "text": "Replace this paragraph with your manuscript."}
                ]
            }
        },
        "pages": [
            {
                "id": "opening",
                "parent": "chapter",
                "items": [
                    {
                        "kind": "label",
                        "id": "title",
                        "style": "title",
                        "text": "First edition",
                        "x": 42,
                        "y": 58,
                        "w": 348,
                        "h": 62,
                    },
                    {
                        "kind": "rect",
                        "id": "rule",
                        "fill": "accent",
                        "x": 42,
                        "y": 138,
                        "w": 348,
                        "h": 2,
                    },
                    {
                        "kind": "frame",
                        "id": "body",
                        "story": "main",
                        "x": 42,
                        "y": 170,
                        "w": 348,
                        "h": 395,
                    },
                ],
            }
        ],
    }
