# Kernfinch 3.1 | Finishing a book and checking its reading copy

Start with complete chapters in reading order. Keep the original manuscript and the illustration folder separate. For example, the commands below build a new project and render a local proof.

```sh
kernfinch ingest story.md --title "Winter harbour" --illustrations Plates --out Harbour
kernfinch template-build hearth Harbour --brand emberkeep --out Proof
kernfinch accessibility Proof/interior.pdf
```

## Page balance and editorial repairs

New imports enable `finish_pages` in `system.json`. Existing projects keep their previous setting and can opt in. This setting affects text fitting and the final pass for single-column template pages. Inspect `report.json` under `finishing` for the actual turns selected and the number of trials.

Kernfinch considers moving a complete paragraph, keeping a list together, carrying an introductory line or heading forward and changing where a longer paragraph breaks. It compares the affected pages with their previous layout. A new isolated line, a new sparse page, a split action group or a moved destination can disqualify the change. Groups of unsuccessful moves are split and tested separately within eight trials. Locked spreads disable this automatic pass. A manual break may also prevent an adjustment.

The paragraph composer tries existing separators in long web addresses, digital identifiers and file names. It checks that joining the fragments restores the exact characters. It can try a second spacing solution for paragraphs with remaining warnings. See `typography.json` for actual spacing and the lines that still need a reader. The engine never rewrites a sentence to improve its fit.

## Forms and supplied artwork

One-column Markdown tables can represent printed record sheets. A line separator in a cell becomes a space, and a zero-width space can stand for an empty cell. Generated title and contents anchors yield to author-defined IDs. Repeated author IDs still stop intake. The intake record lists substitutions for ornaments the bundled typefaces cannot render.

A file such as `I07 - Ana Ruiz-v2.jpg` can match a character heading or a standalone name above descriptive text. Catalog numbers, version suffixes and common art labels are removed for matching. Explicit phrases override file labels. Section restrictions remain binding. Equally strong matches in different sections stay in the review list. Review the filename, source line, evidence and actual picture in context before accepting it. Matching uses text and supplied metadata. The tool does not inspect an image to determine its subject.

Use `cues.json` to supply a phrase, a section ID or an alternative description as described in [Composition studies](41-composition-studio.md). The intake record flags missing descriptions. No alt text is invented from a filename.

## Digital proof structure

Native RGB book interiors include a structure tree, language, titles, marked content, figure descriptions where supplied, headings, lists, table rows and cells, and links. Running heads, folios and decorative rules are artifacts. The exporter reopens the file to check page identifiers, marked content parents and link annotations. Find the counts in `verification.structure`. Print profiles retain their separate export path.

A word divided at the end of a line is whole again for the reader. In the PDF, a hyphen the typesetter added is a soft hyphen, so search, copying and screen readers can join the word. A hyphen from your text, as in "well-known", stays an ordinary one. The page looks the same either way, and print profiles are unchanged. In the reading copy the whole word stands where it starts, even when it ends on the next page. That includes a long web address, and a word whose first letter is a large initial. In the PDF the initial is tagged as part of its paragraph.

PDF apps differ in how they use soft hyphens. Check a divided word in the app your readers use.

Use `layout_edition_build` and `layout_edition_accessibility` with the same build name over MCP. The latter checks the stored proof hash and returns structural findings and the finishing record. The local readiness check uses the InDesign return saved with the revision, otherwise it screens the verified native interior. An `adobe.pdf` put in the revision folder afterwards is not used, and the check holds until you remove it.

This is structural screening. Confirm reading order within each page, list continuations, split tables, link meaning, heading depth, alt text and contrast with a reader using assistive technology. A page the layout left blank on purpose, such as one that lets a chapter open on a right-hand page, is listed under `blank_pages` and causes no warning, provided no text or marks show on it in the PDF. A decorative page can still cause a coverage warning. So can a blank page when you run `kernfinch accessibility` on a PDF alone, because there is no report to say the blank is deliberate. Neither the tag check nor a successful build establishes PDF/UA conformance. Human approval and the printer's bound sample remain separate decisions.
