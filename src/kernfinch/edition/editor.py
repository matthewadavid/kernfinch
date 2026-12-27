"""Local visual editing, versioned design patches and on-demand native proofs."""

import json
import re
import secrets
import shutil
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from PIL import Image
from pydantic import ValidationError

from kernfinch.branding import branded

from ..comparison import render, sha
from ..failures import explain, unfit
from ..model import LayoutError, require, strict_load
from ..output import LOCK
from .critic import stock
from .printpdf import Raster, agent_view, compose_edition, produce
from .type import plain


class Message(dict):
    """The settings a live page sent. Asking for one it left out says which."""

    def __missing__(self, key):
        raise LayoutError("request", f"The request has no {key}")


def publish_editor(root, edition, out, page=1, *, workspace=None):
    out, edition = Path(out), Path(edition)
    require(
        not out.exists() and not out.is_symlink(), "exists", "Choose an unused editor directory"
    )
    with LOCK, TemporaryDirectory() as cache:
        e, r = compose_edition(root)
        pdf = edition / "interior.pdf"
        check = json.loads((edition / "report.json").read_bytes())
        require(
            check["revision"] == r["revision"]
            and check["pdf_sha256"] == sha(pdf)
            and not r["issues"],
            "proof",
            "Rebuild the RGB reading proof from the same project",
        )
        require(1 <= page <= len(e.pages), "page", "Choose a physical page within the book")
        audit = edition / "critique.json"
        critique = json.loads(audit.read_text(encoding="utf-8")) if audit.is_file() else {}
        require(
            not critique or critique["revision"] == r["revision"],
            "proof",
            "Review and proof revisions disagree",
        )
        data = dict(
            title=r["title"],
            revision=r["revision"],
            start=page,
            width=e.W,
            height=e.H,
            bleed=e.b,
            fold=e.d.fold_mm * 72 / 25.4,
            colors=dict(ink=e.d.ink, pale=e.d.pale, rule=e.d.rule, gilt=e.d.gilt, paper=stock(e)),
            inner=e.d.inner,
            outer=e.d.outer,
            pages=r["pages"],
            critique=critique.get("pages", []),
            evaluations=critique.get("pairs", []),
            writing=r["writing"],
            pictures=r["direction"],
            grids={},
            features=r["composition"],
            repairs=r["repairs"],
        )
        for item in data["pictures"]:
            item["source_ppi"] = next(
                a["source_ppi"]
                for a in r["art"]
                if a["page"] == item["page"] and a["key"] == item["key"]
            )
        for b in [b for _, _, blocks in e.s.chapters for b in blocks if b.kind == "table"]:
            info = e.tables[b.src]
            if "labels" in info:
                data["grids"][b.src] = {
                    **info,
                    "copy": [[plain(e.sub(cell)) for cell in row] for row in b.body],
                }
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temp:
            dest = Path(temp) / "editor"
            dest.mkdir()
            with pdfium.PdfDocument(pdf) as book:
                require(len(book) == len(e.pages), "proof", "Page count differs")
                for i in range(len(book)):
                    image, _ = render(book, i)
                    image.save(dest / f"page-{i + 1}.webp", quality=92, method=1)
                    image.thumbnail((142, 200))
                    image.save(dest / f"thumb-{i + 1}.webp", quality=84, method=1)
            art = Raster(e.s, Path(cache))
            sources = r["art"] if workspace else e.meta_art
            for key in sorted({item["key"] for item in sources}):
                with Image.open(art.get(key, None, 340, 340, paper=stock(e))) as im:
                    im.save(dest / f"source-{key}.webp", quality=92, method=1)
            name = "editor.html"
            if workspace:
                workspace(data, r, check, dest)
                name = "designer.html"
            template = branded(Path(__file__).with_name(name))
            (dest / "index.html").write_text(
                template.replace("/*BOOK*/", json.dumps(data).replace("<", "\\u003c")),
                encoding="utf-8",
                newline="\n",
            )
            (dest / "revision.txt").write_text(r["revision"], encoding="utf-8", newline="\n")
            require(
                check["pdf_sha256"] == sha(pdf)
                and all(sha(e.s.path(k)) == v for k, v in r["inputs"].items()),
                "changed",
                "Input changed during editor build",
            )
            dest.rename(out)
    return dict(
        ok=True,
        editor=str((out / "index.html").resolve()),
        pages=len(e.pages),
        revision=r["revision"],
        composition=r["composition"],
    )


