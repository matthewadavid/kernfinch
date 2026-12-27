# Kernfinch · Initial proposal
16 December 2026 · Historical draft for review. Use [the revised plan](04-plan.md) for implementation.

## Outcome

An agent can take a manuscript, style direction and licensed art, design a publication, review page proofs with its editor, and deliver reproducible print and digital editions. The core runs without a window, an account or a particular model. A human can always open a proof, edit the source and ask for revisions.

## Working design

1. Store a JSON document with named pages, reusable parent objects, text frames, graphic frames, swatches and paragraph styles. Put plain text in separate stories. Thread frames in page order. Use point coordinates and a rectangular margin system. Use a top-left origin.
2. Expose the model through Python, CLI and a persistent MCP service. Give the agent generic object creation and field editing, schema discovery, a preview and JSON diagnostics. Reuse an in-memory model to keep interactions fast. Save edits to the file and allow undo by saving snapshots.
3. For the pilot, use a Python compositor with word wrapping, HarfBuzz, embedded fonts and a ReportLab PDF writer. Render each page for preview and compare to the original. Use geometry to flag overset or overlapping frames. Fit a crowded page by reducing type or adding a page.
4. Extend the compositor to spreads, anchored art, wrap, grids, effects, conditional copy, named styles, variables, tables, notes, automatic chapters, indexing, parent inheritance and book synchronization. Add translations and dictionaries. Expose reusable design systems and a planner that samples variants and scores them by fit and balance.
5. Add CMYK output and marks to the PDF writer for print. Add IDML import and export, PDF conversion, batch data merge, HTML, EPUB, interactive PDF and online publishing. Use the same document as the source. Add review comments and shared editing. Support plugins and agent-generated art.
6. Track the [InDesign guide](https://helpx.adobe.com/indesign/desktop.html) by topic. Translate panel operations into equivalent queries, commands and previews. Keep a reference list for Adobe-specific integration features.

## Delivery proposal

| Release | Scope | Intended check |
|---|---|---|
| Prototype | Local create, edit, inspect and export, one editorial specimen | A multi-page sample looks good and all frames fit |
| Editorial | Rich stories, long books, variants, composition, design systems | A single manuscript flows into several sizes |
| Production | Print, packaging, cross-app round trips, digital publishing | Printer and designer accept a book |
| Studio | Shared projects, extensions, optional visual review | Another agent and an editor revise one project |

Start with one engineer and a designer. Reassess after the prototype. Prioritize printed books and magazines while preserving general-purpose page design.
