"""Write a whole book as an IDML package that InDesign can open.

Running text becomes stories threaded from page to page, with named paragraph styles, so a
designer can edit it and InDesign sets it again. Everything else keeps the place Kernfinch
gave it: headings over a chapter, tables (as InDesign tables), stat blocks, boxes, contents,
running heads, pictures, rules and tints each get a frame of their own. Page numbers sit on
a parent page.

The page display list says where each line went; every line carries the paragraph it came
from (see type.Origin), so the text written here is the paragraph itself, without the line
breaks and hyphens Kernfinch chose. The lines are checked against it, letter by letter.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

from ..idml import (
    ALIGN,
    DOM,
    HEAD,
    NO_CHAR,
    NO_PARA,
    PKG,
    Writer,
    a,
    check_package,
    fonts_needed,
    num,
    story_text,
)
from ..model import digest, require
from ..navigation import Navigation, read_navigation
from ..pictures import open_picture, turned, upright_size
from .flow import BOXES
from .type import Glyph, Origin, Trim, tokens

# InDesign's own names, which differ from those in its menus. It gives no warning about a name
# it does not know, and hyphenates the text as US English.
LANGUAGES = {
    "en": "$ID/English: USA",
    "en_gb": "$ID/English: UK",
    "en_ca": "$ID/English: Canadian",
    "fr": "$ID/French",
    "fr_ca": "$ID/French: Canadian",
    "de": "$ID/de_DE_2006",
    "es": "$ID/Spanish: Castilian",
    "it": "$ID/Italian",
    "pt": "$ID/Portuguese",
    "pt_br": "$ID/Portuguese: Brazilian",
    "nl": "$ID/nl_NL_2005",
}
ROLES = {
    "art": "Caption",
    "dm": "GM note",
    "guide": "Note",
    "statblock": "Stat block",
    "read-aloud": "Read aloud",
    "sidebar": "Sidebar",
    "text": "Fixed text",
}
INITIAL_LINES = 3
# What marks a list item: a dot, or a dash on the second level.
BULLETS = {"Bullet 2": 0x2013}
# InDesign's marker for the number of the page it is on.
PAGE_NUMBER = (
    f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}">'
    "<Content><?ACE 18?></Content></CharacterStyleRange>"
)


def offset(size, lead):
    """Distance from the top of a line's box to its baseline."""
    return 0.5 * lead + 0.291 * size


def space_over(above, below, gap):
    """The space InDesign needs over a paragraph that starts gap points below another one.
    It sets a line its own leading below the line above, wherever that line sits in its box."""
    return (
        above.lead
        - offset(above.size, above.lead)
        + gap
        + offset(below.size, below.lead)
        - below.lead
    )


@dataclass
class Letters:
    """A paragraph's text as (face, character) pairs, with spaces, and the positions of
    the characters that are not spaces."""

    pairs: list
    solid: list

    @classmethod
    def of(cls, origin, both=True):
        pairs = []
        if origin.face == "diagram":  # Every sign and space of a diagram has its place.
            pairs = [("diagram", c) for c in origin.text]
        for word in [] if pairs else tokens(origin.text, origin.face, both):
            if pairs:
                # A space between two words in one face belongs to that face.
                same = pairs[-1][0] == word[0][0]
                pairs.append((pairs[-1][0] if same else origin.face, " "))
            for face, text in word:
                # A space inside a word is a no-break join.
                pairs += [(face, "\u00a0" if c == " " else c) for c in text]
        return cls(pairs, [i for i, (_, c) in enumerate(pairs) if c not in " \u00a0"])

    def advance(self, at, word):
        """The position after word, which a line shows at position at, or None. A hyphen
        the typesetter added at a line end is not in the paragraph."""
        word = word.replace(" ", "").replace("\u00a0", "")

        def match(text):
            now = at
            while text:
                if now == len(self.solid):
                    return None
                letter = self.pairs[self.solid[now]][1]
                # A letter can be more than one capital: ß is drawn as SS.
                drawn = next((x for x in (letter, letter.upper()) if text.startswith(x)), None)
                if drawn is None:
                    return None
                text = text[len(drawn) :]
                now += 1
            return now

        after = match(word)
        if after is None and word.endswith("-"):
            after = match(word[:-1])
        return after

    def between(self, start, end):
        if start >= end:
            return []
        return self.pairs[self.solid[start] : self.solid[end - 1] + 1]


@dataclass
class Piece:
    """Some lines of one paragraph, on one page: the ops and the letters they show."""

    origin: Origin
    ops: list
    letters: list  # (face, character) pairs.
    starts: bool = True  # Whether the paragraph's first line is here.
    index: int = 0
    links: list = field(default_factory=list)

    @property
    def top(self):
        _, _, y, size, *_ = self.ops[0]
        return y - offset(self.origin.size, self.origin.lead)

    @property
    def bottom(self):
        o = self.origin
        return self.ops[-1][2] - offset(o.size, o.lead) + o.lead

    @property
    def rows(self):
        return len({round(op[2], 2) for op in self.ops})

    @property
    def box(self):
        """Left edge and width of the column the paragraph was set in."""
        o = self.origin
        first = self.ops[0]
        line = [op for op in self.ops if abs(op[2] - first[2]) < 0.01]
        x, end = line[0][1], line[-1][1] + line[-1][-1]
        if o.align == "center":
            return (x + end - o.width) / 2, o.width
        if o.align == "right":
            return end - o.width, o.width
        return x - (o.indent if self.starts else 0), o.width


def proof_lines(piece, *, discretionary=False):
    """Locate safe word spaces at actual line ends, preserving style and link offsets."""
    if len(piece.ops) < 2 or piece.origin.initial:
        return set()
    pairs = piece.letters
    text = Letters(pairs, [i for i, (_, c) in enumerate(pairs) if c not in " \u00a0"])
    at = 0
    breaks = set()
    for i, op in enumerate(piece.ops):
        for _, _, word in op[6]:
            at = text.advance(at, word)
            if at is None:
                return set()
        if (
            i + 1 == len(piece.ops)
            or at >= len(text.solid)
            or abs(op[2] - piece.ops[i + 1][2]) < 0.01
        ):
            continue
        pos = text.solid[at] - 1
        if discretionary:
            if (
                pos >= 0
                and pairs[pos][1].isalpha()
                and pairs[pos + 1][1].isalpha()
                and op[6]
                and op[6][-1][-1].endswith("-")
                and not any(lo <= pos < hi for lo, hi, *_ in piece.links)
            ):
                breaks.add(pos)
            continue
        if (
            pos >= 0
            and pairs[pos][1] == " "
            and not any(lo <= pos < hi for lo, hi, *_ in piece.links)
        ):
            breaks.add(pos)
    return breaks if at == len(text.solid) else set()


@dataclass
class Frame:
    page: int
    x: float
    y: float
    w: float
    h: float
    first: float  # First baseline below the top.
    room: float = 0  # The height it can take, used for the last frame of a story.
    part: int = 0  # The part of a page with two columns it is in: see BookWriter.column.


@dataclass
class Story:
    pieces: list = field(default_factory=list)
    frames: list = field(default_factory=list)


def under(frame, above):
    """Whether a frame starts in a lower part of the page than another."""
    return frame.page == above.page and frame.part > above.part


