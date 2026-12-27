"""Produce native, page-linked samples for the portable style editor."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from pydantic import ValidationError

from kernfinch.branding import branded
from kernfinch.failures import unfit

from ..model import LayoutError, require
from ..output import LOCK
from .printpdf import compose_edition, draw
from .styles import library


def samples(root, folder, pages):
    base, report = compose_edition(root)
    require(
        1 <= len(pages) <= 16 and all(1 <= n <= len(base.pages) for n in pages),
        "page",
        "Choose one to sixteen existing physical pages",
    )
    data = dict(
        title=report["title"],
        revision=report["revision"],
        count=len(base.pages),
        items={},
        pages=pages,
        project=base.t.face_info["r"]["name"],
        current=report["design"].get("style"),
    )
    targets = {}
    for p in pages:
        pg = report["pages"][p - 1]
        targets[p] = (
            [a for a in pg["anchors"]],
            next((src for src, nums in report["sources"].items() if nums[0] == p), None),
        )
    for key, style in library().items():
        item = data["items"][key] = dict(style=style.model_dump(), samples={})
        try:
            e, r = (
                (base, report)
                if data["current"] == style.model_dump()
                else compose_edition(root, {"style": key, "base_revision": data["revision"]})
            )
            item.update(
                count=len(e.pages), check=r["style_check"], flags=r["typography"]["flagged_lines"]
            )
            for p, (anchors, src) in targets.items():
                n = (
                    r["anchor_pages"][anchors[0]]
                    if anchors
                    else r["sources"][src][0]
                    if src
                    else min(p, len(e.pages))
                )
                item["samples"][p] = n
                buf = BytesIO()
                with TemporaryDirectory() as cache:
                    draw(e, buf, Path(cache), only=n)
                    with pdfium.PdfDocument(buf.getvalue()) as doc:
                        page = doc[0]
                        bitmap = page.render(scale=1.8)
                        bitmap.to_pil().convert("RGB").save(
                            folder / f"source-{key}-{p}.webp", quality=92, method=2
                        )
                        bitmap.close()
                        page.close()
        except ValidationError as exc:
            item["error"] = unfit(exc)
        except LayoutError as exc:
            item["error"] = exc.detail["message"]
    return data


def render(folder, data):
    template = branded(Path(__file__).with_name("studio.html"))
    (folder / "index.html").write_text(
        template.replace("/*DATA*/", json.dumps(data).replace("<", "\\u003c")),
        encoding="utf-8",
        newline="\n",
    )
    (folder / "revision.txt").write_text(data["revision"], encoding="utf-8", newline="\n")


def gallery(root, out, pages):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new gallery directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "gallery"
        stage.mkdir()
        data = samples(root, stage, list(dict.fromkeys(pages)))
        render(stage, data)
        stage.rename(out)
    return dict(
        ok=True,
        output=str(out.resolve()),
        styles={k: v.get("count", v.get("error")) for k, v in data["items"].items()},
    )
