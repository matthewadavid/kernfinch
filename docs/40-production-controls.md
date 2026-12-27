# Kernfinch 2.9

## Review printed references

```sh
kernfinch reference-studio PROJECT --folio-source original.md --out citations.html
kernfinch reference-bind PROJECT --folio-source original.md --map reference-map.json --out revised
```

Open the HTML file locally. You can also open Reference Studio from the Review tab of a running library for the current edition without a companion. It includes text from the manuscript and works offline. Filter unresolved citations, search by subject or source ID, and select one destination or two ordered range endpoints. Add a note and confirm the link, or keep the printed citation. Save a decision file before closing. Resume review imports that file. A draft selection becomes a decision only when confirmed. Unsupported structures require a source edit.

Omit the optional folio source from both commands if you have no marked original. A companion uses markers such as `<!-- p.46 -->`. A page match alone is insufficient evidence. The decision format checks the project and companion digests, target IDs, range order and note keys. Loading a studio map enables verified-only binding for all unreviewed citations. A withheld item remains in the pending count because it has no live link. Compare the copy against the source before publication. Legacy maps still work.

The MCP tool `layout_reference_queue(start=0, limit=20)` returns up to 100 pending items per call from the active edition without a companion. It makes no changes.

## Evaluate spreads

```sh
kernfinch repair-layout PROJECT design.json > proposal.json
```

Inspect `spread_balance`, `light_turns`, rejected trials and the proposed design. Depth is measured in the live type area. The facing pass considers even–odd pairs of single-column continuations in the same section. It skips locked and illustrated pages. A facing proposal must reduce total imbalance and improve each affected gap by more than six percentage points. Earlier passes can also balance short continuations. The guard checks both neighboring spreads after recomposition.

Keep stat blocks and recognizable action groups intact. The protection uses explicit stat blocks and English action labels followed by lists or formatted entries. An existing split may remain and appears in `action_breaks`. The checks preserve extent, anchors and source inventory. Review text density, intentional white space and the exact page turns in the output.

## Reopen the editable book

Use the page-local InDesign option in Production to keep text on the proof pages. The exporter places discretionary hyphens at measured break opportunities in table cells and stat blocks. Normal threaded export remains available. Enabled HTTPS bibliography entries become IDML URL destinations. The checker compares actual destinations, source pages and bookmarks after InDesign reopens the document. A returned PDF may have multiple link rectangles for a wrapped URL.

Native PDF export requests document structure and restores InDesign's previous settings. Check `pdf_navigation.tagged` for the presence of a structure tree and a marked document. Inspect the headings, alternative text, table headers and reading order with assistive technology before claiming accessibility. The compositor proof and the tagged native return are separate files.

With Poppler installed, qualification keeps the raw `layout_order_review` and adds `regional_order`. The second check compares normalized letters and digits in corresponding columns and horizontal bands. It never clears the original flag. A match can explain column interleaving. It cannot establish semantic reading order. Missing Poppler leaves order checks unavailable.

## Plan paper and inspect the proof

```sh
kernfinch press-profile LIBRARY book --printer bookvault --out inquiry
kernfinch press-profile LIBRARY book --printer bookvault --profile paper.json --out estimate
kernfinch press-profile LIBRARY book --printer bookvault --profile paper.json --template supplier.pdf --confirmation confirmed.json --out job
kernfinch press-inspect LIBRARY job
```

Choose a book ID in the current library. The configured printer keys are `bookvault`, `kdp` and `ingram`. The first call writes blank paper and confirmation forms and a job summary. Fill a copy of the paper form using the printer's stock name, document reference, binding, allowed extent and page multiple, caliper per leaf, binding allowance and inspection tolerances in millimetres. A case or jacket also requires a fold tolerance. Run the second command to calculate the estimate and get a confirmation form with the profile digest and current page count.

The estimate rounds the page count up to whole leaves, multiplies by caliper and adds the allowance. It never confirms a spine. For the third command obtain the actual supplier sheet for this edition and complete the new confirmation form with its reference and PDF SHA-256. Use `shasum -a 256 supplier.pdf` for the file digest. Supply explicit sheet measurements for unlabelled templates. Use the exported schemas for `paper`, `confirmation` and `reconciliation` to validate integrations.

Inspect holds in `job.json`. A paperback must match the exact local printer pair. Rebuild if the approved dimensions differ. A case or jacket uses its own fitted shell and requires physical fold checks. After receiving a real copy, fill only the observation in the indicated file under `fit`. Run the fourth command to verify current files, supplier evidence and readings. It does not record approval. Use the existing bound review to record a paperback inspection separately. All four commands operate locally.
