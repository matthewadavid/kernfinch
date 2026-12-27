"""Add status and kernfinch columns to docs/feature-map.csv.

status: done (works headlessly today), partial (some of the topic, see the note), none
(not implemented) or n/a (a desktop, install or support concern with no headless
equivalent). The note names the engine and the feature. Run again after changing STATUS.
"""

import csv
from pathlib import Path

MAP = Path(__file__).resolve().parents[1] / "docs/feature-map.csv"

NA_SECTIONS = {"whats-new", "troubleshoot", "app-integrations"}

# slug: (status, note). Unlisted slugs are "none", or "n/a" in NA_SECTIONS.
STATUS = {
    # get-started
    "supported-file-formats": (
        "partial",
        "JSON documents, Markdown books, DOCX import, PDF and IDML export",
    ),
    "undo-redo-edits": ("done", "core revision history; book layout_edition_history/restore"),
    "recover-documents": ("done", "revisions stored on disk in .kernfinch"),
    "manage-document-states": ("partial", "revisions can branch; no named states"),
    # pages
    "create-new-documents": ("done", "core: new / starter"),
    "create-documents-with-presets": ("partial", "starter document and portable styles"),
    "change-document-setup": ("done", "core: document edit of width, height, bleed"),
    "create-multi-page-spreads": (
        "partial",
        "book engine composes facing spreads; core pages are single",
    ),
    "about-parent-pages": ("done", "core parents"),
    "create-parent-pages": ("done", "core: add parent"),
    "edit-parent-page-layout": ("done", "core: item edits on parents"),
    "manage-parent-items": ("done", "core parents"),
    "delete-parent-pages": ("done", "core: remove parent"),
    "create-save-book-files": ("partial", "book engine: book.json; core 0.2 book metadata"),
    "add-documents-to-book-files": ("partial", "book chapters in book.json; DOCX chapter import"),
    "sync-documents-books": ("partial", "one design applies to every chapter"),
    "manage-book-page-numbering": ("partial", "book engine folios"),
    "add-new-pages": ("done", "core: add page"),
    "move-pages": ("done", "core: move page"),
    "delete-page-spread": ("done", "core: remove page"),
    "add-page-numbers-and-markers": ("done", "core labels {page} and {pages}"),
    "create-running-headers-footers": ("done", "book engine running heads; core labels on parents"),
    "use-sequential-paragraph-numbering": ("partial", "book engine numbered lists"),
    "open-indesign-documents": (
        "none",
        "IDML export only, for page documents and books; no import yet",
    ),
    # layout and grids
    "use-a-baseline-grid": ("partial", "book engine baseline step"),
    "create-customize-layout-grids": ("partial", "book engine grids"),
    # generative ai
    "ai-assistant-capabilities": ("done", "MCP server for agents"),
    "use-ai-assistant": ("done", "MCP server for agents"),
    "check-document": ("done", "inspect, diagnose and critique"),
    # text
    "create-position-text-frames": ("done", "core frames"),
    "change-text-frame-properties": ("done", "core frame columns and gutter"),
    "word-character-count": ("partial", "story word counts in reports"),
    "add-text-to-documents": ("done", "core stories; book manuscripts"),
    "thread-text-frames": ("done", "core frame order threads"),
    "set-up-smart-text-reflow": (
        "partial",
        "book engine adds pages as text grows; core reports overset",
    ),
    "find-replace-text": ("partial", "book manuscript replace edits"),
    "import-text-files": ("done", "flow from text; DOCX import"),
    "import-options": (
        "done",
        "DOCX import: split, front pages, literary; lists what it leaves out",
    ),
    "text-variables-overview": ("partial", "{page} and {pages} only"),
    "create-manage-text-variables": ("partial", "{page} and {pages} only"),
    "marker-types": ("partial", "page number marker"),
    # format and style text
    "create-multi-level-lists": ("done", "book engine: nested lists, three levels"),
    "restart-or-continue-numbered-lists": (
        "done",
        "a list restarts after other text; start at any number to carry on",
    ),
    "change-numbered-list-options": ("partial", "1. / a. / i. by level; formats are fixed"),
    "add-or-change-bullet-characters": ("partial", "dot / dash / small dot by level; fixed"),
    "create-and-edit-text-styles": ("done", "paragraph and character styles"),
    "override-text-styles": ("partial", "italic emphasis and character style spans"),
    "delete-text-styles": ("done", "core: remove style"),
    "map-word-styles": ("partial", "DOCX roles map Word styles to paragraph styles"),
    "adjust-line-spacing-with-leading": ("done", "style leading"),
    "change-text-color-gradient-or-stroke": ("partial", "solid colour only"),
    "type-scaling-and-skewing": ("partial", "book engine glyph scaling"),
    "apply-ligatures-to-letter-pairs": ("partial", "book engine OpenType features"),
    "apply-drop-caps-text-positioning": (
        "partial",
        "book engine drop caps, sized to the opening; up to three lines",
    ),
    "about-kerning-and-tracking": ("done", "font kerning and style tracking"),
    "adjust-kerning": ("partial", "font kerning only; no manual kerning"),
    "adjust-tracking": ("done", "style tracking, negative allowed"),
    "adjust-text-spacing": ("done", "shared word-space limits for justification"),
    "control-glyphing-scaling": ("partial", "book engine only"),
    "highlight-text-spacing": ("partial", "inspect reports word space per frame"),
    "set-indents": ("done", "first-line, left and right indents"),
    "set-text-composition": ("done", "line and paragraph composers"),
    "control-hyphenation-and-word-breaks": ("done", "shared hyphenation with exceptions"),
    "apply-and-manage-text-formatting": ("partial", "styles, emphasis, character styles"),
    "apply-text-wrap": ("partial", "bounding-box wrap; no contour wrap"),
    "paragraph-break-options-in-indesign": (
        "partial",
        "widow and orphan protection; books keep headings, and a table with its introduction",
    ),
    "create-lists": ("partial", "book engine bullets and numbers"),
    # fonts
    "install-and-activate-fonts": ("partial", "project fonts/ folder"),
    "apply-and-format-fonts": ("done", "built-in and project fonts, TrueType and CFF"),
    "opentype-font-attributes": ("partial", "book engine OpenType features"),
    "preview-and-explore-fonts": ("partial", "layout_fonts lists faces"),
    # language
    "set-langage-for-frames-styles": (
        "partial",
        "document language for hyphenation; the book engine's own words in five languages",
    ),
    "assign-a-language-to-text": ("partial", "one language per document"),
    "manage-user-dictionaries": ("done", "spelling_words and hyphen_exceptions in system.json"),
    "check-spelling": (
        "done",
        "book engine: report lists unknown words with pages and suggestions",
    ),
    "set-spelling-preferences": (
        "partial",
        "language, word list, off, mixed-spelling report; no per-passage language",
    ),
    "set-the-default-language-dictionary": ("done", "spelling_language, or the hyphen language"),
    "add-or-remove-words-from-dictionaries": ("done", "spelling_words in system.json"),
    # references
    "table-of-contents-planning": ("partial", "book engine contents"),
    "generate-maintain-tocs": ("done", "book engine :::toc"),
    "customize-toc-style": ("partial", "book engine styles"),
    "add-interactivity-to-tocs": ("partial", "PDF outline and links"),
    "create-image-captions": ("done", "book engine captions"),
    "insert-cross-references": ("done", "book engine {{page:id}} and links"),
    "use-cross-reference-formats": ("partial", "page references only"),
    "manage-cross-references": ("partial", "unresolved references are errors"),
    "create-bookmarks": ("done", "PDF outline and IDML bookmarks"),
    "create-and-manage-footnotes": (
        "done",
        "book engine [^id] notes at the page foot, from text, boxes and tables; Word import",
    ),
    "change-footnote-numbering-and-layout-options": (
        "partial",
        "numbered per chapter; note size and rule are fixed",
    ),
    "text-wrap-with-footnotes": ("partial", "pictures stop above the footnote area"),
    "create-endnotes": ("done", 'book engine notes: "end" collects notes at each chapter end'),
    "change-endnote-numbering-and-layout": (
        "partial",
        "numbered per chapter under a Notes heading",
    ),
    "convert-footnotes-endnotes": ("done", "the notes setting switches the whole book"),
    # graphics
    "add-images": ("done", "core pictures; book art"),
    "fit-object-to-frame": ("done", "cover and contain with focus"),
    "move-frame-content": ("done", "focus point"),
    "crop-objects": ("partial", "book engine crop; core frame clipping"),
    "stack-objects": ("done", "item order"),
    "add-border-background-to-graphics": ("partial", "shape fill and stroke"),
    "transform-objects": ("partial", "move and resize; no rotation"),
    "about-anchored-objects": ("partial", "book engine places art by anchor"),
    "create-position-anchored-objects": ("partial", "book engine art directives"),
    "links-panel-overview": ("partial", "asset hashes and resolution checks"),
    "update-restore-replace-links": ("partial", "edit the picture src"),
    "generate-alt-text-for-images": ("partial", "alt text is required; not generated"),
    "import-options-for-image-formats": ("partial", "PNG and JPEG"),
    "edit-images": ("partial", "book engine soft edges and art direction"),
    "add-frames-paths-as-objects": ("done", "rect, ellipse and path items"),
    # automatic styles
    "create-grep-styles": (
        "partial",
        "book engine: auto_styles by pattern or word list; bold, italic and no-break only",
    ),
    "auto-style-text-and-paragraphs": ("partial", "auto_styles style matches, not paragraphs"),
    "construct-a-grep-expression": ("partial", "Python regular expressions in auto_styles"),
    # tab stops
    "set-and-repeat-tabs": (
        "partial",
        "book engine: :::tabs blocks with left, right, center and decimal stops; no repeat",
    ),
    "edit-and-manage-tab-settings": ("done", "named tab_sets in system.json"),
    "specify-characters-for-decimal-tabs": (
        "partial",
        "aligns on a point or comma before a digit; no custom character",
    ),
    # tables
    "break-tables-across-frames": (
        "done",
        "book engine: repeated header, Continued label, tall rows break between lines",
    ),
    "create-and-import-tables": ("done", "core tables; Markdown and DOCX tables in books"),
    "add-content-to-a-table": ("done", "table rows"),
    "resize-columns-rows-and-tables": ("partial", "fitted or pinned column widths"),
    "change-table-alignment": ("partial", "column alignment, decimal included"),
    "format-text-in-tables": ("done", "header and body styles"),
    "table-and-cell-styles": (
        "done",
        "book engine: named table and cell styles in system.json",
    ),
    "apply-table-cell-styles": ("done", "{style=...} on the Table: line, or a design default"),
    "base-one-table-or-cell-style-on-another": ("done", "based_on, with loop check"),
    "manage-table-and-cell-styles": ("partial", "edit system.json; no rename tool"),
    "override-table-style": ("partial", "grids override a style field by field"),
    "add-alternating-strokes-fills": ("done", "bands, with a style band colour"),
    "add-strokes-fills-to-cells": (
        "partial",
        "cell fills by row and column group; row rules only, no vertical strokes",
    ),
    "table-stroke-and-fill-options": ("partial", "rule colour and bands"),
    # interactive
    "create-hyperlinks": ("partial", "internal PDF and IDML book links"),
    # lines and shapes
    "types-of-paths-and-shapes": ("done", "rect, ellipse, path"),
    "draw-basic-lines-and-shapes": ("done", "rect, ellipse, path"),
    "draw-lines-with-the-pen-tool": ("partial", "straight-segment paths"),
    "line-stroke-options-and-settings": ("partial", "stroke weight; no dashes or caps"),
    "apply-and-save-line-stroke-styles": ("partial", "stroke colour and weight"),
    # colour
    "apply-colors-to-text-objects-and-backgrounds": ("done", "colour swatches"),
    "mix-and-define-custom-colors": ("done", "RGB hex colours"),
    "organize-and-reuse-color-swatches": ("done", "document colour catalog"),
    "swatch-types": ("partial", "RGB process only"),
    "create-and-define-new-swatches": ("done", "core: add color"),
    "modify-and-delete-swatches": ("done", "core: set and remove color"),
    # collaborate
    "track-text-changes": ("partial", "guarded revisions with history; no inline changes"),
    # save and export
    "save-documents": ("done", "JSON source and revisions"),
    "add-edit-file-metadata": ("partial", "PDF title, author and subject"),
    "export-pdfs-for-printing": ("partial", "verified RGB proof; book print profiles"),
    "manage-pdf-presets": ("partial", "print profiles"),
    "adobe-pdf-export-options": ("partial", "print profiles"),
    "export-to-jpeg-png": ("partial", "page previews as PNG"),
    # print
    "configure-and-use-the-preflight-panel": ("done", "issues on every composition"),
    "view-and-resolve-preflight-errors": ("done", "issues name page, item and fix"),
    "live-preflighting": ("done", "every edit is composed and checked"),
    "preflight-book-files": ("done", "book preflight before build"),
    "create-and-manage-preflight-profiles": ("partial", "print profiles"),
    "print-bleed-and-slug-areas": ("partial", "bleed; no slug"),
    "produce-print-ready-pdf-files": ("partial", "PDF/X-4 needs an external validator"),
    "package-files-for-output": ("partial", "export bundle with report"),
    "specify-paper-size-and-orientation": ("done", "document size"),
    # automation
    "automate-workflows-with-scripts": ("done", "CLI and MCP"),
    "automated-workflows-overview": ("done", "CLI and MCP"),
}

