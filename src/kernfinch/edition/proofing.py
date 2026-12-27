"""Proofing reports: unknown words and the words broken across lines."""

import re
from collections import Counter, defaultdict
from functools import lru_cache
from unicodedata import combining, normalize

from ..model import require
from .boxes import passages, rich
from .source import LINK, NOTE, REF
from .type import plain

WORD = re.compile(r"[^\W\d_](?:[^\W\d_]|['’](?=[^\W\d_]))*")
# British spellings that differ from American ones in a regular way, tried in turn.
BRITISH = [
    (r"our(s|ed|ing|ful|less|ite|ites|able)?$", r"or\1"),
    (r"is(e|ed|es|ing|er|ers|ation|ations|able)$", r"iz\1"),
    (r"ys(e|ed|es|ing)$", r"yz\1"),
    (r"tre(s)?$", r"ter\1"),
    (r"bre(s)?$", r"ber\1"),
    (r"ould(s|ed|ing|er|ers|y)?$", r"old\1"),
    (r"([aeiou])ll(ed|ing|er|ers)$", r"\1l\2"),
    (r"ogue(s)?$", r"og\1"),
    (r"ence(s)?$", r"ense\1"),
    (r"ae", "e"),
    (r"oe", "e"),
    (r"grey", "gray"),
    (r"^sceptic", "skeptic"),
    (r"^programme(s)?$", r"program\1"),
    (r"^moult(s|ed|ing)?$", r"molt\1"),
    (r"^draught(s|y)?$", r"draft\1"),
]
# Contractions the dictionary lacks, such as might've and that'll, and parts of hyphenated
# words that are not words alone: pre-existing, matter-of-factly.
CONTRACTION = re.compile(r"(.+)'(?:ve|ll|d|re)$", re.I)
# French and Italian words that lose their last vowel before another: "l'eau", "jusqu'au".
ELISION = re.compile(
    r"(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu|quoiqu|presqu|quelqu|dell|nell|all|sull|un)'(.+)", re.I
)
PARTS = {"anti", "co", "ex", "factly", "mid", "multi", "non", "pre", "re", "semi", "un"}
# Web and email addresses, which are not words to check.
ADDRESS = re.compile(
    r"(?:https?://|www\.)\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|co|uk|gov|edu|info|dev|app)\b(?:/\S*)?",
    re.I,
)
PLACES = (
    "body",
    "bullet",
    "number",
    "quote",
    "dm",
    "guide",
    "aside",
    "read-aloud",
    "bargain",
    "verse",
)


@lru_cache(4)
def checker(language):
    from spellchecker import SpellChecker

    return SpellChecker(language=language, distance=1)


def language_of(design):
    """The spelling language: set, off, or taken from the hyphenation language."""
    from spellchecker import SpellChecker

    choice = design.spelling_language
    if choice == "off":
        return None
    code = design.hyphen_language if choice == "auto" else choice
    base = code.split("_")[0].lower()
    require(
        choice == "auto" or base in SpellChecker.languages(),
        "spelling",
        "No spelling dictionary for this language",
        language=choice,
        available=sorted(SpellChecker.languages()),
    )
    if base not in SpellChecker.languages():
        return None
    return base, code.lower() == "en_gb"


def texts(block):
    """The manuscript text of a block that the spelling check reads."""
    if block.kind == "table":
        return [cell for row in block.body for cell in row]
    if block.kind == "tabs":
        return [field for line in block.body for field in line.split("\t")]
    if rich(block):
        return passages(block)
    if block.kind == "footnote" or block.kind in PLACES:
        return block.body if block.body else [block.text]
    if block.kind in ("h2", "h3", "section"):
        return [block.text]
    if block.kind == "art":
        # The caption; a lead-in in bold is part of it.
        return block.body
    return []


def acronym(word):
    """Capitals, or capitals with a plural s: NPC, NPCs, DCs. Not "As" or "Is"."""
    return len(word) > 1 and (
        word.isupper() or len(word) > 2 and word[:-1].isupper() and word[-1] == "s"
    )


def american_form(spell, word):
    """The American spelling of a word the dictionary knows only in that spelling."""
    if spell.known([word]):
        return None
    for pattern, american in BRITISH:
        other = re.sub(pattern, american, word)
        if other != word and spell.known([other]):
            return other
    return None


