"""One font registry for both engines.

Faces are TrueType files: the ones bundled with Kernfinch, or a project's own files in its
fonts/ folder. Each file is checked once, registered with the PDF writer under a name
derived from its content, and shared by the core compositor and the edition.
"""

import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

import uharfbuzz as hb
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont

from .model import LayoutError, digest, require

BUNDLED = Path(__file__).resolve().parent / "fonts"
FILE = re.compile(r"[\w .-]{1,80}\.(?:ttf|TTF|otf|OTF)")


def bundled(name):
    """Path of a font file that ships with Kernfinch."""
    return str(BUNDLED / name)


def licence(family):
    """The licence text that ships with a bundled typeface, or None for any other."""
    name = re.sub(r"[^a-z0-9]", "", (family or "").lower()) + "-OFL.txt"
    return name if (BUNDLED / name).is_file() else None


@lru_cache(maxsize=1)
def bundled_faces():
    """The faces that ship with Kernfinch."""
    files = sorted(path for path in BUNDLED.iterdir() if FILE.fullmatch(path.name))
    return tuple(face for path in files for face in face_files(path))


def locate(name, root=None):
    """A face file named in a document: the project's fonts/ folder first, then the bundle."""
    require(FILE.fullmatch(name), "font", "Name a .ttf or .otf file in the fonts folder", file=name)
    if root is not None:
        folder = (Path(root) / "fonts").resolve()
        path = (folder / name).resolve()
        if path.is_relative_to(folder) and path.is_file() and not (folder / name).is_symlink():
            return path
    path = BUNDLED / name
    require(
        path.is_file(),
        "font_missing",
        "No such font file in the project's fonts folder or the bundled fonts. "
        "See layout_fonts for the faces you can use",
        file=name,
    )
    return path


def available(root=None):
    """Every face file a document can name, with its family and style."""
    found = {}
    folders = [("bundled", BUNDLED)]
    if root is not None and (Path(root) / "fonts").is_dir():
        folders.append(("project", (Path(root) / "fonts").resolve()))
    for origin, folder in folders:
        for path in sorted(folder.iterdir()):
            if not FILE.fullmatch(path.name) or path.is_symlink():
                continue
            try:
                _, _, sha = file_face(str(path))
            except LayoutError:
                continue
            face = hb.Face(path.read_bytes())
            names = {n.name_id: face.get_name(n.name_id) for n in face.list_names()}
            found[path.name] = {
                "origin": origin,
                "family": names.get(16) or names.get(1),
                "style": names.get(17) or names.get(2),
                "sha256": sha,
            }
    return found


def truetype(data):
    """Face data with TrueType outlines. A CFF (PostScript-flavoured) OpenType face is
    converted: its cubic curves become quadratic ones within one font unit, keeping the
    glyph order, metrics, kerning and features."""
    if data[:4] != b"OTTO":
        return data
    from io import BytesIO

    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont as FontFile
    from fontTools.ttLib import newTable

    try:
        font = FontFile(BytesIO(data))
        require("CFF " in font, "font", "Only CFF OpenType fonts can be converted")
        order = font.getGlyphOrder()
        source = font.getGlyphSet()
        glyf = newTable("glyf")
        glyf.glyphOrder = order
        glyf.glyphs = {}
        for name in order:
            pen = TTGlyphPen(None)
            source[name].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
            glyf.glyphs[name] = pen.glyph()
        font["loca"] = newTable("loca")
        font["glyf"] = glyf
        for table in ("CFF ", "VORG"):
            if table in font:
                del font[table]
        glyf.compile(font)
        hmtx = font["hmtx"]
        for name, glyph in glyf.glyphs.items():
            if hasattr(glyph, "xMin"):
                hmtx[name] = (hmtx[name][0], glyph.xMin)
        maxp = font["maxp"] = newTable("maxp")
        maxp.tableVersion = 0x00010000
        maxp.maxZones = 1
        for key in (
            "maxTwilightPoints",
            "maxStorage",
            "maxFunctionDefs",
            "maxInstructionDefs",
            "maxStackElements",
            "maxSizeOfInstructions",
            "maxComponentElements",
        ):
            setattr(maxp, key, 0)
        post = font["post"]
        post.formatType, post.extraNames, post.mapping = 2.0, [], {}
        post.glyphOrder = order
        font["head"].glyphDataFormat = 0
        font.sfntVersion = "\000\001\000\000"
        out = BytesIO()
        font.save(out)
        return out.getvalue()
    except LayoutError:
        raise
    except Exception as exc:  # noqa: BLE001 - a broken font file is a font error
        raise LayoutError(
            "font", "This OpenType font could not be converted", reason=str(exc)[:200]
        ) from exc


@lru_cache(64)
def _file_face(path, stamp):
    data = truetype(Path(path).read_bytes())
    sha = digest(data)
    name = "Kernfinch-" + sha[:16]
    if name not in pdfmetrics.getRegisteredFontNames():
        try:
            pdf = TTFont(name, BytesIO(data), shapable=True)
        except TTFError as exc:
            raise LayoutError(
                "font",
                "Use a .ttf or .otf font file",
                font=Path(path).name,
                reason=str(exc)[:200],
            ) from exc
        pdfmetrics.registerFont(pdf)
    return hb.Font(hb.Face(data)), name, sha


