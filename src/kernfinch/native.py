"""Optional native verification. Only run our bundled checker, never code from a handoff."""

import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .handoff import proof_script, rewrite, verify
from .model import LayoutError, digest, require, strict_load

APPLE = """on run argv
    set body to read (POSIX file (item 1 of argv)) as «class utf8»
    with timeout of 240 seconds
        tell application id "com.adobe.InDesign" to do script body language javascript
    end timeout
end run"""


def program(manifest, filename, export):
    source = proof_script(manifest).decode()
    # Keep the same counters as the interactive proof. The wrapper supplies a private
    # document, no dialogs and no ability to refresh text in an author's document.
    checks = source.split("(function () {", 1)[1].split("    var summary =", 1)[0]
    require(
        "var report =" in checks and "confirm(" not in checks, "native", "Invalid proof template"
    )
    return (
        Path(__file__)
        .with_name("native.jsx")
        .read_text(encoding="utf-8")
        .replace("/*EXPORT*/", "true" if export else "false")
        .replace("/*PATH*/", json.dumps(str(filename)))
        .replace("/*CHECKS*/", checks)
    )


def navigation(pdf, manifest):
    """Resolve actual returned page targets, including named Adobe GoTo actions."""
    doc = PdfReader(pdf)
    refs = {page.indirect_reference.idnum: n for n, page in enumerate(doc.pages, 1)}
    names = doc.named_destinations

    def number(item):
        n = doc.get_destination_page_number(item)
        return n + 1 if n is not None and n >= 0 else None

    def walk(bookmarks):
        for item in bookmarks:
            if isinstance(item, list):
                yield from walk(item)
            else:
                yield (item.title, number(item))

    web = Counter()
    actual = Counter()
    unresolved = 0
    for n, page in enumerate(doc.pages, 1):
        for ref in page["/Annots"] if "/Annots" in page else []:
            note = ref.get_object()
            if note.get("/Subtype") != "/Link":
                continue
            if "/A" in note and note["/A"].get("/S") == "/URI":
                web[n, str(note["/A"].get("/URI"))] += 1
                continue
            target = (
                note.get("/Dest")
                if "/Dest" in note
                else note["/A"].get("/D")
                if "/A" in note
                else None
            )
            if hasattr(target, "get_object"):
                target = target.get_object()
            page_number = None
            if isinstance(target, list) and target:
                page_number = refs.get(getattr(target[0], "idnum", None))
            elif isinstance(target, str) and target in names:
                page_number = number(names[target])
            if page_number is None:
                unresolved += 1
            actual[n, page_number] += 1
    nav = manifest["navigation"]
    expected = Counter(
        (link["source"], link["page"]) for link in nav["links"] if link["page"] is not None
    )
    urls = Counter(
        (link["source"], link["anchor"]) for link in nav["links"] if link["page"] is None
    )
    # Adobe may emit one annotation per line in a wrapped link.
    lost = sum((urls - web).values())
    extra = sum(count for key, count in web.items() if key not in urls)
    root = doc.trailer["/Root"]
    headings = [(b["title"], b["page"]) for b in nav["bookmarks"]]
    bookmarks = list(walk(doc.outline))
    return dict(
        ok=len(doc.pages) == manifest["pages"]
        and not unresolved
        and not lost
        and not extra
        and actual == expected
        and bookmarks == headings,
        pages=len(doc.pages),
        links=sum(actual.values()) + sum(web.values()),
        web_annotations=sum(web.values()),
        web_targets=len(urls),
        tagged="/StructTreeRoot" in root
        and "/MarkInfo" in root
        and bool(root["/MarkInfo"].get("/Marked")),
        bookmarks=len(bookmarks),
        unresolved=unresolved,
        missing=lost + sum((expected - actual).values()),
        extra=extra + sum((actual - expected).values()),
        bookmarks_match=bookmarks == headings,
    )


def measure(data, manifest, pdf=None):
    require(sys.platform == "darwin", "native", "Native proofing requires InDesign on macOS")
    if pdf:
        pdf = Path(pdf)
        require(
            pdf.suffix.lower() == ".pdf" and not pdf.exists() and not pdf.is_symlink(),
            "exists",
            "Choose a fresh Adobe proof PDF",
        )
    with TemporaryDirectory(prefix="kernfinch-native-") as tmp:
        file = Path(tmp) / "proof.idml"
        file.write_bytes(data)
        # Make the same licensed, bundled faces available beside the temporary
        # document as in the handoff. Never load a package's executable code.
        from .fonts import BUNDLED

        local = file.parent / "Document fonts"
        local.mkdir()
        for f in BUNDLED.glob("*.ttf"):
            shutil.copyfile(f, local / f.name)
        script = file.with_suffix(".jsx")
        script.write_text(program(manifest, file, pdf is not None), encoding="utf-8", newline="\n")
        try:
            result = subprocess.run(
                ["/usr/bin/osascript", "-e", APPLE, str(script)],
                capture_output=True,
                text=True,
                timeout=250,
                encoding="utf-8",
            )
        except subprocess.TimeoutExpired as err:
            raise LayoutError("native", "InDesign did not finish the proof") from err
        require(
            result.returncode == 0 and result.stdout.startswith("KF\t"),
            "native",
            "InDesign could not check this document",
            detail=(result.stderr or result.stdout)[:450],
        )
        head, body = result.stdout.split("\n", 1)
        _, version, fit = head.split("\t")
        count = re.search(r"^Findings (\d+)$", body, re.M)
        require(count, "native", "Incomplete InDesign report")
        report = dict(
            ok=count[1] == "0",
            version=version,
            findings=int(count[1]),
            fit=sorted(set(fit.split()) - {""}),
            report=body.strip(),
            checked_sha256=digest(data),
        )
        if pdf:
            output = Path(tmp) / "proof.pdf"
            require(output.is_file() and output.stat().st_size > 0, "native", "PDF export failed")
            try:
                report["pdf_navigation"] = navigation(output, manifest)
            except (
                PdfReadError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                IndexError,
            ) as exc:
                raise LayoutError(
                    "native", "Could not verify navigation in the returned PDF"
                ) from exc
            report["ok"] = report["ok"] and report["pdf_navigation"]["ok"]
            with output.open("rb") as src, pdf.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            report["pdf"] = str(pdf)
        return report


def check_folder(folder, pdf=None):
    folder = Path(folder).resolve()
    verify(folder)
    manifest = strict_load((folder / "manifest.json").read_bytes())
    require("navigation" in manifest, "native", "Use an edition handoff")
    data = rewrite((folder / "Book.idml").read_bytes(), lambda uri: (folder / uri[5:]).as_uri())
    return measure(data, manifest, pdf)
