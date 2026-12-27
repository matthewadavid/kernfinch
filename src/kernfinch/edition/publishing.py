"""Immutable book revisions inside a local, multi-imprint publishing workspace."""

import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import pypdfium2 as pdf
from pydantic import Field

from ..branding import branded
from ..model import Model, digest, require, strict_load
from ..output import LOCK
from . import calibration
from .artdirector import propose
from .brandbook import write
from .brands import catalog, load
from .builder import draft, revise
from .identity import Hash
from .inspection import (
    compare_pages,
    inventory,
    preview_pages,
    recommendations,
    render,
    spreads,
    thumbnail,
)
from .printpdf import compose_edition, produce
from .production import MOTIFS, Binding, editions
from .publication import check, impact, publish
from .samples import Observation, record, records, validate
from .templates import Plan, library

Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,38}$")]


class Book(Model):
    id: Key
    project: str
    scope: str = Field("", max_length=100)
    design: str | None = None
    brand: str | None = None
    brief: str = Field("A classic literary book", max_length=1800)
    engine: Literal["rules", "apple"] = "rules"
    template: str | None = None
    baseline: str | None = None
    proof: str | None = None
    binding: Binding = Field(default_factory=Binding)
    native: bool = False
    preserve_pages: bool = False


class Catalog(Model):
    books: list[Book] = Field(min_length=1, max_length=100)


def read(path):
    return strict_load(path.read_bytes(), path.name)


def compact(plan):
    return plan.model_dump(exclude={"brand", "checksum"})


def verified(path):
    report = read(path / "report.json")
    require(
        digest((path / "interior.pdf").read_bytes()) == report["pdf_sha256"],
        "proof",
        "Reference PDF does not match report",
    )
    return report


def handoff_zip(proof, out):
    """Keep linked assets and font instructions beside the exchange document."""
    from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

    files = read(proof / "manifest.json")["files"]
    require("InDesign/Book.idml" in files, "proof", "Missing exchange document")
    with ZipFile(out / "InDesign.zip", "x", ZIP_DEFLATED) as package:
        for name, sha in files.items():
            if name.startswith("InDesign/"):
                file = proof / name
                require(
                    file.resolve().is_relative_to((proof / "InDesign").resolve())
                    and ".." not in Path(name).parts
                    and not file.is_symlink(),
                    "proof",
                    "Invalid handoff file",
                )
                data = file.read_bytes()
                require(digest(data) == sha, "stale", "Handoff changed during packaging")
                package.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


def covers(out):
    for name in ("front", "paperback", "hardcover", "collector"):
        image = "cover" if name == "front" else name
        with pdf.PdfDocument(out / "production" / f"{name}.pdf") as doc:
            (out / f"{image}.webp").write_bytes(thumbnail(render(doc, 1, 780), 780))