def file_face(path):
    """(HarfBuzz font, PDF font name, SHA-256) for a face file, registered once."""
    stat = Path(path).stat()
    return _file_face(str(path), (stat.st_size, stat.st_mtime_ns))


def register_face(path, data, features):
    """Map one-to-one GSUB alternates in a private subset while keeping source Unicode."""
    converted = data[:4] == b"OTTO"
    if converted:
        data = truetype(data)
    font = hb.Font(hb.Face(data))
    available = set()
    for table in ("GSUB", "GPOS"):
        for i, script in enumerate(font.face.get_table_script_tags(table)):
            if script in ("DFLT", "latn"):
                available.update(font.face.get_language_feature_tags(table, i, 0xFFFF))
    active = {k: True for k, v in features.items() if k != "kern" and v and k in available}
    name = "Edition" + digest(data)[:16] + (digest(active)[:10] if active else "")
    if name not in pdfmetrics.getRegisteredFontNames():
        try:
            pdf = TTFont(name, BytesIO(data) if converted else str(path), shapable=True)
        except TTFError as exc:
            raise LayoutError(
                "font",
                "Use a .ttf or .otf font file",
                font=Path(path).name,
                reason=str(exc)[:200],
            ) from exc
        if active:
            # ReportLab normally aliases registrations by internal face name.
            pdf.face.name += b"-" + name.encode()
            for code in list(pdf.face.charToGlyph):
                if code < 32 or code > 65535 or not chr(code).isprintable():
                    continue
                b = hb.Buffer()
                b.add_str(chr(code))
                b.guess_segment_properties()
                hb.shape(
                    font, b, {"liga": False, "clig": False, "calt": False, "rvrn": False, **active}
                )
                if (
                    len(b.glyph_infos) == 1
                    and (gid := b.glyph_infos[0].codepoint)
                    and gid != font.get_nominal_glyph(code)
                ):
                    pdf.face.charToGlyph[code] = gid
                    pdf.face.charWidths[code] = (
                        font.get_glyph_h_advance(gid) * 1000 / font.face.upem
                    )
        pdfmetrics.registerFont(pdf)
    return font, name, active, sorted(k for k, v in features.items() if v and k not in available)


def font_folders():
    """Folders where this computer keeps installed fonts, for the platform it runs on."""
    import os
    import sys

    home = Path.home()
    if sys.platform == "darwin":
        return [
            home / "Library/Fonts",
            Path("/Library/Fonts"),
            Path("/System/Library/Fonts"),
            # Fonts activated from Adobe Fonts, which InDesign also sees.
            home / "Library/Application Support/Adobe/CoreSync/plugins/livetype/.r",
        ]
    if sys.platform == "win32":
        windir = Path(os.environ.get("WINDIR", "C:/Windows"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        return [
            windir / "Fonts",
            local / "Microsoft/Windows/Fonts",
            Path(os.environ.get("APPDATA", home)) / "Adobe/CoreSync/plugins/livetype/r",
        ]
    return [home / ".fonts", home / ".local/share/fonts", Path("/usr/share/fonts")]


class FaceFile(NamedTuple):
    """One face, as the tables of its font file describe it."""

    family: str
    style: str
    weight: int
    width: int  # 5 is the normal width.
    italic: bool
    path: Path
    index: int = 0  # Its place in a font collection.
    embeds: bool = True  # Whether the maker lets a document carry it.


def face_files(path):
    """The faces in a font file, or in a font collection."""
    from fontTools.ttLib import TTCollection, TTFont

    def read(font, index):
        table = font["name"]
        family = table.getDebugName(16) or table.getDebugName(1)
        style = table.getDebugName(17) or table.getDebugName(2) or "Regular"
        if not family:
            return []
        os2 = font["OS/2"] if "OS/2" in font else None
        slanted = bool(re.search("italic|oblique", style, re.I))
        return [
            FaceFile(
                family,
                style,
                os2.usWeightClass if os2 else 400,
                os2.usWidthClass if os2 else 5,
                slanted or bool(os2 and os2.fsSelection & 1),
                path,
                index,
                not os2 or os2.fsType & 0xF != 2,
            )
        ]

    try:
        if path.suffix.lower() in (".ttc", ".otc"):
            with TTCollection(path, lazy=True) as fonts:
                return [face for n, f in enumerate(fonts) for face in read(f, n)]
        with TTFont(path, lazy=True, fontNumber=0) as font:
            return read(font, 0)
    except Exception:  # noqa: BLE001 - an unreadable file is simply not a usable face
        return []


def face_names(path):
    """(family, style) pairs named inside a font file, or a font collection."""
    return [(face.family, face.style) for face in face_files(path)]


@lru_cache(maxsize=4)
def installed_files(folders=None):
    """Every face installed in the font folders."""
    found = []
    for folder in folders or font_folders():
        folder = Path(folder)
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*")):
            if path.suffix.lower() in (".ttf", ".otf", ".ttc", ".otc", "") and path.is_file():
                if path.suffix == "" and path.stat().st_size < 1024:
                    continue
                found += face_files(path)
    return tuple(found)


@lru_cache(maxsize=4)
def installed_faces(folders=None):
    """Every (family, style) installed in the font folders, lower-cased for matching."""
    return frozenset((f.family.lower(), f.style.lower()) for f in installed_files(folders))
