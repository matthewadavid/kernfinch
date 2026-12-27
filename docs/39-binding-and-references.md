# Kernfinch 2.8

## Rebalance a sparse continuation

Run `kernfinch repair-layout PROJECT DESIGN.json` and inspect the proposed design before applying it. The new `light_turns` report gives the page numbers, estimated fractions of the type area reached before and after redistribution, and the number of trials. A short ending may be deliberate.

The search considers consecutive pages of the same single-column section. It skips locked spreads and illustrated turns. It tries to move whole paragraphs or list entries from the previous page, testing groups first and isolating failures within ten extra trials. The previous page must remain at least half full. A chapter opener preceding a continuation under 12% full may drop to 42% to balance a very short overrun. The search keeps existing explicit breaks and refuses new short continuations, split list entries, lost heading keeps, moved anchors, table row changes and new review findings during redistribution.

These measurements serve different purposes.

- `sparse_pages` detects underfilled text before forced changes of page type in a chapter.
- `light_turns` finds continuations under half full in the composed page geometry.
- `visual-check` reads the saved PDF. Its `bottom_pct` measures the clear space at the foot of the sampled inner area. An opener, a table and a page of prose can have quite different visual weight.

## Measure a search

```sh
kernfinch trial-lock catalog.json --out trial.lock
kernfinch trial-run catalog.json trial.lock --out current
kernfinch trial-compare previous current
```

An existing lock must match the entire source set, recipes and refocus option. For a repeat test, reuse that lock and change only the engine. Save the original failures. Record any format conversions as a separate comparison.

New trial runs record elapsed and process CPU seconds around the repair search, with trial and duplicate counts. These timings vary with hardware and competing work. For a timing study, repeat runs under the same load. The compositor reuses paragraph solutions, measured tables and line data within a search. The caches are local to the typesetter or repair invocation. Final proofs still recompose, reopen and verify the PDF. Use the repository lockfile for reproducible dependency versions.

Word and Markdown tables can contain up to twelve columns. Wide grids reserve room for short labels when all measured minima fit. An impossible narrowing is rejected without discarding a valid starting grid. The table must still fit the page, including padding. Check dense headings in the editable handoff.

## Check the meaning of a reference

```sh
kernfinch reference-bind PROJECT --folio-source previous.md --verified-only > decisions.json
kernfinch reference-bind PROJECT --folio-source previous.md --map reviewed.json --verified-only --web-sources --out LINKED
kernfinch manuscript-check LINKED
```

The optional source uses ordered markers such as `<!-- p.7 -->`. The audit compares the words before each parenthesized citation with the headings on the original page. It can distinguish a numbered heading such as “C.1 Safe Passage” from a summary called “Safe Passage” later in the book. A distinctive prefix of a heading or emphasized label on the cited page can also support a link. Plain prose and a former page start alone do not qualify. Without a companion, the strict mode can use a unique exact heading. A missing or weak match stays as printed text for review. Check the recorded evidence, especially abbreviated titles and external references.

The default mode still allows provisional page-start matches for older workflows. Use `--verified-only` to withhold these matches and unmapped ranges. Both endpoints of a range need a map. Explicit citation overrides take precedence. See the 2.7 guide for the map format. A map records a supplied choice. Semantic correctness remains an editorial decision. The read-only MCP tool `layout_reference_audit` also accepts `verified_only`.

Review `outside_scope` separately for references in unsupported structures. The intake record checks the saved binding evidence in addition to the source files. Regenerate the linked copy if the evidence changes. Keep the original companion file for provenance.

With `--web-sources`, a standalone Markdown bullet such as `- [Catalogue](https://example.org/items)` becomes a title and domain in print. The reading PDF makes each line clickable. Only supported HTTPS entries are converted. Kernfinch does not contact the site. Verify the destination itself before publication. Web links do not transfer automatically to the native InDesign document.

## Compare commercial bindings

```sh
kernfinch binding-check LIBRARY book paperback.pdf case.pdf jacket.pdf --out comparisons
kernfinch binding-check LIBRARY book case.pdf --stock case.json --out stock-check
kernfinch cover-template case.pdf --spec case.json --library LIBRARY --book book --out fit
kernfinch cover-fit LIBRARY fit
```

Use original, unscaled, single-page supplier PDFs. Metric paperback, case and symmetric jacket labels are supported. Unrecognized sheets need explicit dimensions in a stock file. Use one `--stock` per specification and match it to the exact template digest. A changed or duplicate file fails validation. A jacket with an incompatible fold or asymmetric allowance requires manual interpretation.

The comparison reopens the current interior, checks every trim and audits the saved wrap. The signed deltas in `comparison.json` are the book measurements minus the supplier measurements in millimetres. Check the spine, both panels, hinge, turn-in, flaps and fold marks separately. The inspection overlays retain the supplier graphics and must never be printed as covers. Without stock, the comparison uses the generic production wrap. With paperback stock it checks the named printer pair when available.

A dimensional match cannot establish the stock, page count, barcode, color, binding fit or production approval. Printed measurements can be rounded. Obtain the exact specification from the supplier. For a case or jacket, regenerate a fit folder created before 2.8 so it includes the supplier PDF. Keep the unchanged interior, wrap, supplier sheet and measurement record together. Enter observations only after inspecting the bound copy. Use `bound-check` for a paperback. No command uploads files, orders a copy or authorizes a commercial run.
