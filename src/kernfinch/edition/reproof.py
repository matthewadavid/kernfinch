"""Rebuild an editor's selected changes as an independent, verifiable edition."""

import json
import re
import shutil
from collections import defaultdict
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from pydantic import Field

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from .artreview import review
from .intake import copy_image, verify_intake
from .printpdf import compose_edition, produce
from .proofreview import export, review_form, thumbnail
from .publishing import verified
from .semantic import follow
from .source import Source


class Map(Model):
    file: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    alt: str


class Kit(Model):
    revision: str
    maps: dict[str, list[Map]] = Field(default_factory=dict, max_length=80)
    worksheets: list[str] = Field(default_factory=list, max_length=80)


def save(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def quote(value):
    require(
        isinstance(value, str)
        and value.strip()
        and len(value) <= 2000
        and not re.search(r"[{}\x00-\x1f\u0085\u2028\u2029]|<!--|-->", value),
        "description",
        "Use a plain, single-line description",
    )
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def directive(block, **changes):
    attributes = {**block.attr, **changes}
    # Retain bare flags, IDs and the actual layout of the reviewed frame.
    attrs = " ".join(k if v is True else f"{k}={quote(v)}" for k, v in attributes.items())
    prefix = "# " + block.text if block.kind == "section" else ":::art"
    return prefix + " {" + attrs + "}"


def install(root, assets, filename, sha, slot):
    require(
        assets
        and filename
        and Path(filename).name == filename
        and "\\" not in filename
        and not (assets / filename).is_symlink(),
        "asset",
        "Choose a local file by name",
    )
    folder = root / "art"
    folder.mkdir(exist_ok=True)
    record = copy_image(assets / filename, assets, folder, slot)
    require(record["sha256"] == sha, "stale", "Replacement pixels have changed", file=filename)


def copy_project(root, dest):
    dest.mkdir()
    # Exclude old builds, review history and unrelated local files.
    for name in (
        "art",
        "manuscript",
        "originals",
        "fonts",
        "system.json",
        "intake.json",
        "reference-bind.json",
        "pins.json",
    ):
        path = root / name
        require(not path.is_symlink(), "asset", "Use local project files")
        if path.is_dir():
            require(not any(f.is_symlink() for f in path.rglob("*")), "asset", "Use local files")
            shutil.copytree(path, dest / name)
        elif path.is_file():
            shutil.copyfile(path, dest / name)


def texts(root, chapters):
    """book.json and the named chapters, by project path."""
    names = ["book.json", *(f"{chapter}.md" for chapter in chapters)]
    return {f"manuscript/{n}": (root / "manuscript" / n).read_text(encoding="utf-8") for n in names}


def apply_changes(root, report, assets, answers, kit):
    source = Source(root)
    intake = strict_load((root / "intake.json").read_bytes())
    entries = intake["details"].setdefault("narrative_art", [])
    inventory = report["illustration_review"]["items"]
    edits = defaultdict(dict)
    changed = set()

    def rewrite(block, text):
        chapter, n = block.src.rsplit(":", 1)
        require(int(n) not in edits[chapter], "duplicate", "Conflicting changes", source=block.src)
        edits[chapter][int(n)] = text

    if answers is not None:
        form = review_form(report, answers)
        for index, entry in form["notes"].items():
            if not entry.get("approved"):
                continue
            original = inventory[int(index)]
            slot = original.get("slot")
            matches = [b for b in source.art if b.attr["slot"] == slot]
            require(
                len(matches) == 1
                and slot not in changed
                and sum(i.get("slot") == slot for i in inventory) == 1
                and entry["decision"] in ("keep", "replace"),
                "response",
                "Approve a unique placed illustration for keep or replace",
            )
            block = matches[0]
            alt = entry["alt"].strip()
            quote(alt)
            if entry["decision"] == "replace":
                # Only remove the staged copy. A different file extension must not mask a replacement.
                for suffix in (".jpg", ".png", ".jpeg"):
                    (root / "art" / (slot + suffix)).unlink(missing_ok=True)
                filename = entry.get("replacement", "")
                sha = entry.get("sha256")
                install(root, assets, filename, sha, slot)
                for r in entries:
                    if r.get("slot") == slot:
                        r.update(file=filename, sha256=sha, evidence="editor replacement")
                        r.pop("size", None)
                        r.pop("source_ppi_at_6in", None)
            for r in entries:
                if r.get("slot") == slot:
                    r["alt_pending"] = False
            rewrite(block, directive(block, alt=alt))
            changed.add(slot)

    if kit is not None:
        plan = Kit.model_validate(kit)
        require(plan.revision == report["revision"], "stale", "Check the table kit revision")
        targets = set(plan.maps) | set(plan.worksheets)
        require(
            len(targets) == len(plan.maps) + len(plan.worksheets) and targets,
            "kit",
            "Give each section exactly one purpose",
        )
        heads = {b.key: b for _, b in source.headings}
        require(
            targets <= heads.keys(),
            "kit",
            "Use existing section IDs",
            missing=sorted(targets - heads.keys()),
        )
        containing = set()
        for _, _, blocks in source.chapters:
            key = None
            for b in blocks:
                if b.kind == "section":
                    key = b.key
                elif b.kind in ("art", "map"):
                    containing.add(key)
        for key in plan.worksheets:
            rewrite(heads[key], directive(heads[key], purpose="worksheet"))
        for key, pictures in plan.maps.items():
            require(
                1 <= len(pictures) <= 8
                and key not in containing
                and len({item.sha256 for item in pictures}) == len(pictures),
                "kit",
                "Bind one to eight distinct images to an unillustrated section",
                section=key,
            )
            head = heads[key]
            text = directive(head, purpose="map")
            for i, item in enumerate(pictures, 1):
                slot = "kit-" + digest([key, i])[:20]
                require(
                    slot not in changed and not any(b.attr["slot"] == slot for b in source.art),
                    "kit",
                    "Duplicate map slot",
                )
                install(root, assets, item.file, item.sha256, slot)
                entries.append(
                    dict(
                        file=item.file,
                        sha256=item.sha256,
                        slot=slot,
                        status="placed",
                        section=key,
                        matched_heading=head.text,
                        evidence="section binding",
                        alt_pending=False,
                    )
                )
                text += f'\n\n:::art {{slot="{slot}" layout="inset" float="no" kit="map" alt={quote(item.alt)}}}\n:::'
                changed.add(slot)
            rewrite(head, text)
    require(edits, "response", "Select at least one approved change or kit section")
    before = texts(root, edits)
    for chapter, lines in edits.items():
        path = source.path(f"manuscript/{chapter}.md")
        raw = path.read_text(encoding="utf-8").splitlines()
        for n, line in lines.items():
            raw[n - 1] = line
        path.write_text("\n".join(raw) + "\n", encoding="utf-8", newline="\n")
    if meta := follow(before, texts(root, edits)):
        save(root / "manuscript/book.json", meta)
    revised = Source(root)

    def content(s):
        return [
            (b.kind, b.key, b.text, b.body)
            for _, _, blocks in s.chapters
            for b in blocks
            if b.kind != "art"
        ]

    require(content(source) == content(revised), "source", "Review changed the manuscript text")
    for block in revised.art:
        revised.asset(block.attr["slot"])
    intake["art"] = len(revised.art)
    intake["project"] = revised.hashes
    intake["details"]["reviewed_from"] = report["pdf_sha256"]
    save(root / "intake.json", intake)
    return changed


def changes(before, after, slots, old_path, new_path, out):
    def frames(report):
        return {r["slot"]: r for r in report["illustration_review"]["items"] if r.get("slot")}

    a, b = frames(before), frames(after)
    require(slots <= b.keys() and a.keys() <= b.keys(), "proof", "A placement was lost")
    records = []
    style = """body{font:17px/1.5 system-ui;margin:auto;padding:4%;max-width:960px;color:#183d38;background:#faf9f3}
    h1,h2{font-family:Georgia,serif}article{display:grid;grid-template-columns:1fr 1fr;gap:4%}
    section{min-width:0;overflow-wrap:anywhere}img{width:100%;object-fit:contain;max-height:540px}
    a{color:#07635e}h2{border-top:1px solid #94b3a7;padding-top:18px}small{display:block}
    @media(max-width:530px){article{display:block}}"""
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Proof changes</title><style>{style}</style><h1>Proof changes</h1>",
        f"<p>{before['page_count']} pages to {after['page_count']} pages. Check image fit, crop and descriptions before approval.</p>",
        '<a href="proof/Review.html">Read the new proof</a> · <a href="proof/interior.pdf">Open PDF</a>',
    ]
    with pdfium.PdfDocument(old_path) as original, pdfium.PdfDocument(new_path) as current:
        # Follow frame order, including maps sharing a page.
        for slot in b:
            if slot not in slots:
                continue
            item = dict(slot=slot)
            html.append(f"<h2>{escape(b[slot]['matched'] or slot)}</h2><article>")
            for key, doc, record, report in [
                ("Before", original, a.get(slot), before),
                ("After", current, b[slot], after),
            ]:
                if not record:
                    html.append("<section><h3>Before</h3>Unassigned</section>")
                    continue
                frame = next(r for r in report["art"] if r["key"] == slot)
                item[key.lower()] = {**record, "fit": frame["fit"]}
                n = record["page"]
                html.append(f"""<section><h3>{key} · page {n}</h3>
                <img alt="{key}, page {n}" src="{thumbnail(doc, n)}">
                <strong>{record["ppi"]:g} effective ppi · {escape(frame["fit"])}</strong>
                <small>{escape(record["file"])}</small>
                <p>{escape(record["alt"] or "Missing description")}</p></section>""")
            records.append(item)
            html.append("</article>")
    (out / "Changes.html").write_text("".join(html) + "</html>", encoding="utf-8", newline="\n")
    return records


