"""Offline visual catalog with optional local manuscript proofing."""

import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..branding import branded
from ..model import require
from ..output import LOCK, proof, raster
from .brands import catalog
from .printpdf import compose_edition, produce
from .publication import review
from .sheets import build, sample, sheet_choices
from .templates import COLLECTIONS, Plan, library, part_choices


def data(root=None, brands=None):
    templates = library()
    rows = []
    for k, t in templates.items():
        thumb = Path(__file__).with_name("previews") / (k + ".webp")
        rows.append(
            dict(
                template=t.model_dump(),
                preview=base64.b64encode(thumb.read_bytes()).decode(),
                sample=None if t.parts else sample(t),
            )
        )
    info = {}
    if root:
        _, r = compose_edition(root)
        info = dict(
            revision=r["revision"],
            title=r["title"],
            count=r["page_count"],
            sections=list(r["outline"]),
        )
    return dict(
        project=info,
        items=rows,
        collections=COLLECTIONS,
        brands=[b.model_dump() for b in (brands or catalog()).values()],
        components=part_choices(),
        choices=sheet_choices(),
    )


def gallery(out, root=None, brands=None):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose an unused library folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "library"
        stage.mkdir()
        info = data(root, brands)
        html = branded(Path(__file__).with_name("templates.html"))
        payload = json.dumps(info, ensure_ascii=False).replace("<", "\\u003c")
        (stage / "index.html").write_text(
            html.replace("/*DATA*/", payload), encoding="utf-8", newline="\n"
        )
        if root:
            (stage / "revision.txt").write_text(
                info["project"]["revision"], encoding="utf-8", newline="\n"
            )
            (stage / "templates.json").write_text(
                json.dumps(info["project"]), encoding="utf-8", newline="\n"
            )
        require(not out.exists() and not out.is_symlink(), "exists", "Destination changed")
        stage.rename(out)
    return dict(
        ok=True,
        templates=len(info["items"]),
        path=str((out / "index.html").resolve()),
        project=info["project"],
    )


def live(root, revision, body):
    with LOCK:
        require(body.get("revision") == revision, "stale", "Reopen this library")
        recipe = Plan.model_validate(body["design"])
        action = body["action"]
        require(action in ("proof", "export"), "template", "Choose a preview or export")
        require(
            compose_edition(root)[1]["revision"] == revision,
            "stale",
            "The manuscript changed. Generate a fresh library.",
        )
        if recipe.template.parts:
            if action == "export":
                with TemporaryDirectory() as tmp:
                    dest = Path(tmp) / "proof"
                    produce(root, dest, design={**recipe.patch(), "base_revision": revision})
                    return "application/pdf", (dest / "interior.pdf").read_bytes()
            e, _, report = review(recipe, root)
            page = body.get("page", 1)
            require(type(page) is int and page >= 1, "page", "Choose a page")
            page = min(page, len(e.pages))
            from io import BytesIO

            from .printpdf import draw

            with TemporaryDirectory() as temp:
                buf = BytesIO()
                draw(e, buf, Path(temp), only=page)
                image = raster(buf.getvalue(), 1, 1.42)
        else:
            sheet, report = build(recipe, body["sheet"], root)
            pdf, _ = proof(sheet)
            if action == "export":
                return "application/pdf", pdf
            image = raster(pdf, 1, min(1.5, 1100 / sheet.doc.width))
            page = 1
            report.update(ok=True, pages=1)
        return "application/json", json.dumps(
            dict(
                page=page,
                report=report,
                design=recipe.patch(),
                image=base64.b64encode(image).decode(),
            )
        ).encode()
