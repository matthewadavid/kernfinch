"""Publish complete native design studies and a portable three-column contact sheet."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from kernfinch.branding import branded

from ..model import require
from ..output import LOCK
from .printpdf import produce


def directions():
    common = dict(version="1.1", contour_wrap=True, subject_focus=True, page_balance=True)
    return {
        "heritage": dict(
            name="Heritage",
            description="Warm metalwork, small-cap captions and a traditional folio.",
            design=dict(**common, direction="heritage", caption_style="small_caps"),
        ),
        "nordic": dict(
            name="Nordic",
            description="Blue rules, heavy titles, outer folios and striped tables.",
            design=dict(
                **common,
                direction="nordic",
                gilt="#22576A",
                rule="#7199A5",
                accent="#155468",
                pale="#EAF2F4",
                caption_style="rubric",
                band_rows=True,
                outer_folios=True,
                title=20,
                features={"kern": True, "tnum": True, "lnum": True},
            ),
        ),
        "ember": dict(
            name="Ember",
            description="Centered italic titles, copper ornaments and oldstyle figures.",
            design=dict(
                **common,
                direction="ember",
                gilt="#82462F",
                rule="#AE7754",
                accent="#842F29",
                pale="#FFF3E4",
                caption_style="small_caps",
                caption_tracking=1.05,
                tab_colors=["#A46637", "#713124", "#97442D"],
                tab_width=7,
                band_rows=False,
                outer_folios=False,
                features={"kern": True, "onum": True},
            ),
        ),
    }


def explore(root, out, start=1):
    require(not out.exists() and not out.is_symlink(), "exists", "Use a new gallery folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    variants = directions()
    with LOCK, TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "gallery"
        stage.mkdir()
        common = None
        for key, v in variants.items():
            dest = stage / key
            produce(root, dest, design=v["design"])
            report = json.loads((dest / "report.json").read_text(encoding="utf-8"))
            inputs = {
                name: digest
                for name, digest in report["inputs"].items()
                if not name.startswith("art/")
            }
            if common is None:
                common = inputs
            require(inputs == common, "changed", "Sources changed during the design study")
            (dest / "design.json").write_text(
                json.dumps(v["design"], indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            critique = json.loads((dest / "critique.json").read_text(encoding="utf-8"))
            v.update(
                pages=critique["pages"],
                title=report["title"],
                flags=critique["review_pages"],
                anchors=report["anchor_pages"],
                revision=report["revision"],
                colors={k: report["design"][k] for k in ("accent", "gilt", "rule", "pale")},
            )
            with pdfium.PdfDocument(dest / "interior.pdf") as doc:
                for i in range(len(doc)):
                    pg = doc[i]
                    bitmap = pg.render(scale=min(1.75, 880 / pg.get_width()))
                    try:
                        bitmap.to_pil().save(dest / f"{i + 1}.webp", quality=91, method=1)
                    finally:
                        bitmap.close()
                        pg.close()
        total = max(len(v["pages"]) for v in variants.values())
        require(1 <= start <= total, "page", "Choose a page in the gallery")
        data = dict(variants=variants, start=start, count=total)
        template = branded(Path(__file__).with_name("explore.html"))
        (stage / "index.html").write_text(
            template.replace("/*DATA*/", json.dumps(data).replace("<", "\\u003c")),
            encoding="utf-8",
            newline="\n",
        )
        stage.rename(out)
    return dict(
        ok=True,
        viewer=str((out / "index.html").resolve()),
        directions={
            k: dict(pages=len(v["pages"]), review_pages=len(v["flags"]), revision=v["revision"])
            for k, v in variants.items()
        },
    )
