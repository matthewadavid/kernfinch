"""Read the colors and typefaces that a brief names, and what each of them is for.

Only plain wording is understood: a code or a color name beside the part it colors, such as
"navy headings" or "pages #FBF3E4", and a typeface beside the text it sets, such as "titles in
Cinzel". What is named and not used is noted, never dropped in silence.
"""

import re
from typing import NamedTuple

from .styles import contrast

# Colors as a book prints them, not as a screen shows them.
COLORS = {
    **dict(red="#9B1C1C", crimson="#8E1B2E", scarlet="#A3211B", burgundy="#6B1F2E"),
    **dict(maroon="#6E1F24", oxblood="#5A1A1C", rust="#8F4323", orange="#A85418"),
    **dict(copper="#8C4F2B", bronze="#7D5A29", brass="#8B7030", gold="#96752A"),
    **dict(yellow="#C9A227", ochre="#94691F", brown="#5C4030", sepia="#5B4632"),
    **dict(green="#2F5D3A", olive="#5B6130", emerald="#1E6146", teal="#1F5F63"),
    **dict(turquoise="#1C6E74", blue="#24507A", navy="#1F2F4F", indigo="#33316B"),
    **dict(purple="#523068", violet="#583A78", plum="#5A2A4F", lavender="#E9E3F2"),
    **dict(pink="#B0476A", black="#1A1A1A", charcoal="#33373B", grey="#5E6266"),
    **dict(gray="#5E6266", silver="#8A8F94", white="#FFFFFF", cream="#FBF4E4"),
    **dict(bone="#F6F0E2", amber="#B0701F", slate="#46535E", wine="#64202F"),
    **dict(ivory="#FCF8EC", parchment="#F5E9D3", sand="#EFE3CC", beige="#F3EADB"),
}
COLOR_ROLES = {
    **dict.fromkeys(("heading", "headings", "headline", "headlines", "header"), "headings"),
    **dict.fromkeys(("headers", "title", "titles"), "headings"),
    **dict.fromkeys(("accent", "accents", "label", "labels", "highlights"), "accent"),
    **dict.fromkeys(("ink", "text", "body"), "ink"),
    **dict.fromkeys(("rule", "rules", "line", "lines", "border", "borders"), "rule"),
    **dict.fromkeys(("divider", "dividers"), "rule"),
    **dict.fromkeys(("panel", "panels", "box", "boxes", "sidebar", "sidebars"), "paper"),
    **dict.fromkeys(("tint", "tints", "bands"), "paper"),
    **dict.fromkeys(("paper", "page", "pages", "background", "backgrounds"), "ground"),
    **dict.fromkeys(("frame", "frames"), "frame"),
}
PALETTE = {"color", "colors", "colour", "colours", "palette", "scheme"}
FONT_ROLES = {
    **dict.fromkeys(("heading", "headings", "headline", "headlines", "header"), "display"),
    **dict.fromkeys(("headers", "title", "titles", "display"), "display"),
    **dict.fromkeys(("body", "text", "prose"), "body"),
}
TYPE = {"font", "fonts", "typeface", "typefaces", "typography", "typeset", "lettering"}
NOT = {"no", "not", "without", "avoid", "never"}
# Words that may stand between a color or typeface and what it is for.
LINKS = {"in", "is", "are", "set", "use", "using", "for", "the", "a", "as", "be", *TYPE}
SHADES = {"dark", "deep", "light", "pale", "soft", "warm", "muted", "bright", "rich", "and", "or"}
SHADES |= {"in", "with", "use", "mostly", "of", "on", "a", "the", *PALETTE}

