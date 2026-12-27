# Kernfinch 1.2

18 December 2026. Version 1.1 could set a book written in its own Markdown. Version 1.2 takes a finished Word manuscript and returns a paginated, checked book. It was tested on four real manuscripts: two fifth edition adventures (116 and 30 pages) and two novels (244 and 258 pages). Every word of each reaches the PDF, and none has a layout issue.

## Word manuscripts

Run one command to turn a .docx into a book. See [Interchange with Word and InDesign](20-interchange.md).

- **Chapters.** `--split` makes one chapter per title or Heading 1, each with its own running head.
- **Title page and contents.** The first import into an empty book adds both. A title page in the Word file joins them.
- **Novels.** `--literary` sets fiction: indented paragraphs, drop caps, chapter numbers above their titles, and the Word file's copyright, dedication and epigraph pages. "About the Author" and similar pages start on their own.
- **Verse.** Poems and songs keep their lines and stanzas, in the new `:::verse` block.
- **Scene breaks.** `* * *`, `• • •`, `---` and similar lines become scene breaks.
- **Stat blocks.** Fifth edition stat blocks are recognised in the 2014 and 2024 layouts, including saving throws.
- **Pictures, tab stops and notes** come in with their captions, alt text, alignment and numbering.
- **What was left out** is always listed.

## Typesetting

- Footnotes and endnotes, including in tables and boxes.
- Nested lists with automatic numbering.
- Reusable table and cell styles, vertical column rules, and rows that continue across pages.
- Tab stops with decimal alignment and leaders.
- Automatic styles for patterns and word lists, with small capitals.
- Full-page pictures move to fill pages that a break would leave empty.
- Headings stay with their text. A table stays with its heading and with a short paragraph that introduces it, whether that ends in a colon or a full stop.
- `ornament` in `system.json` changes or removes the "&" on title pages, covers, asides and fiction headings.

## Proofing

- A spelling report with pages and suggestions, in American or British English. It skips acronyms, web addresses and common contractions.
- `mixed` lists words a book spells both ways, such as "colour" and "color".
- A list of every word broken at a line end, and a report of nearly empty pages.

## InDesign and agents

- IDML export for page documents, checked by opening it in Adobe InDesign Server, with a list of fonts to install.
- MCP tools can change structure, edit manuscripts, undo and redo, and return located errors. They were evaluated with 31 editorial briefs.

## Fixed since 1.1

- A chapter that opens with a one- or two-line paragraph starting with a narrow letter, such as "I", no longer stops the build.
- A large initial is no longer reported as colliding with the text beside it when only its blank side space overlaps.
- A long epigraph no longer runs into its attribution.
- The last text page of a book is no longer reported as sparse when a blank page follows it.
- The published design schema matches the code again.

## Upgrading

Existing books need no changes, and design files stay at `"version": "1.1"`. Two things can move text:

- A short paragraph directly above a table may now start the next page with it.
- A one-line chapter opening no longer gets a coloured first letter.

PDFs record the Kernfinch version, so file hashes differ from 1.1 even where the pages are the same.

## Not yet

IDML export covers page documents, not books. Books use one language each, and list bullets and number formats are fixed. PDF/X files still need checking with an independent validator. The [feature map](feature-map.csv) lists the state of every topic.