NA = {
    # Desktop interface, installation and account concerns.
    "cloud-document-management-options",
    "adobe-indesign-technical-requirements",
    "adobe-indesign-server-technical-requirements",
    "available-languages",
    "faq",
    "gpu-performance",
    "support-for-windows-arm",
    "create-deploy-indesign-server-packages",
    "create-and-manage-workspaces",
    "keyboard-shortcuts",
    "customize-panels",
    "indesign-interface-preferences",
    "zoom-and-view-options",
    "set-general-preferences",
    "reset-settings-preferences",
    "customize-menus",
    "change-screen-modes",
    "search-scope-options",
    "export-and-import-user-settings",
    "adjust-text-display-quality",
    "scale-user-interface",
    "view-select-tools",
    "change-the-toolbox-layout",
    "use-contextual-task-bar",
    "create-layouts-with-hand-gestures",
    "change-page-spread-display",
    "create-color-labels-for-page-thumbnails",
    "rotate-spread-view",
    "target-select-pages-spreads",
    "show-hide-guides",
    "snap-objects-to-guides",
    "use-smart-guides",
    "change-ruler-measurement-units",
    "measure-distance-between-points",
    "measure-angles",
    "show-or-hide-grids",
    "snap-objects-to-grids",
    "open-and-use-story-editor",
    "drag-drop-text",
    "view-or-show-hidden-characters",
    "hidden-character-glossary",
    "open-and-view-glyphs",
    "select-objects",
    "select-nested-overlapping-objects",
    "select-tables-rows-and-columns",
    "draw-with-the-pencil-tool",
    "pencil-tool-styles",
    "reposition-anchor-points-as-you-draw",
    "manage-automatic-pen-tool-switch",
    "change-transparency-display-settings",
    "filter-save-and-organize-fonts",
    "fonts-overview",
    "set-up-a-printer",
    "print-as-bitmap",
    "print-setup-issue-windows",
    "embed-unembed-images",
    "edit-original-artwork",
    "cut-copy-and-paste-table-contents",
    "view-custom-fonts",
    "set-user-identification",
    "import-from-cc-libraries",
    "add-and-manage-text-styles-from-cc-libraries",
    "add-manage-graphics-from-cc-library",
    "add-and-manage-colors-from-cc-libraries",
    "use-adobe-stock-images",
    "import-firefly-assets",
    "use-cc-text-assets",
    "export-to-adobe-express",
    "set-up-google-analytics-for-published-documents",
}


def classify(row):
    slug = row["topic_slug"]
    if slug in STATUS:
        return STATUS[slug]
    if slug in NA or row["guide_section"] in NA_SECTIONS:
        return ("n/a", "desktop, install or support topic")
    if row["guide_section"] == "get-started":
        return ("n/a", "desktop, install or support topic")
    return ("none", "")


def main():
    rows = list(csv.DictReader(MAP.open()))
    unknown = set(STATUS) - {r["topic_slug"] for r in rows}
    assert not unknown, f"Unknown slugs in STATUS: {sorted(unknown)}"
    fields = [f for f in rows[0] if f not in ("status", "kernfinch")] + ["status", "kernfinch"]
    for row in rows:
        row["status"], row["kernfinch"] = classify(row)
    with MAP.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: row[k] for k in fields} for row in rows)
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return counts


if __name__ == "__main__":
    print(main())