def server(root, folder):
    """Serve only generated browser assets. Never expose arbitrary project files."""
    root, folder = Path(root), Path(folder).resolve()
    revision = (folder / "revision.txt").read_text(encoding="utf-8")
    require(re.fullmatch("[a-f0-9]{64}", revision), "editor", "Invalid editor revision")
    token = "/" + secrets.token_urlsafe(24) + "/"

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, mime, body, code=200):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            return self.headers.get("Host") == self.server.address and self.path.startswith(token)

        def do_GET(self):
            name = self.path[len(token) :] or "index.html"
            path = folder / name
            citation = re.fullmatch(
                r"books/([a-z][a-z0-9-]{0,38})/([0-9]{6})/references[.]html", name
            )
            if citation and self.local() and (folder / "catalog.json").is_file():
                from ..model import digest
                from .publishing import entries, read
                from .qualification import coverage
                from .reconciliation import studio

                try:
                    with LOCK, TemporaryDirectory() as tmp:
                        catalog = read(folder / "catalog.json")
                        key = citation[1]
                        if digest(catalog) != revision or key not in catalog:
                            return self.send_error(404)
                        current = entries(folder, key)[-1]
                        if current.name != citation[2]:
                            return self.send_error(409, "Select the current book revision")
                        project = Path(catalog[key]["root"])
                        coverage(project, current)
                        output = Path(tmp) / "references.html"
                        studio(project, output)
                        page = output.read_bytes()
                except (IndexError, ValueError, OSError, LayoutError):
                    return self.send_error(409, "Check the source and refresh the current edition")
                return self.send("text/html; charset=utf-8", page)
            if (
                (folder / "catalog.json").is_file()
                and self.local()
                and re.fullmatch(
                    r"device/(?:letter|a4)/sheet[.]pdf|books/[a-z][a-z0-9-]{0,38}/[0-9]{6}/(?:(?:(?:prior|page)-[0-9]+|cover|paperback|collector|hardcover|art-[a-f0-9]{64})[.]webp|(?:adobe|interior|production/(?:front|digital|paperback|hardcover|collector|printers/(?:bookvault|kdp|ingram)/(?:wrap|interior|ticket)))[.]pdf|InDesign[.]zip|(?:design|checksums|production/production)[.]json)",
                    name,
                )
            ):
                if not path.is_file() or path.resolve() != path:
                    return self.send_error(404)
                mime = {
                    ".webp": "image/webp",
                    ".pdf": "application/pdf",
                    ".json": "application/json",
                    ".zip": "application/zip",
                }
                return self.send(mime[path.suffix], path.read_bytes())
            if (
                not self.local()
                or not re.fullmatch(
                    r"index\.html|guide-\d+\.pdf|(?:page-\d+|thumb-\d+|source-[\w-]+)\.webp", name
                )
                or (name.endswith(".pdf") and not (folder / "studio.json").is_file())
                or path.is_symlink()
                or not path.is_file()
            ):
                return self.send_error(404)
            self.send(
                "text/html; charset=utf-8"
                if name == "index.html"
                else ("application/pdf" if name.endswith(".pdf") else "image/webp"),
                path.read_bytes(),
            )

        def do_POST(self):
            action = self.path[len(token) :]
            if (
                not self.local()
                or action
                not in ("preview", "export", "review", "brand", "template", "builder", "publishing")
                or self.headers.get("Origin") != "http://" + self.server.address
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send(
                    "application/json",
                    json.dumps(dict(code="forbidden", message="Request refused")).encode(),
                    403,
                )
            started = False
            try:
                size = int(self.headers.get("Content-Length", "0"))
                require(
                    0
                    < size
                    <= (
                        4000000
                        if action in ("brand", "template", "builder", "publishing")
                        or (folder / "studio.json").exists()
                        else 1000000
                    ),
                    "size",
                    "Invalid revision size",
                )
                body = strict_load(self.rfile.read(size))
                require(isinstance(body, dict), "request", "Send a JSON object")
                body = Message(body)
                if action == "publishing":
                    from .publishing import live

                    require(
                        (folder / "catalog.json").is_file(), "editor", "Open a publishing workspace"
                    )
                    return self.send(
                        "application/json", json.dumps(live(folder, revision, body)).encode()
                    )
                if action == "builder":
                    from .workbench import live

                    require(
                        (folder / "builder.json").is_file(), "editor", "Open a builder workspace"
                    )
                    return self.send(*live(root, revision, body))
                if action == "template":
                    from .library import live

                    require(
                        (folder / "templates.json").is_file(), "editor", "Open a template library"
                    )
                    return self.send(*live(root, revision, body))
                if action == "brand":
                    from .brandstudio import live

                    require(
                        (folder / "studio.json").is_file(),
                        "editor",
                        "Open Brand Studio for this request",
                    )
                    return self.send(*live(root, revision, body))
                page, design = body["page"], body["design"]
                require(
                    isinstance(design, dict)
                    and design.get("base_revision") == revision
                    and type(page) is int,
                    "revision",
                    "Invalid editor revision",
                )
                if action == "review":
                    from .revisions import review_revision

                    result = review_revision(root, design)
                    return self.send("application/json", json.dumps(result).encode())
                if action == "preview":
                    data = agent_view(root, page, design, True)
                    return self.send("image/png", data)
                with TemporaryDirectory() as tmp:
                    stage = Path(tmp) / "proof"
                    produce(root, stage, design=design)
                    pdf = stage / "interior.pdf"
                    started = True
                    self.send_response(200)
                    self.send_header("Content-Type", "application/pdf")
                    self.send_header("Content-Length", str(pdf.stat().st_size))
                    self.send_header(
                        "Content-Disposition", 'attachment; filename="kernfinch-proof.pdf"'
                    )
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    with pdf.open("rb") as stream:
                        shutil.copyfileobj(stream, self.wfile)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as err:  # noqa: BLE001 - the browser must always get an answer
                if started:
                    raise
                answer = explain(err)
                if isinstance(err, ValidationError):
                    answer = {**answer, "message": unfit(err)}
                status = 500 if answer["code"] == "internal" else 422
                self.send("application/json", json.dumps(answer).encode(), status)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Local)
    http.address = "127.0.0.1:" + str(http.server_address[1])
    http.url = "http://" + http.address + token
    return http


def serve(root, folder, launch=True):
    with server(root, folder) as http:
        print(
            "Local editor at " + http.url + "\nPress Control-C to close.",
            file=sys.stderr,
            flush=True,
        )
        if launch:
            webbrowser.open(http.url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
