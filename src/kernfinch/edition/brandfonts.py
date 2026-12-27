"""The typefaces an imprint asks for, and the files that a project has for them.

An imprint names its families. The pages use the files in the project's fonts folder, or else
the typeface of that name that comes with Kernfinch. Without either they keep the pairing of the
imprint's style, and the report says so.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..fonts import BUNDLED as FOLDER
from ..fonts import FILE, FaceFile, bundled_faces, face_files, installed_files
from ..model import digest, require

WEIGHTS = {
    **dict(thin=100, hairline=100, extralight=200, ultralight=200, light=300, book=400),
    **dict(regular=400, roman=400, normal=400, medium=500, demi=600, semibold=600, demibold=600),
    **dict(bold=700, extrabold=800, ultrabold=800, heavy=800, black=900),
}
SLANTS = ("italic", "oblique")
BUNDLED = {"dm-serif": "DM Serif Display", "dm-italic": "DM Serif Display Italic"}
BUNDLED["plex"] = "IBM Plex Mono"
STYLED = tuple(BUNDLED.values())  # A style chooses these by its display_font.
# With one of these words more in its name, a family is another typeface.
OTHERS = {"decorative", "condensed", "compressed", "narrow", "extended", "expanded", "rounded"}
OTHERS |= {"mono", "sans", "serif", "slab", "sc", "caps", "outline", "shadow", "inline", "stencil"}
ROLES = {"body": "Body text is", "display": "Headings are"}


def words(name):
    return re.findall(r"[a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower())


def split(name):
    """The words of a typeface name without the style at its end, then the weight and the
    slant that the style asks for."""
    parts, weight, italic = words(name), None, False
    while len(parts) > 1:
        if parts[-1] in SLANTS:
            italic = True
        elif len(parts) > 2 and (two := "".join(parts[-2:])) in WEIGHTS:
            weight = WEIGHTS[two]
            parts.pop()
        elif parts[-1] in WEIGHTS:
            weight = WEIGHTS[parts[-1]]
        else:
            break
        parts.pop()
    return parts, weight, italic


def family(name, faces):
    """The faces of the family that a name means, with the weight and slant it asks for. This
    is the family itself, or else the one nearest to it that has all its words, as EB Garamond
    has those of Garamond."""
    families = {}
    for face in faces:
        families.setdefault(face.family, []).append(face)
    short, weight, italic = split(name)
    for wanted, *style in ((words(name), None, False), (short, weight, italic)):
        for key, group in families.items():
            if "".join(words(key)) == "".join(wanted):
                return group, *style
    near = [
        key
        for key in families
        if set(short) <= set(words(key)) and not (set(words(key)) - set(short)) & OTHERS
    ]
    key = min(near, key=lambda k: (len(words(k)), k), default=None)
    return families.get(key, []), weight, italic


def nearest(faces, weight, italic):
    """The face with this slant closest to a weight. A plain cut comes before a condensed one
    and before one for captions."""

    def rank(face):
        plain = {*WEIGHTS, *SLANTS, "semi", "extra", "ultra"}
        other = not set(words(face.style)) <= plain
        return other, abs(face.width - 5), abs(face.weight - weight), face.weight, face.path.name

    return min((f for f in faces if f.italic == italic), key=rank, default=None)


def body_faces(name, faces):
    """The faces for body text by role, and the names of those that the family lacks."""
    group, weight, _ = family(name, faces)
    light = [f for f in group if f.weight <= 500]
    heavy = [f for f in group if f.weight >= 600]
    found = dict(
        r=nearest(light, weight or 400, False),
        i=nearest(light, weight or 400, True),
        b=nearest(heavy, 600, False),
    )
    names = dict(r="regular", i="italic", b="bold")
    lacking = [names[k] for k, face in found.items() if face is None]
    if not group or lacking:
        return {}, lacking if group else []
    return {**found, "bi": nearest(heavy, 600, True) or found["i"]}, []


def display_face(name, faces, body=None):
    """The face for headings. Where the body text has the same family, headings are bold."""
    group, weight, italic = family(name, faces)
    if weight is None:
        weight = 700 if group and body and group[0].family == body.family else 400
    return nearest(group, weight, italic) or nearest(group, weight, not italic)


@dataclass
class ImprintFonts:
    """The files in a project that an imprint's typefaces resolve to."""

    brand: object
    body: dict[str, FaceFile] = field(default_factory=dict)
    display: FaceFile | None = None
    lacking: list[str] = field(default_factory=list)

    def files(self, style):
        """File names by role for text in this style. A chapter, series or sheet that sets
        other type for itself keeps it."""
        own = {}
        if style.body_font == "project":
            own.update({role: face.path.name for role, face in self.body.items()})
        if self.display and style.display_font == self.brand.style.display_font:
            own["display"] = self.display.path.name
        return own

    def path(self, source, name):
        """Where a file is. A file of the project counts among the inputs of a book."""
        if any(f.path.name == name for f in shipped_files(self)):
            return FOLDER / name
        return source.path("fonts/" + name)