def snapshot(
    root, plan, binding, out, baseline=None, proof=None, native=False, preserve_pages=False
):
    """Stage a complete family. No public pointer changes until verification succeeds."""
    require(
        plan.brand and plan.template.parts and plan.builder and plan.builder.masters,
        "design",
        "Choose a branded interior with page parents",
    )
    from .completion import scan
    from .intake import verify_intake
    from .quality import preflight

    art_check = preflight(root, plan)
    intake = verify_intake(Path(root))
    e, r = compose_edition(root, plan.patch())
    prior = verified(baseline) if baseline else r
    if baseline:
        require(prior["title"] == r["title"], "baseline", "Choose a proof of this title")
    changes = impact(plan, prior, r)
    require(
        changes["ok"],
        "preflight",
        "Resolve missing content, imprint or layout errors",
        review=changes,
    )
    out.mkdir()
    require(
        not preserve_pages or native or proof,
        "idml",
        "Choose an InDesign handoff to preserve pages",
    )
    if native and proof is None:
        proof = out / "handoff"
        publish(plan, root, proof, native=True, preserve_pages=preserve_pages)
    if proof:
        require(check(proof)["recipe"] == plan.revision(), "proof", "Choose a matching proof")
        if preserve_pages:
            manifest = proof / "InDesign/manifest.json"
            require(
                manifest.is_file() and read(manifest).get("pagination") == "page-local",
                "idml",
                "Choose a proof with page preservation",
            )
        origin = proof / "edition"
        native_result = read(proof / "impact.json").get("native")
        require(
            not native or (native_result and native_result["ok"]),
            "native",
            "This proof needs a native check",
        )
        if native_result and native_result["ok"]:
            shutil.copyfile(proof / "adobe.pdf", out / "adobe.pdf")
        if (proof / "InDesign/Book.idml").is_file():
            handoff_zip(proof, out)
    else:
        origin = out / "composition"
        produce(root, origin, design=plan.patch())
    report = verified(origin)
    require(report["revision"] == r["revision"], "stale", "The proof or project has changed")
    for name in ("interior.pdf", "report.json", "critique.json", "typography.json"):
        shutil.copyfile(origin / name, out / name)
    if report.get("reading_order") and (origin / "reading-order.json").is_file():
        shutil.copyfile(origin / "reading-order.json", out / "reading-order.json")
    if not proof:
        shutil.rmtree(origin)
    write(out / "design.json", plan.patch())
    delta = compare_pages(
        out, out / "interior.pdf", baseline / "interior.pdf" if baseline else None
    )
    from .visualcheck import inspect as visual_check

    rendered = visual_check(out)
    notes = recommendations(report, read(out / "critique.json"), prior)
    assets = inventory(e, report, out)
    production = editions(
        e, report, (out / "interior.pdf").read_bytes(), out / "production", binding
    )
    covers(out)
    for path, sha in report["inputs"].items():
        require(
            digest(e.s.path(path).read_bytes()) == sha,
            "stale",
            "Project input changed during export",
            path=path,
        )
    summary = dict(
        title=r["title"],
        brand=r["brand"],
        style=plan.brand.style.name,
        briefColor=plan.brand.style.headings,
        colors=[
            getattr(plan.brand.style, k) for k in ("ink", "headings", "accent", "rule", "paper")
        ],
        template=plan.template.name,
        design=compact(plan),
        checksum=plan.revision(),
        assets=assets,
        production=production,
        review=dict(
            delta=delta,
            notes=notes,
            rendered={k: rendered[k] for k in ("pdf_sha256", "counts", "findings", "scope")},
            editorial=report.get("critique", {}).get("editorial"),
            intake=intake,
            completion=scan(e.s, report),
            art_check=art_check,
            flags=changes["flags"],
            moved=changes["moved"],
            previous=prior["page_count"] if baseline else 0,
            low=changes["low_resolution"],
            reflow=sum(
                prior["sources"].get(key) != value for key, value in report["sources"].items()
            ),
            base=prior["version"] if baseline else "",
        ),
        native=(out / "adobe.pdf").is_file(),
        idml=(out / "InDesign.zip").is_file(),
        spread=spreads(e, r),
    )
    write(out / "book.json", summary)
    files = {
        p.relative_to(out).as_posix(): digest(p.read_bytes())
        for p in sorted(out.rglob("*"))
        if p.is_file()
    }
    write(out / "checksums.json", files)
    return summary


def verify_folder(out):
    require(
        (out / "checksums.json").is_file(),
        "proof",
        "This folder is not a publication proof. Make one with layout_edition_publishing or the "
        "publishing command",
    )
    files = read(out / "checksums.json")
    require(
        {
            "book.json",
            "design.json",
            "interior.pdf",
            "report.json",
            "production/production.json",
            *(f"production/{k}.pdf" for k in ("digital", "paperback", "hardcover", "collector")),
        }
        <= files.keys(),
        "proof",
        "Incomplete revision",
    )
    for name, sha in files.items():
        file = out / name
        require(
            file.resolve().is_relative_to(out.resolve())
            and file.is_file()
            and not file.is_symlink()
            and digest(file.read_bytes()) == sha,
            "proof",
            "Modified or missing production file",
            file=name,
        )
    return digest(files)


def sample_status(folder):
    revision = verify_folder(folder)
    history = records(folder)
    return dict(
        revision=revision,
        validation=validate(folder, revision, history),
        printers=read(folder / "production/production.json").get("printers", {}),
        inspections=history,
        schema=Observation.model_json_schema(),
    )


def build_family(root, plan, out, binding, baseline=None, native=False):
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new proof folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "family"
        row = snapshot(root, plan, binding, stage, baseline, native=native)
        sha = verify_folder(stage)
        stage.rename(out)
    return dict(path=str(out), checksum=sha, review=row["review"], production=row["production"])


def entries(folder, key):
    path = folder / "books" / key
    return sorted(
        p
        for p in path.iterdir()
        if re.fullmatch(r"[0-9]{6}", p.name) and p.resolve() == p.absolute() and p.is_dir()
    )


