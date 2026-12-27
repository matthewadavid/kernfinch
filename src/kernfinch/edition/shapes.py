"""What a book's JSON files must hold. A wrong value is reported by its file and place, before
the layout meets it. Settings not named here are left alone."""

import json
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, ValidationError

from ..failures import explain, unfit
from ..model import LayoutError, require


class Shape(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class Chapter(Shape):
    running: str | None = None
    tailpiece: str | None = None


class Part(Shape):
    title: str
    starts: str


class Slot(Shape):
    slot: str


class Motif(Shape):
    band: str


class Pending(Shape):
    label: str
    chapter: str
    line: int


class Book(Shape):
    title: str
    chapters: dict[str, Chapter]
    subtitle: str | None = None
    descriptor: str | None = None
    author: str | None = None
    publisher: str | None = None
    series: str | int | None = None
    series_position: str | int | float | None = None
    parts: list[Part] | None = None
    maps: dict[str, Slot] | None = None
    clock_motif: Motif | None = None
    pending_references: list[Pending] | None = None


class Pins(Shape):
    # Each marker is a number, x, y and label.
    markers: dict[str, list[tuple[int | str, int | float, int | float, str]]]


class Front(Shape):
    series: str
    title: str
    subtitle: str
    author: str


class Spine(Shape):
    title: str
    author: str


class Back(Shape):
    series: str
    hook: str
    blurb: list[str]
    inside_label: str
    inside: list[str]
    content_note: str
    credits: str
    tagline: str
    imprint: str
    url: str


class Cover(Shape):
    front: Front
    spine: Spine
    back: Back
    editions: dict[str, dict]
    art: str | None = None
    mark: str | None = None


BOOK = "manuscript/book.json"
SHAPES = {BOOK: Book, "pins.json": Pins, "cover.json": Cover}
PROJECT = ("system.json", "pins.json", BOOK)  # The files every book has or can have.


@contextmanager
def named(file):
    """Say which file holds the settings that do not fit, and what is wrong with the first."""
    try:
        yield
    except ValidationError as exc:
        raise LayoutError(
            "schema", f"{file}: {unfit(exc)}", file=file, issues=explain(exc)["issues"]
        ) from exc


def given(settings):
    """A setting of null counts as left out."""
    return {k: v for k, v in settings.items() if v is not None}


def shaped(data, file):
    """The settings read from one of the book's files, once they are known to fit."""
    require(isinstance(data, dict), "schema", f"{file} must hold a JSON object", file=file)
    if file in SHAPES:
        with named(file):
            SHAPES[file].model_validate_json(json.dumps(data))
        data = given(data)
    if file == BOOK:
        data["chapters"] = {k: given(v) for k, v in data["chapters"].items()}
    return data
