# Kernfinch 2.5 · Page proofs and bound review

Use a continuous InDesign story for editorial work. Once page turns matter, build a page-preserving handoff and check the exported PDF beside the Kernfinch interior.

## 1. Preserve the approved page turns

```sh
./kernfinch export-idml examples/edition --package --preserve-pages --out Handoff
./kernfinch template-build hearth examples/edition --idml --preserve-pages --out PageProof
```

Add `--native` on a Mac with InDesign to measure overset, try bounded fitting and check the Adobe result. A native failure stops delivery. Omit `--preserve-pages` to let stories continue across pages. The independent `--single-pages` switch controls spread geometry.

- Page preservation creates editable stories at proof page boundaries. Continuations suppress repeated labels, drop caps and first-line indents. Multipage tables stay in page-sized fragments. When a word spans the page boundary, check both fragments before editing. After a major edit, regenerate the handoff from the source.
- The second native fit can use the proof's measured tracking for tight single lines, down to −20 thousandths of an em. Font installation, justification, line breaks and object geometry can still differ. Review the manifest, the final native PDF and each relevant turn.
- Compare `qualification.json` with the page images. The native check counts normalized letters and digits on each page including running text. Identical counts can conceal different punctuation, reading order or positioning.
- Select the local InDesign check and page preservation under Production in the live library. In a publishing catalog use `"native": true` with `"preserve_pages": true`. When supplying an existing proof, the manifest must match the requested mode. MCP clients can set `preserve_pages` on `layout_edition_idml` and `layout_edition_template`.

## 2. Improve difficult page turns

```sh
./kernfinch repair-layout examples/edition design.json --refocus
```

Use the design JSON from the book you are reviewing. Look at the proposed edits, the accepted and rejected trials and the before and after proofs. If a group of heading, lead-in or list edits fails, Kernfinch can try up to five individual candidates in each category. The acceptance checks protect destinations, locked spreads and existing quality results. A repair may move text between pages.

An optional `edits.polish` list targets unlocked body paragraphs, quotes and list entries by source ID. The additional fitting search permits a break after a slash between letters and tries slightly wider tracking and glyph adjustments only when ordinary fitting fails. Review surviving flags in context. A section without copy may need material from the author.

## 3. Check the manuscript before layout

```sh
./kernfinch ingest Draft.docx --title "The Estuary" --author "A. Reader" --out Estuary
./kernfinch manuscript-check Estuary
./kernfinch art-check Estuary
```

The read-only scan reports excerpts, source IDs and suggested actions for provisional credits, empty sections, missing art, placeholders and production instructions. The Review tab adds page locations and checks for a byline that repeats the imprint. MCP clients can use `layout_manuscript_check`. These are editorial prompts. A blank map section could be a divider. A marked placeholder could belong to a player handout. Verify the manuscript and rights directly.

Word intake keeps the original bytes and logs substitutions in the working manuscript. The block, scissors and warning symbols become ■, an em dash and [!] respectively. Picture-only tables can supply illustrations in reading order. Review the conversion record for mixed text and image cells, nested tables, unsupported shapes and separate note stories. Main-story letter and digit coverage excludes these visual details.

## 4. Prepare a local paperback sample

```sh
./kernfinch qualify Library --out Samples
./kernfinch bound-check Library Inspection/review.json
```

Unpack the appropriate printer packet before running the second command. The interior and wrap are in `Proof`. Keep the ticket, editorial checks, target dimensions and forms in `Inspection` separate from the pages. Treat all generated covers and spine estimates as provisional until checked against the actual supplier template.

1. Copy `review.json` and keep its identifiers. Follow `review.schema.json`. Enter the template reference, paperback binding, stock, page count, trim width and height, confirmed spine and the supplier's trim and spine tolerances in millimetres in `specification`. Leave `observation` null.
2. Check the result and any holds. If the count differs or trim or spine targets differ by more than 0.01 mm, rebuild the book or wrap with the confirmed dimensions. This comparison checks file targets independently of the physical tolerances.
3. Only after receiving a bound sample, enter the matching ticket, stock, tolerances, reviewer, sample identifier and measurements in `observation`. Mark the edge, registration, color, binding and sequence as pass, fail or unchecked. Confirm the gutter and the pages called out on the ticket.
4. Run the dry check again. Use `./kernfinch bound-check Library Inspection/review.json --record` to append the observation and its specification to the local inspection history. Mismatched and stale records are rejected. Unchecked observations remain incomplete. File checks, desk printer sheets and commercial bound inspections are separate.

These commands run locally. They cannot confirm printer acceptance, place an order or certify the physical book.
