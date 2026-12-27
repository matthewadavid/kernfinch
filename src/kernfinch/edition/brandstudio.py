"""Render true book samples and serve private, revision-guarded Brand Studio requests."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from pydantic import ValidationError

from ..branding import branded
from ..failures import unfit
from ..model import LayoutError, require
from ..output import LOCK
from .brandbook import evaluate, guide
from .brandfonts import inventory
from .brands import Brand, Mark, Selection, catalog, propose
from .printpdf import compose_edition, draw
from .revisions import snapshot


def gallery(root, out, pages, brands=None, suggestions=None):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh studio directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "studio"
        stage.mkdir()
        base, r = compose_edition(root)
        require(
            1 <= len(pages) <= 16 and all(1 <= n <= len(base.pages) for n in pages),
            "page",
            "Select up to 16 pages in this book",
        )
        baseline = snapshot(base, r)
        library = brands or catalog()
        if suggestions:
            library = {
                f"idea{i}": Brand.model_validate(s["brand"])
                for i, s in enumerate(suggestions["directions"])
            }
        data = dict(
            title=r["title"],
            count=len(base.pages),
            revision=r["revision"],
            pages=pages,
            items=[],
            evidence=(suggestions or {}).get("evidence", {}),
        )

        def render(e, page, name):
            buf = BytesIO()
            with TemporaryDirectory() as cache:
                draw(e, buf, Path(cache), only=page)
                with pdfium.PdfDocument(buf.getvalue()) as pdf:
                    bitmap = pdf[0].render(scale=1.65)
                    bitmap.to_pil().convert("RGB").save(stage / name, quality=92, method=2)
                    bitmap.close()

        for p in pages:
            render(base, p, f"source-base-{p}.webp")
        for i, (key, b) in enumerate(library.items()):
            item = dict(
                key=key,
                brand=b.model_dump(),
                fonts=inventory(b, root),
                samples={},
                reason=reasons(suggestions["directions"][i]) if suggestions else [],
            )
            try:
                e, report, info = evaluate(root, Selection(brand=b), baseline)
                item["impact"] = info
                (stage / f"guide-{i}.pdf").write_bytes(guide(b, actual=e.t.face_info))
                for p in pages:
                    anchors = r["pages"][p - 1]["anchors"]
                    source = next(
                        (k for k, nums in r["sources"].items() if nums and nums[0] == p), None
                    )
                    n = next(
                        (report["anchor_pages"][a] for a in anchors if a in report["anchor_pages"]),
                        None,
                    )
                    n = n or (report["sources"].get(source) or [min(p, len(e.pages))])[0]
                    item["samples"][p] = n
                    render(e, n, f"source-{i}-{p}.webp")
            except (LayoutError, ValidationError) as ex:
                item["error"] = ex.detail["message"] if isinstance(ex, LayoutError) else unfit(ex)
            data["items"].append(item)
        (stage / "revision.txt").write_text(r["revision"], encoding="utf-8", newline="\n")
        (stage / "studio.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n"
        )
        render_studio(stage, data)
        stage.rename(out)
    return dict(
        ok=all(not x.get("error") for x in data["items"]),
        path=str(out.resolve()),
        notes=(suggestions or {}).get("notes", []),
        results=[
            dict(
                imprint=x["brand"]["imprint"],
                pages=x.get("impact", {}).get("pages"),
                error=x.get("error"),
                font_notes=x.get("impact", {}).get("audit", {}).get("fonts", []),
            )
            for x in data["items"]
        ],
    )


def render_studio(folder, data):
    html = branded(Path(__file__).with_name("brandstudio.html"))
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    (folder / "index.html").write_text(
        html.replace("/*DATA*/", payload), encoding="utf-8", newline="\n"
    )


def reasons(row):
    """Why a direction was proposed, and what it is not for."""
    return row["reason"] + ([f"Not for: {row['avoid']}"] if row.get("avoid") else [])


def live(root, revision, body):
    with LOCK:
        require(body.get("revision") == revision, "stale", "Refresh Brand Studio")
        action = body["action"]
        if action == "suggest":
            mark = Mark.model_validate(body["logo"]) if body.get("logo") else None
            return "application/json", json.dumps(
                propose(body["brief"], body.get("name"), mark, root=root)
            ).encode()
        selection = Selection.model_validate(body["selection"])
        e, r, info = evaluate(root, selection)
        require(info["base_revision"] == revision, "stale", "Source changed. Rebuild Brand Studio.")
        if action == "guide":
            return "application/pdf", guide(selection.brand, actual=info["faces"])
        require(action == "impact", "brand", "Invalid Brand Studio action")
        return "application/json", json.dumps(info).encode()
