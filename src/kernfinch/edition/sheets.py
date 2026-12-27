"""Compose covers, handouts and campaign artwork as editable, single-page documents."""

from typing import Literal

from pydantic import Field

from ..compose import compose
from ..fonts import locate
from ..model import Document, Model, Style, require
from ..typography import FACES, measure
from .brandfonts import compare, resolve
from .brands import default
from .drawings import FORMS
from .sheetlooks import COVERS, DARK, POSTERS, Board, announcement, cover, front, handout
from .styles import contrast
from .templates import library

MM = 72 / 25.4
SPINE_MM = 6.35  # A narrower spine has no room for type that stays off its folds.
DIGITAL = {"kickstarter": (1280, 720), "launch": (1080, 1080), "reward": (1080, 1350)}


class Sheet(Model):
    title: str = Field(min_length=1, max_length=160)
    credit: str = Field(min_length=1, max_length=180)
    body: str = Field("", max_length=3600)
    callout: str = Field("", max_length=160)
    width_mm: float = Field(152.4, ge=127, le=216)
    height_mm: float = Field(228.6, ge=177.8, le=305)
    bleed_mm: float = Field(3, ge=0, le=8)
    spine_mm: float | None = Field(None, ge=1, le=60)
    flap_mm: float | None = Field(None, ge=45, le=105)
    flap_copy: str = Field("", max_length=1500)
    art: str | None = Field(None, min_length=1, max_length=250)
    alt: str | None = Field(None, min_length=1, max_length=1000)
    drawing: Literal[("auto", *FORMS)] = Field(
        "auto",
        description="The drawing on a sheet without artwork. auto takes it from the words of "
        "the title",
    )
    arrangement: Literal[("auto", *COVERS, *POSTERS)] = Field(
        "auto",
        description="How a front cover places its title and picture. auto gives all books of an "
        "imprint the same one. A poster fills the cover with your artwork",
    )


def sheet_choices():
    """The choices for the fields of a sheet that have a list, for the editors."""
    return dict(
        drawing=dict(enum=["auto", *FORMS]), arrangement=dict(enum=["auto", *COVERS, *POSTERS])
    )


def sample(t):
    values = dict(
        title="The Quiet Estuary",
        credit="Mariner Press",
        body="When the bell sounds, follow the line of boats to the old quay. At low water the stone steps lead down to a second town. The tide will turn at noon.",
        callout="The illustrated edition",
        flap_copy="A field guide to a coastline that changes twice a day.",
        flap_mm=72,
        spine_mm=17,
    )

    content = {k: values[k] for k in t.requires}
    if t.key not in DIGITAL:
        content.update(width_mm=152.4, height_mm=228.6, bleed_mm=3)
    if t.version == 2:
        content["drawing"] = "auto"
        if t.collection == "covers":
            content["arrangement"] = "auto"
    return content


def to_the_edge(item, width, height, bleed):
    """Let a picture that touches the edge of the page run on into the bleed."""
    left, top = item["x"] <= 0.5, item["y"] <= 0.5
    right = item["x"] + item["w"] >= width - 0.5
    foot = item["y"] + item["h"] >= height - 0.5
    item["x"] -= bleed * left
    item["y"] -= bleed * top
    item["w"] += bleed * (left + right)
    item["h"] += bleed * (top + foot)


def spine_type(s, spine, height, font, face=None):
    """The title's style and box for the middle of a spine, or None and the reason there is none.
    face is what the document engine calls a font of the project."""
    if s.spine_mm < SPINE_MM:
        return None, f"The spine is under {SPINE_MM} mm, so it has no title"
    title = " ".join(s.title.split())
    length = height * 0.8
    style = dict(font=font, color="paper", align="center")
    size = min(18, spine * 0.5)
    set_as = Style(**style, size=size, leading=size * 1.2)
    width = measure(title, set_as.model_copy(update={"font": face or font})).width
    size = round(min(size, size * length / width * 0.98), 4)
    if size < 7:
        return None, "The title is too long for the spine, so the spine is blank"
    lead = round(size * 1.2, 4)
    return (
        dict(**style, size=size, leading=lead),
        dict(x=(spine - lead) / 2, y=(height - length) / 2, w=lead, h=length),
    ), None