# Typefaces that a brief can name without a word such as "font" near them.
FACES = """Adobe Garamond|Alegreya|Bebas Neue|Bembo|Big Caslon|Bodoni|Bodoni Moda|Bookman Old Style
Caslon|Century Schoolbook|Cinzel|Cinzel Decorative|Cochin|Cormorant|Cormorant Garamond|Crimson Pro
Crimson Text|DM Serif Display|Didot|EB Garamond|Garamond|Gill Sans|Goudy Old Style|Helvetica|IBM Plex
IBM Plex Mono|IBM Plex Sans|IBM Plex Serif|IM Fell English|Josefin Sans|Libre Baskerville
Libre Caslon Text|Merriweather|Michroma|Minion Pro|Montserrat|Open Sans|Orbitron|Palatino|Pirata One
Playfair Display|Source Sans|Source Serif|Special Elite|Spectral|Spectral SC|Times New Roman
Uncial Antiqua|UnifrakturCook|Vollkorn|Work Sans"""
FACES = set(re.split(r"[|\n]", FACES))
# These are also places, people or plain words, so the brief has to say what they are for.
NAMES = {"Avenir", "Baskerville", "Charter", "Copperplate", "Futura", "Georgia", "Impact", "Lato"}
NAMES |= {"Lora", "Optima", "Oswald", "Papyrus", "Raleway", "Roboto", "Rockwell", "Sabon"}
NAMES |= {"Trajan", "Trajan Pro"}
# What each color is for, as a reader would say it.
PARTS = dict(ground="pages", paper="panels", ink="text", headings="headings", accent="accents")
PARTS |= dict(rule="rules", frame="frames")
LEGIBLE = dict(ink=4.5, headings=3, accent=3)  # The least contrast on every background.
SHOWY = {"Bebas Neue", "Cinzel", "Cinzel Decorative", "Didot", "Michroma", "Orbitron"}
SHOWY |= {"Pirata One", "Trajan", "Trajan Pro", "Uncial Antiqua", "UnifrakturCook"}
KINDS = {"gothic", "victorian", "roman", "serif", "sans", "slab", "modern", "classic", "old"}
KINDS |= {"english", "latin", "french", "german", "spanish", "italian", "capitals", "capital"}

TOKEN = re.compile(r"#\w+|\w+(?:[’'-]\w+)*|[.,;!?()\n]")
STOP = set(".,;!?()\n")


class Named(NamedTuple):
    """A color or typeface in a brief: where its words start and end, and what it means."""

    start: int
    end: int
    value: str
    said: str


def read(brief, families=()):
    """Colors and typefaces by what they are for, and notes on the ones left out."""
    text = re.sub(
        r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)",
        lambda m: "#%02X%02X%02X" % tuple(min(255, int(v)) for v in m.groups()),
        brief,
        flags=re.I,
    )
    words = [m[0] for m in TOKEN.finditer(text)]
    notes = [
        f"{m[0].strip()} is not used. Give the color as a code such as #7A1020."
        for m in re.finditer(r"\b(?:pantone|pms|cmyk)\b[ \d/%CMYKUcmyku]*", text, re.I)
    ]
    fonts, left, unsure = typefaces(words, families)
    colors, more = pigments(words, [*fonts.values(), *left])
    notes += more + unsure
    fonts = {role: named.value for role, named in fonts.items()}
    for named in left:
        free = [r for r in ("body", "display") if r not in fonts]
        role = (
            "display" if named.value in SHOWY and "display" in free else free[0] if free else None
        )
        if role:
            fonts[role] = named.value
        else:
            notes.append(f"{named.value} is not used. The text and headings have other typefaces.")
    fonts = {role: fonts[role] for role in ("body", "display") if role in fonts}
    return dict(colors=colors, fonts=fonts, notes=notes)


def refused(words, start):
    return any(w.lower() in NOT for w in words[max(0, start - 2) : start])


def between(words, named, at):
    """The words between a named thing and the word at an index, or None over a stop."""
    span = words[named.end : at] if at >= named.end else words[at + 1 : named.start]
    return None if STOP & set(span) else span


def assign(found, words, roles, allowed):
    """Give each thing the role word nearest to it, and each role one thing. The best answer
    leaves out the fewest things, then has the least distance in all. A thing whose role is
    taken gets False, and one with no role near it gets None."""
    options = []
    for named in found:
        near = {}
        for at, word in enumerate(words):
            role = roles.get(word.lower())
            if role is None or named.start <= at < named.end:
                continue
            span = between(words, named, at)
            if (
                span is not None
                and allowed(named, span, at < named.start)
                and len(span) < near.get(role, 99)
            ):
                near[role] = len(span)
        options.append(near)

    def best(n, taken):
        if n == len(found):
            return (0, 0), []
        (lost, far), rest = best(n + 1, taken)
        answer = (lost + 1, far), [False if options[n] else None, *rest]
        for role, cost in options[n].items():
            if role not in taken:
                (lost, far), rest = best(n + 1, taken | {role})
                answer = min(answer, ((lost, far + cost), [role, *rest]), key=lambda x: x[0])
        return answer

    return best(0, frozenset())[1]


def shared(placed, words, roles):
    """Give a thing to both parts where the brief joins them, as in "text and headings in
    Georgia". In "navy headings and text in Georgia" the headings are only navy."""
    for n in range(1, len(words) - 2):
        one, two = (roles.get(words[k].lower()) for k in (n - 1, n + 1))
        if words[n].lower() != "and" or not one or not two or one in placed or two not in placed:
            continue
        before = words[n - 2].lower() if n > 1 else ""
        lead = words[n + 2 : placed[two].start]
        if (
            lead
            and {w.lower() for w in lead} <= LINKS
            and before not in COLORS
            and before[:1] != "#"
        ):
            placed[one] = placed[two]
    return placed


