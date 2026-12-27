"""Imprint guidelines, proof impact and portable project-independent brand kits."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from ..fonts import BUNDLED
from ..model import digest, require, strict_load
from ..output import LOCK
from .brandfonts import inventory
from .brands import COLORS, Brand, Selection, audit, decode_logo
from .printpdf import compose_edition, produce
from .revisions import snapshot


def earlier(path):
    """The report.json of an edition built before, to compare a new one with."""
    path = Path(path)
    report = strict_load(path.read_bytes(), path.name)
    kinds = dict(anchor_pages=dict, page_count=int, typography=dict, design=dict)
    require(
        isinstance(report, dict)
        and all(isinstance(report.get(k), kind) for k, kind in kinds.items())
        and "flagged_lines" in report["typography"],
        "report",
        f"{path.name} is not the report.json of a built edition",
        file=path.name,
    )
    return report


def compare(original, after):
    before, now = original["anchor_pages"], after["anchor_pages"]
    moved = {
        k: [before.get(k), now.get(k)]
        for k in sorted(before.keys() | now.keys())
        if before.get(k) != now.get(k)
    }
    return dict(
        before=original["page_count"],
        pages=after["page_count"],
        moved=moved,
        flags_before=original["typography"]["flagged_lines"],
        flags=after["typography"]["flagged_lines"],
        issues=after["issues"],
        revision=after["revision"],
        low_resolution=after["below_300_ppi"],
    )


def evaluate(root, selection, baseline=None):
    if baseline is None:
        base, original = compose_edition(root)
        baseline = snapshot(base, original)
    e, r = compose_edition(root, selection.patch())
    previous = baseline["report"]
    details = compare(previous, r)
    details["audit"] = audit(r, selection.brand, selection.mode)
    details["faces"] = e.t.face_info
    details["base_revision"] = previous["revision"]
    before, after = baseline["pages"], snapshot(e, r)["pages"]
    different = previous.get("brand", {}).get("ground", "#FFFFFF") != selection.brand.ground
    replaced_marks = {a["page"] for a in r["art"] if a["key"] == "logo" and r["brand"]["logo"]}
    details["changed"] = [
        i + 1
        for i in range(max(len(before), len(after)))
        if different or i + 1 in replaced_marks or before[i : i + 1] != after[i : i + 1]
    ]
    details["review"] = digest([selection.patch(), details])
    return e, r, details


def palette(b, icc=None):
    st = b.hierarchy().layers()[-1]
    colors = {k: getattr(st, k) for k in COLORS}
    colors.update(ground=b.ground, frame=b.frame)
    result = {"hex": colors, "rgb": {k: list(bytes.fromhex(c[1:])) for k, c in colors.items()}}
    if icc:
        from .color import PressColor

        p = PressColor(icc)
        result["cmyk_percent"] = {
            k: [
                round(100 * v / 255, 1)
                for v in p.separate(Image.new("RGB", (1, 1), rgb)).getpixel((0, 0))
            ]
            for k, rgb in result["rgb"].items()
        }
        result["profile"] = p.report()
    return result


def lacking(text, font):
    """The letters of a text that a guide font cannot draw. It would print empty boxes."""
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    return [ch for ch in text if not ch.isspace() and not glyphs.get(ord(ch))]


def readable(text, field, font="KFBody"):
    """A guide font that has every letter of the text: the one asked for, or the body font."""
    if font != "KFBody" and not lacking(text, font):
        return font
    gaps = lacking(text, "KFBody")
    require(
        not gaps,
        "glyph",
        "The brand guide has no font with this letter. Spell the text without it",
        field=field,
        letter=gaps[0] if gaps else None,
        unicode=ord(gaps[0]) if gaps else None,
    )
    return "KFBody"


def guide(b, swatches=None, actual=None):
    """Vector letter-size guide. Flow lengthy notes to a fresh page."""
    swatches = swatches or palette(b)
    sw = swatches["hex"]
    st = b.hierarchy().layers()[-1]
    buf = BytesIO()
    for role, file in [
        ("KFBody", "Spectral-Regular.ttf"),
        ("KFHead", "DMSerifDisplay-Regular.ttf"),
    ]:
        if role not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(role, str(BUNDLED / file)))
    c = Canvas(buf, pagesize=(612, 792), invariant=True, initialFontName="KFBody")
    c.setTitle(b.imprint + " | Brand guide")

    def line(x, y, label, font="KFBody", size=11, color=st.ink, max_width=510, field=None):
        font = readable(label, field, font)
        width = pdfmetrics.stringWidth(label, font, size)
        c.setFont(font, size * min(1, max_width / max(width, 1)))
        c.setFillColor(HexColor(color))
        c.drawString(x, y, label)

    def start():
        c.setFillColor(HexColor(b.ground))
        c.rect(0, 0, 612, 792, stroke=0, fill=1)
        line(
            46, 748, "K E R N F I N C H     /     B R A N D   S T U D I O", size=9, color=st.accent
        )
        line(
            430,
            748,
            ("APPROVED" if b.approved else "DRAFT") + "     /     v" + str(b.version),
            size=9,
        )
        line(46, 30, "Identity     " + b.fingerprint()[:22], size=9)
        line(522, 30, str(c.getPageNumber()).zfill(2), size=10)

    start()
    line(46, 690, b.imprint, "KFHead", 32, st.headings, 370 if b.logo else 518, "imprint")
    line(46, 663, st.name, size=15, field="style name")
    if b.logo:
        pad = b.logo.clear_pt
        c.drawImage(
            ImageReader(BytesIO(decode_logo(b.logo.png))),
            432,
            662,
            width=136,
            height=52,
            mask="auto",
            preserveAspectRatio=True,
        )
    for i, (k, value) in enumerate(sw.items()):
        x = 46 + 75 * i
        c.setFillColor(HexColor(value))
        c.setStrokeColor(HexColor("#c8c8c8"))
        c.setLineWidth(0.35)
        c.rect(x, 575, 68, 52, stroke=1, fill=1)
        line(x, 556, k.upper(), size=8)
        line(x, 541, value, size=10)
    y = 505

    def section(title, body):
        nonlocal y
        if not body:
            return
        readable(body, title.lower())
        part = Paragraph(
            escape(body),
            ParagraphStyle(
                "text",
                fontName="KFBody",
                fontSize=11.2,
                leading=15,
                textColor=HexColor(st.ink),
                splitLongWords=True,
            ),
        )
        h = part.wrap(513, 685)[1]
        if y - h < 72:
            c.showPage()
            start()
            y = 701
        line(46, y, title.upper(), "KFBody", 10, st.accent)
        part.drawOn(c, 46, y - h - 7)
        y -= h + 29

    names = actual or {}
    body = names.get("r", {}).get("name", st.body_font)
    display = names.get("display", {}).get("name", body if st.display() == "body" else st.display())
    section(
        "Typography",
        f"Preferred pairing · {b.preferred_body} and {b.preferred_display}. Proof pairing · {body} and {display}. Title {st.title:g} pt, body {st.scale:.0%}, leading {st.leading:.0%}.",
    )
    section(
        "Layout",
        f"{b.grid} Margin adjustment {st.measure:g} pt. Captions use {st.caption.replace('_', ' ')}. Figures use {st.figures}.",
    )
    section("Art direction", b.imagery)
    section("Details", b.decoration)
    section(
        "Use of the mark",
        f"Clear space {pad:g} pt. Minimum width {b.logo.minimum_pt:g} pt. "
        + (
            "A reverse variant is supplied."
            if b.logo.reverse
            else "Use the primary mark on light paper."
        )
        if b.logo
        else "Use the imprint name until a mark is supplied.",
    )
    section(
        "Production",
        "Locked fields · "
        + (", ".join(b.locks) or "None")
        + ". "
        + (
            "See palette.json for the profile and CMYK separations."
            if "profile" in swatches
            else "RGB reference. Supply the printer profile to calculate CMYK values."
        ),
    )
    c.save()
    return buf.getvalue()


def write(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def kit(brand, out, root=None, mode="full", icc=None, approve=None, baseline=None):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new version folder")
    require(
        approve is None or (root and approve and mode == "full"),
        "approval",
        "Approve a complete identity on a proof project",
    )
    require(root or not baseline, "report", "Comparing with an earlier report needs --root")
    baseline = earlier(baseline) if baseline else None
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "kit"
        stage.mkdir()
        b = brand
        selection = Selection(brand=b, mode=mode)
        impact = None
        if root:
            _, report, impact = evaluate(root, selection)
            if approve:
                require(
                    approve == impact["review"]
                    and impact["audit"]["ok"]
                    and not impact["issues"]
                    and not impact["flags"]
                    and not impact["low_resolution"],
                    "approval",
                    "Review this exact project and design first",
                )
                b = Brand.model_validate({**b.model_dump(), "approved": b.fingerprint()})
                selection = Selection(brand=b, mode=mode)
                reviewed = impact
                _, report, impact = evaluate(root, selection)
                require(
                    all(
                        impact[k] == reviewed[k]
                        for k in (
                            "base_revision",
                            "faces",
                            "pages",
                            "issues",
                            "flags",
                            "moved",
                            "low_resolution",
                            "changed",
                        )
                    ),
                    "stale",
                    "Book or fonts changed during approval",
                )
                impact["approved_review"] = approve
            produce(root, stage / "edition", design=selection.patch())
            built = json.loads((stage / "edition/report.json").read_bytes())
            require(built["revision"] == report["revision"], "stale", "Source changed during proof")
            if baseline:
                impact["comparison"] = compare(baseline, built)
            write(stage / "impact.json", impact)
        pal = palette(b, icc)
        write(stage / "palette.json", pal)
        write(stage / "fonts.json", inventory(b, root))
        write(stage / "brand.json", b.model_dump())
        write(stage / "design.json", selection.patch())
        if b.logo:
            (stage / "primary.png").write_bytes(decode_logo(b.logo.png))
            if b.logo.reverse:
                (stage / "reverse.png").write_bytes(decode_logo(b.logo.reverse))
        (stage / "guidelines.pdf").write_bytes(guide(b, pal, impact["faces"] if impact else None))
        manifest = dict(
            brand=b.fingerprint(),
            approved=b.approved,
            files={
                f.relative_to(stage).as_posix(): digest(f.read_bytes())
                for f in sorted(stage.rglob("*"))
                if f.is_file()
            },
        )
        write(stage / "manifest.json", manifest)
        require(not out.exists() and not out.is_symlink(), "exists", "Output appeared during proof")
        stage.rename(out)
    return dict(
        ok=True, path=str(out), sha256=b.fingerprint(), impact=impact, approved=bool(b.approved)
    )


def verify_kit(path):
    root = Path(path).resolve()
    m = strict_load((root / "manifest.json").read_bytes())
    files = m["files"]
    require(
        isinstance(files, dict)
        and {"design.json", "brand.json", "guidelines.pdf", "palette.json", "fonts.json"}
        <= files.keys(),
        "kit",
        "Incomplete kit",
    )
    for name, expected in files.items():
        f = root / name
        require(
            f.resolve().is_relative_to(root)
            and f.is_file()
            and not f.is_symlink()
            and digest(f.read_bytes()) == expected,
            "kit",
            "Kit file missing or changed",
            file=name,
        )
    b = Brand.model_validate(strict_load((root / "brand.json").read_bytes()))
    chosen = Selection.model_validate(strict_load((root / "design.json").read_bytes()))
    require(
        b == chosen.brand and b.fingerprint() == m["brand"] and b.approved == m["approved"],
        "kit",
        "Brand identity mismatch",
    )
    return dict(
        ok=True, imprint=b.imprint, version=b.version, approved=bool(b.approved), files=len(files)
    )