def binding(b, w, h, spine, flap, font, notes):
    """A front cover with the spine, back and flaps that belong to it. Gives the folds."""
    s, width, bleed = b.s, b.width, b.bleed
    kind = cover(s, b.brand)
    dark = kind in DARK
    start = flap + w + spine if spine else 0
    text, heading, line = (
        ("night-light", "night-light", "night-glow") if dark else ("ink", "heading", "rule")
    )
    whole = -bleed, -bleed, width + 2 * bleed, h + 2 * bleed
    b.shape(*whole, "night-back" if dark else "ground")
    folds = []
    # The front first: its color may run up to a fold and no further.
    left = start if spine else -bleed
    front(b, kind, start, w, h, left, start + w + (0 if flap else bleed))
    if spine:
        x = flap + w
        b.shape(x, -bleed, spine, h + 2 * bleed, "heading")
        for y in (h * 0.045, h * 0.955):
            b.shape(x, y, spine, 1.25, "night-glow")
        label, reason = spine_type(s, spine, h, *font)
        if label:
            style, box = label
            b.styles["spine"] = {**style, "color": b.color("night-light")}
            box["x"] += x
            words = " ".join(s.title.split())
            b.items.append(
                dict(id="spine", kind="label", turn="clockwise", style="spine", text=words, **box)
            )
        else:
            notes.append(dict(code="blank_spine", severity="warning", item="spine", message=reason))
        folds = [x, x + spine]
        b.shape(flap + w * 0.13, h * 0.185, w * 0.14, 1.25, line)
        b.copy("back", s.body, (flap + 0.13 * w, 0.22 * h, w * 0.74, h * 0.46), 12, color=text)
        # The place of the barcode, which needs a light ground.
        light = "paper" if contrast(b.tones["day"]["back"], "#000000") >= 7 else "night-light"
        b.shape(x - 142, h - 107, 110, 68, light)
    if flap:
        folds = [flap, *folds, width - flap]
        for x in (0, width - flap):
            b.shape(x + flap * 0.08, h * 0.115, flap * 0.84, 1.3, line)
        b.copy("flap", s.flap_copy, (20, h * 0.17, flap - 40, h * 0.64), 10, color=text)
        box = (width - flap + 16, h * 0.17, flap - 32, h * 0.38)
        b.copy("imprint", b.brand.imprint, box, 11, "semibold", heading)
    return folds


