"""Cold trials, physical measurements and reversible crop proposals."""

import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError
from pypdf import PdfReader
from reportlab.lib.units import mm

from kernfinch import server
from kernfinch.cli import dispatch, parse
from kernfinch.edition import calibration, publishing, trial
from kernfinch.edition.brands import catalog
from kernfinch.edition.builder import draft
from kernfinch.edition.printers import bleed_fit, fit_axis
from kernfinch.edition.samples import Observation, record, verify_pair
from kernfinch.model import LayoutError, digest

ROOT = Path(__file__).resolve().parents[1] / "examples/edition"


def measurement(sha, **patch):
    raw = dict(
        sheet_sha256=sha,
        device="Inkjet",
        stock="Plain",
        reviewer="Test",
        horizontal_mm=99.8,
        vertical_mm=100.2,
        tolerance_mm=0.2,
        corners="pass",
        fine_type="pass",
        neutrals="pass",
        color="pass",
    )
    return calibration.Measurement.model_validate(raw | patch)


@pytest.mark.parametrize("paper", ["letter", "a4"])
def test_device_kit(tmp_path, paper):
    folder = tmp_path / "kit"
    issued = dispatch(parse(["press-sheet", "--paper", paper, "--out", str(folder)]))
    doc = PdfReader(folder / "sheet.pdf")
    assert len(doc.pages) == 1
    assert (doc.pages[0].mediabox.width, doc.pages[0].mediabox.height) == pytest.approx(
        calibration.PAPER[paper]
    )
    assert "100 mm" in doc.pages[0].extract_text()
    assert dispatch(parse(["press-measure", str(folder)]))["status"] == "Awaiting measurement"
    with pytest.raises(LayoutError):
        calibration.create(folder, paper)
    m = measurement(issued["sheet_sha256"])
    assert calibration.check(folder, m)["status"] == "Local checks passed"
    m.fine_type = "unchecked"
    assert calibration.check(folder, m)["status"] == "Incomplete"
    m.horizontal_mm = 98
    m.corners = "fail"
    result = calibration.check(folder, m)
    assert result["status"] == "Recheck device"
    assert len(result["measurements"]) == 3
    assert result["measurements"][0]["result"]["failures"] == ["horizontal", "corners"]
    assert result["measurements"][0]["result"]["errors_mm"]["horizontal"] == -2
    with pytest.raises(LayoutError, match="another sheet"):
        calibration.check(folder, measurement("0" * 64))
    with pytest.raises(ValidationError):
        measurement(issued["sheet_sha256"], vertical_mm=float("nan"))
    with pytest.raises(LayoutError):
        calibration.check(folder, measurement(issued["sheet_sha256"], stock=" "))
    (folder / "sheet.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError, match="unchanged"):
        calibration.check(folder)


def test_measurement_recomputed(tmp_path):
    folder = tmp_path / "print"
    sha = calibration.create(folder)["sheet_sha256"]
    calibration.check(folder, measurement(sha, color="fail"))
    rec = next((folder / "measurements").glob("*.json"))
    item = publishing.read(rec)
    item["result"]["status"] = "Local checks passed"
    rec.unlink()
    (rec.parent / (digest(item) + ".json")).write_text(json.dumps(item))
    with pytest.raises(LayoutError, match="Invalid test record"):
        calibration.check(folder)


def test_mcp_creates_no_printer_job(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "edition_root", tmp_path)
    a = server.layout_edition_press_sheet("test", "a4")
    b = server.layout_edition_press_sheet("test", "a4")
    assert a["sheet_sha256"] == b["sheet_sha256"]
    assert b["measurements"] == []
    assert (tmp_path / "builds/test/sheet.pdf").is_file()


def cohort(tmp_path):
    root = tmp_path / "book"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("builds"))
    cfg = tmp_path / "catalog.json"
    cfg.write_text(
        json.dumps(
            dict(
                books=[
                    dict(id="one", project="book", brand="lamplight", template="hearth"),
                    dict(
                        id="missing", project="book", brand="lamplight", template="not-a-template"
                    ),
                ]
            )
        )
    )
    lock = tmp_path / "lock.json"
    trial.seal(cfg, lock)
    return cfg, lock