def revise(root, proof, out, *, answers=None, kit=None, assets=None, design=None):
    root, proof, out = Path(root).resolve(), Path(proof).resolve(), Path(out)
    assets = Path(assets).resolve() if assets else None
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new revision folder")
    require(
        not out.resolve().is_relative_to(proof)
        and (not out.resolve().is_relative_to(root) or out.resolve().parent == root / "revisions"),
        "path",
        "Keep the new edition separate from its source and proof",
    )
    require(
        verify_intake(root)["status"] == "Verified", "stale", "Choose an intact ingested edition"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "revision"
        dest = stage / "project"
        stage.mkdir()
        copy_project(root, dest)
        require(verify_intake(dest)["status"] == "Verified", "stale", "Staged inputs have changed")
        report = verified(proof)
        require("reading_order" in report, "proof", "Use a native tagged proof")
        if design is None and "rebuild_sha256" in report:
            file = proof / "design.json"
            require(
                file.is_file()
                and not file.is_symlink()
                and digest(file.read_bytes()) == report["rebuild_sha256"],
                "stale",
                "Restore the original design file",
            )
            design = strict_load(file.read_bytes())
            # The revision that a draft was drawn from. This one starts from the proof.
            design.pop("base_revision", None)
        live, current = compose_edition(dest, design)
        require(
            current["revision"] == report["revision"]
            and digest(current["art"]) == digest(report["art"])
            and digest(review(live.s, current)) == digest(report["illustration_review"]),
            "stale",
            "Rebuild the reviewed proof with this edition and design",
        )
        slots = apply_changes(dest, report, assets, answers, kit)
        require(verify_intake(dest)["status"] == "Verified", "stale", "Revised intake failed")
        output = stage / "proof"
        produce(dest, output, design=design)
        revised = verified(output)
        export(output, output / "Review.html")
        records = changes(
            report, revised, slots, proof / "interior.pdf", output / "interior.pdf", stage
        )
        result = dict(
            before=report["pdf_sha256"],
            after=revised["pdf_sha256"],
            pages=[report["page_count"], revised["page_count"]],
            changes=records,
            purpose=revised["page_intent"]["counts"],
            review="Changes.html",
        )
        save(stage / "changes.json", result)
        save(stage / "design.json", design or {})
        if kit is not None:
            save(stage / "kit.json", kit)
        if answers is not None:
            save(stage / "answers.json", answers)
        require(not out.exists() and not out.is_symlink(), "exists", "The output already exists")
        stage.rename(out)
        return result
