# Kernfinch 2.6 · Structured pages and production review

Kernfinch can carry a table into InDesign, test a chapter edit across the book, track an editor’s decision against a saved proof and check a supplier sheet against that same edition. All four workflows run locally.

## 1. Review tables and stat blocks in InDesign

```sh
./kernfinch export-idml examples/edition --package --preserve-pages --native --out NativeProof
./kernfinch qualify Library --out Samples
```

The first command needs a Mac with InDesign. For an exchange file alone omit `--native`. Use the page-preserving option after editorial review. It inserts forced line breaks at word spaces in editable table and stat-block text where the rendered lines can be mapped to the source. It leaves linked words together. For editorial reflow, omit `--preserve-pages`.

Native fitting checks individual cells even when the containing story fits. An affected table can recover inset space and use discretionary hyphens in capitalized headings where the proof already divided a word. Inspect the `structured_breaks` counts and the native report in the manifest. Remaining overset stops delivery.

In an existing publishing library, qualification compares normalized letters and digits per page. With Poppler available, `layout_order_review` also lists pages with a different sequence under `pdftotext -layout`. Without it that field is null. Adjacent columns can interleave in extraction. Review these pages in both PDFs. Neither measurement establishes accessibility, punctuation accuracy or visual equivalence.

## 2. Evaluate a chapter as a whole

```sh
./kernfinch repair-layout examples/edition design.json --refocus
```

Use the book's own saved recipe. After local repair, Kernfinch tests coordinated turns for separated introductions, headings and list ends. It tries bounded line-spacing recovery and carrying related entries across a page break. It splits conflicting groups at chapter boundaries before testing smaller sets. The budget is 12 additional compositions. The proposal records `chapter_search`, accepted edits and rejected trials.

A successful edit must reduce findings without adding new ones or breaking the existing checks for page count, navigation, locked spreads, table placement and typography. Inspect adjacent pages for changed paragraph splits. A lower count can still leave an awkward turn. No source text is rewritten.

Intake logs circled plus and star substitutions where the bundled reading faces need a fallback. Original bytes remain in the project. Check the substitutions when a symbol encodes game mechanics.

## 3. Track manuscript and illustration decisions

```sh
./kernfinch signoff Library estuary
./kernfinch schema decision
./kernfinch signoff Library estuary --decision decision.json --asset replacement.png
```

Choose a book ID in your library. The Review panel and the inspection packet list current items. Check credits, named empty sections, art and map instructions, placements, effective image resolution and literal references such as `(p. 7)`. The reference scan targets bare parenthesized page citations. Check the intended target manually.

Copy the revision from the result, then the item and previous value from the selected row. A first decision uses a null previous value. For a later decision, read the current item again. Replace the placeholders below with the corresponding 64-character values.

```json
{
  "revision": "<revision>",
  "item": "<item>",
  "previous": null,
  "reviewer": "Production editor",
  "action": "supply",
  "reason": "New map includes the missing bridge."
}
```

Preview the action first. Repeat with `--record` to append a local record. Only `supply` takes a file. Choose a PNG or JPEG up to 50 MB and 36 megapixels.

- Use `return` to request changes and `approve` to accept a verified existing item. Missing artwork and unfinished credits require correction.
- Use `confirm-intent` only to document wording that deliberately describes a placeholder, production instruction or pending artwork.
- Use `approve-replacement` to clear a supplied file for placement. The archived file is stored by its hash beside the decision records. Place it in the project and save a new proof for review. A placement approval leaves the original issue open.
- Decisions are scoped to a revision and checked on replay. Back up the local history. Its checksums detect accidental changes and do not authenticate a reviewer.

A sample packet includes the decision snapshot at export. Regenerate packets after recording changes. Editorial decisions and physical inspections have separate records.

## 4. Check a supplier cover sheet

```sh
./kernfinch cover-template supplier.pdf
./kernfinch schema stock
./kernfinch cover-template supplier.pdf --spec stock.json --library Library --book estuary --out Fit
```

The importer reads single-page metric case sheets with wraparound, safety, spine, finished size and document size labels. It checks the origin, rotation, MediaBox and CropBox. A case estimate assumes symmetric overhang and hinges. Ask the supplier to confirm those dimensions. For an unrecognized sheet, the diagnostic includes a PDF checksum. Provide that checksum and explicitly transcribed sheet details in the stock record. Manual input verifies overall media size only. Always compare fold positions with the supplier original.

Use the same Kernfinch version and locked dependencies that built the library. The revision includes PDF library versions. Run the bundled launcher to use the project lock. A confirmed spine can add lettering that was omitted from an estimate of the same width. Rebuild that pair and issue a new ticket before inspection.

The following example uses fictional dimensions. Replace every value with data from the supplier. Omit `sheet` for a recognized metric case template. Use a local profile ID of `bookvault`, `kdp` or `ingram`.

```json
{
  "template_sha256": "<sha256 of the exact supplier PDF>",
  "printer": "bookvault",
  "reference": "Sample estimate",
  "name": "Example stock",
  "pages": 120,
  "caliper_mm": 0.1,
  "allowance_mm": 0,
  "trim_tolerance_mm": 1,
  "spine_tolerance_mm": 0.25,
  "sheet": {
    "binding": "paperback",
    "document_mm": [368, 260],
    "trim_mm": [178, 254],
    "spine_mm": 6,
    "edge_mm": 3,
    "safety_mm": 5
  }
}
```

Multiply the number of leaves, rounded up, by the stock thickness per leaf. Add the supplier's binding allowance. Compare the result to the template spine within the supplied tolerance. The template sets the actual wrap width. The MCP tool `layout_stock_check` can run the same estimate from a specification alone.

Missing stock, a trim or page-count mismatch, or excessive spine deviation blocks a fitted cover. A successful fit produces a clean local wrap, a separate guide sheet and a measurement report. Inspect the pink panel boundaries, cyan safety guides, artwork, barcode and fold positions. The guides do not certify content clearance. A hardcover fit is a case preview only.

For a paperback the tool also checks that the selected printer pair has the same bleed, spine and exact wrap bytes. Rebuild the pair with the confirmed settings if the report requests it. Only an eligible match supplies a prefilled `review.json` with a blank observation. Keep the supplier PDF and reference with the inspection.

```sh
./kernfinch bound-check Library Fit/review.json
```

Measure a real bound sample, enter the measurements and visual checks, then run again with `--record`. The proof ID, revision, printer, stock and tolerances must agree. A missing observation stays pending. No command uploads, prints or orders a book.
