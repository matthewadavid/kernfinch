"""Write a core document as an IDML package that InDesign can open, with a manifest of
what IDML could not carry.

Each page becomes a single-page spread and each parent a master spread. Page items keep
their boxes in page coordinates: every item shares its page's transform, so the numbers in
the file are the document's own points. Stories become story parts with paragraph and
character style ranges, threaded through their frames in order. Styles, colours and fonts
become IDML styles, swatches and font families.

The package is checked here for structure: every part parses, every reference resolves,
threads are consistent and the story text reads back unchanged. Opening it in InDesign is a
separate check this module cannot make.
"""

import io
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

from .assets import load_asset, placement
from .compose import compose, fraction
from .grid import rule_weight
from .model import Frame, Graphic, Label, LayoutError, Picture, Table, digest, require

PKG = 'xmlns:idPkg="http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging"'
DOM = 'DOMVersion="8.0"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
NO_PARA = "ParagraphStyle/$ID/[No paragraph style]"
NO_CHAR = "CharacterStyle/$ID/[No character style]"
# Only story frames make room for a wrap. InDesign pushes the text of every frame a wrap
# reaches, so the frame of a label or a table has to say that it ignores them.
IGNORE_WRAP = '<TextFramePreference IgnoreWrap="true"/>'
FACES = {
    "display": ("DM Serif Display", "Regular"),
    "displayItalic": ("DM Serif Display", "Italic"),
    "roman": ("Spectral", "Regular"),
    "italic": ("Spectral", "Italic"),
    "semibold": ("Spectral", "SemiBold"),
    "mono": ("IBM Plex Mono", "Medium"),
}
ALIGN = {
    "left": "LeftAlign",
    "center": "CenterAlign",
    "right": "RightAlign",
    "justify": "LeftJustified",
}


def a(value):
    return quoteattr(str(value))


def num(value):
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