def pigments(words, others):
    """The colors of a brief by role, and notes on those that are left."""
    notes = []
    inside = {n for named in others for n in range(named.start, named.end)}
    codes, plain = [], []
    for n, word in enumerate(words):
        if word.startswith("#"):
            if re.fullmatch(r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}", word):
                code = word if len(word) == 7 else "#" + "".join(2 * c for c in word[1:])
                codes.append(Named(n, n + 1, code.upper(), word))
            else:
                notes.append(f"{word} is not used. A color code has six digits, as #7A1020 has.")
        elif word.lower() in COLORS and n not in inside:
            plain.append(Named(n, n + 1, COLORS[word.lower()], word.lower()))
    for named in [c for c in (*codes, *plain) if refused(words, c.start)]:
        (codes if named in codes else plain).remove(named)
        notes.append(f"“No {named.said}” is not checked. Look at the colors of each direction.")
    codes, spare = codes[:8], codes[8:]

    def title(named):
        """Whether a color word starts a name, as in Black Sails."""
        after = words[named.end : named.end + 1]
        return bool(after) and after[0][0].isupper() and after[0].lower() not in COLOR_ROLES

    def describes(named):
        """Whether a color word only describes a code, as in "crimson #7A1020" and in "cream
        paper #FBF3E4"."""
        for code in codes:
            span = between(words, named, code.start)
            if span == [] or named.start < code.start and span and len(span) == 1:
                if not span or span[0].lower() in COLOR_ROLES:
                    return True
        return False

    plain = [named for named in plain if not title(named) and not describes(named)]
    roles = assign(codes, words, COLOR_ROLES, lambda _, span, before: len(span) <= 4)
    placed = {role: named for named, role in zip(codes, roles) if role}
    result = {role: named.value for role, named in shared(placed, words, COLOR_ROLES).items()}
    loose = [named for named, role in zip(codes, roles) if not role] + spare
    roles = assign(
        plain[:8],
        words,
        {w: r for w, r in COLOR_ROLES.items() if r not in result},
        lambda _, span, before: not span or len(span) <= 2 and {w.lower() for w in span} <= LINKS,
    )
    placed = {role: named for named, role in zip(plain, roles) if role}
    for role, named in shared(placed, words, COLOR_ROLES).items():
        result.setdefault(role, named.value)
    loose += [
        n for n, role in zip(plain, roles) if role is False or role is None and listed(words, n)
    ]
    for named in loose:
        role = place(named.value, result)
        if role:
            result[role] = named.value
        else:
            notes.append(
                f"{named.said} is not used. Say what it is for, as in “{named.said} rules”."
            )
    return result, notes


def listed(words, named):
    """Whether a color word is part of a list of colors, as in "black and gold"."""

    def clause(stops):
        first, last = named.start, named.end
        while first and words[first - 1] not in stops:
            first -= 1
        while last < len(words) and words[last] not in stops:
            last += 1
        return [w.lower() for w in words[first:last]]

    if PALETTE & set(clause(STOP - {","})):
        return True
    return all(w in COLORS or w in SHADES or w.startswith("#") for w in clause(STOP))


def place(code, taken):
    """Where a color goes when the brief does not say: light ones behind the text, dark ones
    in the headings and then the accents, and those between in the rules."""
    strength = contrast(code, "#FFFFFF")
    order = ("headings", "accent", "rule")
    if strength < 1.7:
        order = ("ground", "paper")
    elif strength < 4.5:
        order = ("rule", "accent")
    elif strength > 14:
        order = ("ink", "headings", "accent")
    return next((role for role in order if role not in taken), None)


