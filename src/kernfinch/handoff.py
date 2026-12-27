"""Build portable InDesign folders and rebase verified links on the receiving machine."""

import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import url2pathname
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile

from .fonts import BUNDLED, face_names, licence
from .idml import check_package
from .model import digest, require, strict_load

LINK = re.compile(rb"""(\bLinkResourceURI=)(["'])(.*?)\2""")
MEDIA = re.compile(r"Links/[0-9a-f]{64}\.[a-z0-9]{2,5}")
FILES = re.compile(r"Book\.idml|Kernfinch Proof\.jsx|Document fonts/[\w.-]+\.(?:ttf|txt)")


def rewrite(data, replace):
    """Only rewrite the URIs emitted by our writers. Preserve ZIP order and XML prologs."""

    def patch(m):
        return m[1] + quoteattr(replace(m[3].decode())).encode()

    output = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as src, ZipFile(output, "w") as dst:
        for info in src.infolist():
            payload = src.read(info)
            if info.filename.startswith(("Spreads/", "MasterSpreads/")):
                payload = LINK.sub(patch, payload)
            dst.writestr(info, payload)
    return output.getvalue()


def proof_script(manifest):
    nav = manifest["navigation"]
    plan = dict(
        pages=int(manifest["pages"]),
        pictures=int(manifest["placements"]),
        bookmarks=[int(b["page"]) for b in nav["bookmarks"]],
        targets=[
            [
                int(q["source"]),
                int(q["page"]) if q["page"] is not None else q["anchor"],
                bool(q["numeric"]),
            ]
            for q in nav["links"]
        ],
    )
    script = Path(__file__).with_name("indesign_check.jsx").read_bytes()
    return script.replace(b"__KERNFINCH_PROOF__", json.dumps(plan).encode())


def seal(manifest):
    """The digest of everything else the manifest says, as it reads back from the file."""
    return digest(json.loads(json.dumps({k: v for k, v in manifest.items() if k != "seal"})))


