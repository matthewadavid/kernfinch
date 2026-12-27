# Kernfinch 2.7

## Fit a page turn

Run `kernfinch repair-layout PROJECT DESIGN.json` to preview the edits. The proposal records changes, reasons for rejecting a candidate and the scores of viable alternatives. Paragraph and chapter changes retain the original extent, anchors, table placements and illustration pages. A repair that splits an intact list entry is rejected. Check the surviving list endings by eye. A longer list can still break between entries.

After the first pass, the chapter search tests whole groups and individual turns. It can carry an introduction or pair, or try two amounts of local line spacing recovery, up to 2.25% and 4.5%. The search budget is 24 additional compositions. Each round starts from the same design. It favors fewer combined findings, fewer split list entries, fewer editorial findings, fewer fragmented blocks, closer facing baselines and fewer edits, in that order. The search can leave more warnings when continuity conflicts with another constraint. Inspect the page before accepting any change.

In narrow measures, a dictionary break can exceed the available space. An emergency break is permitted on an empty line when at least two characters remain on both sides. Inspect unfamiliar words in narrow tables. The import record also shows display substitutions for unsupported characters including six named runes, checkboxes and arrows. Retain the originals for a final glyph check.

## Bring references forward

Markdown intake recognizes `{{Heading name}}` and qualified names such as `{{Bestiary/Tern}}`. A unique matching heading or standalone emphasized label becomes a live page destination. A label in a paragraph gets an ID in the manuscript, such as `{#ref-tern}`, so the reference follows the text when lines are added above it. Review missing or duplicate labels in manuscript checks. Resolve the corresponding entry in `pending_references` in the book metadata when correcting its text. Malformed explicit page IDs still stop import.

```sh
kernfinch reference-bind PROJECT > audit.json
kernfinch reference-bind PROJECT --folio-source original.md > proposed.json
kernfinch reference-bind PROJECT --folio-source original.md --map approved.json --out LINKED
kernfinch manuscript-check LINKED
```

The audit reads local parenthesized references such as (p. 4) and (pp. 8–9). It leaves qualified forms such as (core p. 4) alone. This is a limited syntax. Check external titles and references embedded in unsupported structures manually. A unique preceding heading can supply a target. A companion file with ascending `<!-- p.4 -->` markers supplies candidate blocks through exact normalized text. A repeated marker continues the same page. A named phrase can select a more specific destination. Otherwise the first uniquely aligned block is the suggested page start. A match identifies a location. Editors still need to check the meaning, especially when one former page spans multiple new pages.

Copy the project fingerprint from the audit. Use the following map structure. Replace the sample fingerprint and IDs with those from your project.

```json
{
  "project": "fingerprint from the audit",
  "pages": {"4": "The Harbour", "8": "chapter1:24", "9": "The Beacon"},
  "citations": {"chapter1:47:13": "chapter1:30"}
}
```

A citation ID includes chapter, line and character offset. Its override has priority over the folio map. An empty override keeps an individual reference open. Ranges bind both endpoints or neither. The output is a new project with original files, an updated intake record and `reference-bind.json`. Check the PDF destinations after reflow. Keep the evidence file with the editorial record. Existing builds in a copied project may be stale. The MCP tool `layout_reference_audit` audits the active project without writing.

## Review the actual proof

```sh
kernfinch visual-check PROOF > rendered.json
kernfinch qualify LIBRARY --out LOCAL_SAMPLE_KITS
```

The saved interior must match its recorded digest. The report includes fingerprints for the PDF and line ledger. Each page is rasterized at 480 pixels across trim. The analysis excludes outer margins, estimates the local paper tone and measures occupied rows, internal gaps and bottom space. It compares adjacent continuation spreads and nearby pages in the same chapter. Title pages, art and deliberate blanks are excluded from density comparisons. Wide spaces and line flags come from the composition records. Unusual tables and decorative pages can trigger suggestions.

Use **Rendered pages** in the editor to jump to a finding. Qualification writes a detailed per-book report beside the local inspection kits. MCP clients can call `layout_rendered_review` on a saved proof under the active project's builds directory. Keep raster observations separate from legacy visual and editorial totals.

## Prepare an illustrated binding

```sh
kernfinch cover-study LIBRARY BOOK --art painting.png --out STUDIES
kernfinch schema stock > stock.schema.json
kernfinch cover-template supplier.pdf --spec stock.json --library LIBRARY --book BOOK --art painting.png --out FIT
kernfinch cover-fit LIBRARY FIT
```

The study produces paperback, case and jacket PDF pairs, one clean wrap and one inspection overlay per format. A single front illustration is scaled proportionally over the bleed or turn-in. For a smaller source, add `--framed` to either command to place the full illustration inside a frame at 300 ppi or better. The artwork can be quite small. Review focal crop, text contrast, native pixel resolution, barcode placement and color conversion with the printer. Studies use the current binding assumptions. They have no commercial approval.

For a real fit, use one unscaled supplier sheet, the exact template SHA-256, stock and edition page count. Enter dimensions in millimeters. For a symmetric jacket, provide the finished book trim, full document size, spine, bleed as `edge_mm`, safety, equal flap width, hinge allowance per side and board overhang. Printed metric case labels can supply case dimensions. Confirm any inferred case geometry independently. Asymmetric vendor templates need a separate manual fit.

The guide marks folds and panel safety. Check the reopened media, bleed and trim boxes, live glyph insets and effective image density. Cover studies are RGB. A profile-specific paperback must still match the existing validated printer pair. Cases and jackets require a separate fold tolerance. A compatible pair includes a blank physical inspection form. Use `cover-fit` to read the required observation fields. Measure folds from the left document origin, record actual stock, trim, spine, hinge operation, board fit, type and color, then rerun the check. An altered PDF or stale library revision invalidates the record. A local check never submits a file, orders a copy or grants release approval.

## Check the editable handoff

Page-preserving exports keep each table row at its measured height. This lets InDesign report overset cells instead of growing a table into the next story. Threaded exports keep expandable rows. When editing fixed rows, check for overset after changes and resize the affected frames.

Qualification checks native PDFs for horizontal paths within one point of text and reports the affected pages in `native.rule_clearance`. This scan can flag intentional underlines and cannot detect every collision. Check the PDF alongside the native reading-order report even when all character counts agree.