class Writer:
    def __init__(self, doc, root, plan):
        self.doc, self.root, self.plan = doc, root, plan
        self.loss = Counter()
        self.ids = Counter()
        self.parts = {}
        self.needed = {}

    def uid(self, prefix):
        self.ids[prefix] += 1
        return f"{prefix}{self.ids[prefix]}"

    # Fonts and styles ---------------------------------------------------------------------

    def face(self, font):
        """(family, style) of a document font name."""
        if font in FACES:
            return FACES[font]
        import uharfbuzz as hb

        from .fonts import locate

        path = locate(self.doc.fonts[font].file, self.root)
        face = hb.Face(Path(path).read_bytes())
        names = {n.name_id: face.get_name(n.name_id) for n in face.list_names()}
        return (names.get(16) or names.get(1) or font, names.get(17) or names.get(2) or "Regular")

    def face_file(self, font):
        """Path of the file a document font comes from."""
        from .fonts import bundled, locate
        from .typography import FACES as FILES

        if font in FILES:
            return bundled(FILES[font] + ".ttf")
        return str(locate(self.doc.fonts[font].file, self.root))

    def color(self, key):
        return f"Color/{key}" if key else "Swatch/None"

    def graphic(self):
        swatches = [
            '<Color Self="Color/Black" Model="Process" Space="CMYK" ColorValue="0 0 0 100" '
            'Name="Black" ColorEditable="false" ColorRemovable="false" Visible="true"/>',
            '<Color Self="Color/Paper" Model="Process" Space="CMYK" ColorValue="0 0 0 0" '
            'Name="Paper" ColorEditable="true" ColorRemovable="false" Visible="true"/>',
            '<Color Self="Color/Registration" Model="Registration" Space="CMYK" '
            'ColorValue="100 100 100 100" Name="Registration" ColorEditable="false" '
            'ColorRemovable="false" Visible="true"/>',
        ]
        for key, value in self.doc.colors.items():
            if profile := getattr(self, "profile", None):
                ink = profile.ink(value, key == "ink" and value.lower() in ("#231f1b", "#1f1d1a"))
                space, values = "CMYK", " ".join(num(v * 100) for v in ink.cmyk())
            else:
                space, values = "RGB", " ".join(str(int(value[i : i + 2], 16)) for i in (1, 3, 5))
            swatches.append(
                f'<Color Self={a("Color/" + key)} Model="Process" Space="{space}" '
                f'ColorValue="{values}" Name={a(key)} ColorEditable="true" '
                'ColorRemovable="true" Visible="true"/>'
            )
        swatches.append(
            '<Swatch Self="Swatch/None" Name="None" ColorEditable="false" '
            'ColorRemovable="false" Visible="true"/>'
        )
        if not hasattr(self, "profile"):
            self.loss["colours exported as RGB process swatches"] += len(self.doc.colors)
        return f"{HEAD}<idPkg:Graphic {PKG} {DOM}>{''.join(swatches)}</idPkg:Graphic>"

    def fonts(self):
        families = {}
        used = {s.font for s in self.doc.styles.values()} | {
            c.font for c in self.doc.char_styles.values() if c.font
        }
        if any(p.emphasis for s in self.doc.stories.values() for p in s.paragraphs):
            used |= {"italic"} | {f.italic for f in self.doc.fonts.values() if f.italic}
        for font in sorted(used):
            family, style = self.face(font)
            families.setdefault(family, set()).add(style)
            self.needed[(family, style)] = self.face_file(font)
        out = []
        for n, (family, styles) in enumerate(sorted(families.items()), 1):
            fonts = "".join(
                f"<Font Self={a(f'di{n}Font{family} {style}')} FontFamily={a(family)} "
                f'Name={a(f"{family} {style}")} FontStyleName={a(style)} Status="Installed"/>'
                for style in sorted(styles)
            )
            out.append(f'<FontFamily Self="di{n}" Name={a(family)}>{fonts}</FontFamily>')
        return f"{HEAD}<idPkg:Fonts {PKG} {DOM}>{''.join(out)}</idPkg:Fonts>"

    def styles(self):
        paragraph = [
            f'<ParagraphStyle Self="{NO_PARA}" Name="$ID/[No paragraph style]"/>',
        ]
        for key, s in self.doc.styles.items():
            family, style = self.face(s.font)
            if s.composer == "paragraph":
                composer = "$ID/HL Composer"
            else:
                composer = "$ID/HL Single"
            paragraph.append(
                f"<ParagraphStyle Self={a('ParagraphStyle/' + key)} Name={a(key)} "
                f"PointSize={a(num(s.size))} FontStyle={a(style)} "
                f"FillColor={a(self.color(s.color))} Justification={a(ALIGN[s.align])} "
                f"Tracking={a(num(s.tracking / s.size * 1000))} "
                f"SpaceBefore={a(num(s.before))} SpaceAfter={a(num(s.after))} "
                f"FirstLineIndent={a(num(s.indent))} LeftIndent={a(num(s.left))} "
                f"RightIndent={a(num(s.right))} Hyphenation={a(str(s.hyphenate).lower())} "
                f"Composer={a(composer)}>"
                "<Properties>"
                f'<BasedOn type="object">{NO_PARA}</BasedOn>'
                f'<AppliedFont type="string">{escape(family)}</AppliedFont>'
                f'<Leading type="unit">{num(s.leading)}</Leading>'
                "</Properties></ParagraphStyle>"
            )
        character = [f'<CharacterStyle Self="{NO_CHAR}" Name="$ID/[No character style]"/>']
        for key, c in self.doc.char_styles.items():
            attrs, props = [], ""
            if c.font:
                family, style = self.face(c.font)
                attrs.append(f"FontStyle={a(style)}")
                props = (
                    f'<Properties><AppliedFont type="string">{escape(family)}</AppliedFont>'
                    "</Properties>"
                )
            if c.color:
                attrs.append(f"FillColor={a(self.color(c.color))}")
            character.append(
                f"<CharacterStyle Self={a('CharacterStyle/' + key)} Name={a(key)} "
                f"{' '.join(attrs)}>{props}</CharacterStyle>"
            )
        return (
            f"{HEAD}<idPkg:Styles {PKG} {DOM}>"
            f'<RootCharacterStyleGroup Self="rcsg">{"".join(character)}</RootCharacterStyleGroup>'
            f'<RootParagraphStyleGroup Self="rpsg">{"".join(paragraph)}</RootParagraphStyleGroup>'
            '<RootCellStyleGroup Self="rcesg"><CellStyle Self="CellStyle/$ID/[None]" '
            'Name="$ID/[None]"/></RootCellStyleGroup>'
            '<RootTableStyleGroup Self="rtsg"><TableStyle Self="TableStyle/$ID/[Basic Table]" '
            'Name="$ID/[Basic Table]"/></RootTableStyleGroup>'
            '<RootObjectStyleGroup Self="rosg"><ObjectStyle Self="ObjectStyle/$ID/[None]" '
            'Name="$ID/[None]"/></RootObjectStyleGroup>'
            "</idPkg:Styles>"
        )

    # Text ---------------------------------------------------------------------------------

    def runs(self, paragraph):
        """Character style ranges for one paragraph's text."""
        style = self.doc.styles[paragraph.style]
        out, at = [], 0
        for mark in paragraph.marks():
            start, end = mark[:2]
            if start > at:
                out.append(self.range(paragraph.text[at:start]))
            if len(mark) == 2:
                italic = "italic" if style.font == "roman" else self.doc.fonts[style.font].italic
                family, face = self.face(italic)
                out.append(self.range(paragraph.text[start:end], face=face, family=family))
            else:
                out.append(self.range(paragraph.text[start:end], char=mark[2]))
            at = end
        if at < len(paragraph.text):
            out.append(self.range(paragraph.text[at:]))
        return out

    def range(self, text, char=None, face=None, family=None):
        applied = f"CharacterStyle/{char}" if char else NO_CHAR
        local = f" FontStyle={a(face)}" if face else ""
        props = (
            f'<Properties><AppliedFont type="string">{escape(family)}</AppliedFont></Properties>'
            if family
            else ""
        )
        return (
            f"<CharacterStyleRange AppliedCharacterStyle={a(applied)}{local}>{props}"
            f"<Content>{escape(text)}</Content></CharacterStyleRange>"
        )

    def story(self, sid, paragraphs, extra=""):
        body = []
        for n, p in enumerate(paragraphs):
            runs = "".join(self.runs(p))
            if n < len(paragraphs) - 1:
                runs += f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}"><Br/></CharacterStyleRange>'
            body.append(
                f"<ParagraphStyleRange AppliedParagraphStyle={a('ParagraphStyle/' + p.style)}>"
                f"{runs}</ParagraphStyleRange>"
            )
        self.parts[f"Stories/Story_{sid}.xml"] = (
            f'{HEAD}<idPkg:Story {PKG} {DOM}><Story Self={a(sid)} AppliedTOCStyle="n" '
            f'TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            f"{''.join(body)}{extra}</Story></idPkg:Story>"
        )
        return sid

    def label_story(self, item, master):
        text = item.text
        sid = self.uid("ul")
        pieces = re.split(r"(\{page\}|\{pages\})", text)
        runs = []
        for piece in pieces:
            if piece == "{page}":
                if master:
                    runs.append(
                        f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}">'
                        "<Content><?ACE 18?></Content></CharacterStyleRange>"
                    )
                    continue
                piece = str(self.page_number)
            if piece == "{pages}":
                self.loss["{pages} written as the page count, not a live variable"] += 1
                piece = str(len(self.doc.pages))
            if piece:
                runs.append(self.range(piece))
        self.parts[f"Stories/Story_{sid}.xml"] = (
            f'{HEAD}<idPkg:Story {PKG} {DOM}><Story Self={a(sid)} AppliedTOCStyle="n" '
            f'TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            f"<ParagraphStyleRange AppliedParagraphStyle={a('ParagraphStyle/' + item.style)}>"
            f"{''.join(runs)}</ParagraphStyleRange></Story></idPkg:Story>"
        )
        return sid

    def table_paragraph(self, key, align, end=0):
        """Attributes of a paragraph in a table, or of the one that holds it. Kernfinch sets
        a cell by its column's alignment and ignores the indents and spacing of its style;
        InDesign would apply them, and would move the whole table by the holder's indents."""
        s = self.doc.styles[key]
        attrs = [
            f"AppliedParagraphStyle={a('ParagraphStyle/' + key)}",
            f'Justification="{ALIGN[align]}"',
        ]
        for name, value, styled in (
            ("FirstLineIndent", 0, s.indent),
            ("LeftIndent", 0, s.left),
            ("RightIndent", end, s.right),
            ("SpaceBefore", 0, s.before),
            ("SpaceAfter", 0, s.after),
        ):
            if value != styled:
                attrs.append(f'{name}="{num(value)}"')
        return " ".join(attrs)

    def table_story(self, item):
        sid = self.uid("ut")
        info = self.plan.tables[item.id]
        alignment = info["alignment"]
        widths = info.get("widths") or [item.w / len(item.rows[0])] * len(item.rows[0])
        cols = len(item.rows[0])
        heights = info.get("row_heights") or []
        # InDesign shrinks a row to its text, down to a minimum height of at most 600 pt.
        rows = "".join(
            f'<Row Self="{sid}r{r}" Name="{r}"'
            + (
                f' SingleRowHeight="{num(heights[r])}" '
                f'MinimumHeight="{num(min(heights[r], 600))}" AutoGrow="true"'
                if r < len(heights)
                else ""
            )
            + "/>"
            for r in range(len(item.rows))
        )
        columns = "".join(
            f'<Column Self="{sid}c{c}" Name="{c}" SingleColumnWidth="{num(w)}"/>'
            for c, w in enumerate(widths)
        )
        # Values in a decimal column end short of its right edge by the width that their
        # fraction lacks, as compose sets them.
        body = self.doc.styles[item.style]
        fractions = {
            c: [fraction(row[c], body) for row in item.rows[1:]]
            for c, kind in enumerate(alignment)
            if kind == "decimal"
        }
        if fractions:
            self.loss[
                "table columns lined up on the decimal point with indents, not a decimal tab"
            ] += len(fractions)

        def edge(name, under):
            """The line under a row, or none. InDesign draws every edge not set to 0."""
            if under is None or not item.rule:
                return f'{name}StrokeWeight="0"'
            color = a(self.color(item.rule))
            return f'{name}StrokeWeight="{num(rule_weight(under))}" {name}StrokeColor={color}'

        cells = []
        for r, row in enumerate(item.rows):
            style = (item.header_style or item.style) if r == 0 else item.style
            # The first baseline where compose.add_line sets it, not at the font's ascent,
            # which could also make a closely set row grow.
            first = self.doc.styles[style].leading / 2 + self.doc.styles[style].size * 0.29
            # Two rows share an edge, so both name the same line.
            look = " ".join(
                [
                    edge("TopEdge", r - 1 if r else None),
                    edge("LeftEdge", None),
                    edge("BottomEdge", r),
                    edge("RightEdge", None),
                    *(
                        f'{side}Inset="{num(item.padding)}"'
                        for side in ("Top", "Left", "Bottom", "Right")
                    ),
                    f'FirstBaselineOffset="FixedHeight" MinimumFirstBaselineOffset="{num(first)}"',
                    *([f"FillColor={a(self.color(item.band))}"] if item.band and r % 2 else []),
                ]
            )
            for c, text in enumerate(row):
                content = self.range(text) if text else ""
                end = max(fractions[c]) - fractions[c][r - 1] if r and c in fractions else 0
                align = "left" if alignment[c] == "left" else "right"
                cells.append(
                    f'<Cell Self="{sid}i{c}_{r}" Name="{c}:{r}" RowSpan="1" ColumnSpan="1" '
                    f'AppliedCellStyle="CellStyle/$ID/[None]" {look}>'
                    f"<ParagraphStyleRange {self.table_paragraph(style, align, end)}>"
                    f"{content}</ParagraphStyleRange></Cell>"
                )
        table = (
            f'<Table Self="{sid}tb" HeaderRowCount="1" FooterRowCount="0" '
            f'BodyRowCount="{len(item.rows) - 1}" ColumnCount="{cols}" '
            'AppliedTableStyle="TableStyle/$ID/[Basic Table]" '
            f"{edge('TopBorder', None)} {edge('LeftBorder', None)} "
            f"{edge('BottomBorder', len(item.rows) - 1)} {edge('RightBorder', None)}>"
            f"{rows}{columns}{''.join(cells)}</Table>"
        )
        self.parts[f"Stories/Story_{sid}.xml"] = (
            f'{HEAD}<idPkg:Story {PKG} {DOM}><Story Self={a(sid)} AppliedTOCStyle="n" '
            f'TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            f"<ParagraphStyleRange {self.table_paragraph(item.style, 'left')}>"
            f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}">{table}'
            "</CharacterStyleRange></ParagraphStyleRange></Story></idPkg:Story>"
        )
        return sid

    # Page items ---------------------------------------------------------------------------

    def geometry(self, x, y, w, h, points=None, closed=True):
        if points is None:
            points = [(x, y), (x, y + h), (x + w, y + h), (x + w, y)]
        anchors = "".join(
            f'<PathPointType Anchor="{num(px)} {num(py)}" LeftDirection="{num(px)} {num(py)}" '
            f'RightDirection="{num(px)} {num(py)}"/>'
            for px, py in points
        )
        return (
            "<Properties><PathGeometry>"
            f'<GeometryPathType PathOpen="{str(not closed).lower()}"><PathPointArray>'
            f"{anchors}</PathPointArray></GeometryPathType></PathGeometry></Properties>"
        )

    def wrap(self, item):
        gap = getattr(item, "wrap", None)
        if gap is None:
            return ""
        return (
            '<TextWrapPreference TextWrapMode="BoundingBoxTextWrap" '
            f'TextWrapOffset="{num(gap)} {num(gap)} {num(gap)} {num(gap)}"/>'
        )

    def item(self, item, transform, master, threads):
        common = f'ItemLayer="layer1" ItemTransform="{transform}"'
        box = self.geometry(item.x, item.y, item.w, item.h)
        if isinstance(item, Frame):
            uid = threads["frames"][item.id]
            chain = threads["chains"][item.story]
            at = chain.index(uid)
            previous = chain[at - 1] if at else "n"
            following = chain[at + 1] if at + 1 < len(chain) else "n"
            return (
                f'<TextFrame Self="{uid}" ParentStory={a(threads["stories"][item.story])} '
                f'PreviousTextFrame="{previous}" NextTextFrame="{following}" '
                f'ContentType="TextType" {common}>{box}'
                f'<TextFramePreference TextColumnCount="{item.columns}" '
                f'TextColumnGutter="{num(item.gutter)}"/></TextFrame>'
            )
        if isinstance(item, Label):
            story = self.label_story(item, master)
            if item.turn:
                # An upright frame as wide as the box is high, turned about the box's corner.
                left, top = (float(v) for v in transform.split()[4:])
                turn = f"0 1 -1 0 {num(item.x + item.w + left)} {num(item.y + top)}"
                common = f'ItemLayer="layer1" ItemTransform="{turn}"'
                box = self.geometry(0, 0, item.h, item.w)
            return (
                f'<TextFrame Self="{self.uid("tl")}" ParentStory="{story}" '
                f'PreviousTextFrame="n" NextTextFrame="n" ContentType="TextType" {common}>'
                f"{box}{IGNORE_WRAP}</TextFrame>"
            )
        if isinstance(item, Table):
            # InDesign hides the last row if the line under it, or a rounded height, reaches
            # past the frame. Half a point is room for both.
            rows = sum(self.plan.tables[item.id]["row_heights"])
            box = self.geometry(item.x, item.y, item.w, max(item.h, rows + 0.5))
            story = self.table_story(item)
            return (
                f'<TextFrame Self="{self.uid("tt")}" ParentStory="{story}" '
                f'PreviousTextFrame="n" NextTextFrame="n" ContentType="TextType" {common}>'
                f"{box}{IGNORE_WRAP}</TextFrame>"
            )
        if isinstance(item, Graphic):
            paint = (
                f"FillColor={a(self.color(item.fill))} StrokeColor={a(self.color(item.stroke))} "
                f'StrokeWeight="{num(item.weight if item.stroke else 0)}"'
            )
            if item.kind == "rect":
                tag, geometry = "Rectangle", box
            elif item.kind == "ellipse":
                tag = "Oval"
                geometry = self.ellipse(item)
            else:
                tag = "Polygon" if item.closed else "GraphicLine"
                points = [(item.x + px * item.w, item.y + py * item.h) for px, py in item.points]
                geometry = self.geometry(0, 0, 0, 0, points, item.closed)
            return (
                f'<{tag} Self="{self.uid("g")}" ContentType="GraphicType" {paint} {common}>'
                f"{geometry}{self.wrap(item)}</{tag}>"
            )
        if isinstance(item, Picture):
            asset = load_asset(self.root, item.src, {})
            dx, dy, dw, dh, _ = placement(item, asset)
            pw, ph = asset.image.size
            image = (
                f'<Image Self="{self.uid("img")}" '
                # A picture's transform is relative to its frame, which is in page points.
                f'ItemTransform="{num(dw / pw)} 0 0 {num(dh / ph)} {num(dx)} {num(dy)}">'
                f'<Properties><GraphicBounds Left="0" Top="0" Right="{pw}" Bottom="{ph}"/>'
                "</Properties>"
                f"<Link Self={a(self.uid('lnk'))} "
                f"LinkResourceURI={a((Path(self.root) / item.src).resolve().as_uri())}/></Image>"
            )
            self.loss["images linked by absolute path; relink if the folder moves"] += 1
            return (
                f'<Rectangle Self="{self.uid("p")}" ContentType="GraphicType" '
                f'FillColor="Swatch/None" StrokeColor="Swatch/None" {common}>'
                f"{box}{self.wrap(item)}{image}</Rectangle>"
            )
        raise LayoutError("idml", "Unsupported item", item=item.id)

    def ellipse(self, item):
        # Four anchors with Bezier handles: the standard circle approximation.
        k = 0.5522847498
        cx, cy, rx, ry = item.x + item.w / 2, item.y + item.h / 2, item.w / 2, item.h / 2
        pts = [
            ((cx - rx, cy), (cx - rx, cy - k * ry), (cx - rx, cy + k * ry)),
            ((cx, cy + ry), (cx - k * rx, cy + ry), (cx + k * rx, cy + ry)),
            ((cx + rx, cy), (cx + rx, cy + k * ry), (cx + rx, cy - k * ry)),
            ((cx, cy - ry), (cx + k * rx, cy - ry), (cx - k * rx, cy - ry)),
        ]
        anchors = "".join(
            f'<PathPointType Anchor="{num(p[0][0])} {num(p[0][1])}" '
            f'LeftDirection="{num(p[1][0])} {num(p[1][1])}" '
            f'RightDirection="{num(p[2][0])} {num(p[2][1])}"/>'
            for p in pts
        )
        return (
            '<Properties><PathGeometry><GeometryPathType PathOpen="false"><PathPointArray>'
            f"{anchors}</PathPointArray></GeometryPathType></PathGeometry></Properties>"
        )

    # Package ------------------------------------------------------------------------------

    def build(self):
        doc = self.doc
        w, h = doc.width, doc.height
        transform = f"1 0 0 1 0 {num(-h / 2)}"
        threads = {"frames": {}, "chains": {}, "stories": {}}
        frames = []
        for page in doc.pages:
            frames += [i for i in page.items if isinstance(i, Frame)]
        for parent in doc.parents.values():
            require(
                not any(isinstance(i, Frame) for i in parent),
                "idml",
                "Frames on parents are not exported",
            )
        for sid in doc.stories:
            story_id = "u" + digest(sid)[:8]
            threads["stories"][sid] = story_id
            chain = sorted((f for f in frames if f.story == sid), key=lambda f: f.order)
            threads["chains"][sid] = []
            for f in chain:
                uid = self.uid("tf")
                threads["frames"][f.id] = uid
                threads["chains"][sid].append(uid)
            self.story(story_id, doc.stories[sid].paragraphs)
        masters, spreads = {}, []
        for key, items in doc.parents.items():
            self.page_number = 0
            body = "".join(self.item(i, transform, True, threads) for i in items)
            mid = "m" + digest(key)[:8]
            masters[key] = mid
            self.parts[f"MasterSpreads/MasterSpread_{mid}.xml"] = (
                f"{HEAD}<idPkg:MasterSpread {PKG} {DOM}>"
                f'<MasterSpread Self="{mid}" Name={a(key)} NamePrefix={a(key[:1].upper())} '
                f'BaseName={a(key)} PageCount="1" ItemTransform="1 0 0 1 0 0">'
                f'<Page Self="{mid}p" Name="A" GeometricBounds="0 0 {num(h)} {num(w)}" '
                f'ItemTransform="{transform}"/>{body}</MasterSpread></idPkg:MasterSpread>'
            )
        for n, page in enumerate(doc.pages, 1):
            self.page_number = n
            sid = f"sp{n}"
            body = "".join(self.item(i, transform, False, threads) for i in page.items)
            master = masters.get(page.parent, "n")
            self.parts[f"Spreads/Spread_{sid}.xml"] = (
                f"{HEAD}<idPkg:Spread {PKG} {DOM}>"
                f'<Spread Self="{sid}" PageCount="1" BindingLocation="0" '
                'ItemTransform="1 0 0 1 0 0" ShowMasterItems="true">'
                f'<Page Self="{sid}p" Name="{n}" AppliedMaster="{master}" '
                f'GeometricBounds="0 0 {num(h)} {num(w)}" ItemTransform="{transform}"/>'
                f"{body}</Spread></idPkg:Spread>"
            )
            spreads.append(sid)
        if doc.book:
            self.loss["book outline, links and blank pages left out"] += 1
        if doc.language != "en_US":
            self.loss["document language left out"] += 1
        return self.package(list(masters.values()), spreads, len(doc.pages), w, h, doc.bleed)

    def package(self, masters, spreads, pages, w, h, bleed, facing=False, language=""):
        """Write the resources and the design map, and zip every part."""
        stories = sorted(
            p.removeprefix("Stories/Story_").removesuffix(".xml")
            for p in self.parts
            if p.startswith("Stories/")
        )
        self.parts["Resources/Graphic.xml"] = self.graphic()
        self.parts["Resources/Fonts.xml"] = self.fonts()
        self.parts["Resources/Styles.xml"] = self.styles()
        bleed = num(bleed)
        # PagesPerDocument is the page count for a new document. InDesign
        # opens an IDML file as a new document with that many pages and then
        # adds the spreads, so any value above 1 leaves blank pages in front.
        self.parts["Resources/Preferences.xml"] = (
            f"{HEAD}<idPkg:Preferences {PKG} {DOM}>"
            f'<DocumentPreference PageHeight="{num(h)}" PageWidth="{num(w)}" '
            'PagesPerDocument="1" '
            f'FacingPages="{str(facing).lower()}" '
            f'DocumentBleedTopOffset="{bleed}" DocumentBleedBottomOffset="{bleed}" '
            f'DocumentBleedInsideOrLeftOffset="{bleed}" DocumentBleedOutsideOrRightOffset="{bleed}" '
            'PageBinding="LeftToRight"/>'
            '<ViewPreference HorizontalMeasurementUnits="Points" '
            'VerticalMeasurementUnits="Points"/>'
            "</idPkg:Preferences>"
        )
        self.parts["XML/BackingStory.xml"] = (
            f'{HEAD}<idPkg:BackingStory {PKG} {DOM}><XmlStory Self="ubs" '
            'AppliedTOCStyle="n" TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            f'<ParagraphStyleRange AppliedParagraphStyle="{NO_PARA}">'
            f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}"/></ParagraphStyleRange>'
            "</XmlStory></idPkg:BackingStory>"
        )
        design = (
            HEAD + '<?aid style="50" type="document" readerVersion="6.0" featureSet="257" '
            'product="8.0(370)" ?>\n'
            f'<Document {PKG} {DOM} Self="d" StoryList={a(" ".join(stories))} '
            'ActiveLayer="layer1">'
            '<idPkg:Graphic src="Resources/Graphic.xml"/>'
            '<idPkg:Fonts src="Resources/Fonts.xml"/>'
            '<idPkg:Styles src="Resources/Styles.xml"/>'
            '<idPkg:Preferences src="Resources/Preferences.xml"/>'
            + language
            + '<Layer Self="layer1" Name="Layer 1" Visible="true" Locked="false" Printable="true"/>'
            + "".join(
                f'<idPkg:MasterSpread src="MasterSpreads/MasterSpread_{m}.xml"/>' for m in masters
            )
            + "".join(f'<idPkg:Spread src="Spreads/Spread_{s}.xml"/>' for s in spreads)
            + f'<Section Self="sec1" Length="{pages}" Name="" '
            'PageNumberStyle="Arabic" ContinueNumbering="true" IncludeSectionPrefix="false" '
            f'PageStart="sp1p" SectionPrefix=""/>'
            '<idPkg:BackingStory src="XML/BackingStory.xml"/>'
            + "".join(f'<idPkg:Story src="Stories/Story_{s}.xml"/>' for s in stories)
            + (self.navigation.xml() if hasattr(self, "navigation") else "")
            + "</Document>"
        )
        self.parts["designmap.xml"] = design
        self.parts["META-INF/container.xml"] = (
            f'{HEAD}<container version="1.0" '
            'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="designmap.xml" media-type="text/xml"/>'
            "</rootfiles></container>"
        )
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr(
                zipfile.ZipInfo("mimetype"),
                "application/vnd.adobe.indesign-idml-package",
                compress_type=zipfile.ZIP_STORED,
            )
            for name in sorted(self.parts):
                # Named this way, a part carries a fixed date, not the time of the export.
                z.writestr(
                    zipfile.ZipInfo(name), self.parts[name], compress_type=zipfile.ZIP_DEFLATED
                )
        return stream.getvalue()