class BookWriter(Writer):
    def __init__(self, e, raster=None, single_pages=False, preserve_pages=False):
        self.preserve_pages = preserve_pages
        self.structured_breaks = Counter()
        self.fit_stories = set()
        self.second_fit = set()
        self.raster = raster
        self.single_pages = single_pages
        self.treatments = Counter()
        self.profile = raster.profile if raster else None
        self.e = e
        self.navigation = Navigation(e)
        self.loss = Counter()
        self.ids = Counter()
        self.parts = {}
        self.needed = {}
        self.names = {}  # Font file -> (family, style).
        self.colors = {}
        self.chars = {}
        self.markers = {}  # Colour of a list's markers -> character style.
        self.stylesheet = {}
        self.written = []  # The text of every story, for the check at the end.
        self.literal = 0
        self.annotation_words = 0
        self.contour_lines = 0
        self.repeated = Counter()
        self.tables = {}
        self.threaded_tables = 0
        self.interrupted = False  # Whether a fixed item came last on the page before.

    # Fonts, colours and styles --------------------------------------------------------------

    def family(self, types, face):
        """(family, style) of one of the book's faces, noting that it is needed."""
        import uharfbuzz as hb

        path = types.files[face]
        if path not in self.names:
            font = hb.Face(Path(path).read_bytes())
            names = {n.name_id: font.get_name(n.name_id) for n in font.list_names()}
            self.names[path] = (
                names.get(16) or names.get(1) or Path(path).stem,
                names.get(17) or names.get(2) or "Regular",
            )
        self.needed[self.names[path]] = path
        return self.names[path]

    def swatch(self, value):
        value = value.lower()
        if value == "#ffffff":
            return "Color/Paper"
        if value not in self.colors:
            d = self.e.d
            name = next(
                (k for k in ("ink", "accent", "gilt", "rule", "pale") if getattr(d, k) == value),
                value.lstrip("#"),
            )
            self.colors[value] = name
        return f"Color/{self.colors[value]}"

    def graphic(self):
        self.doc = SimpleNamespace(colors={name: value for value, name in self.colors.items()})
        return super().graphic()

    def fonts(self):
        families = defaultdict(list)
        for family, style in sorted(self.needed):
            families[family].append(style)
        out = []
        for n, (family, styles) in enumerate(families.items(), 1):
            fonts = "".join(
                f"<Font Self={a(f'di{n}Font{family} {style}')} FontFamily={a(family)} "
                f"Name={a(f'{family} {style}')} FontStyleName={a(style)} "
                'Status="Installed"/>'
                for style in styles
            )
            out.append(f'<FontFamily Self="di{n}" Name={a(family)}>{fonts}</FontFamily>')
        return f"{HEAD}<idPkg:Fonts {PKG} {DOM}>{''.join(out)}</idPkg:Fonts>"

    def choose_styles(self, pieces):
        """One paragraph style for each kind of text, with the settings most of that kind
        share. A paragraph that differs overrides them."""
        groups = defaultdict(Counter)
        for types, o in pieces:
            groups[self.kind(types, o)][self.settings(o)] += 1
        roles = defaultdict(list)
        for kind, settings in groups.items():
            roles[kind[0]].append((-sum(settings.values()), kind, settings.most_common(1)[0][0]))
        taken = set()
        for role, kinds in sorted(roles.items()):
            for n, (_, kind, settings) in enumerate(sorted(kinds, key=lambda k: (k[0], k[1]))):
                _, (_, style), align, _, _ = kind
                name = role
                if n:
                    words = [style.lower()] if style != kinds[0][1][1][1] else []
                    name = " ".join([role, *words, *([align] if align != "left" else [])])
                k = 2
                while name in taken:
                    name = f"{role} {k}"
                    k += 1
                taken.add(name)
                self.stylesheet[kind] = (name, settings)

    def kind(self, types, o):
        role = o.flow or ROLES.get(o.role, o.role.replace("-", " ").capitalize())
        return role, self.family(types, o.face), o.align, self.swatch(o.color), o.initial

    @staticmethod
    def settings(o):
        values = (o.size, o.lead, o.track, o.left, o.indent, o.before, o.after)
        return tuple(round(float(v), 3) for v in values)

    def styles(self):
        d = self.e.d
        code = d.hyphen_language.lower()
        language = LANGUAGES.get(code) or LANGUAGES.get(code.split("_")[0])
        if not language:
            self.loss["document language left out"] += 1
        spoken = f" AppliedLanguage={a(language)}" if language else ""
        paragraph = [f'<ParagraphStyle Self="{NO_PARA}" Name="$ID/[No paragraph style]"/>']
        for kind, (name, settings) in sorted(self.stylesheet.items(), key=lambda kv: kv[1][0]):
            role, (family, face), align, color, initial = kind
            size, lead, track, left, indent, before, after = settings
            extra, props = {}, ""
            lists = role.split()[0] if role.split()[0] in ("Bullet", "Number") else None
            if lists:
                # The marker hangs in the space before the text.
                hang = min(left, 10 if lists == "Bullet" else 18)
                indent = -hang
            if lists == "Bullet":
                extra["BulletsAndNumberingListType"] = "BulletList"
                props = (
                    '<BulletChar BulletCharacterType="UnicodeOnly" '
                    f'BulletCharacterValue="{BULLETS.get(role, 0x2022)}"/>'
                    '<BulletsCharacterStyle type="object">'
                    f"{escape(self.marker(d.gilt))}</BulletsCharacterStyle>"
                )
            elif lists:
                # Labels end level with each other, 5 points before the text.
                props = self.tab_list([("right", left - 5, "")])
            if role.startswith(("Heading", "Chapter")):
                extra.update(KeepWithNext=2, KeepLinesTogether="true", KeepAllLinesTogether="true")
            elif align == "justify":
                extra.update(KeepLinesTogether="true", KeepFirstLines=2, KeepLastLines=2)
                extra.update(
                    MinimumWordSpacing=num(max(0, d.space_min * 100)),
                    DesiredWordSpacing=100,
                    MaximumWordSpacing=num(min(1000, d.space_max * 100)),
                    **self.hyphens(),
                )
            if initial:
                extra.update(DropCapCharacters=1, DropCapLines=INITIAL_LINES)
            hyphenate = d.hyphenate and align in ("justify", "left") and size <= 13 and not track
            attrs = "".join(f' {k}="{v}"' for k, v in extra.items())
            paragraph.append(
                f"<ParagraphStyle Self={a('ParagraphStyle/' + name)} Name={a(name)} "
                f"PointSize={a(num(size))} FontStyle={a(face)} FillColor={a(color)} "
                f"Justification={a(ALIGN[align])} Tracking={a(num(track / size * 1000))} "
                f"SpaceBefore={a(num(before))} SpaceAfter={a(num(after))} "
                f"FirstLineIndent={a(num(indent))} LeftIndent={a(num(left))} "
                f'Hyphenation="{str(hyphenate).lower()}" Ligatures="false"{spoken} '
                f'Composer="$ID/HL Composer"{attrs}>'
                "<Properties>"
                f'<BasedOn type="object">{NO_PARA}</BasedOn>'
                f'<AppliedFont type="string">{escape(family)}</AppliedFont>'
                f'<Leading type="unit">{num(lead)}</Leading>{props}'
                "</Properties></ParagraphStyle>"
            )
        character = [f'<CharacterStyle Self="{NO_CHAR}" Name="$ID/[No character style]"/>']
        for (family, face, caps), name in sorted(self.chars.items(), key=lambda kv: kv[1]):
            capital = f' Capitalization="{caps}"' if caps else ""
            character.append(
                f"<CharacterStyle Self={a('CharacterStyle/' + name)} Name={a(name)} "
                f"FontStyle={a(face)}{capital}><Properties>"
                f'<AppliedFont type="string">{escape(family)}</AppliedFont>'
                "</Properties></CharacterStyle>"
            )
        for color, name in self.markers.items():
            character.append(
                f"<CharacterStyle Self={a('CharacterStyle/' + name)} Name={a(name)} "
                f"FillColor={a(color)}/>"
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

    def marker(self, color):
        """The character style that colours the markers of a list."""
        n = len(self.markers) + 1
        name = self.markers.setdefault(
            self.swatch(color), f"List marker {n}" if n > 1 else "List marker"
        )
        return f"CharacterStyle/{name}"

    def hyphens(self):
        """Where InDesign may divide a word in justified text: where Kernfinch would."""
        return dict(
            HyphenateAfterFirst=3,
            HyphenateBeforeLast=3,
            HyphenateWordsLongerThan=6,
            HyphenateLadderLimit=self.e.d.hyphen_limit,
            HyphenateLastWord="false",
        )

    def leeway(self, piece):
        """How far InDesign may tighten the lines of a paragraph: as far as Kernfinch did.
        With less, a line that just fits takes a second one in InDesign, and the end of the
        text no longer shows. With the same leeway everywhere, long text comes out shorter."""
        d = self.e.d
        if piece.origin.align != "justify":
            return []
        letter = min(0, *(op[4] / op[3] for op in piece.ops))
        scale = min(1, *(op[6].factor for op in piece.ops))
        if piece.origin.contour:
            # InDesign gives a line beside a picture the least width along its height.
            letter, scale = min(letter, -d.letter_space), min(scale, 1 - d.expansion)
        if letter == 0 and scale == 1:
            return []
        # InDesign counts letter spacing in hundredths of a word space.
        letter *= 100 / self.e.t.metrics("r", " ")[0]
        return [
            f'MinimumLetterSpacing="{num(letter)}"',
            f'MinimumGlyphScaling="{num(100 * scale)}"',
        ]

    def char_style(self, types, face):
        family, style = self.family(types, face)
        caps = {"sc": "SmallCaps", "rsc": "CapToSmallCap"}.get(face)
        key = (family, style, caps)
        if key not in self.chars:
            name = {"b": "Bold", "i": "Italic", "bi": "Bold italic", "r": "Roman"}.get(face, style)
            name = "Small capitals" if caps else name
            base, n = name, 2
            while name in self.chars.values():
                name, n = f"{base} {n}", n + 1
            self.chars[key] = name
        return f"CharacterStyle/{self.chars[key]}"

    # Text -----------------------------------------------------------------------------------

    def span(self, text, char=NO_CHAR, color=None, size=None, track=None, caps=False, target=None):
        """One character range. Tabs and line breaks are written as they are in text."""
        local = ""
        if color:
            local += f" FillColor={a(self.swatch(color))}"
        if size:
            local += f' PointSize="{num(size)}"'
        if track is not None:
            local += f' Tracking="{num(track)}"'
        if caps:
            local += ' Capitalization="AllCaps"'
        content = f"<Content>{escape(text)}</Content>"
        if target:
            content = self.navigation.source(content, *target)
        return (
            f"<CharacterStyleRange AppliedCharacterStyle={a(char)}{local}>"
            f"{content}</CharacterStyleRange>"
        )

    def inline(self, types, piece, base=None, *, cell=False, narrow=False):
        """Character ranges for a piece, with its initial, capitals and label."""
        o, letters = piece.origin, piece.letters
        if self.preserve_pages and (cell or o.role == "statblock"):
            # U+000A is an InDesign forced line break, inside the same editable
            # paragraph. Never insert a return in a word or a hyperlink.
            stops = proof_lines(piece)
            if stops:
                self.structured_breaks["table" if cell else "statblock"] += len(stops)
                letters = [
                    (face, "\n" if i in stops else ch) for i, (face, ch) in enumerate(letters)
                ]
        if narrow or (self.preserve_pages and (cell or o.role == "statblock")):
            # Explicit discretionary hyphens let InDesign break capitalized column labels
            # at the same syllables used in the proof, even when its dictionary differs.
            soft = proof_lines(piece, discretionary=True)
            if soft:
                self.structured_breaks["discretionary"] += len(soft)
                letters = [
                    (face, ch + "\u00ad" if i in soft else ch)
                    for i, (face, ch) in enumerate(letters)
                ]
        looks = [dict() for _ in letters]
        if piece.starts and o.initial and letters:
            looks[0] = dict(color=types.d.gilt)
        if piece.starts and o.caps:
            count, scale, track = o.caps
            words = 1
            for k, (_, c) in enumerate(letters):
                if c == " ":
                    words += 1
                if words > count:
                    break
                if k or not o.initial:
                    looks[k] = dict(
                        caps=True, size=o.size * scale, track=track / (o.size * scale) * 1000
                    )
            if o.initial and letters:
                # InDesign enlarges the first letter by what the text after it needs to fill
                # the lines, so before smaller capitals it has to start smaller too.
                face = types.faces["r"]
                height = face.get_glyph_extents(face.get_nominal_glyph(ord("H"))).y_bearing
                height *= o.size / face.face.upem
                deep = (INITIAL_LINES - 1) * o.lead
                looks[0]["size"] = o.size * scale * (deep + height) / (deep + height * scale)
        chars = [NO_CHAR if f == o.face else self.char_style(types, f) for f, _ in letters]
        if piece.starts and o.lead_in:
            count, face, size, track, color = o.lead_in
            words = 1
            for k, (_, c) in enumerate(letters):
                words += c == " "
                if words > count:
                    break
                chars[k] = self.char_style(types, face)
                looks[k] = dict(size=size, track=track / size * 1000, color=color)
        if base:
            chars = [NO_CHAR if f == base.face else self.char_style(types, f) for f, _ in letters]
            if o is not base:
                looks = [
                    dict(color=o.color, size=o.size, track=o.track / o.size * 1000) for _ in letters
                ]
        for first, end, page, key in piece.links:
            # Keep a contiguous citation in one source even across a style boundary.
            for j in range(first, end):
                chars[j] = chars[first]
                looks[j] = dict(looks[first], target=(page, key))
        out, k = [], 0
        while k < len(letters):
            end = k + 1
            while end < len(letters) and (chars[end], looks[end]) == (chars[k], looks[k]):
                end += 1
            out.append(self.span("".join(c for _, c in letters[k:end]), chars[k], **looks[k]))
            k = end
        if piece.starts and o.label:
            # A list's own number is set to the right, at the style's tab stop.
            tab = "\t" if (o.flow or "").startswith("Number") else ""
            out.insert(0, self.span(f"{tab}{o.label}\t"))
        return "".join(out)

    def paragraph(
        self,
        types,
        o,
        body,
        last,
        before=None,
        tabs=None,
        fit=False,
        continued=False,
        proof_tracking=None,
        piece=None,
    ):
        """One paragraph range, overriding its style where this paragraph differs. piece
        gives the lines it was set in, for text that has to fit the same number of them."""
        name, usual = self.stylesheet[self.kind(types, o)]
        mine = self.settings(o)
        attrs = [f"AppliedParagraphStyle={a('ParagraphStyle/' + name)}"]
        if piece:
            attrs += self.leeway(piece)
        props = lead = ""
        size = track = None
        # Kernfinch tunes sizes by up to 2% to improve a paragraph's spacing. InDesign sets
        # the text its own way, so those small steps keep the style's size.
        if abs(mine[0] / usual[0] - 1) > 0.021:
            size = num(mine[0])
        tracks = [v[2] / v[0] * 1000 for v in (mine, usual)]
        if abs(tracks[0] - tracks[1]) > 0.5:
            track = num(tracks[0])
        if last and name.startswith(("Heading", "Chapter")):
            # There is no successor in this story. The next item may be a separate table.
            attrs.append('KeepWithNext="0"')
        if fit:
            # Only a native measurement can opt a story into the bounded fit pass.
            tight = fit == 2
            tracking = -12 if o.contour else (-6 if tight else -3)
            if tight and proof_tracking is not None:
                # Single-line copy can already be tightened in the authored proof.
                # Use its measured letter spacing, with a 2% lower bound.
                tracking = max(-20, min(tracking, round(proof_tracking * 1000 / o.size)))
            width = 96 if tight else 98

            def adjust(match):
                attributes = match[1]
                if "Tracking=" not in attributes and not o.track:
                    attributes += f' Tracking="{tracking}"'
                return f'<CharacterStyleRange{attributes} HorizontalScale="{width}">'

            body = re.sub(r"<CharacterStyleRange([^>]*)>", adjust, body)
            lead = f'<Properties><Leading type="unit">{num(mine[1] * (width / 100))}</Leading></Properties>'
        elif abs(mine[1] - usual[1]) > 0.05:
            lead = f'<Properties><Leading type="unit">{num(mine[1])}</Leading></Properties>'
        lists = name.startswith(("Bullet", "Number"))
        for key, index in (("LeftIndent", 3), ("FirstLineIndent", 4), ("SpaceAfter", 6)):
            if abs(mine[index] - usual[index]) > 0.01 and not (lists and index == 4):
                attrs.append(f'{key}="{num(mine[index])}"')
        if name.startswith("Bullet") and o.text.startswith(BOXES):
            attrs += ['FirstLineIndent="0"', 'BulletsAndNumberingListType="NoList"']
        if continued:
            # A page fragment is a fresh story. Its first line has no marker,
            # hanging indent or drop cap. Keep the same named paragraph style.
            attrs = [s for s in attrs if not s.startswith("FirstLineIndent=")]
            attrs.extend(
                [
                    'FirstLineIndent="0"',
                    'DropCapCharacters="0"',
                    'BulletsAndNumberingListType="NoList"',
                ]
            )
            before = 0
        space = mine[5] if before is None else before
        if abs(space - usual[5]) > 0.01:
            attrs.append(f'SpaceBefore="{num(space)}"')
        if tabs:
            props += self.tab_list(tabs)
        if not last:
            body += f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}"><Br/></CharacterStyleRange>'
        if props:
            props = f"<Properties>{props}</Properties>"
        if size or track or lead:
            # InDesign takes these from the characters, not from the paragraph.
            def local(match):
                attrs = match[1]
                if size and "PointSize=" not in attrs:
                    attrs += f' PointSize="{size}"'
                if track and "Tracking=" not in attrs:
                    attrs += f' Tracking="{track}"'
                return f"<CharacterStyleRange{attrs}>{lead}"

            body = re.sub(r"<CharacterStyleRange([^>]*)>", local, body)
        return f"<ParagraphStyleRange {' '.join(attrs)}>{props}{body}</ParagraphStyleRange>"

    @staticmethod
    def tab_list(tabs):
        kinds = dict(left="LeftAlign", right="RightAlign", center="CenterAlign")
        return (
            '<TabList type="list">'
            + "".join(
                '<ListItem type="record">'
                f'<Alignment type="enumeration">{kinds.get(kind, "CharacterAlign")}</Alignment>'
                '<AlignmentCharacter type="string">.</AlignmentCharacter>'
                f'<Leader type="string">{escape(leader or "")}</Leader>'
                f'<Position type="unit">{num(at)}</Position></ListItem>'
                for kind, at, leader in tabs
            )
            + "</TabList>"
        )

    def write_story(self, prefix, body, sid=None, hanging=False):
        """hanging lets punctuation reach a little over the margins, as Kernfinch sets it."""
        sid = sid or self.uid(prefix)
        if hanging and self.e.d.optical:
            body = (
                '<StoryPreference OpticalMarginAlignment="true" '
                f'OpticalMarginSize="{num(self.e.d.body)}"/>{body}'
            )
        self.parts[f"Stories/Story_{sid}.xml"] = (
            f'{HEAD}<idPkg:Story {PKG} {DOM}><Story Self={a(sid)} AppliedTOCStyle="n" '
            f'TrackChanges="false" StoryTitle="$ID/" AppliedNamedGrid="n">'
            f"{body}</Story></idPkg:Story>"
        )
        return sid

    def frame(
        self,
        sid,
        page,
        x,
        y,
        w,
        h,
        first,
        previous="n",
        following="n",
        uid=None,
        grow=True,
        line=None,
        points=None,
    ):
        """A text frame whose first baseline sits first points below its top. line is the
        alignment of a frame that holds a single line, which may also grow in width."""
        size = ' AutoSizingType="HeightOnly" AutoSizingReferencePoint="TopLeftPoint"'
        if line:
            side = {"center": "Center", "right": "Right"}.get(line, "Left")
            size = (
                f' AutoSizingType="HeightAndWidth" AutoSizingReferencePoint="Top{side}Point"'
                ' UseNoLineBreaksForAutoSizing="true"'
            )
        return (
            f'<TextFrame Self="{uid or self.uid("tf")}" Name="KF-{sid}" ParentStory="{sid}" '
            f'PreviousTextFrame="{previous}" NextTextFrame="{following}" '
            f'ContentType="TextType" FillColor="Swatch/None" StrokeColor="Swatch/None" '
            f'StrokeWeight="0" {self.common(page)}>'
            f"{self.geometry(x, y, w, h, points)}"
            f'<TextFramePreference TextColumnCount="1" FirstBaselineOffset="FixedHeight" '
            f'MinimumFirstBaselineOffset="{num(first)}"{size if grow else ""}/></TextFrame>'
        )

    # Pages ----------------------------------------------------------------------------------

    def common(self, page):
        return f'ItemLayer="layer1" ItemTransform="{self.transform(page)}"'

    def transform(self, page):
        # Even pages lie to the left of the spine, at the spread's origin.
        left = -self.e.W / 2 if self.single_pages else (0 if page % 2 else -self.e.W)
        return f"1 0 0 1 {num(left)} {num(-self.e.H / 2)}"

    @staticmethod
    def column(p, op):
        """Where running text stands on a page with parts in two columns: the number of the
        part, counting those across the page, and the left edge of its column."""
        _, x, y, *_ = op
        for n, part in enumerate(p.paired):
            if y < part.top:
                return 2 * n, p.x
            if y <= part.bottom:
                return 2 * n + 1, part.right if x >= part.middle else p.x
        return 2 * len(p.paired), p.x

    def read_lines(self):
        """Match every drawn line with the text of its paragraph. Returns the pieces on
        each page: {page: {op index: Piece, or None for a line inside one}}."""
        whole, at, bad = {}, {}, set()
        lines = []
        for p in self.e.pages:
            for index, op in enumerate(p.box.ops):
                if op[0] != "line":
                    continue
                o = getattr(op[6], "origin", None)
                lines.append((p, index, op, o))
        steps = []
        for p, index, op, o in lines:
            if not isinstance(o, Origin) or id(o) in bad:
                steps.append(None)
                continue
            if id(o) not in whole:
                whole[id(o)] = Letters.of(o, p.types.both)
                at[id(o)] = 0
            text = whole[id(o)]
            # The first letter is drawn large, as a line of its own.
            base = 1 if o.initial else 0
            if at[id(o)] in (0, len(text.solid)):
                at[id(o)] = base  # A repeated table header starts again.
            start = now = at[id(o)]
            for _, face, word in op[6]:
                after = text.advance(now, word) if now is not None else None
                if after is not None and face == "signs":  # Its own face lacks this sign.
                    for i in text.solid[now:after]:
                        text.pairs[i] = (face, text.pairs[i][1])
                now = after
            if now is None:
                bad.add(id(o))
                steps.append(None)
                continue
            at[id(o)] = now
            steps.append((0 if start == base else start, now))
        bad |= {k for k, v in at.items() if v != len(whole[k].solid)}
        result = defaultdict(dict)
        current = None
        for (p, index, op, o), step in zip(lines, steps):
            if not isinstance(o, Origin) or id(o) in bad:
                result[p.number][index] = None
                if o not in ("initial", "label"):
                    # Set as Kernfinch broke it: text beside a shaped picture, for example.
                    piece = self.fixed_line(p, index, op)
                    if o == "annotation":
                        piece.origin.role = "annotation"
                        piece.origin.lead = 23
                        self.annotation_words += 1
                    else:
                        self.literal += 1
                    result[p.number][index] = piece
                current = None
                continue
            start, end = step
            if (
                current
                and current[0] is o
                and current[1] == p.number
                and start
                and (not o.flow or self.column(p, op) == self.column(p, current[2].ops[0]))
            ):
                piece = current[2]
                piece.ops.append(op)
                piece.letters = whole[id(o)].between(current[3], end)
                result[p.number][index] = piece
                continue
            piece = Piece(o, [op], whole[id(o)].between(start, end), not start, index)
            current = (o, p.number, piece, start)
            result[p.number][index] = piece
        for p in self.e.pages:
            for index, piece in self.scene_breaks(p):
                result[p.number][index] = piece
        # The annotated handout draws words separately to leave holes for markers.
        # Regroup only adjacent words on a baseline, stopping at each marker.
        for p in self.e.pages:
            row = result[p.number]
            previous = None
            for idx, op in enumerate(p.box.ops):
                piece = row.get(idx)
                if not (piece and piece.origin.role == "annotation"):
                    previous = None
                    continue
                if previous:
                    last = previous.ops[-1]
                    gap = op[1] - last[1] - last[-1]
                    if (
                        abs(last[2] - op[2]) < 0.01
                        and last[3:6] == op[3:6]
                        and 0.08 * op[3] < gap < 0.68 * op[3]
                        and previous.origin.face == piece.origin.face
                    ):
                        previous.ops.append(op)
                        previous.letters.extend([(piece.origin.face, " "), *piece.letters])
                        previous.origin.width = op[1] + op[-1] - previous.ops[0][1]
                        row[idx] = previous
                        continue
                previous = piece
        for number, page in result.items():
            for index, piece in page.items():
                if piece and index == piece.index:
                    self.navigation.mark(piece, number)
            # An entry's link covers the last line and its right-aligned page number.
            # Use the digits for the InDesign text source, including on fixed pages.
            for index, q in page.items():
                if (
                    not q
                    or q.index != index
                    or not q.links
                    or not getattr(q.ops[-1][6], "link", None)
                ):
                    continue
                _, _, pg, key = q.links[-1]
                op = q.ops[-1]
                end = op[1] + op[6].link[1]
                matches = [
                    v
                    for i, v in page.items()
                    if v
                    and v.index == i
                    and v is not q
                    and not v.links
                    and v.origin.align == "right"
                    and abs(v.ops[0][2] - op[2]) < 0.1
                    and abs(v.ops[0][1] + v.ops[0][-1] - end) < 0.2
                    and "".join(c for _, c in v.letters) == str(self.e.anchors[key])
                ]
                if len(matches) == 1:
                    q.links.pop()
                    v = matches[0]
                    v.links.append((0, len(v.letters), pg, key))
        return result

    @staticmethod
    def scene_breaks(p):
        """The three dots between scenes, as a paragraph of the running text."""
        ops = p.box.ops
        for i in range(len(ops) - 2):
            row = ops[i : i + 3]
            if not all(op[0] == "dot" and isinstance(op[3], Glyph) for op in row):
                continue
            (_, x, y, _, color), (_, mid, v, *_), (_, end, w, *_) = row
            if y == v == w and abs(mid - x - 12) < 0.01 and abs(end - mid - 12) < 0.01:
                size = p.types.d.body
                width = 2 * (mid - BookWriter.column(p, row[1])[1])
                o = Origin("• • •", width, size, 28, "r", "center", color, role="scene")
                o.flow = "Scene break"
                # The spaces are widened until the dots stand 12 points apart.
                step = p.types.width_of("• •", size) - p.types.width_of("•", size)
                o.track = (12 - step) / 2
                base = y - 14 + offset(size, 28)
                op = ("line", mid - 12, base, size, 0, color, [(0, "r", o.text)], 24)
                yield i, Piece(o, [op], Letters.of(o).pairs, True, i)

    def fixed_line(self, p, index, op):
        _, _, _, size, track, color, runs, length = op
        if any(abs(dx) > 0.01 for dx, _, _ in runs):
            text = " ".join(word for _, _, word in runs)
        else:
            text = "".join(word for _, _, word in runs)
        face = runs[0][1]
        o = Origin(text, length, size, size * 1.26, face, "left", color, track, role="set line")
        pairs = []
        for n, (dx, f, word) in enumerate(runs):
            if n and dx > 0.01:
                before = runs[n - 1]
                joined = before[0] + p.types.width_of(before[2], size, before[1], track)
                if dx - joined > size * 0.08:
                    pairs.append((f, " "))
            pairs += [(f, "\u00a0" if c == " " else c) for c in word]
        return Piece(o, [op], pairs, True, index)

    def build(self):
        e = self.e
        pieces = self.read_lines()
        types = {p.number: p.types for p in e.pages}
        self.folios = self.find_folios(pieces)
        if self.single_pages:
            self.folios.update(shared=set(), places={})
        seen, rows = set(), []
        for number, page in pieces.items():
            for piece in page.values():
                if piece and (id(piece.origin), number) not in seen:
                    seen.add((id(piece.origin), number))
                    rows.append((types[number], piece.origin))
        self.choose_styles(rows)
        bodies = {p.number: [] for p in e.pages}
        stories = []
        ground = hasattr(e.s, "selection")
        for p in e.pages:
            if ground and self.single_pages:
                bodies[p.number].append(self.ground(p))
            self.page(p, pieces[p.number], bodies[p.number], stories)
        for number, layer, xml in self.thread(stories, types):
            bodies[number].insert(layer, xml)
        master = self.parent_page()
        # The page color belongs on a parent page: on a page it would cover the number there.
        paper = self.paper_page() if ground and not self.single_pages else None
        spreads = []
        n = 1
        while n <= len(e.pages):
            pair = [n] if self.single_pages or n == 1 or n == len(e.pages) else [n, n + 1]
            sid = f"sp{len(spreads) + 1}"
            for k in pair:
                self.navigation.pages[k] = sid + "p" + ("" if k == pair[0] else "2")
            leaves = "".join(
                f'<Page Self="{sid}p{"" if k == pair[0] else 2}" Name="{k}" '
                f'AppliedMaster="{master if k in self.folios["shared"] else paper or "n"}" '
                f'GeometricBounds="0 0 {num(e.H)} {num(e.W)}" '
                f'ItemTransform="{self.transform(k)}"/>'
                for k in pair
            )
            items = "".join("".join(bodies[k]) for k in pair)
            # The spine lies after the spread's left-hand pages.
            binding = 0 if self.single_pages else sum(1 for k in pair if k % 2 == 0)
            self.parts[f"Spreads/Spread_{sid}.xml"] = (
                f"{HEAD}<idPkg:Spread {PKG} {DOM}>"
                f'<Spread Self="{sid}" PageCount="{len(pair)}" BindingLocation="{binding}" '
                f'ItemTransform="1 0 0 1 0 0" ShowMasterItems="true">{leaves}{items}'
                "</Spread></idPkg:Spread>"
            )
            spreads.append(sid)
            n += len(pair)
        return self.package(
            [master, *([paper] if paper else [])],
            spreads,
            len(e.pages),
            e.W,
            e.H,
            e.b,
            facing=not self.single_pages,
        )

    def find_folios(self, pieces):
        """The page number's usual place on left and right pages, and the pages that have
        it there: those numbers go on the parent page."""
        found = {}
        for number, page in pieces.items():
            for piece in page.values():
                if piece and piece.origin.role == "folio":
                    x, w = piece.box
                    place = (round(x, 2), round(piece.top, 2), round(w, 2))
                    o = piece.origin
                    found[number] = (place, (o.size, o.face, o.align, o.color), piece)
        shared, places = set(), {}
        for side in (0, 1):
            here = {n: v for n, v in found.items() if n % 2 == side}
            if here:
                usual = Counter(v[:2] for v in here.values()).most_common(1)[0][0]
                mine = [n for n, v in here.items() if v[:2] == usual]
                shared |= set(mine)
                places[side] = (mine[0], here[mine[0]][2])
        return dict(shared=shared, places=places, all=set(found))

    def ground(self, p):
        """The color of the paper over a whole page and its bleed."""
        e, b = self.e, self.e.b
        color = e.s.selection.brand.ground
        return self.shape(p, -1, ("rect", -b, -b, e.W + 2 * b, e.H + 2 * b, color))

    def paper_page(self):
        """A parent page with the color of the paper alone, for pages that have no number in
        its usual place."""
        return self.parent("mB", "Paper", self.grounds())

    def grounds(self):
        if self.single_pages or not hasattr(self.e.s, "selection"):
            return ""
        return "".join(self.ground(SimpleNamespace(number=n)) for n in (2, 3))

    def parent_page(self):
        e = self.e
        items = self.grounds()
        for side, (number, piece) in sorted(self.folios["places"].items()):
            x, w = piece.box
            types = e.pages[number - 1].types
            sid = self.write_story("uf", self.paragraph(types, piece.origin, PAGE_NUMBER, True))
            o = piece.origin
            items += self.frame(
                sid, number, x, piece.top, w, o.lead + 4, offset(o.size, o.lead), grow=False
            )
        return self.parent("mA", "Text", items)

    def parent(self, mid, name, items):
        e, prefix = self.e, mid[1:]
        pages = "".join(
            f'<Page Self="{mid}p{k}" Name="{prefix}" GeometricBounds="0 0 {num(e.H)} {num(e.W)}" '
            f'ItemTransform="{self.transform(k)}"/>'
            for k in ((1,) if self.single_pages else (2, 1))
        )
        self.parts[f"MasterSpreads/MasterSpread_{mid}.xml"] = (
            f"{HEAD}<idPkg:MasterSpread {PKG} {DOM}>"
            f'<MasterSpread Self="{mid}" Name="{prefix}-{name}" NamePrefix="{prefix}" BaseName="{name}" '
            f'PageCount="{1 if self.single_pages else 2}" ItemTransform="1 0 0 1 0 0">{pages}{items}</MasterSpread>'
            "</idPkg:MasterSpread>"
        )
        return mid

    def page(self, p, pieces, body, stories):
        """Write a page's fixed items into body, and add its running text to stories."""
        e, ops = self.e, p.box.ops
        tables = [
            (src, t, region)
            for src, t in e.tables.items()
            for region in t.get("regions", [])
            if region["page"] == p.number
        ]
        done, fixed = set(), []  # fixed: the tops of everything that does not flow.
        open_story = stories[-1] if stories and not self.preserve_pages else None
        # A story also ends at a page whose last item is fixed: if its text runs a line over
        # in InDesign, it has room there and does not push the next page's text along.
        broken = self.interrupted
        waiting = []  # Fixed paragraphs that may share a frame.

        def flush():
            if waiting:
                body.append(self.fixed_frame(p, waiting))
                waiting.clear()

        furniture = ("folio", "running head", "footnote")
        for index, op in enumerate(ops):
            if index in done:
                continue
            kind = op[0]
            if kind == "mark":
                continue
            if kind in ("dot", "rect") and isinstance(op[3], Glyph) and not pieces.get(index):
                continue
            table = next((t for t in tables if self.inside(t[2], op)), None)
            if table and kind in ("line", "rect"):
                flush()
                _, spec, region = table
                inside = [i for i, o in enumerate(ops) if i not in done and self.inside(region, o)]
                done.update(inside)
                body.append(self.table(p, spec, region, [(ops[i], pieces.get(i)) for i in inside]))
                fixed.append(region["y"])
                broken = True
                continue
            if kind == "rect" and op[4] < 1 and self.leads(op, pieces.values()):
                continue  # Written as the leader of a tab stop.
            if kind != "line" and not pieces.get(index):
                flush()
                body.append(self.shape(p, index, op))
                fixed.append(op[2])
                broken = broken or self.interrupts(p, op)
                continue
            piece = pieces.get(index)
            if piece is None or piece.index != index:
                continue
            o = piece.origin
            if o.flow:
                flush()
                self.run_on(p, piece, stories, open_story, broken)
                open_story, broken = stories[-1], False
                continue
            if o.role == "folio" and p.number in self.folios["shared"]:
                continue
            if o.role not in furniture:
                broken = True
            fixed.append(piece.top)
            if o.role == "annotation":
                flush()
                # Keep the numbered circles separate, with tab stops reserving their gaps.
                fields = [
                    q
                    for i, q in sorted(pieces.items())
                    if q and q.index == i and q.origin.role == "annotation"
                ]
                done.update(q.index for q in fields)
                body.append(self.tabbed(p, fields))
                continue
            if o.contour:
                flush()
                body.append(self.contour(p, piece))
                continue
            if o.role == "contents" or o.tab:
                flush()
                group = [
                    q
                    for i, q in sorted(pieces.items())
                    if i >= index
                    and q
                    and q.index == i
                    and (q.origin.role == "contents" if o.role == "contents" else q.origin.tab)
                ]
                group = self.contiguous(group, ops, pieces)
                done.update(i for i, q in pieces.items() if q in group)
                body.append(self.tabbed(p, group))
                continue
            if waiting and not self.stacks(waiting[-1], piece):
                flush()
            waiting.append(piece)
        flush()
        self.interrupted = broken
        # The last frame of a story may grow into the space below it. The frames before it
        # hold just their own lines, so that each page keeps the text it has in the PDF.
        for story in {id(s): s for s in stories}.values():
            last = story.frames[-1]
            if last.page != p.number:
                continue
            end = last.y + last.h
            floor = e.limit - p.foot + story.pieces[-1].origin.lead
            # In a page with parts in two columns, text can follow with no fixed item between.
            floor = min([f.y for s in stories for f in s.frames if under(f, last)], default=floor)
            below = min([y for y in fixed if y >= end - 0.5], default=floor)
            last.room = max(last.h, min(below, floor) - last.y)

    def interrupts(self, p, op):
        """Whether a drawn item stands in the text column, unlike an edge tab or the rule
        over the footnotes."""
        _, x, y, *rest = op
        if op[0] == "rect":
            if isinstance(rest[0], Trim):
                return False
            column = x + rest[0] > p.x + 1 and x < self.e.W - 30
            return column and self.e.d.top <= y < self.e.limit - p.foot
        return y < self.e.limit

    @staticmethod
    def leads(op, pieces):
        """Whether a thin rule joins a contents entry to its page number."""
        _, x, y, w, *_ = op
        row = [q for q in pieces if q and q.origin.role == "contents" and q.top < y < q.bottom + 1]
        return any(q.box[0] < x for q in row) and any(
            q.origin.align == "right" and sum(q.box) >= x + w for q in row
        )

    @staticmethod
    def contiguous(group, ops, pieces):
        """The leading pieces of a group with no other text between them."""
        out = []
        for piece in group:
            if out:
                between = range(out[-1].index + 1, piece.index)
                others = [pieces.get(i) for i in between if ops[i][0] == "line"]
                if any(q is not None and q not in group for q in others):
                    break
            out.append(piece)
        return out

    @staticmethod
    def inside(region, op):
        _, x, y, *rest = op
        return (
            op[0] in ("line", "rect")
            and region["x"] - 1 <= x <= region["x"] + region["w"] + 1
            and region["y"] - 0.5 <= y <= region["y"] + region["h"] + 0.5
            and not (op[0] == "rect" and rest[0] > region["w"] + 1)
        )

    @staticmethod
    def stacks(above, below):
        """Whether one fixed paragraph follows another in the same column."""
        (x, w), (xx, ww) = above.box, below.box
        gap = below.top - above.bottom
        return (
            abs(x - xx) < 0.1
            and abs(w - ww) < 0.1
            and -0.05 <= gap <= 14
            # InDesign cannot move a paragraph up: one that would sit too low stands alone.
            and space_over(above.origin, below.origin, gap) > -0.5
            and above.origin.role == below.origin.role
        )

    def contour(self, p, piece):
        """One editable paragraph in a stepped frame that follows the proof's line bands."""
        o = piece.origin
        require(len(o.contour) == len(piece.ops), "idml", "Unexpected contour break", page=p.number)
        left, right = [], []
        for op, width in zip(piece.ops, o.contour, strict=True):
            x = op[1]
            top = op[2] - offset(o.size, o.lead)
            for side, edge in ((left, x), (right, x + width)):
                if side and abs(side[-1][0] - edge) < 0.001:
                    side.pop()
                else:
                    side.append((edge, top))
                side.append((edge, top + o.lead))
        self.contour_lines += len(piece.ops)
        sid = self.uid("contour")
        body = self.paragraph(
            p.types,
            o,
            self.inline(p.types, piece),
            True,
            fit=2 if sid in self.second_fit else sid in self.fit_stories,
            piece=piece,
        )
        self.written.append((piece, o.label))
        return self.frame(
            self.write_story("contour", body, sid, hanging=True),
            p.number,
            0,
            0,
            0,
            0,
            offset(o.size, o.lead),
            grow=False,
            points=left + right[::-1],
        )

    def fixed_frame(self, p, pieces):
        """A frame that holds paragraphs where Kernfinch set them."""
        body = ""
        for n, piece in enumerate(pieces):
            number = piece.origin.role == "folio"
            above = pieces[n - 1]
            gap = space_over(above.origin, piece.origin, piece.top - above.bottom) if n else 0
            body += self.paragraph(
                p.types,
                piece.origin,
                PAGE_NUMBER if number else self.inline(p.types, piece),
                n == len(pieces) - 1,
                before=max(0, gap),
                piece=None if number else piece,
            )
            if not number:
                self.written.append((piece, piece.origin.label))
        sid = self.write_story("ub", body)
        first = pieces[0]
        o = first.origin
        x, w = first.box
        line = o.align if len(pieces) == 1 and first.rows == 1 else None
        if line:
            # InDesign may set a line a little wider: leave a single line room to stay one.
            room = max(4, w * 0.04)
            x -= {"center": room, "right": room}.get(o.align, 0)
            w += room * (2 if o.align == "center" else 1)
        height = pieces[-1].bottom - first.top
        return self.frame(sid, p.number, x, first.top, w, height, offset(o.size, o.lead), line=line)

    def tabbed(self, p, pieces):
        """Lines whose parts share a baseline, such as contents entries, as paragraphs
        with tab stops."""
        rows = []
        for piece in pieces:
            row = rows[-1] if rows else None
            if row and piece.top < max(q.bottom for q in row) - 1 and piece.top > row[0].top - 8:
                row.append(piece)
            else:
                rows.append([piece])
        left = min(q.box[0] for row in rows for q in row)
        right = max(q.box[0] + q.box[1] for row in rows for q in row)
        body, previous = "", None
        for n, row in enumerate(rows):
            row.sort(key=lambda q: q.box[0])
            lead = self.leading(row)
            base = lead.origin
            tabs, text, start = [], "", None
            for k, piece in enumerate(row):
                o, x = piece.origin, piece.ops[0][1]
                if o.tab:
                    kind, at, leader = o.tab
                    stop = (kind, at, leader)
                elif o.align == "right":
                    stop = ("right", sum(piece.box) - left, "_" if o.role == "contents" else "")
                else:
                    stop = ("left", x - left, "")
                if k or (stop[1] > 0.5 and o.align != "center"):
                    tabs.append(stop)
                    text += self.span("\t")
                text += self.inline(p.types, piece, base)
                self.written.append((piece, None))
                start = start if start is not None else piece.top
            gap = 0
            if previous:
                gap = space_over(previous.origin, base, lead.top - previous.bottom)
            previous = lead
            body += self.paragraph(
                p.types, base, text, n == len(rows) - 1, before=max(0, gap), tabs=tabs
            )
        sid = self.write_story("uc", body)
        base = self.leading(rows[0])
        height = max(q.bottom for q in rows[-1]) - base.top
        o = base.origin
        return self.frame(
            sid, p.number, left, base.top, right - left, height, offset(o.size, o.lead)
        )

    @staticmethod
    def leading(row):
        """The part of a tabbed line that gives it its style: a contents entry's title, not
        its chapter number or page."""
        return max(row, key=lambda q: (q.origin.align != "right", q.origin.size, len(q.letters)))

    # Running text ---------------------------------------------------------------------------

    def run_on(self, p, piece, stories, story, broken):
        """Add running text to the story it continues, or start a new one after a fixed
        item, so that text on either side of a table or picture stays on its side."""
        o = piece.origin
        part, column = self.column(p, piece.ops[0])
        width = o.width + o.left + (2 if o.flow.startswith(("Bullet", "Number", "Quote")) else 0)
        if o.flow == "Verse":
            width = o.width + 24 if o.left > 36 else o.width + 18
        continues = story and story.pieces and not piece.starts and story.pieces[-1].origin is o
        if not story or (broken and not continues):
            story = Story()
            stories.append(story)
        frame = story.frames[-1] if story.frames else None
        place = frame and (frame.page, frame.part, frame.x)
        if place != (p.number, part, column) or (broken and continues):
            frame = Frame(p.number, column, piece.top, width, 0, offset(o.size, o.lead), part=part)
            story.frames.append(frame)
        frame.w = max(frame.w, width)
        frame.h = max(frame.h, piece.bottom - frame.y)
        if continues:
            offset_chars = len(story.pieces[-1].letters) + len(self.gap(story.pieces[-1], piece))
            story.pieces[-1].links.extend(
                (start + offset_chars, end + offset_chars, page, key)
                for start, end, page, key in piece.links
            )
            story.pieces[-1].ops = [*story.pieces[-1].ops, *piece.ops]
            story.pieces[-1].letters = [
                *story.pieces[-1].letters,
                *self.gap(story.pieces[-1], piece),
                *piece.letters,
            ]
        else:
            story.pieces.append(
                Piece(o, piece.ops, piece.letters, piece.starts, piece.index, piece.links.copy())
            )
            story.pieces[-1].types = p.types

    @staticmethod
    def gap(above, below):
        """The space between two parts of a paragraph, unless a word is broken there."""
        whole = Letters.of(above.origin)
        end = sum(c not in " \u00a0" for _, c in above.letters)
        between = whole.pairs[whole.solid[end - 1] + 1 : whole.solid[end]]
        return between

    def thread(self, stories, types):
        """Write each story and yield (page, position, frame)."""
        for story in stories:
            sid = self.uid("us")
            body = ""
            for n, piece in enumerate(story.pieces):
                body += self.paragraph(
                    piece.types,
                    piece.origin,
                    self.inline(piece.types, piece),
                    n == len(story.pieces) - 1,
                    fit=2 if sid in self.second_fit else sid in self.fit_stories,
                    continued=self.preserve_pages and not piece.starts,
                    proof_tracking=piece.ops[0][4]
                    if self.preserve_pages and len(piece.ops) == 1
                    else None,
                    piece=piece,
                )
                self.written.append((piece, piece.origin.label if piece.starts else None))
            self.write_story("us", body, sid, hanging=True)
            uids = [self.uid("th") for _ in story.frames]
            story.frames[-1].h = max(story.frames[-1].h, story.frames[-1].room)
            for n, f in enumerate(story.frames):
                yield (
                    f.page,
                    10**6,
                    self.frame(
                        sid,
                        f.page,
                        f.x,
                        f.y,
                        f.w,
                        f.h,
                        f.first,
                        uids[n - 1] if n else "n",
                        uids[n + 1] if n + 1 < len(uids) else "n",
                        uids[n],
                        grow=False,
                    ),
                )

    # Tables ---------------------------------------------------------------------------------

    def table(self, p, spec, region, parts):
        widths, heights = spec["widths"], region["heights"]
        tops = [region["y"] + sum(heights[:r]) for r in range(len(heights))]
        edges = [region["x"] + sum(widths[:c]) for c in range(len(widths))]
        cells, fills, rules, extra = defaultdict(list), {}, {}, ""
        for op, piece in parts:
            if op[0] == "line":
                if piece is None or piece.ops[0] is not op:
                    continue
                r = max(k for k, y in enumerate(tops) if op[2] >= y - 0.01)
                c = max(k for k, x in enumerate(edges) if op[1] >= x - 0.01)
                cells[r, c].append(piece)
                continue
            _, x, y, w, h, color = op
            r = max(k for k, top in enumerate(tops) if y >= top - 0.5)
            if h <= 2 and r and y < tops[r] + 1.5:
                r -= 1  # A rule on the line between two rows belongs to the row above.
            if w >= region["w"] - 1 and h > 2 and abs(h - heights[r]) < 1:
                fills[r] = color
            elif w >= region["w"] - 1 and h <= 2 and y > tops[r] + heights[r] / 2:
                rules[r] = (h, color)
            else:
                extra += self.shape(p, 0, op)
        regions = spec["regions"]
        pos = regions.index(region)
        join = not self.preserve_pages and len(regions) > 1 and not spec.get("split_rows")
        if join:
            # Only merge complete rows. A split body cell needs its two visual fragments.
            if not pos:
                self.tables[id(spec)] = SimpleNamespace(
                    sid=self.uid("tb"),
                    story=self.uid("ut"),
                    ids=[self.uid("tt") for _ in regions],
                    rows="",
                    cells="",
                    count=0,
                    header=None,
                    rule=None,
                )
            chain = self.tables[id(spec)]
            sid = chain.sid
            header = [
                [(piece.letters, piece.origin.label) for piece in cells[0, c]]
                for c in range(len(widths))
            ]
            if pos:
                require(
                    header == chain.header, "idml", "Continuation has a different table heading"
                )
                for c in range(len(widths)):
                    for piece in cells[0, c]:
                        require(not piece.links, "idml", "Repeated header contains a hyperlink")
                        self.repeated.update(squeeze("".join(x for _, x in piece.letters)).upper())
            else:
                chain.header = header
        else:
            sid = self.uid("tb")
        table_story = chain.story if join else self.uid("ut")
        skip = int(join and pos > 0)
        start = chain.count if join else 0
        # A page-local table shares the page with independently positioned
        # stories. Expanding a row can silently cover the following paragraph.
        # Make insufficient height an observable native overset instead.
        grow_rows = "false" if self.preserve_pages else "true"
        rows = "".join(
            f'<Row Self="{sid}r{r}" Name="{r}" SingleRowHeight="{num(h)}" '
            f'MinimumHeight="{num(min(h, 600))}" AutoGrow="{grow_rows}"/>'
            for r, h in enumerate(heights[skip:], start)
        )
        columns = "".join(
            f'<Column Self="{sid}c{c}" Name="{c}" SingleColumnWidth="{num(w)}"/>'
            for c, w in enumerate(widths)
        )
        out = ""
        default = next(q.origin for group in cells.values() for q in group)

        def edge(side, rule):
            """The line on one side of a cell. InDesign draws every edge not set to 0."""
            weight, tint = rule or (0, None)
            color = f" {side}EdgeStrokeColor={a(self.swatch(tint))}" if tint else ""
            return f'{side}EdgeStrokeWeight="{num(weight)}"{color}'

        for r in range(skip, len(heights)):
            global_row = start + r - skip
            for c, width in enumerate(widths):
                group = cells.get((r, c), [])
                inner = ""
                for n, piece in enumerate(group):
                    inner += self.paragraph(
                        p.types,
                        piece.origin,
                        self.inline(
                            p.types,
                            piece,
                            cell=True,
                            narrow=r == 0 and table_story in self.fit_stories,
                        ),
                        n == len(group) - 1,
                        fit=2
                        if table_story in self.second_fit
                        else table_story in self.fit_stories,
                    )
                    self.written.append((piece, piece.origin.label))
                if not group:
                    name, _ = self.stylesheet[self.kind(p.types, default)]
                    inner = (
                        f"<ParagraphStyleRange AppliedParagraphStyle={a('ParagraphStyle/' + name)}>"
                        f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}"/>'
                        "</ParagraphStyleRange>"
                    )
                    if table_story in self.fit_stories:
                        # Empty header cells can force a phantom line into every continuation.
                        inner = (
                            f'<ParagraphStyleRange AppliedParagraphStyle="{NO_PARA}">'
                            f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}" PointSize="1">'
                            '<Properties><Leading type="unit">1</Leading></Properties>'
                            "</CharacterStyleRange></ParagraphStyleRange>"
                        )
                inset = max(0, group[0].top - tops[r]) if group else 2.5
                side = group[0].box if group else (edges[c] + 4, width - 8)
                before = max(0, side[0] - edges[c])
                after = max(0, edges[c] + width - side[0] - side[1])
                if table_story in self.fit_stories:
                    # Retain some padding while recovering width for narrow, unbreakable headers.
                    gain = 1.5 if table_story in self.second_fit else 0.75
                    before, after = (max(0, v - min(gain, v / 2)) for v in (before, after))
                    inset = max(0, inset - min(gain, inset / 2))
                first = group[0].origin if group else default
                # Two rows share an edge, so both name the same line. The first row after a
                # page break follows the last one on the page before.
                over = chain.rule if join and r == skip and pos else rules.get(r - 1)
                fill = self.swatch(fills[r]) if r in fills else "Swatch/None"
                out += (
                    f'<Cell Self="{sid}i{c}_{global_row}" Name="{c}:{global_row}" RowSpan="1" ColumnSpan="1" '
                    f'AppliedCellStyle="CellStyle/$ID/[None]" FillColor="{fill}" '
                    f"{edge('Top', over)} {edge('Left', None)} {edge('Right', None)} "
                    f"{edge('Bottom', rules.get(r))} "
                    # The first baseline where Kernfinch sets it, not at the font's ascent.
                    f'FirstBaselineOffset="FixedHeight" '
                    f'MinimumFirstBaselineOffset="{num(offset(first.size, first.lead))}" '
                    f'TopInset="{num(inset)}" LeftInset="{num(before)}" '
                    f'BottomInset="0" RightInset="{num(after)}">{inner}</Cell>'
                )
        count = len(heights)
        if join:
            chain.rule = rules.get(len(heights) - 1)
            chain.rows += rows
            chain.cells += out
            chain.count += count - skip
            ids = chain.ids
            frame = self.frame(
                chain.story,
                p.number,
                region["x"],
                region["y"],
                region["w"],
                # A threaded table also needs clearance for its insertion point.
                region["h"] + 6,
                0,
                ids[pos - 1] if pos else "n",
                ids[pos + 1] if pos + 1 < len(ids) else "n",
                ids[pos],
                grow=False,
            )
            if pos + 1 < len(ids):
                return extra + frame
            self.threaded_tables += 1
            rows, out, count = chain.rows, chain.cells, chain.count
        table = (
            f'<Table Self="{sid}" HeaderRowCount="1" FooterRowCount="0" '
            f'BodyRowCount="{count - 1}" ColumnCount="{len(widths)}" '
            f'AppliedTableStyle="TableStyle/$ID/[Basic Table]" SpaceBefore="0" SpaceAfter="0" '
            f'TopBorderStrokeWeight="0" LeftBorderStrokeWeight="0" '
            f'BottomBorderStrokeWeight="0" RightBorderStrokeWeight="0">'
            f"{rows}{columns}{out}</Table>"
        )
        story = self.write_story(
            "ut",
            f'<ParagraphStyleRange AppliedParagraphStyle="{NO_PARA}">'
            f'<CharacterStyleRange AppliedCharacterStyle="{NO_CHAR}" PointSize="1">'
            f'<Properties><Leading type="unit">1</Leading></Properties>{table}'
            "</CharacterStyleRange></ParagraphStyleRange>",
            sid=table_story,
        )
        if join:
            return extra + frame
        if len(spec["regions"]) > 1 and region is spec["regions"][0]:
            self.loss["tables over several pages, written as one table to a page"] += 1
        return extra + self.frame(
            story, p.number, region["x"], region["y"], region["w"], region["h"] + 2, 0
        )

    # Shapes and pictures ----------------------------------------------------------------------

    def shape(self, p, index, op):
        kind, x, y, *rest = op
        common = self.common(p.number)
        plain = 'StrokeColor="Swatch/None" StrokeWeight="0"'
        if kind == "rect":
            w, h, color = rest
            x, w = self.trim_spine(p.number, x, w)
            return (
                f'<Rectangle Self="{self.uid("g")}" ContentType="Unassigned" '
                f"FillColor={a(self.swatch(color))} {plain} {common}>"
                f"{self.geometry(x, y, w, h)}</Rectangle>"
            )
        if kind == "dot":
            r, color = rest
            box = SimpleNamespace(x=x - r, y=y - r, w=2 * r, h=2 * r)
            return (
                f'<Oval Self="{self.uid("g")}" ContentType="Unassigned" '
                f"FillColor={a(self.swatch(color))} {plain} {common}>"
                f"{self.ellipse(box)}</Oval>"
            )
        if kind == "balloon":
            w, h, tip, style, ink, accent, _ = rest
            stroke = f'StrokeColor={a(self.swatch(ink if tip else accent))} StrokeWeight="0.76"'
            self.loss["speech balloons written as plain shapes"] += 1
            out = (
                f'<Rectangle Self="{self.uid("g")}" ContentType="Unassigned" '
                f'FillColor="Color/Paper" {stroke} {common}>{self.geometry(x, y, w, h)}</Rectangle>'
            )
            if tip:
                u, v, tx, ty = tip
                points = [(u - 3.3, v), (tx, ty), (u + 3.3, v)]
                out += (
                    f'<Polygon Self="{self.uid("g")}" ContentType="Unassigned" '
                    f'FillColor="Color/Paper" {stroke} {common}>'
                    f"{self.geometry(0, 0, 0, 0, points)}</Polygon>"
                )
            return out
        require(kind == "art", "idml", "Unsupported drawing", kind=kind)
        return self.picture(p, index, op, common)

    def trim_spine(self, page, x, w):
        """An item's left edge and width without its bleed past the spine, which would show
        on the facing page."""
        if page % 2 and page > 1:
            return max(0, x), w + min(0, x)
        if page % 2 == 0 and page < len(self.e.pages):
            return x, min(w, self.e.W - x)
        return x, w

    def picture(self, p, index, op, common):
        from .printpdf import backing, position

        _, x, y, key, w, h, mode, _, crop = op
        (xx, yy, ww, hh), _ = position(self.e, op)
        path = self.e.s.asset(key)
        # A 16-bit picture is read through a temporary 8-bit copy: link the original.
        copies = {v: k for k, v in self.e.s.__dict__.get("converted", {}).items()}
        path = Path(copies.get(path, path)).resolve()
        edge = self.e.edges.get((p.number, index)) if mode != "turned" else None
        white = self.e.d.paper_white.get(key)
        with open_picture(path) as im:
            sideways = turned(im)
        if sideways and not self.raster:
            self.loss[
                "pictures that a camera saved on their side; check that they are upright"
            ] += 1
        if self.raster and (edge or white or self.profile or sideways):
            # Use the proof renderer at the exact placement, baking any crop once.
            width, height = (hh, ww) if mode == "turned" else (ww, hh)
            paper = backing(self.e, p, index)
            path = Path(self.raster.get(key, crop, width, height, edge, paper))
            crop = None
            self.treatments["rendered"] += 1
            self.treatments["soft_edges"] += int(bool(edge))
            self.treatments["paper_white"] += int(bool(white))
        with open_picture(path) as im:
            pw, ph = upright_size(im)
        left, top, across, down = crop or (0, 0, 1, 1)
        wide, high = ww / across, hh / down  # The whole picture, before its crop.
        matrix = (wide / pw, 0, 0, high / ph, xx - left * wide, yy - top * high)
        if mode == "turned":
            matrix = (0, -hh / pw, ww / ph, 0, xx, yy + hh)

        def image(matrix):
            return (
                f'<Image Self="{self.uid("img")}" ItemTransform="{" ".join(map(num, matrix))}">'
                f'<Properties><GraphicBounds Left="0" Top="0" Right="{pw}" Bottom="{ph}"/>'
                f"</Properties><Link Self={a(self.uid('lnk'))} "
                f"LinkResourceURI={a(path.as_uri())}/></Image>"
            )

        self.loss["images linked by absolute path; relink if the folder moves"] += 1
        if edge and not self.raster:
            self.loss["soft picture edges left out; the edges are cut straight"] += 1
        if white and not self.raster:
            self.loss["paper-white corrections to pictures left out"] += 1
        mirror = self.e.b and (
            mode in ("leaf_left", "leaf_right")
            or (
                mode in ("left", "right")
                and self.e.d.direction != "legacy"
                and self.e.d.mirror_binding
            )
        )
        bleed = ""
        if mirror and self.single_pages:
            # Clip a second placement to the inside bleed, reflecting it around the trim line.
            spine = self.e.W if mode in ("leaf_left", "left") else 0
            sx, _, _, sy, tx, ty = matrix
            strip = self.geometry(spine if spine else -self.e.b, y, self.e.b, h)
            flipped = image((-sx, 0, 0, sy, 2 * spine - tx, ty))
            bleed = (
                f'<Rectangle Self="{self.uid("p")}" ContentType="GraphicType" '
                f'FillColor="Swatch/None" StrokeColor="Swatch/None" StrokeWeight="0" {common}>'
                f"{strip}{flipped}</Rectangle>"
            )
            self.treatments["mirrored_strips"] += 1
        elif mirror:
            self.loss[
                "inside bleed clipped at the spine on facing pages, use single pages for mirrored strips"
            ] += 1
        if mode == "medallion":
            shape = SimpleNamespace(x=x, y=y, w=w, h=h)
            stroke = 'StrokeColor="Swatch/None" StrokeWeight="0"'
            tag, box = "Oval", self.ellipse(shape)
            # The rings stand outside the portrait, as printpdf draws them.
            rings = [(2, 0.65), (4, 0.35)] if p.types.d.direction == "heritage" else [(2, 0.65)]
            for out, weight in rings:
                around = SimpleNamespace(x=x - out, y=y - out, w=w + 2 * out, h=h + 2 * out)
                bleed += (
                    f'<Oval Self="{self.uid("g")}" ContentType="Unassigned" '
                    f'FillColor="Swatch/None" StrokeColor={a(self.swatch(p.types.d.gilt))} '
                    f'StrokeWeight="{num(weight)}" {common}>{self.ellipse(around)}</Oval>'
                )
        else:
            # A picture shown whole takes a frame of its own size.
            x0, y0 = max(x, xx - left * wide), max(y, yy - top * high)
            x1, y1 = min(x + w, xx + ww), min(y + h, yy + hh)
            if crop:
                x0, y0 = max(x, xx), max(y, yy)
            stroke = 'StrokeColor="Swatch/None" StrokeWeight="0"'
            x0, across = self.trim_spine(p.number, x0, x1 - x0)
            tag, box = "Rectangle", self.geometry(x0, y0, across, y1 - y0)
        return (
            f'<{tag} Self="{self.uid("p")}" ContentType="GraphicType" '
            f'FillColor="Swatch/None" {stroke} {common}>{box}{image(matrix)}</{tag}>{bleed}'
        )


