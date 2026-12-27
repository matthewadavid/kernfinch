"""Export an offline reader and artwork review tied to a verified native digital edition."""

import base64
import json
import re
from contextlib import closing
from html import escape
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium

from ..model import digest, require
from ..output import LOCK
from .intent import blanks
from .publishing import verified
from .readiness import accessibility

TAGS = {
    "P": "p",
    "H1": "h1",
    "H2": "h2",
    "H3": "h3",
    "Table": "table",
    "TR": "tr",
    "TD": "td",
    "TH": "th",
    "L": "ul",
    "LI": "li",
    "Lbl": "span",
    "LBody": "span",
    "BlockQuote": "blockquote",
    "Note": "aside",
}


def markup(node):
    if isinstance(node, str):
        return escape(node)
    kind = node["role"]
    value = " ".join(markup(child) for child in node["parts"])
    label = escape(node.get("alt", ""))
    if kind == "Link":
        if "page" in node:
            href = f"#page-{int(node['page'])}"
        else:
            href = node.get("url", "")
            if not re.match(r"^https?://", href, re.I):
                return value or label
        return (
            f'<a href="{escape(href)}" aria-label="{label}" rel="noreferrer">{value or label}</a>'
        )
    if kind == "Figure":
        label = label or "Illustration awaiting a description"
        return f'<span role="img" aria-label="{label}" class="figure">{label}</span>'
    tag = TAGS.get(kind, "div")
    attr = ' scope="col"' if tag == "th" else ""
    block = f"<{tag}{attr}>{value}</{tag}>"
    return '<div class="scroll" tabindex="0">' + block + "</div>" if tag == "table" else block


def thumbnail(doc, n):
    with closing(doc[n - 1]) as page:
        scale = 540 / max(page.get_size())
        image = page.render(scale=scale)
        try:
            out = BytesIO()
            image.to_pil().convert("RGB").save(out, "JPEG", quality=88)
            return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
        finally:
            image.close()


def review_form(report, answers=None):
    art = report["illustration_review"]
    form = dict(
        format="kernfinch.review/1",
        proof=report["pdf_sha256"],
        revision=report["revision"],
        inventory=digest(art),
        notes={},
    )
    if answers is not None:
        require(
            isinstance(answers, dict)
            and {**answers, "notes": {}} == form
            and isinstance(answers.get("notes"), dict),
            "stale",
            "Responses belong to a different proof or image inventory",
        )
        for index, entry in answers["notes"].items():
            require(
                index in {str(j) for j in range(len(art["items"]))}
                and isinstance(entry, dict)
                and {"decision", "alt", "comment"}
                <= set(entry)
                <= {"decision", "alt", "comment", "approved", "replacement", "sha256"}
                and isinstance(entry.get("approved", False), bool)
                and entry["decision"] in ("review", "keep", "move", "replace", "omit")
                and all(
                    isinstance(v, str) and len(v) <= 2000
                    for k, v in entry.items()
                    if k != "approved"
                ),
                "response",
                "Invalid image review",
            )
        form = answers
    return form


