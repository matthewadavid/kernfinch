# Kernfinch 2.4 · Full manuscript proofs

Start a book from an original manuscript, check the art at the intended trim, compare page turns and prepare a local inspection packet. Preserve the input, the original proof and every proposed change.

## 1. Read the entire manuscript

Use one Word document or a sequence of UTF-8 Markdown files in reading order. Each command writes a new project. Use a new output path for each intake.

```sh
./kernfinch ingest Original.docx --title "Night Watch" --author "A. Reader" --out Watch
./kernfinch ingest Draft/01.md Draft/02.md --title "Estuary" --assets Draft --out Estuary
```

Open `intake.json` to check the source filenames, hashes, conversions and warnings. The editable chapters live in `manuscript/`. The reader keeps copies of the input documents in `originals/`. Keep both folders private. Reimport an approved revision to create a new record after manuscript changes. Editing a previously verified file invalidates that record.

- Word content controls open in story order. Kernfinch rebuilds the generated Word contents from headings. Nested tables become ordered text rows inside the parent cell. Check alignment, merged cells, nested styling and the list of unsupported objects. The comparison of ordered Unicode letters and digits covers the main story before styling. It excludes generated contents, punctuation and separate note stories.
- Markdown uses Kernfinch section and block syntax. Put each local JPEG or PNG link on its own line. Relative paths resolve from the manuscript. Use `--assets` to name the allowed parent directory when artwork lives elsewhere. Explicit art slots resolve under its `art/` directory. A line of supported ornaments becomes a scene break. Review any draft instructions and remove them in the approved manuscript.
- [Files written for other Markdown tools](#markdown-from-other-tools) can go straight in. Check the `warnings` list afterwards.
- Add `--external references.json` for deliberate references to a different work. A map such as `{"atlas":"Field Atlas, chapter 4"}` converts `page {{page:atlas}}` to a readable citation and records the original. Internal targets remain live. Missing, conflicting and unused mappings need correction.

### Markdown from other tools

In a Kernfinch manuscript each line is a paragraph of its own. Most Markdown tools instead join lines until a blank one. Intake reads these forms from other tools and logs each change under `transformations` in `intake.json`:

| In the file | In the book |
| --- | --- |
| A paragraph, list item, quotation or note broken at the editor's margin | One paragraph |
| `_italic_`, `__bold__` and `___both___` | Italic and bold. Names such as `snake_case` and blanks such as `____` stay as they are |
| Fields between `---` lines at the very top | Left out. A `title` names the chapter if the file has no heading |
| Code between ```` ``` ```` lines, with or without a language name, or after `~~~` and a language name | A diagram block that keeps its `#` marks |
| A title underlined with `===` | A section heading |
| A lone `>` between two quoted paragraphs | A paragraph break |
| `+` before a list item | A bullet |
| A list or a table inside a quotation | A list or a table of its own, below the quoted lines before it |
| `- [ ]` and `- [x]`, or a row of a table that starts with ☐ | A list item with an open or a ticked box in place of its bullet |
| A heading of the fourth level or below | A heading of the third level, or a bold label if it is under one of the third |
| A title at the very top that repeats the book's title, with the next section straight below it | Left out, as the title page has it |
| A scene break right before a section or at the end of the file | Left out |
| A line of three to nine underscores, such as `___` | A scene break, as with `---` and `***` |
| A fifth edition stat block written with bold labels and an ability table | A [stat block](20-interchange.md#stat-blocks). The rules between its parts are left out |
| A box such as `::: note Title`, `:::tip[Title]` or `::: {.warning title="Title"}` | A [box](07-native.md#boxes). `readaloud` and `boxtext` become text to read aloud, `gm` and `referee` a note to the game master, `warning`, `caution`, `danger` and `important` a sidebar with an alert frame, and any other name a sidebar. The `warnings` list has each name that Kernfinch does not know |
| `::: statblock` around a stat block written out as text | A stat block, whatever the headings in it are called |
| A `<div>` or `</div>` on a line of its own | Left out |
| Straight quotation marks and apostrophes in English text | Curly ones: “lamp” and ’90s. Marks for feet and inches stay, and so does all text in code, tags and addresses. A file in another language keeps its marks |

Symbols such as →, ☐, ≠ and ≤ stay as they are where the text fonts have them. In headings, and where a font lacks one, a substitute such as `->` is printed and logged. In a diagram, box lines and symbols are drawn, each one place wide, so the columns stay in line.

Lines are joined only where the text shows the break: a list item whose next line is indented under it, a long line that stops in the middle of a sentence, or lines that all fill the same margin. Lines ending with two spaces or a backslash stay apart, and so do short lines such as credits. Nothing inside a `:::` block is joined, so put verse with long lines in a `:::verse` block.

The `warnings` list under `details` in `intake.json`, also returned by `layout_edition_intake_status`, says what to check, with line numbers in your file:

- fields left out from the top of the file
- lines directly below another that became paragraphs of their own
- Markdown that prints as typed: code marks, web links, strikethrough, HTML tags, single underscores and backslashes
- rows of ten or more underscores, which print as lines to write on
- asterisks without a partner, which print as typed, or are left out where one is left over at a quotation mark. An escaped asterisk (`\*`) prints as an asterisk
- footnotes on a heading, which move to the end of the paragraph below it
- invisible characters, such as soft hyphens, which are left out
- a `---` rule directly below a line of text, which makes a scene break and not a heading

## 2. Check illustrations before layout

```sh
./kernfinch art-check Estuary --ppi 300
./kernfinch art-check Estuary --design design.json --ppi 300
```

Use the saved design when comparing layouts. Inspect effective resolution, proposed pixel requirements and maximum print dimensions. Unknown frames require a composed proof. The report estimates the original frame before any resolution repair. Compare it with the placement in the final report. MCP clients can call `layout_edition_intake_status` and `layout_edition_art_check` against the active edition.

A proposal made with `repair-layout Estuary design.json --refocus` can reduce a half-page or plate frame to reach 300 ppi. It keeps the original pixels and center, reserves the same space for text and rejects frames below 70% of their original dimensions. Review the resulting white space. Supply a better original for a large reduction or full bleed.

## 3. Review page turns on identical inputs

```sh
./kernfinch trial-lock catalog.json --refocus --out cohort.lock
./kernfinch trial-run catalog.json cohort.lock --out earlier
./kernfinch trial-run catalog.json cohort.lock --out candidate
./kernfinch trial-compare earlier candidate
```

Run the first trial under the earlier build and the second under the candidate. Keep a separate untouched first import under the earlier reader to expose conversion differences. Use the same projects and starting designs for both layout runs. See the publishing catalog in `examples/publishing.json`.

The editorial report counts pages with one or more findings once in the score. It lists each finding separately with its source and page. Check stranded subheadings, empty headings, detached introductions, split list ends, discontinuous explicit numbering and single paragraph lines. A deliberate divider can be valid. An empty appendix may need the author. A perfect score cannot certify content completeness.

Inspect the visual and editorial reports separately. The proposal records rejected attempts, including cases where moving a heading or list would alter navigation or introduce another issue. Compare the original and proposed spreads before accepting edits.

## 4. Qualify a revision for a bound proof

```sh
./kernfinch publishing catalog.json --out Library
./kernfinch publishing-check Library
./kernfinch qualify Library --out Samples
./kernfinch publishing-open Library
```

Use a publishing catalog with the intended printer profiles. Omit `--out` from `qualify` for a read-only audit. Qualification checks current input hashes, recorded block locations, table placements, destinations, page counts and printer pairs. An unverified intake, a failed sample, an out-of-range premium color book or a failed geometry check can hold a packet. Review the reasons and warnings in `qualification.json`. Correct the project and qualify a fresh revision in a new folder.

Each eligible archive separates the interior and cover wrap from the inspection ticket. Check the provider template, exact stock, binding, spine, cover copy, editorial findings and bleed before any order. Approve each external action separately. Kernfinch does not place an order or send a print job.

Match the ticket ID to the delivered book. Inspect trim, gutter, spine, sequence, registration and color in Production. Record measurements against the agreed tolerances and inspect every marked spread. A device sheet covers one device test only. Bound inspections belong to the exact paired files and do not transfer to a changed revision.

When an Adobe PDF is present, qualification also identifies pages whose extracted letter and digit counts differ after InDesign recomposes the book. Compare those page turns before using the editable export. Matching whole-book totals cannot prove that words appear in the right order. Printer packets always use the Kernfinch interior.
