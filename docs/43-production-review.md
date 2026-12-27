# Kernfinch 3.2 | Page turns and reading review

Build a digital edition, then open its review in a browser. The review works offline and reads the structure from the saved PDF, with text from the matching compositor runs. Keep it private with the proof.

```sh
kernfinch ingest story.md --title "Beacon Point" --illustrations Plates --out Beacon
kernfinch template-build hearth Beacon --brand emberkeep --out Proof
kernfinch accessibility Proof/interior.pdf
kernfinch proof-review Proof --out Reading.html
```

## Page turns

On single-column templates with page finishing enabled, Kernfinch can move whole table rows between adjacent pages. It can recover space near a widow, an isolated list entry or an introduction that lost its table. A trial can reduce leading by 3.5 percent, narrow paragraph gaps by one point and reduce space after a table from nine to five points. It can hold the next paragraph or line break in place to prevent further reflow.

The compositor tests up to eight additional batches. It rejects changes to page count, anchors, references, art placement, notes, table headers or row order. It checks group breaks, sparse pages, type warnings and editorial findings before keeping a change. Each trial uses a window of at most five pages. Inspect the selected adjustments, row numbers and rejected trials under `finishing` in `report.json`. An unresolved finding stays in the critique.

## Space with a purpose

Mark intentional space on a top-level manuscript heading. For example, a sheet for recording answers can use the following source.

```markdown
# Log book {#log purpose="worksheet"}

| Date | Entry |
| --- | --- |
|     |       |
```

The accepted purposes are `worksheet`, `map`, `divider`, `blank` and `text`. These are review instructions. They do not insert pages or supply missing pictures. Map labels, tracker headings and empty cells can suggest a purpose. Confirm those suggestions. A declared map with no image stays in review. A declared blank page with content raises a conflict.

See `page_intent` in the report and `triage` in the critique. The original visual and editorial counts remain available. Only confirmed intentional space can leave the active queue. A declaration protects the section from the automatic finishing pass. A hard layout lock is still needed to freeze the entire spread.

## Illustration review

For each narrative picture the review shows the rendered page, matching evidence, effective resolution after placement, minimum frame pixels at 300 ppi, and supplied description. Check that the actual subject and crop suit the passage. A held illustration has a reason for review. The filename alone cannot establish its subject.

Save review notes to JSON before closing. To reopen them, pass the downloaded file to a new export.

```sh
kernfinch proof-review Proof --answers notes.json --out Second-look.html
```

Kernfinch checks the PDF hash, edition revision and illustration inventory. The review records a proposed placement decision and alternative text. To change the book, edit the source or illustration cues and rebuild. Approval and manuscript changes are separate.

## Accessible reading

The native exporter puts links with their text and attaches destination labels. A skipped heading level is adjusted in the tag hierarchy and recorded under `reading_order.headings`. The page design is preserved. The exporter reopens the PDF, traverses the structure in reading order and checks content ownership, page sequence and annotation references. The transcript in `reading-order.json` must match the report hash.

Use the reading view to move between headings, follow contents links, read tables and test page order. Read aloud uses a local browser voice when available. Review link wording and transitions with a screen reader in the destination PDF viewer too. Marked-content numbering can differ from reading order in imported documents. Treat within-page order warnings as prompts to inspect. Structural checks and speech playback cannot establish PDF/UA conformance.

Agents can use `layout_edition_proof_review` on a named build. Supply a new review name for each export and optionally pass the saved answers object. `layout_edition_accessibility` gives a separate machine-readable screen. Print profiles keep their existing export path.