def export(folder, out, answers=None):
    """Leave manuscript, evidence and approvals untouched. Resume only matching decisions."""
    folder, out = Path(folder), Path(out)
    with LOCK:
        files = ["interior.pdf", "report.json", "reading-order.json"]
        require(
            all((folder / n).is_file() and not (folder / n).is_symlink() for n in files),
            "proof",
            "Choose an intact native digital proof",
        )
        require(
            out.suffix.lower() == ".html" and not out.exists() and not out.is_symlink(),
            "exists",
            "Choose a new HTML file",
        )
        report = verified(folder)
        raw = (folder / "reading-order.json").read_bytes()
        require(
            digest(raw) == report.get("reading_order", {}).get("sha256"),
            "stale",
            "Reading copy has changed",
        )
        ordered = json.loads(raw)
        screen = accessibility(folder / "interior.pdf", blanks(report))
        require(
            screen["marked"]
            and len(ordered) == screen["pages"]
            and screen["sha256"] == report["pdf_sha256"],
            "proof",
            "Rebuild the tagged digital edition",
        )
        art = report["illustration_review"]
        form = review_form(report, answers)
        reader = []
        for n, content in enumerate(ordered, 1):
            body = (
                "".join(map(markup, content))
                or "<p>No tagged content. Check this page in the PDF.</p>"
            )
            reader.append(
                f'<section tabindex="-1" id="page-{n}" aria-label="Page {n}"><b class="folio">Page {n}</b>{body}</section>'
            )
        rows = []
        with pdfium.PdfDocument(folder / "interior.pdf") as doc:
            for i, r in enumerate(art["items"]):
                if r["status"] == "held":
                    rows.append(
                        f'<p class="held"><strong>{escape(r["file"])}</strong> • {escape(r["reason"])}</p>'
                    )
                    if r.get("options"):
                        choices = "".join(
                            f"<li><code>{escape(v['target'])}</code> · {escape(v['chapter'])} / {escape(v['heading'])}<p>{escape(v['context'])}</p></li>"
                            for v in r["options"]
                        )
                        rows.append(
                            f"<details><summary>Compare candidate passages</summary><p>Set target in cues.json for this file before ingesting the same manuscript again.</p><ol>{choices}</ol></details>"
                        )
                    continue
                n = r["page"]
                width, height = r["minimum_pixels"]
                flags = (
                    ", ".join(x.replace("_", " ") for x in r["flags"])
                    or "Check subject and placement"
                )
                prior = form["notes"].get(str(i), {})
                options = "".join(
                    f"<option {'selected' if prior.get('decision') == v else ''}>{v}</option>"
                    for v in ("review", "keep", "move", "replace", "omit")
                )
                checked = "checked" if prior.get("approved") else ""
                rows.append(f"""<article data-index="{i}"><img alt="Full proof page {n}" src="{thumbnail(doc, n)}">
<div><a href="#page-{n}">Read page {n}</a> · {escape(r["file"])}<h3>{escape(r["matched"] or r["slot"])}</h3>
<p>{escape(r["evidence"])} · {r["ppi"]:.0f} effective ppi · {width} × {height} px at 300 ppi</p>
<strong>{escape(flags)}</strong>
<label>Placement<select>{options}</select></label>
<label>Suggested alternative text<textarea maxlength="2000">{escape(prior.get("alt", r["alt"]))}</textarea></label>
<label>Notes<input maxlength="2000" value="{escape(prior.get("comment", ""))}"></label>
<label>Replacement image<input type="file" accept="image/jpeg,image/png"></label>
<small class="filename">{escape(prior.get("replacement", ""))}</small>
<label><input type="checkbox" {checked}> Approve description or replacement for a new proof</label></div></article>""")
        intent = "".join(
            f'<li><a href="#page-{r["page"]}">Page {r["page"]}</a> · {escape(r["title"])} · {escape(r["purpose"])} ({escape(r["evidence"])})<br>{escape(r["action"])}</li>'
            for r in report["page_intent"]["pages"]
        )
        problems = list(screen["findings"])
        problems.extend(
            f"Page {r['page']} · figure · {r['reason']} · {r['label']}"
            for r in screen["figure_review"]
        )
        problems.extend(
            f"Page {r['page']} · link label “{r['label']}”" for r in screen["link_review"]["weak"]
        )
        problems.extend(
            f"Page {r['page']} · {r['original']} reads as H{r['level']}. Confirm this hierarchy."
            for r in report["reading_order"]["headings"]
        )
        values = dict(
            title=escape(screen["title"]),
            lang=escape(screen["language"] or "en"),
            pages=str(len(reader)),
            sequence="".join(reader),
            art="".join(rows) or "<p>No narrative illustrations supplied.</p>",
            intent=intent or "<li>No special page purposes recorded.</li>",
            findings="".join("<li>" + escape(r) + "</li>" for r in problems)
            or "<li>No automated findings.</li>",
            answers=json.dumps(form).replace("<", r"\u003c"),
            links=str(screen["link_review"]["annotations"]),
        )
        template = Path(__file__).with_name("proofreview.html").read_text(encoding="utf-8")
        html = re.sub(r"%%(\w+)%%", lambda m: values[m[1]], template)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as f:
            f.write(html)
        return dict(
            output=str(out.resolve()),
            proof=form["proof"],
            pages=len(reader),
            illustrations=art["counts"],
            intent=report["page_intent"]["counts"],
            notes=len(form["notes"]),
            screen=screen,
        )