def state(folder):
    from .signoff import review as review_items

    result = []
    for k, config in read(folder / "catalog.json").items():
        history = []
        for f in entries(folder, k):
            row = read(f / "book.json")
            history.append(
                dict(
                    number=f.name,
                    inspections=records(f),
                    count=row["spread"]["count"],
                    checksum=row["checksum"],
                    placements=row["assets"]["placements"],
                    slots={key: item["asset"] for key, item in row["assets"]["slots"].items()},
                    images={key: item["sha256"] for key, item in row["assets"]["images"].items()},
                )
            )
        result.append(
            dict(
                **row,
                id=k,
                history=history,
                approvals=review_items(f, row, verify_folder(f)),
                current=f.name,
                scope=config.get("scope", ""),
                brief=config["brief"],
                engine=config["engine"],
            )
        )
    return dict(
        devices=device_kits(folder),
        books=result,
        templates={k: t.model_dump() for k, t in library().items() if t.parts},
        motifs=MOTIFS,
    )


def device_kits(folder, create=False):
    devices = {}
    for paper in calibration.PAPER:
        path = folder.resolve() / "device" / paper
        require(path.resolve() == path, "path", "Use local device records")
        if not path.exists() and create:
            calibration.create(path, paper)
        if path.exists():
            devices[paper] = calibration.check(path)
            require(devices[paper]["paper"] == paper, "paper", "Wrong test kit")
    return devices


