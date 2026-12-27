"""Console contract. JSON on stdout, including document and composition failures."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import __version__
from .book import Book, compile_book
from .compose import compose
from .failures import explain
from .flow import flow
from .model import Document, LayoutError, require, strict_load
from .operations import Batch, edit, fit
from .output import publish


def read(path):
    with path.open("rb") as f:
        return strict_load(f.read(4_000_001), path.name)


def page_list(text):
    """Pages typed with commas between them."""
    parts = [part.strip() for part in text.split(",")]
    require(
        all(re.fullmatch("[0-9]{1,5}", part) for part in parts),
        "pages",
        "Give page numbers with commas between them, such as 1,3",
        pages=text,
    )
    return [int(part) for part in parts]


def parse(args):
    cli = argparse.ArgumentParser(
        prog="kernfinch", description="Compose, inspect and proof editable publications."
    )
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="command", required=True)
    sub.add_parser("new", help="Print a complete starter document")
    config = sub.add_parser(
        "mcp-config", help="Print MCP client settings for this checkout, with absolute paths"
    )
    config.add_argument("--source", type=Path, help="Document to preload")
    config.add_argument("--edition-root", type=Path, help="Book project to open")
    mcp = sub.add_parser("mcp", help="Start the local stdio MCP server")
    mcp.add_argument(
        "--edition-root",
        type=Path,
        help="Allow book measurement and preview within this project, and builds into its builds/ folder",
    )
    mcp.add_argument("--source", type=Path, help="Preload one document for revision-based editing")
    mcp.add_argument(
        "--root",
        type=Path,
        help="Folder that linked images resolve under. Defaults to the --source folder",
    )
    mcp.add_argument(
        "--history",
        type=Path,
        help="Keep revisions and edit history in this folder so they survive a restart. "
        "Defaults to .kernfinch/revisions in the --root or --source folder",
    )
    mcp.add_argument("--no-history", action="store_true", help="Keep revisions in memory only")
    manuscript = sub.add_parser("flow", help="Paginate UTF-8 text into an editable document")
    manuscript.add_argument("source", type=Path)
    manuscript.add_argument("--title", required=True)
    critique = sub.add_parser(
        "critique",
        help="Review rendered page balance, hierarchy, readability and illustration risks",
    )
    critique.add_argument("root", type=Path)
    critique.add_argument("--page", type=int)
    critique.add_argument("--design", type=Path)
    explore = sub.add_parser(
        "explore", help="Build three complete design directions and an offline proof gallery"
    )
    explore.add_argument("root", type=Path)
    explore.add_argument("--out", type=Path, required=True)
    explore.add_argument("--start", type=int, default=1)
    manuscript.add_argument("--design", choices=["book", "journal"], default="book")
    manuscript.add_argument("--style")
    fixed = sub.add_parser("restyle", help="Recompose a fixed document with a portable style")
    fixed.add_argument("source", type=Path)
    fixed.add_argument("--style", required=True)
    fixed.add_argument("--roles", type=Path)
    consistency = sub.add_parser("check-style", help="Verify a report against a series baseline")
    consistency.add_argument("report", type=Path)
    consistency.add_argument("--against", type=Path)
    presets = sub.add_parser(
        "styles", help="List portable styles, export a preset or validate a JSON style"
    )
    presets.add_argument("style", nargs="?")
    gallery = sub.add_parser(
        "style-studio", help="Compose a style library with native sample pages"
    )
    gallery.add_argument("root", type=Path)
    gallery.add_argument("--out", type=Path, required=True)
    gallery.add_argument(
        "--pages", default="1", help="Comma-separated physical pages in the base book"
    )
    words = sub.add_parser(
        "words", help="Compare positioned PDF words and trace manuscript paragraphs"
    )
    words.add_argument("original", type=Path)
    words.add_argument("candidate", type=Path)
    words.add_argument("--out", type=Path, required=True)
    words.add_argument("--source", type=Path)
    words.add_argument("--report", type=Path)
    words.add_argument(
        "--visual", action="store_true", help="Render offline page pairs with word-level highlights"
    )
    extract = sub.add_parser(
        "extract-style", help="Infer type and palette rules from a selectable PDF"
    )
    extract.add_argument("reference", type=Path)
    extract.add_argument("--root", type=Path)
    extract.add_argument("--out", type=Path, required=True)
    extract.add_argument("--name")
    diff = sub.add_parser(
        "style-diff", help="Record changes between resolved styles or hierarchy files"
    )
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    learn = sub.add_parser("learn", help="Infer reusable rules from several reference PDFs")
    learn.add_argument("books", type=Path, nargs="+")
    learn.add_argument("--root", type=Path)
    learn.add_argument("--name", default="House style")
    learn.add_argument("--parent", default="winter")
    learn.add_argument("--out", type=Path, required=True)
    tune = sub.add_parser("improve", help="Measure and improve paper transitions on rendered pages")
    tune.add_argument("root", type=Path)
    tune.add_argument("--reference", type=Path)
    tune.add_argument("--out", type=Path, required=True)
    tune.add_argument(
        "--align",
        action="store_true",
        help="Compare native spot and inner bleed geometry against a reference",
    )
    pre = sub.add_parser(
        "press-check", help="Run native, external and printer checks on a press PDF"
    )
    pre.add_argument("pdf", type=Path)
    pre.add_argument("--profile", type=Path, required=True)
    pre.add_argument("--validator", default="pdfnative")
    job = sub.add_parser(
        "print-job",
        help="Choose the printer's preferred supported format, export and check one component",
    )
    job.add_argument("root", type=Path)
    for option in ("profile", "out", "icc"):
        job.add_argument("--" + option, type=Path, required=True)
    job.add_argument("--design", type=Path)
    job.add_argument("--validator", default="pdfnative")
    work = sub.add_parser("designer", help="Assemble one visual workspace from a verified edition")
    work.add_argument("root", type=Path)
    for arg in ("edition", "out", "spreads", "words", "studio"):
        work.add_argument("--" + arg, type=Path, required=arg in ("edition", "out"))
    work.add_argument("--page", type=int, default=1)
    desk = sub.add_parser("spreads", help="Compare alternative breaks and lock spread designs")
    desk.add_argument("root", type=Path)
    desk.add_argument("--out", type=Path, required=True)
    desk.add_argument("--pages", default="2", help="Starting physical pages, comma separated")
    desk = sub.add_parser(
        "publishing", help="Build an integrated publishing workspace from a catalog"
    )
    desk.add_argument("catalog", type=Path)
    desk.add_argument("--out", type=Path, required=True)
    desk.add_argument("--live", action="store_true")
    for name in ("publishing-open", "publishing-check"):
        sub.add_parser(name).add_argument("folder", type=Path)
    readiness = sub.add_parser(
        "manuscript-check",
        help="Find missing sections, provisional art and production instructions before layout",
    )
    readiness.add_argument("root", type=Path)
    first = sub.add_parser(
        "start", help="Print a text to fill in for a magazine, newsletter, flyer or other piece"
    )
    first.add_argument("kind", nargs="?", help="Without a kind, the list of them")
    first.add_argument("--out", type=Path, help="New Markdown file")
    quick = sub.add_parser(
        "make", help="Turn a manuscript into a finished book, or a text into a print piece"
    )
    quick.add_argument("files", type=Path, nargs="+", help="Word or Markdown, or a book folder")
    quick.add_argument(
        "--kind",
        help="A print piece and not a book: magazine, newsletter, flyer, poster, handout, "
        "brochure, menu or postcard. A text can also say it at its top",
    )
    quick.add_argument("--style", help="See the command brands. Otherwise lamplight")
    quick.add_argument("--title", help="Otherwise the first heading, or the name of the file")
    quick.add_argument("--author", default="", help="Also puts a cover on the book")
    quick.add_argument("--drawing", help="The drawing on the cover, such as ship or lantern")
    quick.add_argument("--cover", type=Path, help="Your own picture for the cover")
    quick.add_argument(
        "--cover-look",
        choices=["poster", "framed", "full", "band", "arch", "medallion", "label"],
        help="How the cover places its picture. poster fills the cover",
    )
    quick.add_argument("--size", help="Page width and height in mm, such as 152.4x228.6")
    quick.add_argument("--template", help="Another page layout. See the command templates")
    quick.add_argument("--illustrations", type=Path, help="Match local artwork to narrative cues")
    quick.add_argument("--out", type=Path, required=True, help="New folder")
    ingest = sub.add_parser(
        "ingest", help="Create a book from one DOCX or Markdown files in reading order"
    )
    ingest.add_argument("files", type=Path, nargs="+")
    ingest.add_argument("--title", required=True)
    ingest.add_argument("--author", default="")
    ingest.add_argument("--illustrations", type=Path, help="Match local artwork to narrative cues")
    ingest.add_argument("--assets", type=Path, help="Allowed root for linked illustrations")
    ingest.add_argument(
        "--external", type=Path, help="JSON map of external page IDs to readable labels"
    )
    ingest.add_argument("--out", type=Path, required=True)
    scan = sub.add_parser(
        "art-check", help="Estimate source resolution and frame budgets before pagination"
    )
    scan.add_argument("root", type=Path)
    scan.add_argument("--design", type=Path)
    scan.add_argument("--ppi", type=int, default=300)
    sign = sub.add_parser(
        "signoff", help="Review manuscript and artwork decisions for the latest edition"
    )
    sign.add_argument("library", type=Path)
    sign.add_argument("book")
    sign.add_argument("--decision", type=Path)
    sign.add_argument("--asset", type=Path)
    sign.add_argument("--record", action="store_true")
    template = sub.add_parser(
        "cover-template", help="Measure a printer PDF, compare stock and fit the current cover"
    )
    fit = sub.add_parser(
        "cover-fit", help="Check a case or jacket reading against a supplier proof"
    )
    study = sub.add_parser("composition-study", help="Compare and rank branded design alternatives")
    study.add_argument("root", type=Path)
    study.add_argument("design", type=Path)
    study.add_argument("--brief", default="")
    study.add_argument("--engine", choices=["rules", "apple"], default="rules")
    study.add_argument("--out", type=Path)
    rendered = sub.add_parser(
        "composition-check", help="Verify the proposed treatment against rendered proofs"
    )
    for name in ("study", "original", "candidate"):
        rendered.add_argument(name, type=Path)
    proof_review = sub.add_parser(
        "proof-review", help="Build an offline reading and illustration review for a native proof"
    )
    proof_review.add_argument("proof", type=Path)
    proof_review.add_argument("--out", type=Path, required=True)
    proof_review.add_argument("--answers", type=Path)
    table = sub.add_parser(
        "table-kit", help="Build duplex card sheets and tiled maps at physical scale"
    )
    table.add_argument("plan", type=Path)
    table.add_argument("--assets", type=Path, required=True)
    table.add_argument("--out", type=Path, required=True)
    revise = sub.add_parser(
        "revise-proof", help="Apply approved illustration edits and kit sections in a new edition"
    )
    revise.add_argument("project", type=Path)
    revise.add_argument("proof", type=Path)
    revise.add_argument("--out", type=Path, required=True)
    for option in ("answers", "kit", "assets", "design"):
        revise.add_argument("--" + option, type=Path)
    screen = sub.add_parser("accessibility", help="Check reading copy structure and page order")
    screen.add_argument("pdf", type=Path)
    ready = sub.add_parser(
        "readiness", help="Verify reading copy, supplier job and publisher decision"
    )
    ready.add_argument("library", type=Path)
    ready.add_argument("book")
    ready.add_argument("--printer", choices=["bookvault", "kdp", "ingram"], required=True)
    ready.add_argument("--job", type=Path)
    ready.add_argument("--decision", type=Path)
    ready.add_argument("--record", action="store_true")
    press = sub.add_parser(
        "press-profile", help="Plan stock, spine and inspection for a current book"
    )
    press.add_argument("library", type=Path)
    press.add_argument("book")
    press.add_argument("--printer", choices=["bookvault", "kdp", "ingram"], required=True)
    for option in ("profile", "template", "confirmation", "out"):
        press.add_argument("--" + option, type=Path, required=option == "out")
    inspect_job = sub.add_parser(
        "press-inspect", help="Reverify the supplier proof and inspect a measured sample"
    )
    inspect_job.add_argument("library", type=Path)
    inspect_job.add_argument("folder", type=Path)
    comparison = sub.add_parser(
        "binding-check", help="Compare a saved book to supplier PDF templates at actual size"
    )
    comparison.add_argument("library", type=Path)
    comparison.add_argument("book")
    comparison.add_argument("templates", nargs="+", type=Path)
    comparison.add_argument("--stock", type=Path, action="append", default=[])
    comparison.add_argument("--out", type=Path, required=True)
    fit.add_argument("library", type=Path)
    fit.add_argument("folder", type=Path)
    template.add_argument("template", type=Path)
    template.add_argument("--art", type=Path, help="Illustration for the front panel")
    study = sub.add_parser(
        "cover-study", help="Make illustrated paperback, case and jacket studies"
    )
    study.add_argument("library", type=Path)
    study.add_argument("book")
    study.add_argument("--art", type=Path, required=True)
    for cmd in (study, template):
        cmd.add_argument(
            "--framed",
            action="store_true",
            help="Fit the complete illustration at a minimum of 300 ppi",
        )
    study.add_argument("--out", type=Path, required=True)
    visual = sub.add_parser(
        "visual-check", help="Measure the saved interior and inspect facing pages"
    )
    visual.add_argument("proof", type=Path)
    studio = sub.add_parser(
        "reference-studio", help="Create a local citation review with editable decisions"
    )
    studio.add_argument("project", type=Path)
    studio.add_argument("--folio-source", type=Path)
    studio.add_argument("--out", type=Path, required=True)
    link = sub.add_parser(
        "reference-bind", help="Audit printed page references or bind them in a new project"
    )
    link.add_argument("project", type=Path)
    link.add_argument("--map", type=Path)
    link.add_argument(
        "--verified-only",
        action="store_true",
        help="Withhold weak, conflicting or unconfirmed range links",
    )
    link.add_argument(
        "--folio-source", type=Path, help="Companion Markdown with original page markers"
    )
    link.add_argument("--out", type=Path)
    link.add_argument(
        "--web-sources",
        action="store_true",
        help="Typeset standalone HTTPS bibliography bullets as live titles with domains",
    )
    template.add_argument("--spec", type=Path)
    template.add_argument("--library", type=Path)
    template.add_argument("--book")
    template.add_argument("--out", type=Path)
    bound = sub.add_parser(
        "bound-check",
        help="Compare supplier specifications and bound sample measurements with the latest local paperback",
    )
    bound.add_argument("library", type=Path)
    bound.add_argument("review", type=Path)
    bound.add_argument(
        "--record", action="store_true", help="Append a completed inspection to the local library"
    )
    qualify = sub.add_parser(
        "qualify", help="Inspect the latest complete editions and build local sample kits"
    )
    qualify.add_argument("library", type=Path)
    qualify.add_argument("--out", type=Path, help="New folder for printer-specific sample packages")
    sheet = sub.add_parser("press-sheet", help="Create a single-sheet device test without printing")
    sheet.add_argument("--paper", choices=["letter", "a4"], default="letter")
    sheet.add_argument("--out", required=True, type=Path)
    measurements = sub.add_parser(
        "press-measure", help="Review or record a scale sheet measurement"
    )
    measurements.add_argument("folder", type=Path)
    measurements.add_argument("--record", type=Path)
    for name, help_text in [
        ("trial-lock", "Freeze a publishing cohort before layout"),
        ("trial-run", "Compose a locked cohort and retain failures"),
    ]:
        trial = sub.add_parser(name, help=help_text)
        trial.add_argument("catalog", type=Path)
        trial.add_argument("--out", required=True, type=Path)
        if name == "trial-lock":
            trial.add_argument("--refocus", action="store_true")
        else:
            trial.add_argument("lock", type=Path)
    compare = sub.add_parser("trial-compare", help="Compare two runs of the same locked cohort")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    fit_bleed = sub.add_parser(
        "bleed-fit", help="Propose a reversible three-edge crop using existing pixels"
    )
    fit_bleed.add_argument("root", type=Path)
    fit_bleed.add_argument("design", type=Path)
    fit_bleed.add_argument("--profile", choices=["kdp", "ingram"], default="kdp")
    bleed = sub.add_parser(
        "bleed-proof", help="Check existing PDF paint and prove a 3.175 mm three-edge interior"
    )
    bleed.add_argument("source", type=Path)
    bleed.add_argument("--out", type=Path, required=True)
    sample = sub.add_parser(
        "proof-check", help="Inspect a print revision or append a measured sample"
    )
    sample.add_argument("folder", type=Path)
    sample.add_argument("--record", type=Path, help="JSON record of a physical sample")
    repair = sub.add_parser(
        "repair-layout", help="Measure and propose a reversible typography revision"
    )
    repair.add_argument("root", type=Path)
    repair.add_argument("design", type=Path)
    repair.add_argument(
        "--refocus",
        action="store_true",
        help="Include a reversible alternative to a manuscript crop",
    )
    director = sub.add_parser("art-direct", help="Measure three design directions")
    director.add_argument("root", type=Path)
    director.add_argument("design", type=Path)
    director.add_argument("--brief", required=True)
    director.add_argument("--engine", default="rules", choices=("rules", "apple"))
    director.add_argument("--base")
    editions = sub.add_parser(
        "editions", help="Produce four editions and compare to an earlier proof"
    )
    editions.add_argument("root", type=Path)
    editions.add_argument("design", type=Path)
    editions.add_argument("--binding", type=Path)
    editions.add_argument("--baseline", type=Path)
    editions.add_argument("--native", action="store_true")
    editions.add_argument("--out", type=Path, required=True)
    builder = sub.add_parser(
        "template-builder", help="Build a drag and drop workspace for a book or sheet"
    )
    builder.add_argument("root", type=Path)
    builder.add_argument("--out", required=True, type=Path)
    builder.add_argument("--design", type=Path)
    builder.add_argument("--sheet", type=Path)
    builder.add_argument("--page", type=int)
    builder.add_argument("--brand", action="append")
    builder.add_argument("--live", action="store_true")
    create = sub.add_parser("template-create", help="Design a template from an editorial brief")
    create.add_argument("root", type=Path)
    create.add_argument("brief")
    create.add_argument("--brand")
    create.add_argument("--base")
    create.add_argument("--name")
    create.add_argument("--engine", choices=["rules", "apple"], default="rules")
    extract = sub.add_parser(
        "template-extract",
        help="Measure PDF, IDML or native InDesign pages into an editable template",
    )
    extract.add_argument("reference", type=Path)
    extract.add_argument("--root", type=Path)
    extract.add_argument("--brand")
    extract.add_argument("--base")
    extract.add_argument("--out", required=True, type=Path)
    for command, help_text in [
        ("template-revise", "Save a changed template design as the next version of its recipe"),
        ("template-share", "Print a template design without its brand and history"),
        ("template-family", "Draft the cover, campaign and announcement sheets for a book"),
    ]:
        op = sub.add_parser(command, help=help_text)
        op.add_argument("design", type=Path)
        if command == "template-revise":
            op.add_argument("candidate", type=Path)
        if command == "template-family":
            op.add_argument("root", type=Path)
        if command == "template-share":
            op.add_argument("--brand")
    approve = sub.add_parser(
        "template-approve", help="Record a named approval for one verified proof"
    )
    approve.add_argument("folder", type=Path)
    approve.add_argument("--reviewer", required=True)
    shelf = sub.add_parser("templates", help="Search and rank the publication library")
    shelf.add_argument("query", nargs="?", default="")
    shelf.add_argument("--collection")
    gallery = sub.add_parser(
        "template-library", help="Build a browsable library with optional manuscript proofing"
    )
    gallery.add_argument("--out", required=True, type=Path)
    gallery.add_argument("--root", type=Path)
    gallery.add_argument("--brand", action="append")
    check_template = sub.add_parser("check-template", help="Verify a published template proof")
    check_template.add_argument("folder", type=Path)
    check_template.add_argument("--approval", type=Path)
    for command, help_text in [
        ("template-plan", "Save the resolved template and brand as a design patch on stdout"),
        (
            "template-build",
            "Publish a book or standalone sheet with an optional Adobe return proof",
        ),
        ("template-impact", "Report changes from applying a layout to an edition"),
    ]:
        tool = sub.add_parser(command, help=help_text)
        tool.add_argument("template", help="Template ID or saved design.json")
        tool.add_argument("--brand", help="Imprint ID or profile JSON")
        tool.add_argument("--mode", choices=["full", "palette"])
        tool.add_argument("--section", action="append", help="Section anchor=template ID")
        tool.add_argument("--part", action="append", help="Component=value")
        if command != "template-plan":
            tool.add_argument("root", type=Path)
            tool.add_argument("--baseline", type=Path)
        if command == "template-build":
            tool.add_argument("--out", type=Path, required=True)
            tool.add_argument("--sheet", type=Path)
            tool.add_argument(
                "--family",
                action="store_true",
                help="Generate a front cover, square announcement and campaign hero",
            )
            tool.add_argument(
                "--supplements",
                type=Path,
                help="Named cover, handout or campaign sheets to build with a branded interior",
            )
            tool.add_argument("--idml", action="store_true")
            tool.add_argument(
                "--preserve-pages",
                action="store_true",
                help="Break text threads at proof page boundaries",
            )
            tool.add_argument("--native", action="store_true")
    studio = sub.add_parser("brand-studio", help="Compare imprint identities on a manuscript")
    studio.add_argument("root", type=Path)
    studio.add_argument("--out", type=Path, required=True)
    studio.add_argument("--pages", default="1,3")
    studio.add_argument("--brand", action="append", help="Preset or brand JSON. Repeat to compare.")
    studio.add_argument("--brief")
    studio.add_argument("--logo", type=Path)
    studio.add_argument("--reference", type=Path)
    studio.add_argument("--name")
    advice = sub.add_parser(
        "brand-suggest", help="Rank three design directions from a brief, logo or PDF"
    )
    advice.add_argument("brief", nargs="?", default="")
    advice.add_argument("--root", type=Path)
    advice.add_argument("--reference", type=Path)
    advice.add_argument("--logo", type=Path)
    advice.add_argument("--name")
    styles = sub.add_parser(
        "style-list", help="Show the styles for make, or the three that suit what you describe"
    )
    styles.add_argument(
        "brief", nargs="*", help='What you are making, such as "a ghost story set in winter"'
    )
    profile = sub.add_parser("brands", help="List the styles, or print the whole profile of one")
    profile.add_argument("brand", nargs="?", help="The key of a style")
    faces = sub.add_parser(
        "brand-fonts", help="Show whether a project has an imprint's typefaces, or copy them in"
    )
    faces.add_argument("brand")
    faces.add_argument("--root", type=Path, required=True)
    faces.add_argument(
        "--copy",
        action="store_true",
        help="Copy them from this computer into the project's fonts folder",
    )
    kit = sub.add_parser(
        "brand-kit", help="Save a versioned brand, guidelines, colors and optional proof"
    )
    kit.add_argument("brand")
    kit.add_argument("--out", type=Path, required=True)
    kit.add_argument("--root", type=Path)
    kit.add_argument("--icc", type=Path)
    kit.add_argument("--approve", help="Exact review hash to approve after proofing")
    kit.add_argument("--mode", choices=["palette", "full"], default="full")
    kit.add_argument("--baseline", type=Path, help="Earlier edition report.json for comparison")
    check = sub.add_parser(
        "check-brand", help="Check a kit folder or audit a report with a profile"
    )
    check.add_argument("brand")
    check.add_argument("--report", type=Path)
    check.add_argument("--mode", choices=["palette", "full"], default="full")
    impact = sub.add_parser(
        "brand-impact", help="Measure a proposed brand across one or more books"
    )
    impact.add_argument("brand")
    impact.add_argument("roots", nargs="+", type=Path)
    impact.add_argument("--mode", choices=["palette", "full"], default="full")
    schema = sub.add_parser("schema", help="Print JSON Schema")
    schema.add_argument(
        "type",
        choices=[
            "document",
            "batch",
            "book",
            "design",
            "style",
            "hierarchy",
            "printer",
            "brand",
            "catalog",
            "binding",
            "template",
            "sheet",
            "reconciliation",
            "paper",
            "confirmation",
            "stock",
            "decision",
        ],
        nargs="?",
        default="document",
    )
    press = sub.add_parser(
        "press", help="Compose a CMYK PDF/X candidate with an explicit output profile"
    )
    press.add_argument("root", type=Path)
    press.add_argument(
        "--standard", choices=["PDF/X-4", "PDF/X-1a:2001", "PDF/X-3:2002"], default="PDF/X-4"
    )
    press.add_argument("--out", type=Path, required=True)
    press.add_argument("--icc", type=Path, required=True)
    press.add_argument(
        "--wrap", action="store_true", help="Build the cover bindings in this project"
    )
    preflight = sub.add_parser(
        "preflight", help="Check the Kernfinch CMYK subset and profile in a PDF"
    )
    preflight.add_argument("pdf", type=Path)
    preflight.add_argument("--icc", type=Path, help="Also verify the exact output profile")
    diag = sub.add_parser(
        "diagnose", help="Explain paragraph fit, optical alignment and flagged pages"
    )
    diag.add_argument("root", type=Path)
    diag.add_argument("--page", type=int)
    diag.add_argument("--design", type=Path, help="JSON with temporary design overrides")
    edition = sub.add_parser(
        "edition", help="Compose an illustrated manuscript using native type and table layout"
    )
    edition.add_argument("root", type=Path)
    edition.add_argument(
        "--out",
        type=Path,
        help="Write the interior PDF and native report. Omit for diagnostics only",
    )

    for parser in (edition, press):
        parser.add_argument("--style", help="Named library style or portable style JSON")
        parser.add_argument(
            "--design", type=Path, help="Apply a design revision without changing project files"
        )
    check_revision = sub.add_parser(
        "review", help="Check the entire book for reflow and try safe adjustments"
    )
    check_revision.add_argument("root", type=Path)
    check_revision.add_argument("--design", type=Path)
    register = sub.add_parser(
        "register", help="Test artwork alignment against a matching reference PDF"
    )
    register.add_argument("root", type=Path)
    register.add_argument("reference", type=Path)
    register.add_argument("--out", required=True, type=Path)
    art = sub.add_parser("direct", help="Explain automatic placement and table decisions")
    art.add_argument("root", type=Path)
    art.add_argument("--design", type=Path)
    art.add_argument("--page", type=int)
    editor = sub.add_parser(
        "editor", help="Create a local visual editor from a verified reading proof"
    )
    editor.add_argument("root", type=Path)
    editor.add_argument("--edition", type=Path, required=True)
    editor.add_argument("--out", type=Path, required=True)
    editor.add_argument("--page", type=int, default=1)
    live = sub.add_parser(
        "live", help="Open an editor with native recomposition and PDF export on loopback"
    )
    live.add_argument("root", type=Path)
    live.add_argument("--editor", type=Path, required=True)
    live.add_argument("--no-browser", action="store_true")
    wrap = sub.add_parser(
        "wrap", help="Compose paperback and case wraps from binding dimensions, art and cover copy"
    )
    wrap.add_argument("root", type=Path)
    wrap.add_argument("--out", type=Path, required=True)
    book = sub.add_parser(
        "book", help="Paginate a multi-chapter book spec. Print compiled JSON or export with --out."
    )
    book.add_argument("source", type=Path)
    book.add_argument("--style")
    book.add_argument("--out", type=Path)
    book.add_argument("--previews", action="store_true")
    compare = sub.add_parser("compare", help="Compare two PDF interiors page by page")
    compare.add_argument("original", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument(
        "--guide", type=Path, help="JSON with start, jumps, caption and note for the reader"
    )
    compare.add_argument(
        "--reports",
        type=Path,
        nargs=2,
        help="Original and candidate reports containing anchor_pages",
    )
    compare.add_argument(
        "--typography",
        type=Path,
        help="Add line and image warnings from the candidate typography.json (requires --reports)",
    )
    compare.add_argument("--out", type=Path, required=True)
    compare.add_argument(
        "--lock",
        action="store_true",
        help="Fail after review on any text, geometry, page count or bookmark change",
    )
    compare.add_argument("--sample", type=Path, help="Optional independently typeset excerpt")
    compare.add_argument(
        "--first", type=int, help="First original page covered by the excerpt (default: 1)"
    )
    idml = sub.add_parser("export-idml", help="Write a document as IDML for InDesign")
    idml.add_argument("source", type=Path)
    idml.add_argument(
        "--preserve-pages",
        action="store_true",
        help="Keep editable text and table fragments on their proof pages",
    )
    idml.add_argument("--design", type=Path, help="Edition patch or brand kit design.json")
    idml.add_argument(
        "--single-pages",
        action="store_true",
        help="Separate edition pages with room for mirrored spine bleed",
    )
    idml.add_argument("--icc", type=Path, help="CMYK printer profile for an edition package")
    idml.add_argument(
        "--package",
        action="store_true",
        help="Create a new folder with images, bundled fonts and verification manifest",
    )
    idml.add_argument(
        "--native",
        action="store_true",
        help="Measure and refit overflow in Adobe InDesign on macOS before publishing an edition",
    )
    check_idml = sub.add_parser("check-idml", help="Verify a portable IDML folder after transfer")
    check_idml.add_argument("folder", type=Path)
    check_idml.add_argument(
        "--native", action="store_true", help="Recheck a temporary copy with InDesign on macOS"
    )
    check_idml.add_argument(
        "--native-pdf", type=Path, help="Also export the Adobe proof to a new PDF"
    )
    check_idml.add_argument(
        "--prepare", help="Write a new local .idml file inside the package with rebased image links"
    )
    idml.add_argument(
        "--out", type=Path, required=True, help="New .idml file, or a new folder with --package"
    )
    idml.add_argument("--root", type=Path, help="Folder for linked images and fonts")
    reading = sub.add_parser(
        "reading-pdf", help="Write a book and its cover as one PDF to read on screen"
    )
    reading.add_argument("root", type=Path, help="Book folder")
    reading.add_argument("--cover", type=Path, help="Cover as a page document (.json) or a PDF")
    reading.add_argument("--design", type=Path, help="Saved design (JSON) to build the book with")
    reading.add_argument("--out", type=Path, required=True, help="New .pdf file")
    word = sub.add_parser(
        "import-docx", help="Read a Word manuscript as book Markdown, or into a book's chapters"
    )
    word.add_argument("docx", type=Path)
    word.add_argument("--edition-root", type=Path, help="Add it to this book as a chapter")
    word.add_argument(
        "--references", type=Path, help="Reviewed citation changes for this Word file (JSON)"
    )
    word.add_argument("--name", help="Chapter file name, e.g. 03_dusk (with --edition-root)")
    word.add_argument(
        "--short-page-lists",
        action="store_true",
        help="Also infer a second page in a two-item named list",
    )
    word.add_argument(
        "--expected",
        type=Path,
        help="JSON file mapping unlisted manuscript paths to their expected SHA-256 for intentional replacement",
    )
    word.add_argument("--after", help="Place the chapter after this one in book.json")
    word.add_argument(
        "--split",
        action="store_true",
        help="Start a chapter at each title or level 1 heading: NAME-01, NAME-02...",
    )
    word.add_argument(
        "--front",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Add a title page and contents first (default: only for a book with no chapters)",
    )
    word.add_argument(
        "--literary",
        action="store_true",
        help="Set it as fiction: one chapter per level 1 heading, indented paragraphs, drop "
        "caps, and the Word file's copyright, dedication and epigraph pages",
    )
    for name, description in (
        ("inspect", "Compose and check all pages"),
        ("edit", "Return a guarded candidate document"),
        ("fit", "Rank permitted heights for one frame"),
        ("export", "Write a verified proof bundle"),
    ):
        cmd = sub.add_parser(name, help=description)
        cmd.add_argument("source", type=Path)
        if name == "inspect":
            cmd.add_argument("--detail", action="store_true")
            cmd.add_argument("--page", type=int)
        elif name == "edit":
            cmd.add_argument("batch", type=Path)
        elif name == "fit":
            cmd.add_argument("frame")
            cmd.add_argument("heights", type=float, nargs="+")
        else:
            cmd.add_argument(
                "--out",
                type=Path,
                required=True,
                help="New directory for proof.pdf and report.json",
            )
            cmd.add_argument("--previews", action="store_true", help="Render each page to PNG")
    return cli.parse_args(args)


def advice(answer, styles):
    """The styles that suit a description, for reading in a terminal."""
    if answer["clear"]:
        out = ["", "These styles suit it, the best first."]
    else:
        out = [
            "",
            "Nothing in the description points clearly to one style. Here are three to look at.",
            "Say what kind of thing it is, what it is about and who reads it for a better answer.",
        ]
    for row in answer["directions"]:
        style = styles[row["direction"]]
        wide, high = row["make"]["size_mm"]
        out += ["", f"  {row['direction']}  {style['suits']}"]
        out += [f"    {line}" for line in row["reason"]]
        if row["avoid"]:
            out.append(f"    Not for: {row['avoid'][0].lower()}{row['avoid'][1:]}")
        out.append(f"    Page: {wide:g} x {high:g} mm")
    out += ["", "Make the first one:"]
    out += [f"  {line}" for line in answer["directions"][0]["make"]["commands"]]
    if "brief" in answer["evidence"]:
        out += ["", "make uses the colors and typefaces of the style. For the ones you named, run"]
        out += ["kernfinch brand-suggest with the same words."]
    out += ["", *answer["notes"]] if answer["notes"] else []
    return "\n".join(out)


def dispatch(args):
    if args.command == "manuscript-check":
        from .edition.completion import inspect

        return inspect(args.root)
    if args.command == "style-list":
        from .edition.brands import listing, propose

        if args.brief:
            print(advice(propose(" ".join(args.brief)), listing()))
            return None
        group = None
        for key, row in listing().items():
            if row["group"] != group:
                group = row["group"]
                print(f"\n{group}")
            print(f"  {key:<14}{row['suits'] or row['description']}")
        print("\nUse one with: kernfinch make story.docx --style KEY --out MyBook")
        print('Not sure? Say what it is: kernfinch style-list "a ghost story set in winter"')
        return None
    if args.command == "start":
        from .edition.pieces import KINDS, starter

        if not args.kind:
            return dict(ok=True, kinds={k: said for k, (_, said) in KINDS.items()})
        text = starter(args.kind.lower())
        if not args.out:
            print(text, end="")
            return None
        require(not args.out.exists(), "exists", "Choose a new file for --out", path=str(args.out))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8", newline="\n")
        return dict(ok=True, kind=args.kind.lower(), text=str(args.out))
    if args.command == "make":
        from .edition.quick import make

        size = None
        if args.size:
            found = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", args.size.strip())
            require(found, "size", "Give the size as width x height in mm, such as 152.4x228.6")
            size = [float(v) for v in found.groups()]
        from .edition import pieces

        kind = args.kind or pieces.kind_of(args.files[0])
        if kind:
            require(len(args.files) == 1, "input", "A print piece is one Markdown file")
            unused = dict(template=args.template, illustrations=args.illustrations)
            unused |= {"cover-look": args.cover_look, "author": args.author}
            for name, value in unused.items():
                require(not value, "input", f"--{name} is for books and not for a {kind}")
            return pieces.make(
                args.files[0],
                args.out,
                kind,
                args.style,
                args.title,
                size,
                args.cover,
                args.drawing,
            )
        return make(
            args.files,
            args.style,
            args.out,
            args.title,
            args.author,
            size,
            args.template,
            args.illustrations,
            args.drawing,
            args.cover,
            args.cover_look,
        )
    if args.command == "ingest":
        from .edition.intake import ingest

        return ingest(
            args.files,
            args.out,
            args.title,
            args.author,
            args.assets,
            read(args.external) if args.external else None,
            illustrations=args.illustrations,
        )
    if args.command == "art-check":
        from .edition.quality import preflight
        from .edition.templates import Plan

        return preflight(
            args.root, Plan.model_validate(read(args.design)) if args.design else None, args.ppi
        )
    if args.command == "signoff":
        from .edition.signoff import inspect as signoff

        return signoff(args.library, args.book, args.decision, args.asset, args.record)
    if args.command == "reference-studio":
        from .edition.reconciliation import studio as references

        return references(args.project, args.out, args.folio_source)
    if args.command == "reference-bind":
        from .edition.semantic import bind as bind_references

        return bind_references(
            args.project,
            args.map,
            args.out,
            args.folio_source,
            verified_only=args.verified_only,
            web_sources=args.web_sources,
        )
    if args.command == "visual-check":
        from .edition.visualcheck import inspect as inspect_visual

        return inspect_visual(args.proof)
    if args.command == "composition-study":
        from .edition.compositions import study
        from .edition.templates import Plan

        return study(
            args.root,
            Plan.model_validate(read(args.design)),
            args.brief,
            args.out,
            engine=args.engine,
        )
    if args.command == "composition-check":
        from .edition.compositions import review_rendered

        return review_rendered(args.study, args.original, args.candidate)
    if args.command == "table-kit":
        from .edition.tablekit import impose

        return impose(read(args.plan), args.assets, args.out)
    if args.command == "revise-proof":
        from .edition.reproof import revise

        return revise(
            args.project,
            args.proof,
            args.out,
            assets=args.assets,
            answers=read(args.answers) if args.answers else None,
            kit=read(args.kit) if args.kit else None,
            design=read(args.design) if args.design else None,
        )
    if args.command == "proof-review":
        from .edition.proofreview import export

        return export(args.proof, args.out, read(args.answers) if args.answers else None)
    if args.command == "accessibility":
        from .edition.readiness import accessibility

        return accessibility(args.pdf)
    if args.command == "readiness":
        from .edition.readiness import readiness

        return readiness(
            args.library, args.book, args.printer, args.job, args.decision, args.record
        )
    if args.command == "press-profile":
        from .edition.pressprofile import prepare

        return prepare(
            args.library,
            args.book,
            args.printer,
            args.out,
            args.profile,
            args.template,
            args.confirmation,
        )
    if args.command == "press-inspect":
        from .edition.pressprofile import check as check_job

        return check_job(args.library, args.folder)
    if args.command == "binding-check":
        from .edition.bindingcheck import compare as compare_bindings

        return compare_bindings(args.library, args.book, args.templates, args.out, args.stock)
    if args.command == "cover-fit":
        from .edition.factory import inspect_fit

        return inspect_fit(args.library, args.folder)
    if args.command == "cover-study":
        from .edition.factory import study

        return study(args.library, args.book, args.art, args.out, args.framed)
    if args.command == "cover-template":
        from .edition.factory import measure

        return measure(
            args.template, args.spec, args.library, args.book, args.out, args.art, args.framed
        )
    if args.command == "bound-check":
        from .edition.bound import inspect as inspect_bound

        return inspect_bound(args.library, args.review, args.record)
    if args.command == "qualify":
        from .edition.qualification import qualify

        return qualify(args.library, args.out)
    if args.command in ("press-sheet", "press-measure"):
        from .edition import calibration

        if args.command == "press-sheet":
            return calibration.create(args.out, args.paper)
        measurement = (
            calibration.Measurement.model_validate(read(args.record)) if args.record else None
        )
        return calibration.check(args.folder, measurement)
    if args.command.startswith("trial-"):
        from .edition import trial

        if args.command == "trial-lock":
            return trial.seal(args.catalog, args.out, args.refocus)
        if args.command == "trial-run":
            return trial.run(args.catalog, args.lock, args.out)
        return trial.compare(args.before, args.after)
    if args.command == "bleed-proof":
        from .edition.bleedproof import recover

        return recover(args.source, args.out)
    if args.command in (
        "publishing",
        "repair-layout",
        "bleed-fit",
        "proof-check",
        "publishing-check",
        "publishing-open",
        "art-direct",
        "editions",
    ):
        from .edition import publishing
        from .edition.editor import serve

        if args.command == "proof-check":
            folder = args.folder.resolve()
            if args.record:
                return publishing.record(
                    folder, publishing.Observation.model_validate(read(args.record))
                )
            return publishing.sample_status(folder)
        if args.command == "publishing-check":
            return publishing.verify_catalog(args.folder.resolve())
        if args.command == "publishing-open":
            folder = args.folder.resolve()
            publishing.verify_catalog(folder)
            publishing.refresh(folder)
            return serve(folder, folder)
        if args.command == "publishing":
            result = publishing.create(args.catalog, args.out)
            if args.live:
                serve(args.out, args.out)
            return result
        design = publishing.Plan.model_validate(read(args.design))
        if args.command == "bleed-fit":
            from .edition.printers import bleed_fit

            return bleed_fit(args.root, design, args.profile)
        if args.command == "repair-layout":
            from .edition.remedy import repair_plan

            return repair_plan(args.root, design, refocus=args.refocus)
        if args.command == "art-direct":
            return publishing.propose(args.root, design, args.brief, args.engine, args.base)
        binding = publishing.Binding.model_validate(read(args.binding) if args.binding else {})
        return publishing.build_family(
            args.root, design, args.out, binding, args.baseline, args.native
        )
    if args.command == "mcp":
        from .server import run

        require(
            not args.edition_root or (args.edition_root / "system.json").is_file(),
            "input",
            "--edition-root is not a book folder: it has no system.json",
            path=str(args.edition_root),
        )
        require(not args.root or args.root.is_dir(), "input", "No such folder", path=str(args.root))
        root = args.root or (args.source.resolve().parent if args.source else None)
        history = args.history or (root / ".kernfinch/revisions" if root else None)
        return run(
            Document.model_validate(read(args.source)) if args.source else None,
            args.edition_root,
            root.resolve() if root else None,
            None if args.no_history else history,
        )
    if args.command == "new":
        return starter()
    if args.command == "mcp-config":
        import shutil

        # A checkout has the launcher at its root; an installed package has a script.
        launcher = Path(__file__).resolve().parents[2] / "kernfinch"
        if not launcher.is_file():
            found = shutil.which("kernfinch")
            require(found, "installation", "Cannot find the kernfinch launcher")
            launcher = Path(found).resolve()
        command = ["mcp"]
        for flag, path in (("--source", args.source), ("--edition-root", args.edition_root)):
            if path:
                require(path.exists(), "input", "No such file or folder", path=str(path))
                command += [flag, str(path.resolve())]
        return {"mcpServers": {"kernfinch": {"command": str(launcher), "args": command}}}
    if args.command == "check-idml":
        from .handoff import verify

        result = verify(args.folder, args.prepare)
        if args.native or args.native_pdf:
            from .native import check_folder

            result["native"] = check_folder(args.folder, args.native_pdf)
            result["ok"] = result["native"]["ok"]
        return result
    if args.command == "export-idml":
        from .idml import export

        require(not args.out.exists(), "exists", "Choose a new output file", path=str(args.out))
        require(
            not args.icc or (args.source.is_dir() and args.package),
            "idml",
            "Use --icc with an edition and --package",
        )
        require(
            not (args.single_pages or args.preserve_pages) or args.source.is_dir(),
            "idml",
            "Single pages require an edition folder",
        )
        require(
            not args.native or args.source.is_dir(), "idml", "Native fitting requires an edition"
        )
        require(not args.design or args.source.is_dir(), "idml", "A design needs an edition")
        require(
            not (args.root and args.source.is_dir()),
            "idml",
            "Use --root with a single document. A book's pictures and fonts are in its own folder",
        )
        design = read(args.design) if args.design else None
        if args.source.is_dir():
            if args.package:
                from .handoff import export_edition

                return export_edition(
                    args.source.resolve(),
                    args.out,
                    design=design,
                    single_pages=args.single_pages,
                    preserve_pages=args.preserve_pages,
                    icc=args.icc,
                    native=args.native,
                )
            from .edition.idml import export_book

            data, manifest = export_book(
                args.source.resolve(),
                design=design,
                single_pages=args.single_pages,
                preserve_pages=args.preserve_pages,
                native=args.native,
            )
        else:
            root = args.root or args.source.resolve().parent
            data, manifest = export(Document.model_validate(read(args.source)), root)
        if args.package:
            from .handoff import package

            return package(data, manifest, args.out)
        with args.out.open("xb") as f:
            f.write(data)
        return {"path": str(args.out), **manifest}
    if args.command == "reading-pdf":
        from .edition.reading import reading_pdf

        design = read(args.design) if args.design else None
        return reading_pdf(args.root.resolve(), args.out, args.cover, design)
    if args.command == "import-docx":
        from . import docx

        if args.edition_root:
            from .edition.manuscript import import_docx

            require(args.name, "name", "Give --name for the chapter file")
            root = args.edition_root.resolve()
            source = args.docx.resolve()
            require(
                source.is_relative_to(root),
                "path",
                "Put the .docx inside the book project first",
            )
            return import_docx(
                root,
                source.relative_to(root).as_posix(),
                args.name,
                args.after,
                split=args.split,
                front=args.front,
                literary=args.literary,
                references=read(args.references) if args.references else None,
                short_lists=args.short_page_lists,
                expected=read(args.expected) if args.expected else None,
            )
        require(args.references is None, "reference", "Use --references with --edition-root")
        unused = {
            "--name": args.name is not None,
            "--after": args.after is not None,
            "--expected": args.expected is not None,
            "--split": args.split,
            "--literary": args.literary,
            "--front": args.front is not None,
            "--short-page-lists": args.short_page_lists,
        }
        require(
            not any(unused.values()),
            "input",
            "Without --edition-root, the Word file is only shown as Markdown. Leave these out, or "
            "add --edition-root to put it in a book",
            options=[name for name, given in unused.items() if given],
        )
        blocks, losses = docx.read(args.docx)
        markdown, losses = docx.to_markdown(blocks, losses=losses)
        return {"markdown": markdown, "left_out": losses}
    if args.command == "check-style":
        from .edition.styles import compare_checks

        return compare_checks(read(args.report), read(args.against) if args.against else None)
    if args.command in ("book", "flow", "restyle"):
        from .edition.styles import load_style, restyle

        style = load_style(args.style) if args.style else None
    if args.command == "restyle":
        document = Document.model_validate(read(args.source))
        return restyle(
            document, style, read(args.roles) if args.roles else None, args.source.resolve().parent
        ).model_dump(exclude_unset=True)
    if args.command == "flow":
        with args.source.open("rb") as f:
            text = f.read(640001).decode("utf-8-sig")
        return flow(text, args.title, args.design, style).model_dump(exclude_unset=True)
    if args.command == "extract-style":
        from .edition.extract import extract_style

        return extract_style(args.reference, args.out, args.root, args.name)
    if args.command == "style-diff":
        from .edition.identity import changes

        return changes(read(args.before), read(args.after))
    if args.command == "learn":
        from .edition.series import learn

        return learn(args.books, args.out, args.name, args.root, args.parent)
    if args.command == "improve":
        from .edition.coach import align_art, tune

        if args.align:
            if not args.reference:
                raise LayoutError("reference", "Supply a reference PDF for alignment")
            return align_art(args.root, args.reference, args.out)
        return tune(args.root, args.out, args.reference)
    if args.command == "print-job":
        from .edition.presscheck import print_job

        return print_job(
            args.root,
            args.out,
            args.icc,
            read(args.profile),
            read(args.design) if args.design else None,
            args.validator,
        )
    if args.command == "press-check":
        from .edition.presscheck import press_check

        return press_check(args.pdf, read(args.profile), args.validator)
    if args.command == "designer":
        from .edition.designer import build

        return build(
            args.root, args.edition, args.out, args.page, args.spreads, args.words, args.studio
        )
    if args.command == "spreads":
        from .edition.desk import spread_desk

        return spread_desk(args.root, args.out, page_list(args.pages))
    if args.command == "words":
        from .edition.words import compare_words

        return compare_words(
            args.original, args.candidate, args.out, args.source, args.report, args.visual
        )
    if args.command == "styles":
        from .edition.styles import library, load_style

        return (
            load_style(args.style).model_dump()
            if args.style
            else {k: v.model_dump() for k, v in library().items()}
        )
    if args.command in {
        "template-builder",
        "template-create",
        "template-extract",
        "template-revise",
        "template-share",
        "template-family",
        "template-approve",
    }:
        from .edition import builder
        from .edition.brands import load
        from .edition.templates import Plan

        if args.command == "template-approve":
            return builder.review_record(args.folder, args.reviewer)
        if args.command == "template-create":
            for part in builder.ignored(args.brief, args.engine):
                print(f"Not understood in the brief: {part}", file=sys.stderr)
            return builder.draft(
                args.root,
                args.brief,
                load(args.brand) if args.brand else None,
                args.base,
                args.engine,
                args.name,
            ).patch()
        if args.command == "template-extract":
            from tempfile import TemporaryDirectory

            from .edition.brandbook import write
            from .edition.trace import trace

            choice, evidence = trace(
                args.reference, args.base, load(args.brand) if args.brand else None, args.root
            )
            out = args.out
            require(not out.exists() and not out.is_symlink(), "exists", "Choose a fresh folder")
            out.parent.mkdir(exist_ok=True, parents=True)
            with TemporaryDirectory(dir=out.parent) as tmp:
                stage = Path(tmp) / "study"
                stage.mkdir()
                write(stage / "design.json", choice.patch())
                write(stage / "evidence.json", evidence)
                stage.rename(out)
            return dict(ok=True, path=str(out), evidence=evidence)
        choice = Plan.model_validate(read(args.design)) if args.design else None
        if args.command == "template-builder":
            from .edition.workbench import workspace

            result = workspace(
                args.root,
                args.out,
                choice,
                read(args.sheet) if args.sheet else None,
                [load(v) for v in args.brand or []],
                args.page,
            )
            if args.live:
                from .edition.editor import serve

                serve(args.root, args.out)
            return result
        if args.command == "template-revise":
            return builder.revise(choice, Plan.model_validate(read(args.candidate))).patch()
        if args.command == "template-family":
            return builder.family(args.root, choice)
        v = builder.share(choice)
        if args.brand:
            v.brand = load(args.brand)
        return v.patch()
    if args.command in (
        "templates",
        "template-library",
        "template-plan",
        "template-impact",
        "template-build",
        "check-template",
    ):
        from .edition.brands import load
        from .edition.publication import check, review
        from .edition.publication import publish as publish_proof
        from .edition.templates import Plan, catalog, library, plan

        if args.command == "templates":
            return {"templates": catalog(args.query, args.collection)}
        if args.command == "check-template":
            if args.approval:
                from .edition.builder import validate_review

                return validate_review(args.folder, read(args.approval))
            return check(args.folder)
        if args.command == "template-library":
            from .edition.library import gallery

            return gallery(
                args.out, args.root, {n: load(k) for n, k in enumerate(args.brand or [])}
            )

        def pairs(options):
            settings = {}
            for pair in options or []:
                k, _, v = pair.partition("=")
                require(k and v and k not in settings, "template", "Use a unique name=value pair")
                settings[k] = v
            return settings

        if args.template.partition("@")[0] in library():
            values = pairs(args.part)
            for k, kind in (
                ("space", float),
                ("columns", int),
                ("gutter", float),
                ("scale", float),
            ):
                if k in values:
                    try:
                        values[k] = kind(values[k])
                    except ValueError:
                        raise LayoutError(
                            "template", f"Give {k} as a number", value=values[k]
                        ) from None
            choice = plan(
                args.template,
                load(args.brand) if args.brand else None,
                pairs(args.section),
                args.mode or "full",
                values,
            )
        else:
            require(
                not any((args.part, args.section, args.brand, args.mode)),
                "template",
                "Use the saved settings or create a new plan",
            )
            choice = Plan.model_validate(read(Path(args.template)))
        if args.command == "template-plan":
            return choice.patch()
        from .edition.brandbook import earlier

        baseline = earlier(args.baseline) if args.baseline else None
        if args.command == "template-impact":
            require(choice.template.parts, "template", "Impact is for book interiors")
            return review(choice, args.root, baseline)[2]
        from .edition.builder import family

        require(
            not (args.supplements and args.family),
            "family",
            "Choose automatic or explicit supplements",
        )
        return publish_proof(
            choice,
            args.root,
            args.out,
            read(args.sheet) if args.sheet else None,
            baseline,
            args.idml,
            args.native,
            preserve_pages=args.preserve_pages,
            supplements=family(args.root, choice)
            if args.family
            else read(args.supplements)
            if args.supplements
            else None,
        )
    if args.command in {
        "brands",
        "brand-fonts",
        "brand-kit",
        "brand-impact",
        "check-brand",
        "brand-studio",
        "brand-suggest",
    }:
        from .edition.brandbook import earlier, evaluate, kit, verify_kit
        from .edition.brands import Mark, Selection, audit, listing, load, propose

        if args.command == "brands":
            return load(args.brand).model_dump() if args.brand else listing()
        if args.command in ("brand-studio", "brand-suggest"):
            import base64

            from .edition.brandstudio import gallery

            suggestions = None
            if args.brief or args.logo or args.reference or args.command == "brand-suggest":
                mark = (
                    Mark(png=base64.b64encode(args.logo.read_bytes()).decode())
                    if args.logo
                    else None
                )
                suggestions = propose(args.brief or "", args.name, mark, args.reference, args.root)
            if args.command == "brand-suggest":
                return suggestions
            require(
                not (args.brand and suggestions),
                "brand",
                "Choose explicit profiles or request directions",
            )
            brands = {f"custom{i}": load(key) for i, key in enumerate(args.brand or [])}
            return gallery(args.root, args.out, page_list(args.pages), brands, suggestions)
        if args.command == "check-brand" and not args.report:
            return verify_kit(args.brand)
        b = load(args.brand)
        if args.command == "brand-fonts":
            from .edition.brandfonts import fetch, inventory

            return fetch(b, args.root) if args.copy else inventory(b, args.root)
        if args.command == "brand-kit":
            return kit(b, args.out, args.root, args.mode, args.icc, args.approve, args.baseline)
        if args.command == "check-brand":
            return audit(earlier(args.report), b, args.mode)
        return {
            "books": [
                dict(root=str(p), **evaluate(p, Selection(brand=b, mode=args.mode))[2])
                for p in args.roots
            ]
        }
    if args.command == "style-studio":
        from .edition.studio import gallery

        return gallery(args.root, args.out, page_list(args.pages))

    def patch():
        from .edition.styles import load_style

        d = read(args.design) if args.design else {}
        if args.style:
            if "style" in d:
                raise LayoutError("style", "Choose a style once")
            d["style"] = load_style(args.style).model_dump()
        return d

    if args.command == "schema":
        from .edition.brands import Brand
        from .edition.factory import Stock
        from .edition.identity import Hierarchy
        from .edition.presscheck import PrintProfile
        from .edition.pressprofile import Confirmation, Paper
        from .edition.publishing import Binding, Catalog
        from .edition.reconciliation import Decisions
        from .edition.sheets import Sheet
        from .edition.signoff import Decision
        from .edition.source import Design
        from .edition.styles import Style
        from .edition.templates import Plan

        return {
            "reconciliation": Decisions,
            "paper": Paper,
            "confirmation": Confirmation,
            "stock": Stock,
            "decision": Decision,
            "catalog": Catalog,
            "binding": Binding,
            "brand": Brand,
            "template": Plan,
            "sheet": Sheet,
            "style": Style,
            "hierarchy": Hierarchy,
            "printer": PrintProfile,
            "design": Design,
            "document": Document,
            "batch": Batch,
            "book": Book,
        }[args.type].model_json_schema()
    if args.command in ("press", "preflight"):
        from .edition.color import PressColor
        from .edition.cover import covers
        from .edition.pdfx import check
        from .edition.printpdf import produce

        profile = PressColor(args.icc, getattr(args, "standard", "PDF/X-4")) if args.icc else None
        if args.command == "preflight":
            return check(args.pdf, profile.sha if profile else None)
        if args.wrap:
            if args.design or args.style:
                raise LayoutError(
                    "design", "Interior revisions cannot change binding specifications"
                )
            return covers(args.root, args.out, profile)
        return produce(args.root, args.out, profile, patch())
    if args.command == "review":
        from .edition.revisions import review_revision

        return review_revision(args.root, read(args.design) if args.design else None)
    if args.command == "register":
        from .edition.registration import register

        return register(args.root, args.reference, args.out)
    if args.command == "direct":
        from .edition.direction import decisions

        return decisions(args.root, args.page, read(args.design) if args.design else None)
    if args.command in ("editor", "live"):
        from .edition.editor import publish_editor, serve

        if args.command == "live":
            return serve(args.root, args.editor, not args.no_browser)
        return publish_editor(args.root, args.edition, args.out, args.page)
    if args.command == "diagnose":
        from .edition.printpdf import agent_view

        return agent_view(
            args.root, args.page, read(args.design) if args.design else {}, False, diagnose=True
        )
    if args.command == "critique":
        from .edition.critic import critique

        return critique(args.root, args.page, read(args.design) if args.design else None)
    if args.command == "explore":
        from .edition.explore import explore

        return explore(args.root, args.out, args.start)
    if args.command == "edition":
        from .edition.printpdf import produce

        return produce(args.root, args.out, design=patch())
    if args.command == "wrap":
        from .edition.cover import covers

        return covers(args.root, args.out)
    if args.command == "book":
        doc = compile_book(
            Book.model_validate(read(args.source)), args.source.resolve().parent, style
        )
        if args.out is None:
            return doc.model_dump(exclude_unset=True)
        return publish(compose(doc, args.source.resolve().parent), args.out, args.previews)
    if args.command == "compare":
        from .comparison import Guide, compare

        require(args.sample or args.first is None, "sample", "Use --first with --sample")
        return compare(
            args.original,
            args.candidate,
            args.out,
            args.sample,
            1 if args.first is None else args.first,
            args.lock,
            Guide.model_validate(read(args.guide)) if args.guide else None,
            args.reports,
            args.typography,
        )
    doc = Document.model_validate(read(args.source))
    root = args.source.resolve().parent
    if args.command == "edit":
        updated = edit(doc, Batch.model_validate(read(args.batch)))
        return updated.model_dump(exclude_unset=True)
    if args.command == "fit":
        return fit(doc, args.frame, args.heights, root)
    plan = compose(doc, root)
    if args.command == "inspect":
        return plan.report(args.page, args.detail)
    return publish(plan, args.out, args.previews)


def use_utf8():
    """Start again in Python's UTF-8 mode where the system is set to another encoding, as some
    Linux systems are. Titles and file names typed with accents or dashes arrive damaged there."""
    if sys.getfilesystemencoding().lower().replace("-", "") == "utf8":
        return
    command = [sys.executable, "-X", "utf8", *sys.orig_argv[1:]]
    os.execve(sys.executable, command, dict(os.environ, PYTHONUTF8="1"))


WELCOME = """Kernfinch turns a manuscript into a finished book.

  1. Pick a style      kernfinch style-list
  2. Make the book     kernfinch make story.docx --style lamplight --author "Your Name" --out MyBook
  3. Open it           MyBook/book.pdf

The manuscript can be a Word file (.docx) or Markdown (.md). It is never changed.
Every other command: kernfinch --help"""


def main(argv=None):
    if argv is None:
        use_utf8()
        if len(sys.argv) == 1:
            print(WELCOME)
            return 0
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # Windows would use the system's code page.
    args = parse(argv)
    try:
        result = dispatch(args)
    except Exception as exc:
        result = {"ok": False, "error": explain(exc)}
    if result is None:
        return 0
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if result.get("ok", True) else 2


if __name__ == "__main__":
    sys.exit(main())