def test_locked_trial_reports_failures_and_detects_tampering(tmp_path):
    cfg, lock = cohort(tmp_path)
    out = tmp_path / "run"
    result = trial.run(cfg, lock, out)
    assert result["finished"] == 1 and "error" in result["books"]["missing"]
    rows = trial.compare(out, out)["books"]
    assert not rows["missing"]["comparable"]
    assert (
        rows["one"]["comparable"]
        and rows["one"]["initial_changed_pages"] == rows["one"]["changed_pages"] == []
    )
    assert not rows["one"]["moved"]
    with pytest.raises(LayoutError):
        trial.run(cfg, lock, out)
    (out / "one/initial/interior.pdf").write_bytes(b"changed")
    with pytest.raises(LayoutError, match="modified"):
        trial.compare(out, out)


@pytest.mark.parametrize("change", ["brief", "art", "deleted", "lock", "scope"])
def test_changed_trial_is_refused_before_composition(change, tmp_path):
    cfg, lock = cohort(tmp_path)
    if change in ("brief", "scope"):
        obj = publishing.read(cfg)
        obj["books"][0][change] = "new"
        cfg.write_text(json.dumps(obj))
    elif change == "art":
        (tmp_path / "book/new.png").write_bytes(b"changed")
    elif change == "deleted":
        (tmp_path / "book/manuscript/01_tide.md").unlink()
    else:
        obj = publishing.read(lock)
        obj["protocol"]["refocus"] = True
        lock.write_text(json.dumps(obj))
    with pytest.raises(LayoutError, match="changed|Modified"):
        trial.run(cfg, lock, tmp_path / "run")
    assert not (tmp_path / "run").exists()


def test_profiles_and_bound_history(tmp_path):
    plan = draft(ROOT, "A literary book", catalog()["lamplight"], "hearth")
    folder = tmp_path / "proof"
    publishing.build_family(
        ROOT, plan, folder, publishing.Binding(profiles=["bookvault", "ingram", "kdp"])
    )
    res = publishing.sample_status(folder)
    assert len(res["validation"]) == 3
    assert all(
        x["files"] == "Geometry verified" and x["physical"] == "Awaiting bound copy"
        for x in res["validation"].values()
    )
    row = res["printers"]["kdp"]
    prod = folder / "production"
    pair = prod / "printers/kdp"
    rev = publishing.read(prod / "production.json")["revision"]
    with pytest.raises(LayoutError):
        verify_pair("kdp", dict(row, geometry=dict(row["geometry"], spine=4.5)), pair, rev)
    obs = Observation(
        printer="kdp",
        proof_id=row["proof_id"],
        reviewer="A",
        sample="1",
        stock="Paper",
        width_mm=row["trim_mm"][0],
        height_mm=row["trim_mm"][1],
        spine_mm=row["geometry"]["spine"],
        trim_tolerance_mm=0.2,
        spine_tolerance_mm=0.2,
        edge="pass",
        registration="fail",
        color="pass",
        binding="pass",
        sequence="pass",
    )
    bad = record(folder, obs)
    obs.sample = "2"
    obs.registration = "pass"
    record(folder, obs)
    report = publishing.sample_status(folder)["validation"]["kdp"]
    assert (
        report["samples"] == {"1": "Rework", "2": "Sample checks passed"}
        and report["physical"] == "Rework"
    )
    obs.sample = "1"
    record(folder, obs)
    assert (
        publishing.sample_status(folder)["validation"]["kdp"]["physical"] == "Sample checks passed"
    )
    bad["result"]["status"] = "Sample checks passed"
    (folder.parent / "inspections/proof" / (digest(bad) + ".json")).write_text(json.dumps(bad))
    with pytest.raises(LayoutError, match="assessment"):
        publishing.sample_status(folder)
    shutil.copyfile(prod / "printers/bookvault/ticket.pdf", pair / "ticket.pdf")
    with pytest.raises(LayoutError, match="ticket"):
        verify_pair("kdp", row, pair, rev)