def refresh(folder):
    from .. import __version__

    device_kits(folder, create=True)
    data = json.dumps(state(folder), ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    html = (
        branded(Path(__file__).with_name("publishing.html"))
        .replace("<!--VERSION-->", __version__)
        .replace("/*CATALOG*/", data)
    )
    with TemporaryDirectory(dir=folder) as tmp:
        pending = Path(tmp) / "index.html"
        pending.write_text(html, encoding="utf-8", newline="\n")
        pending.replace(folder / "index.html")


def create(config, out):
    base = config.resolve().parent
    books = Catalog.model_validate(read(config)).books
    require(len({b.id for b in books}) == len(books), "book", "Choose unique book IDs")
    require(
        not out.exists() and not out.is_symlink(), "exists", "Choose a new publication directory"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp).resolve() / "library"
        projects = {}
        for spec in books:
            root = (base / spec.project).resolve()
            if spec.design:
                require(
                    not (spec.brand or spec.template),
                    "design",
                    "Choose a saved design or give a brand and brief",
                )
                plan = Plan.model_validate(read(base / spec.design))
            else:
                require(spec.brand, "brand", "Choose a brand")
                brand = load(spec.brand if spec.brand in catalog() else str(base / spec.brand))
                plan = draft(root, spec.brief, brand, spec.template, spec.engine)
            parent = folder / "books" / spec.id
            parent.mkdir(parents=True)
            stage = parent / "000001"
            snapshot(
                root,
                plan,
                spec.binding,
                stage,
                base / spec.baseline if spec.baseline else None,
                base / spec.proof if spec.proof else None,
                spec.native,
                spec.preserve_pages,
            )
            verify_folder(stage)
            projects[spec.id] = dict(
                root=str(root), scope=spec.scope, brief=spec.brief, engine=spec.engine
            )
        write(folder / "catalog.json", projects)
        (folder / "revision.txt").write_text(digest(projects), encoding="utf-8", newline="\n")
        refresh(folder)
        folder.rename(out)
    return dict(path=str(out / "index.html"), books=len(books))


def verify_catalog(folder):
    config = read(folder / "catalog.json")
    require(
        digest(config) == (folder / "revision.txt").read_text(encoding="utf-8"),
        "stale",
        "Catalog changed",
    )
    device_kits(folder)
    result = {}
    for key in config:
        chain = entries(folder, key)
        require(
            chain and [p.name for p in chain] == [f"{i + 1:06d}" for i in range(len(chain))],
            "history",
            "Missing revision",
        )
        previous = None
        for f in chain:
            revision = verify_folder(f)
            result[f.relative_to(folder).as_posix()] = revision
            validate(f, revision, records(f))
            plan = Plan.model_validate(read(f / "design.json"))
            if previous:
                require(plan.builder.parent == previous, "history", "Broken design lineage")
            previous = plan.revision()
    return dict(ok=True, books=len(config), revisions=result)


class Action(Model):
    action: Literal["save", "preview", "restore", "direct", "repair", "cover", "inspect", "measure"]
    paper: Literal["a4", "letter"] | None = None
    measurement: calibration.Measurement | None = None
    observation: Observation | None = None
    refocus: bool = False
    id: Key
    current: str = Field(pattern=r"^[0-9]{6}$")
    checksum: Hash
    design: dict | None = None
    binding: Binding | None = None
    page: int = Field(default=1, ge=1)
    target: str | None = Field(None, pattern=r"^[0-9]{6}$")
    brief: str = ""
    engine: Literal["apple", "rules"] = "rules"
    template: Key | None = None
    native: bool = False
    preserve_pages: bool = False


def live(folder, revision, body):
    with LOCK:
        req = Action.model_validate(body)
        config = read(folder / "catalog.json")
        require(
            digest(config) == revision and req.id in config, "catalog", "Choose an existing title"
        )
        if req.action == "measure":
            require(
                req.measurement and req.paper in device_kits(folder),
                "device",
                "Choose a device kit",
            )
            item = calibration.check(folder / "device" / req.paper, req.measurement)
            refresh(folder)
            return item
        root = Path(config[req.id]["root"])
        chain = entries(folder, req.id)
        old = chain[-1]
        prev = Plan.model_validate(read(old / "design.json"))
        require(
            req.current == old.name and req.checksum == prev.revision(),
            "stale",
            "A newer revision exists. Reload the desk.",
        )
        base = verified(old)
        for key, sha in base["inputs"].items():
            path = (root / key).resolve()
            require(
                path.is_relative_to(root) and path.is_file() and digest(path.read_bytes()) == sha,
                "stale",
                "Project inputs changed. Rebuild the workspace.",
                file=key,
            )
        if req.action == "inspect":
            require(req.observation, "sample", "Enter the measured sample")
            item = record(old, req.observation)
            refresh(folder)
            return item
        if req.action == "restore":
            target = next((f for f in chain if f.name == req.target), None)
            require(target, "history", "Choose a previous revision")
            verify_folder(target)
            candidate = Plan.model_validate(read(target / "design.json"))
            settings = Binding.model_validate(
                read(target / "production/production.json")["settings"]
            )
        else:
            candidate = Plan.model_validate(
                {**(req.design or compact(prev)), "brand": prev.brand.model_dump()}
            )
            settings = req.binding or Binding.model_validate(
                read(old / "production/production.json")["settings"]
            )
        if req.action == "repair":
            from .remedy import repair_plan

            result = repair_plan(root, candidate, refocus=req.refocus)
            del result["original"]
            result["design"] = compact(Plan.model_validate(result["design"]))
            return result
        if req.action == "direct":
            options = propose(root, candidate, req.brief, req.engine, req.template)
            for item in options:
                item["design"] = compact(Plan.model_validate(item["design"]))
            return dict(options=options)
        plan = revise(prev, candidate)
        if req.action == "cover":
            from base64 import b64encode

            from .production import cover, load_cover

            e, _ = compose_edition(root, plan.patch())
            art, _ = load_cover(e, settings)
            dimensions = settings.dimensions("paperback", e.d.trim_mm, len(e.pages))
            data, ppi = cover(e, "paperback", dimensions, settings, art)
            with pdf.PdfDocument(data) as doc:
                image = b64encode(thumbnail(render(doc, 1, 1300), 1300)).decode()
            return dict(preview="data:image/webp;base64," + image, ppi=ppi)
        if req.action == "preview":
            e, r = compose_edition(root, plan.patch())
            report = impact(plan, base, r)
            return dict(
                spread=spreads(e, r),
                images=preview_pages(e, min(req.page, len(e.pages))),
                flags=report["flags"],
                moved=report["moved"],
                ok=report["ok"],
                issues=report["issues"],
                art=r["art"],
            )
        verify_folder(old)
        new = old.parent / f"{len(chain) + 1:06d}"
        with TemporaryDirectory(dir=old.parent) as tmp:
            stage = Path(tmp) / "new"
            snapshot(
                root,
                plan,
                settings,
                stage,
                old,
                native=req.native,
                preserve_pages=req.preserve_pages,
            )
            verify_folder(stage)
            require(not new.exists(), "stale", "Reload for the latest revision")
            stage.rename(new)
            refresh(folder)
        return dict(ok=True, current=new.name)
