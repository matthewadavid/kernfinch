"""Measure text movement between two composed PDFs using distinct text samples."""

import argparse
import json
import unicodedata
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium

from kernfinch.comparison import read_text, sha

WIDTH = 48


def compact(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def pages(path):
    with pdfium.PdfDocument(path) as doc:
        return list(map(compact, read_text(path, doc)))


def locations(before, after):
    # Nonoverlapping samples from each original physical page. Short residual
    # fragments at the bottom have no vote. Never join adjacent pages.
    wanted = Counter(t[i : i + WIDTH] for t in before for i in range(0, len(t) - WIDTH + 1, WIDTH))

    def index(texts):
        seen = {}
        for pg, text in enumerate(texts, 1):
            for i in range(len(text) - WIDTH + 1):
                token = text[i : i + WIDTH]
                if token in wanted:
                    seen[token] = None if token in seen else pg
        return seen

    a = index(before)
    b = index(after)
    rows = []
    for token in wanted:
        if not a[token]:
            continue
        match = b.get(token)
        reason = (
            "missing"
            if token not in b
            else "ambiguous"
            if not match
            else "same"
            if match == a[token]
            else "moved"
        )
        rows.append(dict(original=a[token], candidate=match, status=reason))
    counts = Counter(r["status"] for r in rows)
    return dict(
        width=WIDTH,
        original_samples=sum(wanted.values()),
        unique_original=len(rows),
        same=counts["same"],
        moved=counts["moved"],
        ambiguous=counts["ambiguous"],
        missing=counts["missing"],
        within_one_page=sum(
            r["candidate"] is not None and abs(r["original"] - r["candidate"]) <= 1 for r in rows
        ),
        by_page=[
            dict(page=i, **Counter(r["status"] for r in rows if r["original"] == i))
            for i in range(1, len(before) + 1)
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    result = locations(pages(args.original), pages(args.candidate))
    print(
        json.dumps(
            dict(original=sha(args.original), candidate=sha(args.candidate), **result), indent=2
        )
    )


if __name__ == "__main__":
    main()