@pytest.mark.parametrize("focus", [0, 0.5, 1])
def test_bleed_only_redistributes_surplus(focus):
    height = 240 * mm
    frame = height + 6 * mm
    image = frame + 0.8 * mm
    value = fit_axis(-(3 + focus * 0.8) * mm, image, frame, focus, -3.175 * mm, height + 3.175 * mm)
    assert 3 + value * 0.8 >= 3.175 and 3.8 - value * 0.8 >= 3.175
    if focus == 0.5:
        assert value == focus
    assert fit_axis(-3 * mm, frame, frame, 0, -3.175 * mm, height + 3.175 * mm) is None


def test_no_fit_needed_keeps_recipe():
    plan = draft(ROOT, "A literary book", catalog()["lamplight"], "hearth")
    result = bleed_fit(ROOT, plan, "ingram")
    assert result["design"] == plan.patch() and not result["changes"]
    with pytest.raises(LayoutError):
        bleed_fit(ROOT, plan, "bookvault")


def test_studio_visual_note_keeps_scale_and_bound_checks_open(tmp_path):
    folder = tmp_path / "desk"
    publishing.create(ROOT.parent / "publishing.json", folder)
    data = publishing.state(folder)
    book = data["books"][0]
    obs = dict(
        sheet_sha256=data["devices"]["letter"]["sheet_sha256"],
        reviewer="Test",
        device="Test printer",
        visual="pass",
    )
    body = dict(
        action="measure",
        paper="letter",
        measurement=obs,
        id=book["id"],
        current=book["current"],
        checksum=book["checksum"],
    )
    token = (folder / "revision.txt").read_text()
    check = publishing.live(folder, token, body)
    assert check["status"] == "Visual pass, scale pending"
    assert check["measurements"][0]["result"]["errors_mm"] == {}
    assert not publishing.state(folder)["books"][0]["history"][0]["inspections"]
    with pytest.raises(LayoutError):
        publishing.live(folder, token, dict(body, paper="a4"))
    with pytest.raises(LayoutError):
        publishing.live(folder, token, dict(body, measurement=obs | dict(horizontal_mm=100)))
    assert publishing.verify_catalog(folder)["ok"]


def test_whole_paragraph_break_cannot_leave_a_heading_behind():
    from types import SimpleNamespace as Object

    from kernfinch.edition.remedy import heading_pairs, local_edits, safe
    from kernfinch.edition.spreadedit import Edits

    src = Object(
        chapters=[
            (
                "story",
                {},
                [
                    Object(kind=k, src=str(n))
                    for n, k in enumerate(["body", "h2", "body", "body", "h3", "body"])
                ],
            )
        ]
    )
    pairs = heading_pairs(src)
    assert pairs == {("1", "2"), ("4", "5")}
    initial = {"sources": {"1": [1], "2": [1, 2], "4": [2], "5": [2]}}
    broken = {"sources": {"1": [1], "2": [2], "4": [2], "5": [2]}}
    with pytest.raises(LayoutError, match="heading"):
        safe(initial, broken, [], [], None, pairs)
    book = Object(
        s=src,
        pages=[None, Object(section="intro", story_top=0, story_height=100)],
        d=Object(locks={}, keep_breaks=[], breaks={}),
        typography=[
            dict(page=1, line=1, baseline=pos, source=key, section="intro")
            for key, pos in [("2", 65), ("3", 72)]
        ],
    )
    plan = draft(ROOT, "A literary book", catalog()["lamplight"], "hearth")
    plan.edits = Edits()
    trial_plan, _ = local_edits(book, {}, plan, plan, [(2, "short_page")], False, 0.15, set(), {})
    assert trial_plan.edits.breaks == {"3": 0}
    assert not plan.edits.breaks
