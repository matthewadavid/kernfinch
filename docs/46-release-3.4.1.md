# Kernfinch 3.4.1

22 December 2026. This release fixes the faults found in a full audit of 3.4 and in the testing that followed. The commands and agent tools are the same, and twelve test books keep the number of pages they had in 3.4.0.

## Before you update

1. **Restart every agent server** that uses your documents. One still running 3.4.0 can overwrite the shared edit history.
2. **Finish open editing sessions first.** Live pages and unsaved editor drafts from 3.4.0 are refused with a message that the project or manuscript has changed. Make the page again. Books, saved designs, publishing libraries and approvals carry over.
3. **Update scripts that call `layout_template_builder`.** It now returns the design under `design`, next to the list of what it did not understand under `ignored`. Pass `design` to `layout_edition_template`.
4. **Check hardcover printer profiles.** The trim box is now correct, so add 6 mm to the width in `trim_mm` for a hardcover made with `press --wrap` or `print-job`. Paperbacks are unchanged.
5. **Build a book again** and make its cover again to get these fixes. PDFs you already have stay as they are.
6. **Check linked copies.** Bind page references again in a copy made with 3.4.0 or earlier if you have edited it since.

## What is fixed

### Text and pages

- **Page references follow their text.** References that the import or `reference-bind` makes now use an ID in the manuscript, so adding a paragraph no longer shifts them to the wrong page. Regenerate a linked copy made with 3.4.0 or earlier if you have edited it since, or check its page numbers.
- **No text disappears from front pages.** Text under a title, half-title or contents heading stops the build. An epigraph page shows every line.
- **Text stays in its column** after a stat block in a literary chapter, and in a literary section that starts partway down a page. The report lists any line that runs past its column as a `column` issue.
- **Footnotes stay with their markers when a table row breaks across pages.** All of a broken row's notes used to print on the page where the row began. A raised digit typed in the text, as in 10¹, no longer pulls a note to its page either.
- **A table row that nearly fills a page no longer stops the build** with "Table flow made no progress".
- **A long word partly in bold or italic is divided** like any other. It used to stop the build. A table widens the column first if that keeps the word whole.
- **Two-column pages end evenly.** A heading could be left alone at the foot of a column, and the last page of a section could have one long column and one short. The two columns now end as close together as whole lines allow. Books with long two-column sections also build up to three times faster.
- **Words divided at a line end are whole in the reading PDF and the reading copy.** "Sandbanks" used to read as "sand- banks", and a large first letter was a paragraph of its own. [Digital proof structure](42-digital-proofs.md#digital-proof-structure) has the details. Build a book again to get this in its PDF.
- **Locking a spread no longer turns off page finishing**, which made the next build fail. Spreads approved with finishing off stay as they were approved.
- **A live editing session splits tables where a fresh build does.**

### Pictures and captions

- **Every caption prints.** Six layouts left the caption out without a word: `cameo`, `portrait`, `vignette`, `frontispiece`, `opener` and the maps in a table kit. The report now has a `caption` issue if one is missing from its page. See [where captions go](07-native.md#captions).
- **Soft edges and clear areas take the color behind the picture.** They used to print on white, which showed as a pale box on a tinted page or panel. This holds on screen, in both press formats and in InDesign files.
- **Clear areas in PNG pictures print as paper** when the file stores them in its palette, not only when it has an alpha channel. These printed black before.
- **Text beside a wrapped picture matches its chapter** in size and line spacing.
- **A picture's name prints once** when the heading above it says the same.
- **Damaged pictures are found before the build.** A cut-off JPEG or PNG could pass `ingest` and `art-check` and then stop the build. Both now read every pixel, and the error names the file.
- **Using a picture twice explains itself.** The message names the picture and both places. A picture can appear once in a book. To show it again, copy its file under another name.

### Covers and sheets

- **The hardcover trim box no longer cuts 3 mm into each cover.** It now follows the outer edges of the front and back. In a printer profile for a hardcover made with `press --wrap` or `print-job`, add 6 mm (twice the bleed) to the width in `trim_mm`. Paperbacks are unchanged.
- **The title is on the spine** of the paperback wrap and the jacket. A spine that is too narrow for it stays blank, and the report has a `blank_spine` warning.
- **Sheet text with no place to go stops the build**, and the message names the layouts that print it. It used to be dropped.
- **A cover can hold web links.** `reading-pdf` used to refuse a cover PDF that had any link. It keeps links to web and mail addresses, and drops a link to a page of the cover's own file, which would have nowhere to go.
- **The front cover is read aloud.** In a tagged book the cover had no tags, so a screen reader passed over it. It is now one picture described by the title, the author and, for a cover made here, what its pictures show.
- **The brand guide stops on a letter its fonts lack** and names it. It used to print an empty box.

### Imports

- **Word manuscripts keep more, and say what they lose.** Typed numbers, restarted lists, text boxes, raised digits and struck-out words are kept. The rest is listed under `left_out` (see [What is reported](20-interchange.md#what-is-reported)).
- **Damaged Word files are named**, with what to do about them. A Word file with nothing in it is refused. A damaged picture inside one no longer stops the import: it is [left out and listed](20-interchange.md#what-is-reported).
- **A Word file longer than any book is refused at once.** Above 200,000 paragraphs the import used to run for minutes and then fail on the page limit.
- **Intake reads Markdown from other tools.** Wrapped lines, front matter, code blocks and `_italic_` used to be misread without a word. They are now converted, and the record [warns about the rest](35-full-books.md#markdown-from-other-tools).
- **A count after a page number is no longer turned into a page.** In "page 6 and 8 goblins" the 8 used to become a reference. It now stays as typed and is [listed for review](20-interchange.md#translated-manuscripts).
- **A lone `>` between quoted paragraphs no longer prints on the page.** To find any in a book imported earlier, search its `manuscript/` files for a line that holds only `>`.

### Approval and InDesign

- **A book with a deliberate blank page can be approved.** The final check used to hold every such book for a page without tagged content, with no way to clear it.
- **Final approval only reads an InDesign PDF saved with the revision.** It used to screen any file named `adobe.pdf` in the revision folder in place of the verified interior.
- **The same book gives the same InDesign file every time**, byte for byte, so a changed checksum means something in the book changed. Spelling suggestions no longer vary between runs either.
- **`check-idml` notices changed notes.** The manifest also lists what the export left out or could not check, and those lists could be edited without a word. They are now covered by the check. A handoff made with 3.4.0 or earlier still opens, with `notes` saying they were not checked.

### Template Builder and briefs

- **A brief says what it did not understand.** The builder, `template-create` and `layout_template_builder` list the parts they left out, such as “3 columns”. A size can come before or after its name, in points, millimeters, centimeters or inches.
- **Generate keeps your template.** The builder writes an opening brief for the template you chose. For 24 of the 31 templates, pressing Generate on it switched the book to another one.
- **New parts have room.** They used to land on top of each other, which stopped the proof. Each now goes to the first free place in the margins.

### Editing and agents

- **Saving a chapter during an agent's edit no longer locks the book.** Your version is kept and the edit is refused.
- **Two agents can share a document's history.** Each server kept its own copy of the edit history and saved it over the other's, so one agent's edits dropped out of `layout_history`. They now share one history, and an edit to a revision the other agent already changed is refused. Repeating an edit, or undoing past a branch, no longer drops later work either. Restart every server that uses the folder: one still running 3.4.0 can overwrite the history.
- **An edit you undid can be found again.** Undoing and then making a new edit used to drop the undone one from the book's history. It is now listed under [`branches`](18-unify.md#project-revisions-undo-and-redo). Revisions from before a change made by hand are listed too, under `others`.
- **An agent can repair a `system.json` or `book.json` that no longer reads as JSON.** Its edit used to be refused because of the damage it was fixing.
- **Agent builds stay in the book's folder.** `layout_edition_build` and `layout_edition_reading` used to follow a `builds` folder that was a link to somewhere else. They now refuse, as the other tools did.
- **Every failed agent call has a code.** Wrong arguments, unreadable files and unknown tools used to return plain text. See [MCP](../README.md#mcp).
- **Tools that need a book are offered only when one is open.** Eleven of them used to be listed without one.

### Messages

- **Mistakes in a book's own files say where they are.** A value of the wrong kind in `system.json`, `book.json`, `pins.json` or `cover.json` used to be reported as a fault in Kernfinch. The error now gives the file, the setting and the reason, and the line for a JSON typing mistake. Titles, names and running heads must be text, so put quotes around a title such as `"1984"`. A setting of `null` counts as left out.
- **Errors from setting the text name the line.** A letter the font lacks, or a word that cannot fit, now comes with `source`, such as `02_marks:16`.
- **Live pages answer in plain words.** A setting out of range used to show several lines of program text. It now reads, for example, “inner must be 20 or more (in builder.grid)”.
- **A file that is not an edition report is refused by name** in `brand-kit`, `check-brand`, `template-impact` and `template-build`.

## Checks

- All 1,265 tests pass, and the reference proof is unchanged.
- Twelve books were built with 3.4.0 and 3.4.1, five of them in two columns as well. No page count changed. The pages that look different are six in a heavily illustrated test book, which gained captions or changed around them, and two in one two-column book, whose columns now end evenly.
- Publishing libraries, approvals and template proofs made with 3.4.0 were checked, saved again and restored with 3.4.1.

## Limits

- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- InDesign files are checked by structure. Open one in InDesign before relying on its line breaks.
- A single line, a heading or a bold label can be left alone at the end of a page or column. This is fixed in [3.4.2](47-release-3.4.2.md).
- With Apple Intelligence chosen, the builder cannot tell which parts of a brief were left out.

See the [3.4 notes](45-table-kits.md) for table kits and page turns.