def fonts_needed(writer, installed=None):
    """The faces InDesign needs, each with its file and whether this computer has it.

    IDML names fonts but cannot carry them. A face InDesign cannot find is replaced, and
    the text reflows in the replacement, so each missing one is a warning to install it.
    """
    from .fonts import installed_faces

    have = installed_faces() if installed is None else installed
    fonts = [
        dict(
            family=family,
            style=style,
            file=file,
            installed=(family.lower(), style.lower()) in have,
        )
        for (family, style), file in sorted(writer.needed.items())
    ]
    warnings = [
        dict(
            code="font_not_installed",
            family=f["family"],
            style=f["style"],
            file=f["file"],
            message=f"{f['family']} {f['style']} is not installed on this computer. "
            "InDesign will substitute another font and the text will reflow: install "
            "this file on the computer that opens the IDML first",
        )
        for f in fonts
        if not f["installed"]
    ]
    return fonts, warnings


def export(doc, root=None, installed=None):
    """(IDML bytes, manifest). The manifest lists what IDML does not carry, the fonts
    InDesign needs and the checks made on the package. installed overrides the set of
    (family, style) pairs found on this computer, lower-cased."""
    plan = compose(doc, root)
    writer = Writer(doc, root, plan)
    data = writer.build()
    checks = verify(data, doc)
    fonts, warnings = fonts_needed(writer, installed)
    return data, {
        "pages": len(doc.pages),
        "stories": len(doc.stories),
        "sha256": digest(data),
        "left_out": [{"what": k, "count": v} for k, v in sorted(writer.loss.items())],
        "checks": checks,
        "not_checked": "Opening in InDesign and comparing line breaks; InDesign recomposes "
        "the text with its own composer, so lines can break differently",
        "fonts": fonts,
        "warnings": warnings,
        "issues": [i for i in plan.issues if i["severity"] == "error"],
    }


