"""Offline review forms tied to a current printer pair. No printer or network access."""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from .identity import Hash
from .publishing import entries, sample_status, verify_catalog
from .samples import Observation, Printer, assess, record


class Specification(Model):
    template_reference: str = Field(pattern=r"\S", max_length=240)
    binding: Literal["paperback", "perfect-bound paperback"]
    stock: str = Field(pattern=r"\S", max_length=120)
    pages: int = Field(ge=1, le=1024)
    trim_mm: list[Annotated[float, Field(gt=0, le=2000)]] = Field(min_length=2, max_length=2)
    spine_mm: float = Field(gt=0, le=150)
    trim_tolerance_mm: float = Field(ge=0, le=10)
    spine_tolerance_mm: float = Field(ge=0, le=10)


class Review(Model):
    format: Literal["kernfinch.sample/1"]
    book: str = Field(pattern=r"^[a-z][a-z0-9-]{0,38}$")
    revision: Hash
    printer: Printer
    proof_id: Hash
    specification: Specification | None = None
    observation: Observation | None = None


def form(book, revision, key, proof):
    return Review(
        format="kernfinch.sample/1", book=book, revision=revision, printer=key, proof_id=proof
    ).model_dump()


def inspect(library, path, save=False):
    from .publishing import read, verified
    from .qualification import assess_pair, coverage

    data = strict_load(path.read_bytes())
    review = Review.model_validate(data)
    with LOCK:
        library = Path(library).resolve()
        verify_catalog(library)
        catalog = read(library / "catalog.json")
        require(review.book in catalog, "sample", "Choose a book in this library")
        folder = entries(library, review.book)[-1]
        state = sample_status(folder)
        key = review.printer
        row = state["printers"].get(key)
        require(
            row and state["revision"] == review.revision and review.proof_id == row.get("proof_id"),
            "stale",
            "Use a form from the current revision and printer pair",
        )
        source = coverage(catalog[review.book]["root"], folder)
        pair = assess_pair(key, row, state["validation"][key], verified(folder), source)
        holds = list(pair["hold"])
        spec = review.specification
        obs = review.observation
        result = None
        if spec is None:
            holds.append("Awaiting supplier specification")
        else:
            if spec.pages != row["pages"] or any(
                abs(t - u) > 0.01 for t, u in zip(spec.trim_mm, row["trim_mm"], strict=True)
            ):
                holds.append("Rebuild for the supplier trim or page count")
            if abs(spec.spine_mm - row["geometry"]["spine"]) > 0.01:
                holds.append("Rebuild the wrap for the confirmed spine")
            if obs:
                require(
                    obs.printer == key
                    and obs.proof_id == review.proof_id
                    and obs.stock == spec.stock
                    and obs.trim_tolerance_mm == spec.trim_tolerance_mm
                    and obs.spine_tolerance_mm == spec.spine_tolerance_mm,
                    "sample",
                    "Match the ticket, stock and supplier tolerances",
                )
                if not holds:
                    result = assess(row, obs)
        require(
            not obs or spec is not None,
            "sample",
            "Enter the supplier specification before recording an observation",
        )
        saved = False
        if save:
            require(
                obs and result and not holds,
                "sample",
                "Resolve specification holds and enter a physical observation first",
            )
            record(folder, obs, specification=spec.model_dump(mode="json"))
            saved = True
        return dict(
            book=review.book,
            printer=key,
            proof_id=review.proof_id,
            form_sha256=digest(data),
            holds=holds,
            physical=result["status"] if result else "Awaiting bound copy",
            assessment=result,
            recorded=saved,
            previous=pair["physical"],
            scope="Measurements only. No order, publication or printer approval.",
        )
