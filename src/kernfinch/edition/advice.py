"""Which style suits a request in plain words, how well, and what it should not be used for.

The word lists stand beside each style in imprints.json. A pair with a hyphen, such as
"space-opera", is two words that belong together.

- words: they point to the style by themselves
- hints: they fit the style, but fit others too
- against: they speak against it
- avoid: what the style is not for, as a phrase for people
"""

import math
import re
import unicodedata

NOT = {"no", "not", "without", "never", "avoid", "isn", "nothing", "non"}
# A denial reaches over these: "not too scary", "not a children's book".
OVER = {"a", "an", "any", "the", "too", "very", "really", "at", "all", "be", "t", "for", "s", "or"}
# After these, a request names its subject: "a memoir about ships".
TURN = {"about", "on", "from", "with", "where", "who", "whose", "when", "that", "which", "set"}
BOOKS = {"book", "novel", "novella", "memoir", "story", "manual", "textbook", "workbook", "guide"}
BOOKS |= {"cookbook", "poem", "catalog", "catalogue", "biography", "thriller", "romance"}
AGES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split()
AGE = re.compile(
    r"\b(\d{1,2}|" + "|".join(AGES) + r")(?:\s*(?:-|–|to|and)\s*\w+)?[\s-]*years?[\s-]*old"
)
AGED = re.compile(r"\bage[sd]?\s+(\d{1,2}|" + "|".join(AGES) + r")\b")

PIECES = {
    "magazine": "magazine",
    "newsletter": "newsletter bulletin",
    "flyer": "flyer flier leaflet handbill",
    "poster": "poster",
    "handout": "handout worksheet factsheet fact-sheet cheat-sheet",
    "brochure": "brochure trifold tri-fold pamphlet",
    "menu": "menu",
    "postcard": "postcard",
}


ODD = {"children": "child", "women": "woman", "men": "man", "wolves": "wolf", "mice": "mouse"}


def stem(word):
    """One form for a word and its plural."""
    if word in ODD:
        return ODD[word]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def forms(said):
    """The entries of a word list in the form that requests are read in."""
    return {"-".join(map(stem, entry.split("-"))) for entry in (said or "").split()}


def terms(brief, skip=()):
    """The words and pairs of a request. Each has its spelling and whether it stands in the
    part that says what the thing is, before its subject. Denied words are left out."""
    text = unicodedata.normalize("NFKD", brief).lower()
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).replace("&", "n")
    text = re.sub(r"['’](?=s\b)", " ", text)
    found, head = {}, True
    for part in re.split(r"[.,;:!?()\n]+", text):
        denied, last = False, None
        for word in re.findall(r"[a-z]+|\d{4}s?", part):
            if word in NOT:
                denied, last = True, None
                continue
            if word in {"but", "just", "only", "more"}:
                denied, last = False, None
                continue
            if word in TURN and found:
                head = False
            if denied:
                denied = word in OVER
                continue
            key = stem(word)
            if key not in skip and word not in skip:
                found.setdefault(key, (word, head))
                if last:
                    found.setdefault(f"{last[0]}-{key}", (f"{last[1]} {word}", head))
            last = key, word
    for pattern in (AGE, AGED):
        for m in pattern.finditer(text):
            age = int(m[1]) if m[1].isdigit() else AGES.index(m[1]) + 1
            if age <= 17:
                found.setdefault("child" if age <= 12 else "teen", (m[0], True))
    return found


def piece(brief):
    """The kind of print piece that a request asks for, or None for a book."""
    found = terms(brief)
    lists = {kind: forms(said) for kind, said in PIECES.items()}
    named = {kind: [found[w] for w in sorted(said & set(found))] for kind, said in lists.items()}
    for kind, places in named.items():
        if any(head for _, head in places):
            return kind
    if any(word in found and found[word][1] for word in BOOKS):
        return None
    return next((kind for kind, places in named.items() if places), None)


def score(brief, rows, skip=()):
    """Points and the matching words for each style, by its key."""
    found = terms(brief, skip)
    lists = {
        key: {name: forms(row.get(name)) for name in ("words", "hints", "against")}
        for key, row in rows.items()
    }
    shared = {}
    for row in lists.values():
        for word in row["words"]:
            shared[word] = shared.get(word, 0) + 1
    out = {}
    for key, row in lists.items():
        total, hits, against = 0.0, [], []
        for word, (spelled, head) in found.items():
            weight = 1.5 if head else 1.0
            if word in row["words"]:
                total += weight * 4 / math.sqrt(shared[word])
                hits.append(spelled)
            elif word in row["hints"]:
                total += weight
                hits.append(spelled)
            if word in row["against"]:
                total -= 4
                against.append(spelled)
        out[key] = dict(points=total, hits=sorted(set(hits)), against=sorted(set(against)))
    return out