def verify(data, doc):
    """Structural checks: parts parse, references resolve, text reads back."""
    trees, result = check_package(data)
    # Story text reads back as the document's paragraphs, joined by paragraph breaks.
    for sid, story in doc.stories.items():
        text = story_text(trees[f"Stories/Story_u{digest(sid)[:8]}.xml"])
        require(
            text == "\n".join(p.text for p in story.paragraphs),
            "idml",
            "Story text does not read back",
            story=sid,
        )
    return {**result, "text_readback": "ok"}


def story_text(tree):
    text = []
    for el in tree.iter():
        if el.tag == "Content":
            text.append(el.text or "")
        elif el.tag == "Br":
            text.append("\n")
    return "".join(text)


def check_package(data):
    """The package's parts as parsed XML, once its structure holds together."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    require(names[0] == "mimetype", "idml", "mimetype must come first")
    require(z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED, "idml", "mimetype stored")
    trees = {}
    for name in names:
        if name.endswith(".xml"):
            try:
                trees[name] = ElementTree.fromstring(z.read(name))
            except ElementTree.ParseError as exc:
                raise LayoutError("idml", "A part is not valid XML", part=name) from exc
    design = trees["designmap.xml"]
    for ref in design:
        src = ref.get("src")
        require(src is None or src in trees, "idml", "Missing part", part=src)
    selves = Counter(
        el.get("Self") for tree in trees.values() for el in tree.iter() if el.get("Self")
    )
    duplicates = [k for k, v in selves.items() if v > 1]
    require(not duplicates, "idml", "Duplicate Self IDs", ids=duplicates[:5])
    story_ids = set(design.get("StoryList").split())
    frames = {}
    for name, tree in trees.items():
        if name.startswith(("Spreads/", "MasterSpreads/")):
            for frame in tree.iter("TextFrame"):
                require(
                    frame.get("ParentStory") in story_ids,
                    "idml",
                    "Frame names an unknown story",
                    frame=frame.get("Self"),
                )
                frames[frame.get("Self")] = frame
    for uid, frame in frames.items():
        for side, back in (
            ("NextTextFrame", "PreviousTextFrame"),
            ("PreviousTextFrame", "NextTextFrame"),
        ):
            other = frame.get(side)
            if other != "n":
                require(
                    other in frames and frames[other].get(back) == uid,
                    "idml",
                    "Broken text thread",
                    frame=uid,
                )
    styles = trees["Resources/Styles.xml"]
    defined = {el.get("Self") for el in styles.iter() if el.get("Self")}
    swatches = {el.get("Self") for el in trees["Resources/Graphic.xml"].iter() if el.get("Self")}
    for tree in trees.values():
        for el in tree.iter():
            for attr in ("AppliedParagraphStyle", "AppliedCharacterStyle"):
                if (
                    el.tag == "HyperlinkTextSource"
                    and attr == "AppliedCharacterStyle"
                    and el.get(attr) == "n"
                ):
                    continue
                if el.get(attr):
                    require(el.get(attr) in defined, "idml", "Unknown style", style=el.get(attr))
            for attr in ("FillColor", "StrokeColor"):
                if el.get(attr):
                    require(el.get(attr) in swatches, "idml", "Unknown swatch", swatch=el.get(attr))
    from .navigation import read_navigation

    links, bookmarks = read_navigation(trees)
    return trees, {
        "hyperlinks": len(links),
        "bookmarks": len(bookmarks),
        "parts": len(names),
        "xml_parse": "ok",
        "references": "ok",
        "threads": "ok",
    }
