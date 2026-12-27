"""Page-indexed PDF comparison. Read-only inputs, local viewer, no browser service."""

import hashlib
import json
import re
import shutil
import subprocess
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import ImageChops
from pypdf import PdfReader

from kernfinch.branding import branded

from .model import LayoutError, Model, require


class Guide(Model):
    start: int = 1
    before: str = "Original"
    jumps: dict[str, str]
    caption: str
    note: str
    details: dict[str, str] = {}
    editions: dict[str, str] = {}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_text(path, doc, *, layout=False):
    """The text of each page. A hyphen added at a line end is a plain one here, because only
    tagged PDFs mark it as soft."""
    tool = shutil.which("pdftotext")
    if tool:
        result = subprocess.run(
            [tool, "-layout" if layout else "-raw", "-enc", "UTF-8", str(path.resolve()), "-"],
            capture_output=True,
            timeout=240,
        )
        require(result.returncode == 0, "text_extract", "Poppler failed to read one PDF")
        pages = result.stdout.decode().replace("\u00ad", "-").split("\f")
        if pages[-1] == "":
            pages.pop()
        require(len(pages) == len(doc), "page_count", "Text pages disagree with PDF pages")
        return pages
    result = []
    for n in range(len(doc)):
        pg = doc[n]
        text = pg.get_textpage()
        result.append(text.get_text_bounded().replace(chr(2), "-").replace("\u00ad", "-"))
        text.close()
        pg.close()
    return result


def render(doc, i):
    page = doc[i]
    boxes = [
        round(v, 3)
        for method in (page.get_mediabox, page.get_bleedbox, page.get_trimbox, page.get_cropbox)
        for v in method()
    ]
    boxes.append(page.get_rotation())
    scale = min(1.75, 1800 / max(page.get_size()))
    bitmap = page.render(scale=scale)
    img = bitmap.to_pil().convert("RGB")
    bitmap.close()
    page.close()
    return img, boxes


def outline(path):
    """Compare the order, hierarchy, labels and resolved physical destinations."""

    def walk(nodes, depth=0):
        for node in nodes:
            if isinstance(node, list):
                yield from walk(node, depth + 1)
            else:
                dest = reader.get_destination_page_number(node)
                yield (depth, node.title, dest)

    with path.open("rb") as stream:
        reader = PdfReader(stream)
        return list(walk(reader.outline))


def compare_anchors(paths, fingerprints, lengths):
    sets = []
    checked = []
    for path, sha256, count in zip(paths, fingerprints[:2], lengths[:2], strict=True):
        data = json.loads(path.read_bytes())
        require(
            data.get("pdf_sha256", sha256) == sha256,
            "report",
            "Report fingerprint disagrees with PDF",
        )
        anchors = data.get("anchor_pages")
        require(
            isinstance(anchors, dict)
            and anchors
            and all(type(i) is int and 1 <= i <= count for i in anchors.values()),
            "report",
            "Expected a nonempty map of physical pages",
        )
        sets.append(anchors)
        checked.append("pdf_sha256" in data)
    a, b = sets
    return dict(
        original=len(a),
        same=sum(b.get(k) == v for k, v in a.items()),
        missing=sorted(a.keys() - b.keys()),
        added=sorted(b.keys() - a.keys()),
        moved={k: [a[k], b[k]] for k in a if k in b and b[k] != a[k]},
        fingerprint_checked=checked,
    )


def review_notes(typography, reports, candidate_sha, count):
    from .edition.paragraph import stats

    require(reports, "report", "Include reports to validate the typography revision")
    candidate = json.loads(reports[1].read_bytes())
    data = json.loads(typography.read_bytes())
    measured = stats(data["lines"])
    if all(
        "glyph_scale" not in line for line in data["lines"]
    ) and "adjusted_lines" not in candidate.get("typography", {}):
        measured.pop("adjusted_lines", None)
    require(
        candidate.get("pdf_sha256") == candidate_sha
        and data.get("revision")
        and data["revision"] == candidate.get("revision")
        and data.get("page_count") == count
        and all(1 <= line["page"] <= count for line in data["lines"])
        and measured == candidate.get("typography"),
        "report",
        "Typography does not match this candidate",
    )
    result = [dict(lines=[], art=[], initials=[]) for _ in range(count)]
    for line in data["lines"]:
        item = result[line["page"] - 1]
        if line["flags"]:
            item["lines"].append(
                {k: line[k] for k in ("text", "source", "line", "flags", "space_ratio")}
            )
        if "initial" in line:
            item["initials"].append(line["initial"])
    for image in candidate["below_300_ppi"]:
        result[image["page"] - 1]["art"].append(dict(key=image["key"], ppi=image["ppi"]))
    return result