def squeeze(text):
    return re.sub(r"\s", "", text)


def export_book(
    root,
    design=None,
    installed=None,
    *,
    assets=None,
    single_pages=False,
    preserve_pages=False,
    profile=None,
    native=False,
):
    """(IDML bytes, manifest) for the edition in root. The manifest lists what IDML does
    not carry, the fonts InDesign needs, and the checks made on the package."""
    from .printpdf import compose_edition

    e, report = compose_edition(root, design)
    require(
        not report["issues"], "preflight", "Resolve edition preflight", issues=report["issues"][:20]
    )
    from .printpdf import Raster

    require(not profile or assets is not None, "idml", "CMYK artwork needs a portable package")
    require(
        assets is not None or not hasattr(e.s, "brand_logo"),
        "brand",
        "Export a package to preserve the linked brand logo",
    )
    if hasattr(e.s, "brand_logo"):
        # The package stages links after this function returns and the Source
        # object may already be gone. Keep the mark beside the other rasters.
        mark = Path(assets) / "brand-logo.png"
        with mark.open("xb") as f:
            f.write(e.s.brand_logo.read_bytes())
        e.s.brand_logo = mark
    writer = BookWriter(
        e, Raster(e.s, assets, profile) if assets else None, single_pages, preserve_pages
    )
    data = writer.build()
    measured = None
    if native:
        from ..native import measure

        def proof():
            return dict(
                pages=len(e.pages),
                placements=sum(len(t.findall(".//Link")) for t in check_package(data)[0].values()),
                navigation=dict(
                    links=writer.navigation.links, bookmarks=writer.navigation.bookmarks
                ),
            )

        before = measure(data, proof())
        affected = {sid for sid in before["fit"] if re.fullmatch(r"(?:us|ut|contour)\d+", sid)}
        after = before
        if affected:
            writer = BookWriter(e, writer.raster, single_pages, preserve_pages)
            writer.fit_stories = affected
            data = writer.build()
            after = measure(data, proof())
        second = set(after["fit"]) & affected if not after["ok"] else set()
        intermediate = after
        if second:
            writer = BookWriter(e, writer.raster, single_pages, preserve_pages)
            writer.fit_stories = affected
            writer.second_fit = second
            data = writer.build()
            after = measure(data, proof())
        require(
            after["ok"],
            "native_preflight",
            "InDesign found unresolved issues. No handoff published.",
            before=before,
            after=after,
        )
        measured = dict(
            before=before,
            after=after,
            adjusted=sorted(affected),
            second_pass=dict(
                stories=sorted(second),
                horizontal_scale=96,
                leading_scale=0.96,
                tracking=-6,
                single_line_tracking_floor=-20 if preserve_pages else -6,
                prior=intermediate,
            )
            if second
            else None,
            horizontal_scale=98,
            leading_scale=0.98,
            tracking=-3,
            contour_tracking=-12,
        )
    trees, checks = check_package(data)
    # Every letter on the pages is in a story once, except page numbers on the parent page
    # and hyphens added at line ends.
    stories = [
        story_text(tree) for name, tree in trees.items() if name.startswith("Stories/Story_")
    ]
    found = Counter(squeeze("".join(stories)))
    expected = Counter()
    expected["\u00ad"] += writer.structured_breaks["discretionary"]
    for piece, label in writer.written:
        expected.update(squeeze("".join(c for _, c in piece.letters) + (label or "")))
    require(found == expected, "idml", "Story text does not read back")
    pages = Counter()
    for p in e.pages:
        for op in p.box.ops:
            if op[0] == "line":
                pages.update(squeeze("".join(word for *_, word in op[6])).upper())
    for number in writer.folios["all"]:
        pages.subtract(str(number))
    pages.subtract(writer.repeated)
    short = pages - Counter("".join(found.elements()).upper())
    short.pop("-", None)
    require(not short, "idml", "Text on the pages is missing from the export", letters=dict(short))
    if writer.literal:
        writer.loss["lines set one by one, such as text around a shaped picture"] += writer.literal
    if e.footnotes:
        writer.loss["footnotes written as text at the foot of the page, not live notes"] += len(
            e.footnotes
        )
    links, bookmarks = read_navigation(trees)
    require(
        links
        == [{k: v for k, v in row.items() if k != "source"} for row in writer.navigation.links]
        and bookmarks == writer.navigation.bookmarks,
        "idml",
        "Navigation failed to round-trip",
    )
    fonts, warnings = fonts_needed(writer, installed)
    return data, {
        "pages": len(e.pages),
        "stories": len(stories),
        "threaded_tables": writer.threaded_tables,
        "pagination": "page-local" if preserve_pages else "threaded",
        "structured_breaks": dict(writer.structured_breaks),
        "treatments": dict(writer.treatments),
        "facing_pages": not single_pages,
        "color": dict(space="CMYK", icc=profile.report()) if profile else dict(space="RGB"),
        "annotation_words": writer.annotation_words,
        "contour_lines": writer.contour_lines,
        "navigation": dict(links=writer.navigation.links, bookmarks=bookmarks, numbering="proof"),
        "styles": sorted(name for name, _ in writer.stylesheet.values()),
        "sha256": digest(data),
        "left_out": [{"what": k, "count": v} for k, v in sorted(writer.loss.items()) if v],
        "checks": {**checks, "text_readback": "ok"},
        **(
            {"native": measured}
            if measured
            else {
                "not_checked": "This file was not opened in InDesign. InDesign recomposes "
                "the text with its own composer, so running text can end a page a line early or late"
            }
        ),
        "fonts": fonts,
        "warnings": warnings,
    }
