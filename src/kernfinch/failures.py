"""What went wrong, in one form for the command line and for agents."""

import traceback
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from PIL.Image import DecompressionBombError
from pydantic import ValidationError
from pypdf.errors import PyPdfError
from pypdfium2 import PdfiumError

from .model import LayoutError

INPUT = (
    ValueError,
    OSError,
    RecursionError,
    PyPdfError,
    PdfiumError,
    BadZipFile,
    ParseError,
    DecompressionBombError,
)


# What pydantic finds wrong with a setting, in words for people. The rest keep its own words.
WRONG = {
    "greater_than_equal": "must be {ge} or more",
    "less_than_equal": "must be {le} or less",
    "greater_than": "must be more than {gt}",
    "less_than": "must be less than {lt}",
    "string_too_long": "must have {max_length} characters or fewer",
    "too_short": "must have {min_length} or more entries",
    "too_long": "must have {max_length} or fewer entries",
    "literal_error": "must be {expected}",
    "extra_forbidden": "is not a setting here",
    "missing": "is missing",
    "int_type": "must be a whole number",
    "int_from_float": "must be a whole number",
    "int_parsing": "must be a whole number",
    "float_type": "must be a number",
    "float_parsing": "must be a number",
    "finite_number": "must be a number",
    "bool_type": "must be true or false",
    "bool_parsing": "must be true or false",
    "string_type": "must be text",
    "model_type": "must be a group of settings",
    "dict_type": "must be a group of settings",
    "list_type": "must be a list",
}


def unfit(exc):
    """The first setting that does not fit, what is wrong with it and where it is, in a sentence."""
    issues = exc.errors(include_input=False, include_url=False)
    issue, kind = issues[0], issues[0]["type"]
    context = {
        k: int(v) if isinstance(v, float) and v.is_integer() else v
        for k, v in issue.get("ctx", {}).items()
    }
    *place, name = [str(step) for step in issue["loc"]] or [""]
    if kind == "value_error":  # Kernfinch's own sentence, which can stand alone.
        text = issue["msg"].removeprefix("Value error, ")
        place = [*place, name] if name else []
    else:
        if kind == "string_too_short":
            least = context["min_length"]
            reason = "must not be empty" if least == 1 else f"must have {least} or more characters"
        elif kind == "string_pattern_mismatch":
            color = context["pattern"] == "^#[0-9a-fA-F]{6}$"
            reason = "must be a color such as #1A2B3C" if color else "is not in the right form"
        elif kind in WRONG:
            reason = WRONG[kind].format(**context)
        else:
            reason = "does not fit: " + issue["msg"]
        text = f"{name.replace('_', ' ') or 'This'} {reason}"
    where = f" (in {'.'.join(place)})" if place else ""
    more = f", and {len(issues) - 1} more" if len(issues) > 1 else ""
    return text + where + more


def explain(exc):
    """The details of an exception. There is always a code and a message."""
    if isinstance(exc, LayoutError):
        return exc.detail
    if isinstance(exc, ValidationError):
        return {
            "code": "schema",
            "message": f"{exc.error_count()} invalid field(s) in {exc.title.removesuffix('Arguments')}",
            "issues": exc.errors(include_input=False, include_url=False, include_context=False),
        }
    if isinstance(exc, INPUT):
        return {"code": "input", "message": str(exc) or type(exc).__name__}
    # Anything else is a defect in Kernfinch, not in the input. Say so, and say where.
    frame = traceback.extract_tb(exc.__traceback__)[-1]
    return {
        "code": "internal",
        "message": "Kernfinch hit an internal error. Please report it with the command and input",
        "type": type(exc).__name__,
        "detail": str(exc),
        "where": f"{Path(frame.filename).name}:{frame.lineno}",
    }
