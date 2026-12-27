# Kernfinch 2.2 · From manuscript to printed sample

## Try a new manuscript

Build a workspace from your own catalog or try the example. The CLI, local editor and MCP tools share the same underlying composer.

```sh
./kernfinch publishing examples/publishing.json --out output/my-library --live
./kernfinch publishing-check output/my-library
./kernfinch publishing-open output/my-library
```

Keep an untouched copy of the manuscript. Record the version, scope, included artwork and import warnings. Word imports preserve paragraphs in one-column callouts and pull explicitly merged footers out of rectangular data tables. A single stack of cells under an empty spanning row with an omitted final column is treated as a text box. The grid remains available to other importers. Check dialogue, notes, reference panels and omitted drawings against the Word document. Reimporting can change the page count and contents destinations. Use a new project when block identities change.

### Compare designs

1. Start from the same approved imprint, template, source files and design brief. Save the initial composition and the best prior proposal.
2. Open **Review → Test automatic repairs**. Inspect every proposed change. Select **Include alternative crops for review** to test a centered crop where a subject was clipped. Explicit focus overrides are preserved. The picture file stays intact.
3. Use **Preview on spread**. Check the previous and following page, the running heads and dense reference material. **Build revision** saves a separate copy. **History** retains earlier proofs.
4. To compare engine versions, keep the imported manuscript fixed. Report a fresh import separately. Record all typography flags, changed pages, moved references and rejected changes. A low suggestion count still needs editorial review.

```sh
./kernfinch repair-layout examples/edition output/my-library/books/estuary/000001/design.json --refocus
```

The proposal can move intact paragraphs to a short closing page, adjust leading locally and rebalance a run of short lines. **Spread → Flowing text frames → Optical shift** moves a section in the same horizontal direction on facing pages. The inner and outer margins still mirror. The shift is in points, bounded by 32 pt and subject to margin checks. Inherit the frame to reset it. The proposal rejects changed extent, displaced destinations, added visual findings, moved table rows and unsafe text. The same choices are available through `layout_repair_design`.

### Check an InDesign handoff

Native checks require InDesign on macOS. The first measured pass adjusts only identified overflowing stories and tables. A second measured pass can reduce horizontal scale and leading to 96% for a story that still overflows. Empty header cells in affected tables use a small insertion line. The exporter rejects unresolved native findings. Review the resulting Adobe PDF and open the linked exchange package before making editorial changes. Differences in font metrics and line endings can remain.

## Prove the paperback

Enable one or more printer profiles in **Production** and build a revision. Read every warning and check the current printer template. The desktop produces paperback proofs, including separate wrap and interior files. No printer receives files from this workflow.

For a wider bleed the exporter measures every affected illustration at the current placement. It can expand the clipping rectangle into opaque source pixels without moving or stretching the artwork. A three-edge profile drops the gutter bleed. Missing coverage, unsupported masks and uncertain transparency prevent a wider export. Supply an extended original or adjust the design if a file is withheld. The proof report records the page, source, available depth, required depth and effective source resolution. The compositor cannot determine whether an opaque white area is deliberate.

### Inspect a physical sample

1. Open the printer's **Inspection sheet**. Keep this single-page ticket separate from the book. Print it at actual size and check its 100 mm rule. Match the ticket to the exact pair of files. Confirm stock, finished extent, trim, binding, spine calculation, cover template, color requirements and barcode before ordering a sample independently.
2. With the bound sample in hand, inspect both sides of the sheet, bleed, crop, dark areas, gutter, page order and folios. Measure the trim and spine. Use the printer's actual tolerances. No default tolerance is assumed.
3. In the live editor, open **Production → Record physical inspection**. Identify the sample and reviewer. Save measured dimensions, checks and notes. A failed check or measurement outside tolerance gives **Rework**. Outstanding checks give **Incomplete**. **Sample checks passed** applies only to those recorded observations. Printer warnings stay visible.
4. Rebuild a revision for any change to the artwork, stock or layout. Each print pair has an ID tied to its revision, geometry and file hashes. Previous inspections remain with the older revision.

```sh
./kernfinch proof-check output/my-library/books/estuary/000001
./kernfinch proof-check output/my-library/books/estuary/000001 --record measured-sample.json
```

The first command returns the available printers, proof IDs, observation schema and prior inspections. The second expects a completed JSON observation matching that schema. Standalone editions also accept these commands. The read-only MCP tool `layout_edition_proof_status` accepts a proof name under the current edition's builds folder.

Inspection records are written separately under a sibling `inspections/<revision>/` directory. Keep this directory with the project. Each file is named by content hash to expose accidental edits. This local history is not a signed audit service. Keep personal details, project materials, proofs and licensed fonts private.

### Make a three-edge proof from an existing print PDF

```sh
./kernfinch bleed-proof print-interior.pdf --out output/new-bleed-proof
```

This separate path is for a trusted, static print PDF with explicit, consistent trim boxes, standard page units, no rotation, and at least 3 mm already present on the three outer edges. Page 1 is a right-hand page. The two three-edge profiles share a single proof geometry. The command preserves the source and writes a new interior and a page-level report. It reuses existing page content and image data. It cannot rebuild an editable layout from the original manuscript.

The check requires images crossing a trim edge to extend at least 3.175 mm at that edge. A binding strip extending at least 3 mm into the excluded gutter and overlapping trim by at most 0.35 pt is logged separately. The complete top, bottom and outside strips must render opaque at 300 dpi on every nonblank page. Each trimmed page must match its source pixels at 144 dpi. Failure withholds the proof.

Review full-bleed illustrations and seams at high magnification. Bounding rectangles and opacity checks can miss clipping effects, opaque white strips, vector discontinuities and unwanted marks outside trim. This test does not certify PDF/X, adjust a binding, or establish that a printer supports the trim and page count.
