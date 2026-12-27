"""Reuse paper data but require new supplier evidence for each edition."""

from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import Field

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from . import bound, factory
from .bindingcheck import interior
from .brandbook import write
from .identity import Hash
from .publishing import entries, read, sample_status, verify_catalog
from .qualification import assess_pair, coverage, interior_holds
from .samples import Printer


class Paper(Model):
    format: Literal["kernfinch.paper/1"]
    printer: Printer
    binding: Literal["paperback", "hardcover", "jacket"]
    name: str = Field(pattern=r"\S", max_length=120)
    reference: str = Field(pattern=r"\S", max_length=150)
    min_pages: int = Field(ge=1, le=1024)
    max_pages: int = Field(ge=1, le=1024)
    multiple: int = Field(ge=1, le=64)
    caliper_mm: float = Field(ge=0.02, le=0.5)
    allowance_mm: float = Field(ge=0, le=30)
    trim_tolerance_mm: float = Field(ge=0, le=10)
    spine_tolerance_mm: float = Field(ge=0, le=10)
    fold_tolerance_mm: float | None = Field(None, ge=0, le=10)

    def estimate(self, printer, pages):
        require(
            self.printer == printer and self.min_pages <= self.max_pages,
            "paper",
            "Check printer and page limits",
        )
        require(
            self.binding == "paperback" or self.fold_tolerance_mm is not None,
            "paper",
            "Specify fold tolerance for case and jacket inspections",
        )
        return dict(
            estimated_spine_mm=round(ceil(pages / 2) * self.caliper_mm + self.allowance_mm, 4),
            eligible=self.min_pages <= pages <= self.max_pages and pages % self.multiple == 0,
        )


class Confirmation(Model):
    """The supplier confirms these details for a specific page count and stock."""

    profile_sha256: Hash
    reference: str = Field(pattern=r"\S", max_length=150)
    template_sha256: Hash
    pages: int = Field(ge=1, le=1024)
    sheet: factory.Sheet | None = None

    def stock(self, paper, pages):
        values = paper.model_dump()
        require(
            self.profile_sha256 == digest(values) and self.pages == pages,
            "stale",
            "Reconfirm the paper profile and final page count with the printer",
        )
        return factory.Stock.model_validate(
            {
                **{k: v for k, v in values.items() if k in factory.Stock.model_fields},
                **self.model_dump(exclude={"profile_sha256"}),
            }
        )


def prepare(library, book, printer, out, profile=None, template=None, confirmation=None):
    library, out = Path(library).resolve(), Path(out)
    require(
        not out.exists() and not out.is_symlink() and not out.resolve().is_relative_to(library),
        "path",
        "Use a new directory outside the library",
    )
    require(
        bool(template) == bool(confirmation) and (not template or profile),
        "paper",
        "Supply both the sheet and confirmation with a profile",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, TemporaryDirectory(dir=out.parent) as tmp:
        verify_catalog(library)
        config = read(library / "catalog.json")
        require(book in config, "book", "Choose a current book")
        folder = entries(library, book)[-1]
        state = sample_status(folder)
        row = state["printers"].get(printer)
        require(row, "paper", "Build this printer profile first")
        info = coverage(config[book]["root"], folder)
        pages = info["pages"]
        require(row["pages"] == pages, "stale", "Rebuild the print pair")
        report = read(folder / "report.json")
        pair = assess_pair(printer, row, state["validation"][printer], report, info)
        paper = Paper.model_validate(strict_load(profile.read_bytes())) if profile else None
        paperback = paper is None or paper.binding == "paperback"
        # A case or jacket has the same pages as the paperback, and a wrap of its own.
        holds = list(pair["hold"]) if paperback else interior_holds(report, info)
        dest = Path(tmp) / "job"
        dest.mkdir()
        path = folder / "production" / "printers" / printer / "interior.pdf"
        source = interior(path.read_bytes(), pages, row["trim_mm"]) if path.is_file() else None
        if source is None:
            holds.append("Missing interior")
        job = dict(
            book=book,
            printer=printer,
            revision=state["revision"],
            pages=pages,
            trim_mm=row["trim_mm"],
            interior=source,
            proof_id=pair["proof_id"] if paperback else None,
            current_paperback_spine_mm=pair["spine_mm"],
            warnings=pair["warnings"],
            holds=holds,
            physical="Awaiting bound copy",
            inspection=None,
        )
        if paper:
            job.update(
                paper.estimate(printer, pages),
                profile_sha256=digest(paper.model_dump()),
                binding=paper.binding,
                stock=paper.name,
            )
            write(dest / "paper.json", paper.model_dump())
            if not job["eligible"]:
                holds.append("Extent outside the paper profile or signature multiple")
            if paperback:
                job["estimate_minus_wrap_mm"] = round(
                    job["estimated_spine_mm"] - pair["spine_mm"], 4
                )
        else:
            holds.append("Awaiting stock profile")
            write(
                dest / "paper.json",
                dict.fromkeys(Paper.model_fields)
                | dict(format="kernfinch.paper/1", printer=printer, binding="paperback"),
            )
        if not template:
            holds.append("Awaiting edition-specific supplier sheet and confirmation")
            write(
                dest / "confirmation.json",
                dict(
                    pages=pages,
                    profile_sha256=job.get("profile_sha256"),
                    template_sha256=None,
                    reference=None,
                    sheet=None,
                ),
            )
        else:
            evidence = Confirmation.model_validate(strict_load(confirmation.read_bytes()))
            stock = evidence.stock(paper, pages)
            write(dest / "confirmation.json", evidence.model_dump())
            write(dest / "stock.json", stock.model_dump())
            measured = factory.measure(template, dest / "stock.json", library, book, dest / "fit")
            require(
                measured["sheet"]["binding"] == paper.binding,
                "paper",
                "Binding differs from the stock profile",
            )
            job.update(
                template_sha256=stock.template_sha256,
                confirmed_spine_mm=measured["sheet"]["spine_mm"],
                estimate_minus_sheet_mm=measured["delta_mm"],
            )
            if not holds:
                if "review" in measured:
                    job["inspection"] = "review.json"
                if "fit_form" in measured:
                    job["inspection"] = "fit.json"
            holds.extend(h for h in measured["holds"] if h not in holds)
        write(dest / "job.json", job)
        dest.rename(out)
        return job


def check(library, folder):
    """Recreate a confirmed job from its saved inputs before reading any measurements."""
    folder = Path(folder)
    prior = read(folder / "job.json")
    require(
        prior.get("inspection") in ("review.json", "fit.json"),
        "paper",
        "Resolve stock and supplier holds first",
    )
    fit = folder / "fit"
    with LOCK, TemporaryDirectory() as tmp:
        out = Path(tmp) / "checked"
        job = prepare(
            library,
            prior["book"],
            prior["printer"],
            out,
            folder / "paper.json",
            fit / "supplier.pdf",
            folder / "confirmation.json",
        )
        require(job == prior, "stale", "The print job has changed")
        form = job["inspection"]
        for file in (out / "fit").iterdir():
            original = fit / file.name
            if file.name == form:
                require(
                    read(original) | {"observation": None} == read(file),
                    "stale",
                    "The inspection specification changed",
                )
            elif file.name != "guides.pdf":
                require(
                    original.read_bytes() == file.read_bytes(),
                    "stale",
                    "The supplier proof changed",
                )
        return (
            bound.inspect(library, fit / form)
            if form == "review.json"
            else factory.inspect_fit(library, fit)
        )