def build(recipe, values, root=None):
    s = Sheet.model_validate(values)
    t = recipe.template
    key = t.key
    require(not t.parts, "template", "Choose a sheet")
    require(s.width_mm <= s.height_mm, "trim", "Choose a portrait trim")
    for k in t.requires:
        v = getattr(s, k)
        require(
            v and (not isinstance(v, str) or v.strip()), "slot", "Fill the required field", field=k
        )
    for k in ("body", "callout", "flap_copy"):
        require(
            k in t.requires or not getattr(s, k).strip(),
            "slot",
            f"The {t.name} layout has no place for this text. Remove it or choose another layout",
            field=k,
            layouts=sorted(q.key for q in library().values() if k in q.requires),
        )
    require(bool(s.art) == bool(s.alt), "asset", "Supply artwork and its alternative text together")
    require(
        s.drawing == "auto" or (t.version == 2 and not s.art),
        "drawing",
        "Take out the artwork to have a drawing"
        if s.art
        else "The first version of this layout has one drawing. Plan the layout again to choose one",
    )
    require(
        s.arrangement == "auto" or (t.version == 2 and t.collection == "covers"),
        "arrangement",
        "Only a cover has an arrangement"
        if t.collection != "covers"
        else "The first version of this cover has one arrangement. Plan the cover again to "
        "choose one",
    )
    require(
        s.arrangement not in POSTERS or s.art,
        "arrangement",
        "A poster cover needs artwork",
    )
    brand = recipe.brand or default()
    st = brand.hierarchy().layers()[-1]
    # The imprint's own files, for the title and for the text in each of its three faces.
    imprint = resolve(brand, root) if recipe.mode == "full" else None
    own = imprint.files(st) if imprint else {}
    fonts = {f"imprint-{role}": dict(file=name) for role, name in own.items() if role != "bi"}
    if "i" in own:
        fonts["imprint-r"]["italic"] = fonts["imprint-b"]["italic"] = "imprint-i"
    faces = {"roman": "r", "semibold": "b"}
    font = (
        {"dm-serif": "display", "dm-italic": "displayItalic", "plex": "mono", "body": "semibold"}[
            st.display()
        ]
        if recipe.mode == "full"
        else "display"
    )
    face = None
    if "display" in own:
        font, face = "imprint-display", "@" + str(locate(own["display"], root))
    elif "b" in own and st.display() == "body":
        font, face = "imprint-b", "@" + str(locate(own["b"], root))
    colors = dict(
        ink=st.ink,
        heading=st.headings,
        rule=st.rule,
        ground=brand.ground,
        paper=st.paper,
        accent=st.accent,
    )
    w, h = s.width_mm * MM, s.height_mm * MM
    bleed = s.bleed_mm * MM
    spine = s.spine_mm * MM if key in ("wrap", "jacket") else 0
    flap = s.flap_mm * MM if key == "jacket" else 0
    if key in DIGITAL:
        w, h = DIGITAL[key]
        bleed = 0
    width = w if not spine else 2 * (flap + w) + spine
    require(width <= 1800, "trim", "The complete sheet exceeds 1,800 pt")
    items = []
    styles = {}
    stories = {}
    notes = []

    def shape(x, y, dx, dy, fill=None, stroke=None, kind="rect", weight=1):
        items.append(
            dict(
                id=f"art{len(items)}",
                kind=kind,
                x=x,
                y=y,
                w=dx,
                h=dy,
                fill=fill,
                stroke=stroke,
                weight=weight,
            )
        )

    def copy(role, txt, x, y, dx, dy, size, face="roman", color="ink", align="left", lead=1.32):
        if faces.get(face) in own:
            face = f"imprint-{faces[face]}"
        styles[role] = dict(font=face, color=color, size=size, leading=size * lead, align=align)
        stories[role] = dict(paragraphs=[dict(style=role, text=" ".join(txt.split()))])
        items.append(dict(id="area-" + role, kind="frame", story=role, x=x, y=y, w=dx, h=dy))

    def artwork(x, y, dx, dy):
        if s.art:
            items.append(dict(id="image", kind="image", src=s.art, alt=s.alt, x=x, y=y, w=dx, h=dy))
        else:
            # A printable sun and tidal lines occupy the optional illustration area.
            r = min(dx, dy) * 0.32
            shape(x + dx / 2 - r, y + dy * 0.43 - r, 2 * r, 2 * r, "rule", kind="ellipse")
            for i in range(7):
                length = dx * (0.78 - i * 0.077)
                shape(
                    x + (dx - length) / 2, y + dy * (0.52 + i * 0.061), length, dy * 0.04, "ground"
                )
                shape(
                    x + (dx - length) / 2,
                    y + dy * (0.54 + i * 0.061),
                    length,
                    max(0.65, dy * 0.007),
                    "heading",
                )

    folds = []
    if t.version == 2:
        named = {role: f"imprint-{k}" if k in own else role for role, k in faces.items()}
        board = Board(s, brand, st, width, h, bleed, named, (font, face or font))
        items, styles, stories = board.items, board.styles, board.stories
        if t.collection == "covers":
            folds = binding(board, w, h, spine, flap, (font, face), notes)
        elif key in DIGITAL:
            announcement(board, key, w, h)
        else:
            shape(-bleed, -bleed, width + 2 * bleed, h + 2 * bleed, "ground")
            handout(board, key, w, h)
        colors |= board.colors
    else:
        shape(-bleed, -bleed, width + 2 * bleed, h + 2 * bleed, "ground")
    if t.version == 2:
        pass
    elif t.collection == "covers":
        start = flap + w + spine if spine else 0
        if spine:
            shape(flap + w, -bleed, spine, h + 2 * bleed, "heading")
            label, reason = spine_type(s, spine, h, font, face)
            if label:
                styles["spine"], box = label
                items.append(
                    dict(
                        id="spine",
                        kind="label",
                        turn="clockwise",
                        style="spine",
                        text=" ".join(s.title.split()),
                        x=flap + w + box["x"],
                        **{k: box[k] for k in ("y", "w", "h")},
                    )
                )
            else:
                notes.append(
                    dict(code="blank_spine", severity="warning", item="spine", message=reason)
                )
            folds = [flap + w, flap + w + spine]
            copy("back", s.body, flap + 0.13 * w, 0.22 * h, w * 0.74, h * 0.46, 12)
            shape(flap + w - 142, h - 107, 110, 68, "paper")
        if flap:
            folds = [flap, *folds, width - flap]
            for x in (0, width - flap):
                shape(x + flap * 0.08, h * 0.115, flap * 0.84, 1.3, "rule")
            copy("flap", s.flap_copy, 20, h * 0.17, flap - 40, h * 0.64, 10)
            copy(
                "imprint",
                brand.imprint,
                width - flap + 16,
                h * 0.17,
                flap - 32,
                h * 0.38,
                11,
                "semibold",
                "heading",
            )
        shape(start + w * 0.056, h * 0.042, w * 0.888, h * 0.916, stroke="rule", weight=1.25)
        copy(
            "title",
            s.title,
            start + w * 0.12,
            h * 0.14,
            w * 0.76,
            h * 0.32,
            min(w * 0.097, h * 0.067),
            font,
            "heading",
            "center",
            1.13,
        )
        artwork(start + 0.16 * w, h * 0.47, w * 0.68, h * 0.28)
        copy(
            "credit",
            s.credit,
            start + w * 0.1,
            h * 0.81,
            w * 0.8,
            h * 0.11,
            13,
            "semibold",
            "ink",
            "center",
        )
    elif key in DIGITAL:
        wide = key == "kickstarter"
        right = key == "reward"
        inset = w * 0.075
        shape(inset, h * 0.075, w - inset * 2, 3, "rule")
        tw = w * (0.48 if wide else 0.85)
        align = "left" if wide or right else "center"
        copy(
            "credit", s.credit, inset, h * 0.112, tw, h * 0.105, w * 0.024, "semibold", "ink", align
        )
        copy(
            "title",
            s.title,
            inset,
            h * 0.235,
            tw,
            h * (0.44 if wide else 0.235),
            w * (0.061 if wide else 0.083),
            font,
            "heading",
            align,
            1.12,
        )
        if wide:
            artwork(w * 0.6, h * 0.185, w * 0.325, h * 0.62)
        else:
            artwork(inset, h * 0.48, w * 0.85, h * 0.26)
        if right:
            shape(0, h * 0.8, w, h * 0.20, "paper")
        copy(
            "callout",
            s.callout,
            inset,
            h * 0.835,
            w * 0.85,
            h * 0.108,
            w * 0.034,
            "semibold",
            "heading",
            align,
        )
    else:
        x = w * 0.092
        measure = w - 2 * x
        if key == "player":
            shape(x * 0.5, x * 0.5, w - x, h - x, stroke="rule")
            copy("title", s.title, x, h * 0.11, measure, h * 0.16, 23, font, "heading", "center")
            copy("body", s.body, x, h * 0.30, measure, h * 0.32, 12)
            artwork(w * 0.39, h * 0.64, w * 0.22, h * 0.09)
            y = h * 0.78
        elif key == "record":
            shape(x, h * 0.08, measure, h * 0.165, "paper")
            copy("title", s.title, x + 12, h * 0.10, measure - 24, h * 0.14, 21, font, "heading")
            copy("body", s.body, x, h * 0.29, measure * 0.58, h * 0.29, 10.5)
            artwork(x + measure * 0.63, h * 0.29, measure * 0.37, h * 0.25)
            y = h * 0.60
        else:
            shape(x, h * 0.07, measure, 3, "rule")
            copy("title", s.title, x, h * 0.10, measure, h * 0.15, 23, font, "heading")
            copy("body", s.body, x, h * 0.27, measure * 0.6, h * 0.50, 11)
            artwork(x + measure * 0.65, h * 0.3, measure * 0.35, h * 0.17)
            for i in range(4):
                shape(x + measure * 0.65, h * (0.52 + 0.065 * i), measure * 0.35, 0.6, "rule")
            y = h * 0.80
        while y < h * 0.875:
            shape(x, y, measure, 0.55, "rule")
            y += 21
        copy("credit", s.credit, x, h * 0.91, measure, h * 0.045, 9, "semibold", "heading")
    if recipe.builder and recipe.builder.frames:
        from .masters import arrange

        arrange(items, recipe.builder.frames, width, h)
    for i in items if t.version == 2 else ():
        if i["kind"] == "image":
            to_the_edge(i, width, h, bleed)
    for step in range(7):
        doc = Document.model_validate(
            dict(
                version="0.1",
                title=s.title,
                width=width,
                height=h,
                bleed=bleed,
                colors=colors,
                fonts=fonts,
                styles=styles,
                stories=stories,
                pages=[dict(id="sheet", items=items)],
            )
        )
        result = compose(doc, root)
        # A letter that leans out of its box gets a size smaller once, where that is all.
        leaning = step == 0 and {i["code"] for i in result.issues} == {"ink_overhang"}
        if step == 6 or result.ok and not leaning:
            break
        for issue in result.issues:
            if issue.get("severity") != "error" and not leaning:
                continue
            role = issue["item"].removeprefix("area-")
            if role not in styles or styles[role]["size"] * 0.954 < 8.5:
                continue
            for k in ("size", "leading"):
                styles[role][k] = round(styles[role][k] * 0.954, 4)
    require(result.ok, "overset", "Revise the copy or supply a larger trim", issues=result.issues)
    typefaces = {}
    if imprint and recipe.brand:
        text = locate(own.get("r", FACES["roman"] + ".ttf"), root)
        title = locate(
            own[font.removeprefix("imprint-")] if font in fonts else FACES[font] + ".ttf", root
        )
        typefaces = dict(fonts=compare(imprint, text, title))
    return result, dict(
        **typefaces,
        folds_pt=folds,
        proof_size_pt=[width, h],
        bleed_pt=bleed,
        template=key,
        recipe=recipe.revision(),
        sizes={k: v["size"] for k, v in styles.items()},
        pixel_size=DIGITAL.get(key),
        warnings=[*notes, *result.issues],
    )
