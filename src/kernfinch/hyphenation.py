"""Dictionary hyphenation shared by the core compositor and the edition pipeline."""

import re
from functools import lru_cache

import pyphen

from .model import require

# Letters, with apostrophes inside the word. Punctuation around a word is kept whole.
WORD = re.compile(r"^(\W*)([^\W\d_](?:[^\W\d_]|['’])*[^\W\d_])(\W*)$")


class Hyphenator:
    """Break points from Pyphen, overridden by explicit exceptions such as 'har-bour'."""

    def __init__(self, language="en_US", exceptions=None):
        # French and Spanish have one dictionary each, so "fr_FR" and "fr_CA" use "fr".
        asked, general = language, re.split("[_-]", language)[0].lower()
        language = language if language in pyphen.LANGUAGES else general
        require(
            language in pyphen.LANGUAGES,
            "language",
            "No installed hyphenation dictionary",
            language=asked,
        )
        self.dic = pyphen.Pyphen(lang=language, left=3, right=3)
        self.fine_dic = pyphen.Pyphen(lang=language, left=2, right=3)
        self.exceptions = {
            word.casefold(): [
                j - i for i, j in enumerate([n for n, c in enumerate(value) if c == "-"])
            ]
            for word, value in (exceptions or {}).items()
        }

    def divisions(self, word, fine=False):
        if word.casefold() in self.exceptions:
            return self.exceptions[word.casefold()]
        return (self.fine_dic if fine else self.dic).positions(word)

    def pieces(self, token, shortest=6):
        """Split one space-free token at its break points. Leading and trailing
        punctuation stays on the first and last piece; joined, the pieces are the token."""
        match = WORD.match(token)
        if not match or len(match[2]) < shortest:
            return [token]
        lead, word, tail = match.groups()
        cuts = [0, *self.divisions(word), len(word)]
        parts = [word[a:b] for a, b in zip(cuts, cuts[1:])]
        parts[0] = lead + parts[0]
        parts[-1] += tail  # The same piece when the word has no division.
        return parts


@lru_cache(8)
def hyphenator(language="en_US"):
    return Hyphenator(language)