def typefaces(words, families):
    """Typefaces that have a place in the text, by role, the ones whose place is open, and
    notes on those that may be no typeface."""
    known = {tuple(f.lower().split()): f for f in {*families, *FACES, *NAMES} if f[:1] != "."}
    longest = max(len(k) for k in known)
    found = []
    n = 0
    while n < len(words):
        size = next(
            (
                size
                for size in range(min(longest, len(words) - n), 0, -1)
                if tuple(w.lower() for w in words[n : n + size]) in known
            ),
            0,
        )
        name = known.get(tuple(w.lower() for w in words[n : n + size]))
        if not size and (size := new(words, n)):
            name = " ".join(words[n : n + size])
        if size and not refused(words, n):
            found.append(Named(n, n + size, name, " ".join(words[n : n + size])))
        n += size or 1

    def clear(named):
        """Whether these words can only mean a typeface."""
        return named.value in FACES and (named.said[0].isupper() or " " in named.said)

    def allowed(named, span, before):
        if clear(named):
            return len(span) <= 4
        links = {w.lower() for w in span}
        # A word in small letters may be a plain one, as in "high impact titles".
        sure = named.said[0].isupper() or " " in named.said or before or "in" in links
        return links <= LINKS and (sure or named.value in FACES - {"Spectral"})

    roles = assign(found[:8], words, FONT_ROLES, allowed)
    placed = shared({r: named for named, r in zip(found, roles) if r}, words, FONT_ROLES)
    left, notes = [], []
    for named in found[:8]:
        if named in placed.values():
            continue
        near = (between(words, named, n) for n, w in enumerate(words) if w.lower() in TYPE)
        lead = [w.lower() for w in words[max(0, named.start - 2) : named.start]]
        if clear(named) or any(span is not None and len(span) < 2 for span in near):
            left.append(named)
        elif named.value in NAMES and named.said[0].isupper() and lead == ["set", "in"]:
            name = named.value
            notes.append(f"{name} is not used, since it can be a name. Write “text in {name}”.")
    return placed, left, notes


def new(words, start):
    """How many words from here on name a typeface that is not a known one: "titles in
    Fraunces", or "the Fraunces font"."""
    end = start
    while end < len(words) and (words[end][0].isupper() or end > start and words[end].isdigit()):
        if words[end].lower() in {*COLORS, *KINDS, *COLOR_ROLES, *FONT_ROLES, *TYPE, *LINKS}:
            break
        end += 1
    if end == start:
        return 0
    if words[end : end + 1] and words[end].lower() in ("font", "typeface"):
        return end - start if words[start - 1 : start] not in (["a"], ["an"]) else 0
    n, links = start, set()
    while n and words[n - 1].lower() in LINKS:
        n -= 1
        links.add(words[n].lower())
    role = bool(n) and words[n - 1].lower() in FONT_ROLES
    return end - start if "in" in links and (role or links & TYPE) else 0


def recolor(style, ground, frame, colors):
    """A direction's colors with those of the brief in their places: the style, page and frame
    colors, and what was done. Text has to stay easy to read, so a color that would be too
    faint for it goes to the rules, and a page that is too dark for it is left out."""
    style = dict(style)
    pages = dict(ground=ground, paper=style["paper"])
    done, left = {}, []

    def faint(code, role, backgrounds):
        return min(contrast(code, b) for b in backgrounds) < LEGIBLE[role]

    for role in ("ground", "paper"):
        code = colors.get(role)
        if code and any(faint("#1A1A1A", r, [code]) for r in LEGIBLE):
            left.append(f"{code} is too dark for the {PARTS[role]}. Text is printed dark on light.")
        elif code:
            pages[role] = done[role] = code
    backgrounds = [*pages.values(), "#FFFFFF"]
    for role in LEGIBLE:
        code = colors.get(role)
        if not code:
            continue
        if not faint(code, role, backgrounds):
            style[role] = done[role] = code
        elif role != "ink" and "rule" not in colors and "rule" not in done:
            style["rule"] = done["rule"] = code
            left.append(f"{code} is too pale for the {PARTS[role]}, so the rules have it.")
        else:
            left.append(f"{code} is too pale for the {PARTS[role]} and is not used.")
    for role in LEGIBLE:
        if role not in done and faint(style[role], role, backgrounds):
            style[role] = darker(style[role], lambda c, r=role: not faint(c, r, backgrounds))
            verb = "is" if role == "ink" else "are"
            left.append(f"The {PARTS[role]} {verb} darker than usual, to stay clear on the page.")
    if "rule" in colors:
        style["rule"] = done["rule"] = colors["rule"]
    if "frame" in colors:
        frame = done["frame"] = colors["frame"]
    style["paper"] = pages["paper"]
    said = ", ".join(f"{part} {done[role]}" for role, part in PARTS.items() if role in done)
    return style, pages["ground"], frame, [f"Colors from the brief: {said}"] * bool(said) + left


def darker(code, passes):
    """The first shade of a color toward black that passes."""
    rgb = bytes.fromhex(code[1:])
    shades = ("#%02X%02X%02X" % tuple(round(v * n / 20) for v in rgb) for n in range(20, -1, -1))
    return next(shade for shade in shades if passes(shade))