def package(data, report, out):
    """Stage a fresh handoff. Only redistribute bundled faces and their licences."""
    out = Path(out).absolute()
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new package directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "handoff"
        folder.mkdir()
        files = {}

        def store(rel, payload):
            dst = folder / rel
            dst.parent.mkdir(exist_ok=True)
            dst.write_bytes(payload)
            files[rel] = digest(payload)

        links = []

        def picture(uri):
            u = urlsplit(uri)
            require(u.scheme == "file" and not u.netloc, "idml", "Expected a local picture")
            src = Path(url2pathname(u.path))
            payload = src.read_bytes()
            rel = f"Links/{digest(payload)}{src.suffix.lower()}"
            require(MEDIA.fullmatch(rel), "idml", "Unexpected picture extension")
            if rel not in files:
                store(rel, payload)
            links.append(rel)
            return "file:" + rel

        portable = rewrite(data, picture)
        store("Book.idml", portable)
        fonts = []
        warnings = []
        for item in report["fonts"]:
            src = Path(item["file"]).resolve()
            license_name = licence(item["family"])
            entry = dict(
                family=item["family"], style=item["style"], installed=item["installed"], file=None
            )
            if src.parent == BUNDLED.resolve() and license_name:
                entry["file"] = "Document fonts/" + src.name
                store(entry["file"], src.read_bytes())
                store("Document fonts/" + license_name, (BUNDLED / license_name).read_bytes())
            else:
                warnings.append(
                    dict(
                        code="external_font",
                        family=item["family"],
                        style=item["style"],
                        message="Supply this project font separately under its licence.",
                    )
                )
            fonts.append(entry)
        manifest = {
            **report,
            "format": "kernfinch-handoff-1",
            "sha256": digest(portable),
            "files": files,
            "fonts": fonts,
            "warnings": warnings,
            "placements": len(links),
            "left_out": [
                v
                for v in report["left_out"]
                if not v["what"].startswith("images linked by absolute path")
            ],
        }
        if "navigation" in manifest:
            store("Kernfinch Proof.jsx", proof_script(manifest))
        manifest["seal"] = seal(manifest)
        (folder / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (folder / "README.txt").write_text(
            "Kernfinch · InDesign handoff\n\n"
            "Keep Book.idml, Document fonts, Links (when present) and manifest.json together.\n"
            "After copying this folder, run the following command from Kernfinch.\n\n"
            '  ./kernfinch check-idml "/path/to/folder" --prepare Open.idml\n\n'
            "Open the new copy in InDesign on that computer. It uses local image paths.\n"
            "Use a fresh output name each time. Install missing faces from Document fonts if needed.\n"
            "Review manifest.json for export limitations and any external font requirements.\n"
            "Check fonts, links, overset text, line breaks and page count against the PDF proof.\n"
            "For an edition, run Kernfinch Proof.jsx from the InDesign Scripts panel on that copy.\n"
            "Review reported targets before any optional number refresh. Run the check again after editing.\n",
            encoding="utf-8",
            newline="\n",
        )
        checks = verify(folder)
        require(
            not out.exists() and not out.is_symlink(), "exists", "Output appeared during export"
        )
        folder.rename(out)
    return dict(path=str(out), **manifest, verification=checks)


def verify(folder, prepare=None):
    """Check every asset, face and URI. Optionally prepare a separate local IDML."""
    folder = Path(folder).resolve()
    require(
        (folder / "manifest.json").is_file(),
        "idml",
        "This folder is not a portable IDML package: it has no manifest.json",
    )
    manifest = strict_load((folder / "manifest.json").read_bytes())
    require(manifest.get("format") == "kernfinch-handoff-1", "idml", "Expected a Kernfinch handoff")
    files = manifest["files"]
    for rel, sha in files.items():
        p = folder / rel
        require(
            (MEDIA.fullmatch(rel) or FILES.fullmatch(rel))
            and p.resolve() == p
            and p.is_file()
            and digest(p.read_bytes()) == sha,
            "idml",
            "Missing or changed package file",
            file=rel,
        )
    require(files.get("Book.idml") == manifest["sha256"], "idml", "Missing document hash")
    data = (folder / "Book.idml").read_bytes()
    trees, checks = check_package(data)
    if "navigation" in manifest:
        from .navigation import read_navigation

        links, bookmarks = read_navigation(trees)
        nav = manifest["navigation"]
        require(
            links == [{k: v for k, v in row.items() if k != "source"} for row in nav["links"]]
            and bookmarks == nav["bookmarks"]
            and all(1 <= row["source"] <= manifest["pages"] for row in nav["links"]),
            "idml",
            "Navigation does not match the handoff",
        )
        require(
            files.get("Kernfinch Proof.jsx") == digest(proof_script(manifest)),
            "idml",
            "Wrong InDesign check script",
        )
    images = [el.get("LinkResourceURI", "") for tree in trees.values() for el in tree.iter("Link")]
    require(
        len(images) == manifest["placements"]
        and all(x.startswith("file:Links/") for x in images)
        and set(images) == {"file:" + r for r in files if MEDIA.fullmatch(r)},
        "idml",
        "Unresolved picture in handoff",
    )
    faces = 0
    for entry in manifest["fonts"]:
        rel = entry["file"]
        if rel is None:
            continue
        require(
            rel in files
            and rel.startswith("Document fonts/")
            and (entry["family"], entry["style"]) in face_names(folder / rel)
            and "Document fonts/" + (licence(entry["family"]) or "") in files,
            "idml",
            "Missing or mismatched typeface",
            file=rel,
        )
        faces += 1
    checks.update(
        placements=len(images),
        pictures=len(set(images)),
        packaged_faces=faces,
        external_faces=len(manifest["fonts"]) - faces,
        pages=sum(
            1
            for key, tree in trees.items()
            if key.startswith("Spreads/")
            for _ in tree.iter("Page")
        ),
    )
    require(checks["pages"] == manifest["pages"], "idml", "IDML page count does not match handoff")
    # Packages made by 3.4.0 and earlier have no seal, so their notes cannot be checked.
    sealed = "seal" in manifest
    require(
        not sealed or manifest["seal"] == seal(manifest),
        "idml",
        "The notes in manifest.json have changed since the export",
        file="manifest.json",
    )
    checks["notes"] = "unchanged" if sealed else "not checked: exported by version 3.4.0 or earlier"
    if prepare is not None:
        require(
            re.fullmatch(r"[\w-][\w .-]{0,70}\.idml", prepare), "name", "Give a new .idml file name"
        )
        new = folder / prepare
        require(not new.exists() and not new.is_symlink(), "exists", "Choose a new IDML name")
        locations = {uri: (folder / uri[5:]).as_uri() for uri in images}
        local = rewrite(data, locations.__getitem__)
        parsed, _ = check_package(local)
        require(
            [el.get("LinkResourceURI") for tree in parsed.values() for el in tree.iter("Link")]
            == [locations[u] for u in images],
            "idml",
            "Unable to rebase every image link",
        )
        with new.open("xb") as f:
            f.write(local)
        checks.update(path=str(new), sha256=digest(local))
    return checks


def export_edition(
    root, out, design=None, *, single_pages=False, icc=None, native=False, preserve_pages=False
):
    """Keep proof-rendered artwork alive until all linked files have been staged."""
    from .edition.color import PressColor
    from .edition.idml import export_book

    with TemporaryDirectory(prefix="kernfinch-idml-") as tmp:
        data, report = export_book(
            root,
            design,
            assets=Path(tmp),
            native=native,
            single_pages=single_pages,
            preserve_pages=preserve_pages,
            profile=PressColor(icc) if icc else None,
        )
        return package(data, report, out)