def shipped_files(own):
    return [f for f in (*own.body.values(), own.display) if f and f.path.parent == FOLDER]


def project_faces(root):
    folder = Path(root) / "fonts" if root is not None else None
    if folder is None or not folder.is_dir():
        return []
    return [
        face
        for path in sorted(folder.iterdir())
        if FILE.fullmatch(path.name) and not path.is_symlink()
        for face in face_files(path)
    ]


def choose(brand, faces):
    body, lacking = body_faces(brand.preferred_body, faces)
    display = display_face(brand.preferred_display, faces, body.get("r"))
    if display and body and brand.style.display() == "body":
        if display.family == body["r"].family:
            display = None  # The style already sets headings in the body family.
    return ImprintFonts(brand, body, display, lacking)


def shipped(name):
    """The faces of the bundled typeface with exactly this name. EB Garamond is not used for
    "Garamond": a design that asks for a typeface it lacks keeps the look it had."""
    wanted = split(name)[0]
    return [f for f in bundled_faces() if words(f.family) in (wanted, words(name))]


def resolve(brand, root):
    """The project's own files first, then what comes with Kernfinch."""
    faces = project_faces(root)
    body = faces if body_faces(brand.preferred_body, faces)[0] else shipped(brand.preferred_body)
    display = faces
    if not family(brand.preferred_display, faces)[0]:
        kept = words(brand.preferred_display) in map(words, STYLED)
        display = [] if kept else shipped(brand.preferred_display)
    own = choose(brand, body)
    heads = display_face(brand.preferred_display, display, own.body.get("r"))
    if heads and own.body and brand.style.display() == "body":
        if heads.family == own.body["r"].family:
            heads = None  # The style already sets headings in the body family.
    lacking = own.lacking if own.body else body_faces(brand.preferred_body, faces)[1]
    return ImprintFonts(brand, own.body, heads, lacking)


def explain(role, preferred, used, own):
    """Why the pages have another typeface than the imprint asks for."""
    text = f"{ROLES[role]} in {used}. This imprint asks for {preferred}"
    style = own.brand.style
    if role == "body" and own.lacking:
        return f"{text}. The project's fonts folder has no {' or '.join(own.lacking)} file for it."
    if role == "body" and (own.body or preferred == "Spectral"):
        return f"{text}. The style has body_font {style.body_font}, which sets other type."
    key = next((k for k, name in BUNDLED.items() if words(name) == words(preferred)), None)
    if role == "display" and (key or own.display):
        hint = f"display_font {key}" if key else "the imprint's own display_font"
        return f"{text}. Use {hint} in the style to get it."
    return f"{text}, which is not in the project's fonts folder."


def receipt(e):
    """What the pages of a book are set in, beside what their imprint asks for."""
    return compare(e.s.imprint_fonts, e.t.files["r"], e.t.files.get("display"))


def compare(own, body, display=None):
    """The files for the text and for headings, beside the typefaces an imprint asks for."""
    rows = {}
    for role, path in (("body", Path(body)), ("display", Path(display or body))):
        used = face_files(path)
        preferred = getattr(own.brand, f"preferred_{role}")
        matched = bool(family(preferred, used)[0])
        name = used[0].family if used else path.stem
        rows[role] = dict(preferred=preferred, used=name, file=path.name, matched=matched)
        if not matched:
            rows[role]["note"] = explain(role, preferred, name, own)
    return rows


def notes(report):
    """The sentences about typefaces in a report, for a summary."""
    rows = (report.get("brand") or {}).get("fonts") or {}
    return [row["note"] for row in rows.values() if "note" in row]


