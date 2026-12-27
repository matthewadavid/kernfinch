"""Read-only production gates. Keep PDF syntax, external PDF/X and printer requirements separate."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field
from pypdf import PdfReader

from ..comparison import sha
from ..model import Model, require
from .identity import Hash
from .pdfx import check


class PrintProfile(Model):
    name: str = Field(min_length=1, max_length=120)
    component: Literal["interior", "paperback", "hardcover"] = "interior"
    trim_mm: list[Annotated[float, Field(gt=0)]] = Field(min_length=2, max_length=2)
    bleed_mm: float = Field(ge=0, le=100)
    pages: int = Field(ge=1, le=1024)
    target_ppi: int = Field(default=300, ge=72, le=1200)
    expected_icc: Hash
    preferred_formats: list[str] = Field(
        default_factory=lambda: ["PDF/X-4"], min_length=1, max_length=10
    )
    notes: str = ""


def run_tool(program, *args):
    path = shutil.which(str(program))
    if not path:
        return dict(status="unavailable")
    try:
        call = subprocess.run([path, *map(str, args)], capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(status="error", reason=str(exc)[:160])
    return dict(
        status="pass" if call.returncode == 0 else "fail",
        code=call.returncode,
        stdout=call.stdout.decode(errors="replace"),
        stderr=call.stderr.decode(errors="replace")[:400],
    )


def independent(path, command):
    raw = run_tool(command, "inspect", "--check", "pdfx", "--input", path)
    if "code" not in raw:
        return raw
    try:
        info = json.loads(raw["stdout"])
        verdict = info["pdfx"]
        return dict(
            engine="pdfnative-cli",
            status="pass"
            if raw["code"] == 0
            and verdict["valid"] is True
            and not verdict["errors"]
            and info.get("pdfxConformance") == "PDF/X-4"
            else "fail",
            pages=info["pageCount"],
            errors=verdict["errors"],
            warnings=verdict["warnings"],
            scope="PDF/X-4 structural checks",
        )
    except (ValueError, KeyError, TypeError):
        return dict(status="error", reason=raw.get("stderr") or "No PDF/X report")


def classic_structure(path, target):
    """Inspect the actual object graph with a second parser for our opaque CMYK subset."""
    raw = run_tool("qpdf", "--json", "--json-key=qpdf", "--json-stream-data=none", path)
    if raw["status"] != "pass":
        raw.pop("stdout", None)
        return raw
    try:
        header, objects = json.loads(raw["stdout"])["qpdf"]

        def visit(o):
            if isinstance(o, dict):
                yield o
                for v in o.values():
                    yield from visit(v)
            elif isinstance(o, list):
                for v in o:
                    yield from visit(v)

        records = list(visit(objects))
        errors = []
        if header["pdfversion"] != "1.3":
            errors.append("version")
        info = [o for o in records if "/GTS_PDFXVersion" in o]
        ident = "PDF/X-1:2001" if target == "PDF/X-1a:2001" else target
        if (
            len(info) != 1
            or info[0].get("/GTS_PDFXVersion") != "u:" + ident
            or info[0].get("/GTS_PDFXConformance")
            != ("u:" + target if target == "PDF/X-1a:2001" else None)
        ):
            errors.append("identity")
        if sum(o.get("/S") == "/GTS_PDFX" and "/DestOutputProfile" in o for o in records) != 1:
            errors.append("output intent")
        if any(
            {
                "/SMask",
                "/OCProperties",
                "/ExtGState",
                "/Group",
                "/CA",
                "/ca",
                "/AA",
                "/AcroForm",
                "/Encrypt",
                "/Metadata",
                "/Mask",
            }
            & o.keys()
            for o in records
        ):
            errors.append("transparency or unsupported features")
        if any(
            o.get("/Subtype") == "/Image" and o.get("/ColorSpace") != "/DeviceCMYK" for o in records
        ):
            errors.append("image color space")
        pages = sum(o.get("/Type") == "/Page" for o in records)
        return dict(
            engine="qpdf",
            status="fail" if errors else "pass",
            pages=pages,
            errors=errors,
            warnings=[],
            scope="Second parser for PDF 1.3 identity, intent, CMYK images and opacity. No ISO certification.",
        )
    except (ValueError, AttributeError, KeyError, TypeError):
        return dict(status="error", reason="Unexpected qpdf object report")


def press_check(path, spec, command="pdfnative"):
    spec = PrintProfile.model_validate(spec)
    path = Path(path).resolve()
    start = sha(path)
    result = check(path, spec.expected_icc)
    classic = result["target"] in ("PDF/X-1a:2001", "PDF/X-3:2002")
    third = classic_structure(path, result["target"]) if classic else independent(path, command)
    tests = {("qpdf_objects" if classic else "pdfnative"): third}
    for tool, args in [
        ("qpdf", ["--check"]),
        ("gs", ["-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dPDFSTOPONERROR", "-sDEVICE=nullpage"]),
    ]:
        test = run_tool(tool, *args, path)
        test.pop("stdout", None)
        tests[tool] = test
    pdf = PdfReader(path, strict=True)
    failures = []
    warnings = []
    if len(pdf.pages) != spec.pages:
        failures.append(dict(code="pages", actual=len(pdf.pages)))
    if third.get("status") in ("unavailable", "error"):
        # Without the second validator the file is unverified, not miscounted.
        failures.append(
            dict(
                code="validator_unavailable",
                tool="qpdf" if classic else str(command),
                status=third["status"],
                **({"reason": third["reason"]} if third.get("reason") else {}),
            )
        )
    elif third.get("pages") != len(pdf.pages):
        failures.append(dict(code="independent_page_count"))
    for n, p in enumerate(pdf.pages, 1):
        trim, bleed = p.trimbox, p.bleedbox
        mm = 25.4 / 72
        dims = [round(float(v) * mm, 3) for v in (trim.width, trim.height)]
        edges = [
            round(float(b - a) * mm, 3)
            for a, b in zip(
                [bleed.left, bleed.bottom, trim.right, trim.top],
                [trim.left, trim.bottom, bleed.right, bleed.top],
            )
        ]
        if p.rotation or any(abs(a - b) > 0.1 for a, b in zip(spec.trim_mm, dims)):
            failures.append(dict(page=n, code="trim", mm=dims))
        if any(v < spec.bleed_mm - 0.05 for v in edges):
            failures.append(dict(page=n, code="bleed", mm=edges))
    images = run_tool("pdfimages", "-list", path)
    if images["status"] == "pass":
        samples = []
        low = []
        for line in images["stdout"].splitlines()[2:]:
            fields = line.split()
            if len(fields) < 14 or fields[2] != "image":
                continue
            try:
                pg, x, y = int(fields[0]), int(fields[12]), int(fields[13])
            except ValueError:
                failures.append(dict(code="image_measurement"))
                continue
            samples.append((pg, x, y))
            if min(x, y) < spec.target_ppi:
                low.append(dict(page=pg, ppi=min(x, y)))
        images = {"status": "pass", "placements": len(samples), "low": low}
        if result["images"] and not samples:
            failures.append(dict(code="missing_image_measurements"))
        if low:
            warnings.append(dict(code="below_target", pages=sorted({t["page"] for t in low})))
    tests["pdfimages"] = images
    if result["target"] not in spec.preferred_formats:
        warnings.append(dict(code="format_review", preferred=spec.preferred_formats))
    if third.get("warnings"):
        warnings.append(dict(code="external_warnings"))
    require(start == sha(path), "changed", "File changed during preflight")
    passed = result["ok"] and not failures and all(v["status"] == "pass" for v in tests.values())
    return dict(
        ok=passed and not warnings,
        structural_checks=passed,
        certified=False,
        decision="blocked" if not passed else "review" if warnings else "checks_passed",
        pdf_sha256=start,
        profile=spec.model_dump(),
        native=result,
        independent=tests,
        failures=failures,
        warnings=warnings,
    )


def print_job(root, out, icc, spec, design=None, command="pdfnative"):
    """Stage one printer component and publish only an independently checked candidate."""
    from tempfile import TemporaryDirectory

    from .color import PressColor
    from .cover import covers
    from .printpdf import produce

    spec = PrintProfile.model_validate(spec)
    out = Path(out)
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh job directory")
    target = next(
        (
            fmt
            for fmt in spec.preferred_formats
            if fmt in ("PDF/X-4", "PDF/X-1a:2001", "PDF/X-3:2002")
        ),
        None,
    )
    require(target, "standard", "No supported PDF/X format in this printer profile")
    color = PressColor(icc, target)
    require(color.sha == spec.expected_icc, "icc", "Printer profile requires another output intent")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder) / "candidate"
        if spec.component == "interior":
            produce(root, stage, color, design)
        else:
            require(design is None, "design", "Use a cover project for binding settings")
            covers(root, stage, color, spec.component)
        result = press_check(stage / (spec.component + ".pdf"), spec, command)
        if result["structural_checks"]:
            (stage / "press-check.json").write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            stage.rename(out)
            result["output"] = str(out.resolve())
        return result