def compare(
    original,
    candidate,
    out,
    sample=None,
    first=1,
    lock=False,
    guide=None,
    reports=None,
    typography=None,
):
    require(
        not out.exists() and not out.is_symlink(), "exists", "Choose a new comparison directory"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    inputs = [original, candidate] + ([sample] if sample else [])
    with TemporaryDirectory(dir=out.parent) as tmp, ExitStack() as stack:
        folder = Path(tmp) / "review"
        (folder / "pages").mkdir(parents=True)
        try:
            docs = [stack.enter_context(pdfium.PdfDocument(p)) for p in inputs]
        except (pdfium.PdfiumError, FileNotFoundError) as e:
            raise LayoutError("pdf", "Could not open input PDF") from e
        fingerprints = list(map(sha, inputs))
        lengths = list(map(len, docs))
        anchors = compare_anchors(reports, fingerprints, lengths) if reports else None
        count = max(lengths[:2])
        require(0 < count <= 1024, "page_count", "Compare one to 1,024 pages")
        if guide:
            require(
                all(
                    re.fullmatch(r"(?:\.\./)*(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.html", v)
                    for v in guide.editions.values()
                ),
                "guide",
                "Use local HTML paths for other editions",
            )
            require(
                all(1 <= int(n) <= count for n in [guide.start, *guide.jumps, *guide.details]),
                "guide",
                "Page menu refers to a missing page",
            )
        if sample:
            require(
                1 <= first and first - 1 + lengths[2] <= lengths[0],
                "sample_range",
                "Native excerpt outside original",
            )
        notes = review_notes(typography, reports, fingerprints[1], lengths[1]) if typography else []
        bookmarks = [outline(path) for path in inputs[:2]]
        pages = []
        a, b = (read_text(p, doc) for p, doc in zip(inputs[:2], docs[:2]))
        for i in range(count):
            row = {"n": i + 1, "text": None, "geometry": None, "delta": None}
            if i < len(notes):
                row["inspection"] = notes[i]
            images = []
            for k, doc in enumerate(docs):
                offset = i if k < 2 else i + 1 - first
                if not 0 <= offset < len(doc):
                    continue
                name = ["original", "candidate", "sample"][k]
                image, boxes = render(doc, offset)
                identical = False
                if k == 1 and images:
                    orig, geometry = images[0]
                    row["geometry"] = geometry == boxes
                    row["text"] = a[i] == b[i]
                    row["compact"] = "".join(a[i].split()) == "".join(b[i].split())
                    if orig.size == image.size:
                        diff = ImageChops.difference(orig, image)
                        identical = diff.getbbox() is None
                        r, g, blue = diff.split()
                        maxdiff = ImageChops.lighter(ImageChops.lighter(r, g), blue)
                        changed = sum(maxdiff.histogram()[13:])
                        row["delta"] = round(changed * 100 / (image.width * image.height), 4)
                        row["identical"] = identical
                        if changed:
                            mask = maxdiff.point(
                                [255 if v > 12 else 0 for v in range(256)]
                            ).convert("1")
                            row["mask"] = f"pages/change-{i + 1}.png"
                            mask.save(folder / row["mask"])
                images.append((image, boxes))
                if identical:
                    row[name] = row["original"]
                else:
                    row[name] = f"pages/{name}-{i + 1}.webp"
                    image.save(folder / row[name], quality=91, method=1)
            pages.append(row)
        summary = dict(
            guide=guide.model_dump() if guide else None,
            anchors=anchors,
            files=[
                {
                    "title": d.get_metadata_dict().get("Title") or p.stem,
                    "pages": len(d),
                    "sha256": fingerprint,
                }
                for d, p, fingerprint in zip(docs, inputs, fingerprints)
            ],
            text_reader="Poppler raw UTF-8" if shutil.which("pdftotext") else "PDFium bounded text",
            bookmark_counts=list(map(len, bookmarks)),
            matching_bookmarks=bookmarks[0] == bookmarks[1]
            # A bookmark that only groups others has no page.
            and all(dest is None or 0 <= dest < count for _, _, dest in bookmarks[0]),
            exact_text=sum(p["text"] is True for p in pages),
            exact_geometry=sum(p["geometry"] is True for p in pages),
            exact_pixels=sum(p.get("identical", False) for p in pages),
            page_count=count,
            changed_text_pages=[p["n"] for p in pages if p["text"] is not True],
            changed_geometry_pages=[p["n"] for p in pages if p["geometry"] is not True],
            sample_first=first if sample else None,
        )
        summary["lock_passed"] = (
            summary["exact_text"] == summary["exact_geometry"] == count
            and summary["matching_bookmarks"]
        )
        report = dict(summary=summary, pages=pages)
        (folder / "comparison.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n"
        )
        template = branded(Path(__file__).with_name("comparison.html"))
        (folder / "index.html").write_text(
            template.replace("/*DATA*/", json.dumps(report).replace("<", "\\u003c")),
            encoding="utf-8",
            newline="\n",
        )
        require(
            all(sha(p) == f["sha256"] for p, f in zip(inputs, summary["files"])),
            "changed_input",
            "PDF changed during comparison",
        )
        folder.rename(out)
    return {
        "ok": not lock or summary["lock_passed"],
        "review": str((out / "index.html").resolve()),
        **summary,
    }