def known(spell, word, british):
    if spell.known([word.lower()]):
        return True
    if contraction := CONTRACTION.fullmatch(word):
        return known(spell, contraction[1], british)
    if elision := ELISION.fullmatch(word.replace("’", "'")):
        return len(elision[1]) < 2 or known(spell, elision[1], british)
    if "œ" in word.lower():
        # The dictionaries spell "cœur" without the ligature.
        return known(spell, word.lower().replace("œ", "oe"), british)
    if british:
        low = word.lower()
        for pattern, american in BRITISH:
            other = re.sub(pattern, american, low)
            if other != low and spell.known([other]):
                return True
    return False


def bare(word):
    return "".join(c for c in normalize("NFD", word) if not combining(c))


def suggestion(spell, word):
    """The likeliest spelling: one that differs only in its accents, else the most frequent.
    The dictionary's own choice between equals changes from run to run. Take the first."""
    found = spell.candidates(word) or ()
    accents = [c for c in found if bare(c) == bare(word)]
    return min(accents or found, key=lambda c: (-spell[c], c), default=None)


def spelling(e):
    """Words not in the dictionary or the book's own word list, with their pages."""
    chosen = language_of(e.d)
    if not chosen:
        return dict(language=None, words=[], names=[])
    language, british = chosen
    spell = checker(language)
    accepted = {w.casefold() for w in e.d.spelling_words}
    found = defaultdict(lambda: dict(count=0, pages=set()))
    used = Counter()
    for _, _, blocks in e.s.chapters:
        for b in blocks:
            pages = e.sources.get(b.src, [])
            for text in texts(b):
                text = plain(NOTE.sub(" ", LINK.sub(r"\1", REF.sub(" ", text))))
                text = ADDRESS.sub(" ", text)
                for m in WORD.finditer(text):
                    word = m[0].replace("’", "'")
                    core = re.sub(r"'s$", "", word)
                    if language in ("fr", "it") and (elision := ELISION.fullmatch(core)):
                        core = elision[1]  # "d'Adela" is the name Adela.
                    used[core.lower()] += 1
                    joined = "-" in (text[m.start() - 1 : m.start()], text[m.end() : m.end() + 1])
                    if joined and core.lower() in PARTS:
                        continue
                    if (
                        len(core) < 2
                        or core.casefold() in accepted
                        or word.casefold() in accepted
                        or acronym(core)
                        or known(spell, core, british)
                    ):
                        continue
                    entry = found[core]
                    entry["count"] += 1
                    entry["pages"].update(pages)
    words, names = [], []
    for word, entry in sorted(found.items(), key=lambda kv: (kv[0].casefold(), kv[0])):
        row = dict(word=word, count=entry["count"], pages=sorted(entry["pages"]))
        if word[0].isupper():
            names.append(row)
        else:
            guess = suggestion(spell, word.lower())
            if guess and guess != word.lower():
                row["suggestion"] = guess
            words.append(row)
    out = dict(language="en_GB" if british else language, words=words, names=names)
    if len(words) > 50 and len(words) > 0.1 * len(used):
        out["note"] = (
            "The installed dictionary lacks many ordinary words in this language, so most "
            "of this list is likely correct. Use it only as a rough guide"
        )
    if language == "en":
        # Words the book spells both ways, such as colour and color.
        out["mixed"] = [
            dict(british=word, british_count=used[word], american=other, american_count=used[other])
            for word in sorted(used)
            if (other := american_form(spell, word)) and other in used
        ]
    return out


def hyphenation(e):
    """Every word broken at the end of a line, joined as it was broken."""
    lines = [
        (p.number, op)
        for p in e.pages
        for op in p.box.ops
        if op[0] == "line" and op[6] and op[2] >= e.d.top - 1
    ]
    breaks = []
    for (page, op), (_, after) in zip(lines, lines[1:]):
        last = op[6][-1][2]
        if not re.search(r"[^\W\d_]-$", last) or not WORD.match(after[6][0][2]):
            continue
        tail = WORD.match(after[6][0][2])[0]
        head = WORD.findall(last)
        breaks.append(dict(page=page, word=(head[-1] if head else last) + "-" + tail))
    return breaks
