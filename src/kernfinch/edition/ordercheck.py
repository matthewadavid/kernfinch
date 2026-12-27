"""Second view on ambiguous Poppler row order. Preserve every raw flag."""

import subprocess
import unicodedata
from xml.etree import ElementTree as ET

from pypdf import PdfReader


def words(path, numbers):
    # Trim-relative coordinates. Adobe generally removes the proof bleed.
    doc = PdfReader(path)
    out = {}
    for n in numbers:
        if n > len(doc.pages):
            continue
        page = doc.pages[n - 1]
        box = page.trimbox
        x = float(box.left - page.mediabox.left)
        y = float(page.mediabox.top - box.top)
        data = subprocess.run(
            ["pdftotext", "-bbox", "-f", str(n), "-l", str(n), str(path), "-"],
            capture_output=True,
            check=True,
            timeout=30,
        )
        rows = []
        for el in ET.fromstring(data.stdout).iterfind(".//{*}word"):
            text = "".join(
                c for c in unicodedata.normalize("NFKC", el.text or "").casefold() if c.isalnum()
            )
            if text:
                rows.append(
                    (
                        float(el.get("xMin")) - x,
                        float(el.get("xMax")) - x,
                        (float(el.get("yMin")) + float(el.get("yMax"))) / 2 - y,
                        text,
                    )
                )
        out[n] = rows
    return out


def sequence(rows):
    lines = []
    for word in sorted(rows, key=lambda w: w[2]):
        if not lines or word[2] - lines[-1][0][2] > 2:
            lines.append([])
        lines[-1].append(word)
    return "".join(w[3] for line in lines for w in sorted(line))


def cuts(rows):
    right = None
    for left, end, _, _ in sorted(rows):
        if right is not None and left - right >= 4.5:
            yield 0, (left + right) / 2
        right = max(right, end) if right is not None else end
    ys = sorted(set(w[2] for w in rows))
    for gap, a, b in sorted(((b - a, a, b) for a, b in zip(ys, ys[1:])), reverse=True):
        if gap < 6:
            break
        yield 2, (a + b) / 2


def regions(a, b, depth=0):
    """Split only through shared gutters or line gaps. Never shuffle text to match."""
    if not a or not b:
        return 0
    if sequence(a) == sequence(b):
        return 1
    if depth >= 24:
        return 0
    # Select boundaries by geometry alone. They must leave content on both sides
    # in both proofs and conserve the entire letter count of each partition.
    for axis, threshold in cuts(a + b):
        first = [w for w in a if w[axis] < threshold]
        second = [w for w in b if w[axis] < threshold]
        if not (0 < len(first) < len(a) and 0 < len(second) < len(b)):
            continue
        if sum(len(w[3]) for w in first) != sum(len(w[3]) for w in second):
            continue
        left = regions(first, second, depth + 1)
        if not left:
            return 0
        right = regions(
            [w for w in a if w[axis] >= threshold],
            [w for w in b if w[axis] >= threshold],
            depth + 1,
        )
        return left + right if right else 0
    return 0


def evidence(folder, order):
    if order is None:
        return None
    matched = {}
    if order:
        try:
            a, b = (words(folder / name, order) for name in ("interior.pdf", "adobe.pdf"))
            for n in order:
                count = regions(a.get(n, []), b.get(n, []))
                if count:
                    matched[str(n)] = count
        except (ET.ParseError, ValueError, subprocess.SubprocessError, OSError):
            pass
    return dict(
        matching_regions=matched,
        unresolved=[n for n in order if str(n) not in matched],
        scope="Normalized letter and digit order within shared columns and bands. This does not verify assistive reading order, punctuation or PDF/UA.",
    )
