"""Render word-level exceptions in their actual PDF pages for offline proofreading."""

import json
from pathlib import Path

import pypdfium2 as pdfium

from kernfinch.branding import branded

from ..model import require
from ..output import LOCK


def make(folder, original, candidate, rows):
    with LOCK:
        dimensions = []
        for side, path in enumerate([original, candidate], 1):
            sizes = {}
            numbers = {row[side][0] for row in rows if row[side]}
            with pdfium.PdfDocument(path) as doc:
                for n in sorted(numbers):
                    page = doc[n - 1]
                    w, h = page.get_size()
                    require(0 < max(w, h) < 15000, "page", "Unsupported page size")
                    sizes[n] = [round(w, 3), round(h, 3)]
                    bitmap = page.render(scale=min(2.3, 1500 / max(w, h)))
                    bitmap.to_pil().convert("RGB").save(
                        folder / f"proof-{side}-{n}.webp", quality=91, method=1
                    )
                    bitmap.close()
                    page.close()
            dimensions.append(sizes)
        data = json.dumps(dict(sizes=dimensions, rows=rows), separators=(",", ":")).replace(
            "<", "\\u003c"
        )
        (folder / "visual.html").write_text(
            branded(Path(__file__).with_name("visual.html")).replace("/*DATA*/", data),
            encoding="utf-8",
            newline="\n",
        )