def inventory(brand, root=None):
    """The files a project has for an imprint, and whether this computer has the typefaces."""
    own, here = resolve(brand, root), choose(brand, installed_files())
    rows = dict(
        body=(own.body.values(), own.lacking, here.body.values(), here.lacking),
        display=(
            [own.display] if own.display else [],
            [],
            [here.display] if here.display else [],
            [],
        ),
    )
    return {
        role: dict(
            preferred=getattr(brand, f"preferred_{role}"),
            bundled=built_in(role, getattr(brand, f"preferred_{role}")),
            files=sorted({face.path.name for face in found}),
            lacking=lacking,
            installed=bool(installed),
            installed_lacking=short,
        )
        for role, (found, lacking, installed, short) in rows.items()
    }


def copies(face):
    """Whether a font on this computer may go into a project. The makers of some forbid
    embedding, and Adobe Fonts are lent to one computer: their files may not be copied."""
    return face.embeds and "CoreSync" not in face.path.parts


def families(root=None):
    """The names of the typefaces in a project and on this computer."""
    faces = (*project_faces(root), *bundled_faces(), *installed_files())
    return {face.family for face in faces}


def retype(props, fonts):
    """A direction's settings with the typefaces of a brief. The bundled ones are chosen in the
    style. Others are looked up in the project's fonts folder when the pages are made."""
    style = dict(props["style"])
    if body := fonts.get("body"):
        props["preferred_body"] = body
        style["body_font"] = "spectral" if words(body) == ["spectral"] else "project"
    if display := fonts.get("display"):
        props["preferred_display"] = display
        key = next((k for k, name in BUNDLED.items() if words(name) == words(display)), None)
        if key or words(display) == words(props["preferred_body"]):
            style["display_font"] = key or "body"
    props["style"] = style
    return props


def built_in(role, name):
    """Whether a typeface comes with Kernfinch for this part."""
    names = ["Spectral"] if role == "body" else STYLED
    faces = shipped(name)
    whole = body_faces(name, faces)[0] if role == "body" else faces
    return words(name) in [words(n) for n in names] or bool(whole)


def supply(fonts, root=None):
    """What to do for each typeface of a brief that a project does not have yet."""
    ready, here, notes = project_faces(root), installed_files(), []
    for role, name in fonts.items():
        if built_in(role, name):
            continue
        if role == "body":
            found, lacking = body_faces(name, ready)
            local = list(body_faces(name, here)[0].values())
        else:
            found, lacking, local = family(name, ready)[0], [], family(name, here)[0]
        if found:
            continue
        if local and not all(map(copies, local)):
            text = "is on this computer, but its files may not be copied. Buy it for the project"
        elif local:
            face = local[0]
            known = "" if words(face.family) == words(name) else f" as {face.family}"
            text = f"is on this computer{known}. brand-fonts --copy puts it in the project"
        elif lacking:
            text = f"needs its {' and '.join(lacking)} files in the project's fonts folder"
        else:
            text = "is not on this computer. Put its files in the project's fonts folder"
        notes.append(f"{name} {text}. Until then the pages have a bundled typeface.")
    return notes


def fetch(brand, root):
    """Copy an imprint's typefaces from this computer into a project's fonts folder. A face in
    a collection becomes a file of its own. Nothing in the folder is replaced."""
    from io import BytesIO

    from fontTools.ttLib import TTFont

    folder = Path(root).resolve() / "fonts"
    require(Path(root).is_dir(), "asset", "Choose the folder of a project", folder=str(root))
    own, here = resolve(brand, root), choose(brand, installed_files())
    wanted = {}
    if not own.body and not built_in("body", brand.preferred_body):
        wanted.update({face: "body" for face in here.body.values()})
    if not own.display and here.display and not built_in("display", brand.preferred_display):
        wanted.setdefault(here.display, "display")
    new = {}
    for face in wanted:
        require(
            copies(face),
            "font_licence",
            "The terms of this font do not let a project have its file. Choose another font",
            font=f"{face.family} {face.style}",
        )
        data = face.path.read_bytes()
        kind = ".otf" if data[:4] == b"OTTO" else ".ttf"
        if data[:4] == b"ttcf":
            out = BytesIO()
            with TTFont(face.path, fontNumber=face.index) as font:
                kind = ".otf" if "CFF " in font else ".ttf"
                font.save(out)
            data = out.getvalue()
        name = "-".join(re.sub(r"\W", "", part) for part in (face.family, face.style)) + kind
        path = folder / name
        require(
            not path.exists() or digest(path.read_bytes()) == digest(data),
            "exists",
            "The fonts folder has another file with this name",
            file=name,
        )
        new[path] = data
    if new:
        folder.mkdir(exist_ok=True)
    for path, data in new.items():
        path.write_bytes(data)
    return dict(copied=sorted(path.name for path in new), fonts=inventory(brand, root))
