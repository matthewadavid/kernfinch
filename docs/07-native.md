# Native illustrated books in Kernfinch

The `edition` command turns a directory of annotated Markdown, design settings and linked art into an illustrated book interior. All page construction happens inside Kernfinch. It uses HarfBuzz to measure type, Pyphen for English hyphenation and ReportLab to write the PDF. A source PDF, HTML renderer, studio adapter and external templates play no part in this command.

## Try a complete book

Run these commands from the source distribution with uv. Choose a fresh directory for each export.

```sh
./kernfinch schema design
./kernfinch edition examples/edition
./kernfinch edition examples/edition --out output/estuary
./kernfinch mcp --edition-root examples/edition
```

The first edition command measures the book and prints a JSON report. The second writes `interior.pdf`, `report.json` and `typography.json` after verification. The last starts an optional stdio agent server. The sample includes generated contents, a right-hand opening with a dropped initial, forward and backward page references and a table with alternating row tints.

## Author a project

Copy [the sample](../examples/edition) to a working directory. Keep linked files inside that directory. Use UTF-8 and select trusted inputs.

| Project file | What to put there |
|---|---|
| [system.json](../examples/edition/system.json) | A named set of reusable design rules. Validate against [the design schema](../schemas/design.json). |
| [manuscript/book.json](../examples/edition/manuscript/book.json) | Title, author and a chapters object in binding order. Each chapter key names a Markdown file. Optional parts supply a title and starting chapter. |
| [manuscript/01_tide.md](../examples/edition/manuscript/01_tide.md) | Each physical line of body copy is a paragraph. Use single asterisks for italics, double for bold. Write `\*` for an asterisk to print; one that has no partner, as in `2d6 * 10`, prints too. The exception is one left over at a quotation mark in a paragraph with other italics, which is taken as a slip and left out. Start every file with a heading (`# Title`), and give it a unique ID. |
| [manuscript/02_marks.md](../examples/edition/manuscript/02_marks.md) | Use a caption starting with `Table:`, a pipe header, a separator and rectangular data rows. Use two to ten columns. Add `{style="name"}` at the end of the caption line to apply a [table style](09-direction.md#style-tables). |
| art/ | PNG or JPEG files named by asset ID. For example, the slot `estuary` reads `art/estuary.png`. A picture can appear once in a book. To show it again, copy its file under another name. A photograph that a camera saved on its side is turned upright, and a picture with its own RGB or grey colour profile keeps its colours: they are converted to sRGB. |
| fonts/ | Optional TrueType faces. Set all four names under `fonts` using keys `r`, `i`, `b` and `bi`. Add `display` for headings, or set it alone to keep Spectral for text. It is used when the style leaves `display_font` at `match`. An imprint finds [its own typefaces](28-brand-studio.md#use-the-imprints-own-typefaces) here. Bundled Spectral has no bold italic, so bold within italics shows as bold. |
| pins.json | Optional atlas markers. Each map ID under `markers` maps to rows of number, x, y and label on a 1,000-unit square. The matching map in book.json identifies the artwork slot. |

### Give a paragraph an ID

End a paragraph, list item or quotation with `{#some-id}` to make it a place that `{{page:some-id}}` can point to. The ID is not printed, and it moves with its text when you edit the chapter. A `:::` block takes its ID on its first line, such as `:::verse {#song}` or `:::statblock {page="flow" #warden}`.

### Start a heading on a new page

A `# Title` starts a new page by itself. To start a smaller heading on one, add `page="new"` to it:

```md
### The keeper {page="new"}
```

Use it for pages to hand out, such as one character to a page. The page before ends where its text ends, and in two columns those columns are evened. A heading directly above goes along. If the open page holds only titles so far, the heading stays on it. A picture that [floats](11-design.md#floating-pictures) never moves past the heading. On the front pages, handouts, maps and two-column indexes, and in boxes, start another section instead.

### Pages at the front

Some pages take their text from elsewhere, so the build stops if you write anything under their heading. The error names the line to move.

| Family | What it shows |
|---|---|
| `title`, `half-title` | The title, author and other fields of `book.json` |
| `toc` | The headings of the book |
| `epigraph` | Every line under it. The first is in italics |
| `copyright`, `dedication` | Every paragraph and list item under it |

Tables, pictures and boxes belong in a section of their own, not on these pages.

### A facing illustration

```md
# The shoreline {#shore family="literary" side="right"}

At dawn the tide was out. See page {{page:marks}}.

::: art {slot="estuary" layout="spread" focus="50% 40%"}
**The old quay.** A footpath emerges at low water.
:::
```

Include the target heading `marks` elsewhere in the manuscript. The illustration begins on a left page. Both halves share one image transform. The right page carries the caption. Use `half` inside a chapter or `plate` for a single inset illustration. A frontispiece or opener fills a page. The reader also understands three heading levels, lists, quotations, guides, asides, boxed readings and generated contents.

### Captions

The text inside a picture block is its caption, and every layout prints it except `turned`, which takes none:

| Layout | Where the caption goes |
| --- | --- |
| `half`, `inset`, `plate`, `portrait`, `vignette` | Under the picture |
| `cameo` | Under the picture, in its width. The text runs around both |
| `spread`, `opener`, `frontispiece` | On the picture, in the clearest corner. See [direct the pictures](09-direction.md) |

Two titles are left out because the reader finds them elsewhere. A bold title with no other words on an `opener` or `frontispiece` names the picture in the illustration list, when the book has one. The bold title of a `cameo` caption is not repeated when it matches the picture's `name`. If a caption is not on its page for any other reason, the report has a `caption` issue.

### Maps and other wide pictures

Use `turned` to give a wide picture a page of its own, turned a quarter so that it fills the page:

```text
:::art {#village-map slot="map" layout="turned"}
:::
```

The top of the picture is at the left of the page, so a reader turns the book clockwise. The picture is never cropped, and the side next to the spine keeps a wider margin. The page has no running head or page number, but contents entries and `{{page:village-map}}` still lead there. In a PDF made with `reading-pdf` the page opens upright, so nobody has to turn the screen.

Put the picture where a page can end, such as after the last paragraph of a chapter. When a chapter holds only the picture and the picture has its own title, add `heading="hide"`: the chapter stays in the contents and bookmarks, and its heading does not take a page. A turned picture takes no caption.

### Boxes

| Box | For |
| --- | --- |
| `:::read-aloud` | Text to read to the players |
| `:::dm` | A note to the game master. `dm_label` in `system.json` sets the words above it |
| `:::sidebar` | Options, rules and background beside the main text |
| `:::sidebar {tone="alert"}` | A sidebar that must not be missed, in a heavy frame |
| `:::aside`, `:::guide` | A centered aside, and a short line of guidance in italic |

The first three take a `title`, and hold paragraphs, lists, small headings and tables:

```markdown
:::sidebar {title="The rope shop"}
The keeper sells two things.

- Rope, by the fathom
- Lamp oil

| Hour | Water |
| --- | --- |
| 3 | The causeway is dry |
:::
```

A layout with boxes of its own gives a sidebar another form than the text to read aloud, so the two are never mistaken for each other. In two columns a box goes in a column when it is short enough there and no word in its table has to be cut. Otherwise it crosses the page. A box is not divided between pages. On a handout a box can have a title and lists, but no table.

### Tab stops

Use a `tabs` block for price lists, tide times and other lines whose parts line up in columns without a table's rules. Separate the parts of each line with a tab character, and give the stops for the second part onwards:

```text
:::tabs {stops="decimal 92% ."}
Lamp oil, per gallon→2.80
A new chimney glass→12.50
:::
```

Here → stands for a tab character. The first part of a line starts at the left margin. Each stop is a kind, a position and an optional leader, and stops are separated by commas:

- **Kind.** `left` and `right` put that edge of the part at the stop, and `center` centres the part on it. `decimal` puts the last full stop or comma that has a digit after it on the stop, so 2.80 and 12.50 line up on their points. A part with no point ends at the stop.
- **Position.** Points (`300` or `300pt`) or a percentage of the text width (`92%`).
- **Leader.** `.` fills the gap before the part with dots, placed on a shared grid so they line up from line to line. `_` draws a thin rule.

A line that starts with a tab leaves its first part empty. List the stops from left to right. To reuse a set, name it in `system.json` (`"tab_sets": {"prices": "decimal 92% ."}`) and write `{stops="prices"}`.

The build stops with an error when a part runs into the next one or past the margin, a part needs more than one line, a line has more tabs than stops, or a line has no tab. Tab lines are part of the check that every word of the manuscript reaches the PDF. Tab stops in a Word manuscript are imported as `tabs` blocks (see [Word manuscripts in](20-interchange.md#word-manuscripts-in)). The IDML export writes them as paragraphs with tab stops (see [Books to InDesign](20-interchange.md#books-to-indesign)).

### Verse

Use a `verse` block for poems, songs and anything else whose lines must break where you break them:

```text
:::verse
The wind has no first word.
It enters as if returning.

A blank line starts a new stanza.
:::
```

Lines are indented and never justified or hyphenated. A line too long for the page turns over with a deeper indent. A stanza of up to twelve lines stays on one page.

### Lists

Start a bulleted item with `- ` or `* ` and a numbered item with a number and `. ` or `) `. Indent an item further than the one above to nest it, up to three levels:

```markdown
1. The tide table.
1. The weather:
   - wind from the east;
   - wind from the west:
     1. watch the creek mouths first;
     1. then the old street.
1. The lamp.
```

- **Numbering is automatic.** A numbered list starts at its first item's number and counts on from there, whatever the later items say, so `1. 1. 1.` reads 1, 2, 3. Any other block ends the list, and the next list starts again. To carry on after a paragraph, start the new list at the next number, such as `4.`.
- **A new list straight after another.** Put `<!-- new list -->` on its own line above an item to start again from that item's number.
- **Plain text that looks like a list.** Put a backslash first: `\1. Not a list` prints as "1. Not a list". This works before anything that would start another kind of block, such as `#`, `-`, `>` or `|`.
- **Each level has its own style.** Numbers read 1. at the first level, a. at the second and i. at the third. Bullets are a dot, then a dash, then a small dot.
- **Items hang.** The number or bullet sits to the left, and every line of the item, wrapped lines too, starts at the same indent. Each level steps in by 16 points.
- **Space around a list.** Items sit a little closer than paragraphs. A list, and a block quotation, has the paragraph gap before and after it, so the paragraph that follows does not read as one more item. (Literary chapters, where paragraphs have no gap, are unchanged.)

### Tables across pages

A table that does not fit on the page continues on the next one. Each continuation page repeats the header row under a small **Continued** label. A table starts on a page only when its header and first two rows fit there. A wide table (four or more columns) also waits for the next page rather than start in the bottom 29% of one, and a table never leaves a single row behind on its last page. A heading or a short lead-in paragraph ending in a colon (such as "Items for sale:") just before a table moves to the next page with the table rather than be left at the foot of a page.

The same holds for any block that moves to the next page: a statblock, a box, a picture set within the text, a text diagram or a second heading takes the headings and scene breaks directly above it along. The report's `events` list records each move as `keep_heading`. A text diagram that would only just miss fitting below its heading is set up to 15% smaller. Two cases are left as written. A heading directly above a full-page picture stays on the page before it, so put the heading after the picture if it belongs to the text. A heading that opens its page stays there too.

A bold label counts as a heading here. It is a paragraph of one or two lines that is all bold, such as `**Rewards:**`, and it goes to the next page or column with the block below it. A heading above the label goes too. Three or more bold paragraphs in a row read as a list, so text below them does not take them along. A label directly above a heading stays where it is, because it does not introduce the heading, and so does a label that contains a footnote reference.

A row taller than half a page can break across pages, between lines of its text. Its first part fills the rest of the page and the rest continues under the repeated header. Each cell's text moves to the top of a broken row, so a short cell stays beside the start of a long one. At least three lines of the row must fit on the page where it starts; otherwise the table starts on the next page. When only a row's spare height would overflow, the row gives that up and stays whole.

The report's `tables` entry lists one page per manuscript row in `placements`, and a broken row in `split_rows` with the page where it starts. Each region in `regions` names its rows in `rows`, so a broken row appears in two regions. The word check reads both parts as one cell.

### Footnotes and endnotes

```md
The resolution was framed in the porch of the chapel.[^board]

[^board]: The Hollin Level Drainage Board, constituted 1842.
```

Cite a note with `[^id]` and define it on a line of its own anywhere in the same chapter. A chapter or section heading (`#`) cannot carry a note, because its text is also set in the contents and at the top of pages: cite the note in the text below it. Notes are numbered by order of citation and the numbering restarts in each chapter. Every definition must be cited exactly once, and a note cannot cite another note.

By default notes are footnotes. Each one is set in smaller type at the foot of the page where its marker falls, under a short rule. The engine reserves that space as it fills the page, so a line carrying a marker moves to the next page together with its note when both don't fit. A single footnote may take at most half a page.

Footnotes can be cited from body paragraphs, lists, quotations, boxed text (`dm`, `guide`, `aside`, `read-aloud`, `sidebar` and `bargain`) and tables:

- **Boxes** are never split, so a box's notes go on the page that holds the box. When the box and its notes don't both fit, they move to the next page together.
- **Tables** carry notes row by row. A note cited in a row goes on the page where that row lands, and a table that runs across pages takes each note with its row. When a row itself breaks across pages, each note goes on the page that holds its marker. Notes cited in the caption or the header row go on the page where the table starts. A repeated header keeps its marker, but the note is printed once.

Set `"notes": "end"` in `system.json` for endnotes instead. Endnotes are collected under a **Notes** heading at the end of each chapter, and they can be cited from any text. Headings, stat blocks, picture captions and panels take endnotes only: citing a footnote there stops the build with an error that suggests endnotes. The report's `footnotes` list gives each note's chapter, ID, mode and page.

### Design rules and fitting

Contents entries and page references are links in the PDF: a click goes to the page. They are not underlined or coloured. PDF/X files from `press` have none, because the standard does not allow them inside the page. The build checks that every link leads to the right page, and the report counts them under `verification.links`.

Use millimetres for trim, bleed and live-area limits. Type, margins, tracking and other geometry use points. The sample sets outer folios and alternating table bands. Separate literary and reference settings control measure, point size and leading. Color values use six-digit hex. A `paper_white` entry maps one illustration ID to an RGB paper tone. Channels are independently scaled so this tone prints white. This clips some highlights. The linked file remains intact.

The compositor measures bold, italic and roman runs before wrapping. It kerns, hyphenates, indents, limits justification stretch and reserves space for a dropped initial. The optional `opening_caps` setting applies reduced capitals to the first few words when space allows. Table widths are optimized by measuring the row heights at alternative widths. The header repeats on continuations. Rows stay intact. Oversized rows and unsupported glyphs stop the export.

The `balance` switch enables short closing keeps and a search for less wasteful continuation pages. The search tries reductions of up to four percent for eligible sections. An explicit `scale` entry for a section overrides automatic fitting there. Inspect the trials and the selected settings in the report. The `float_art` switch, on by default, lets a full-page picture move past a few following blocks when that fills a sparse page; see [Floating pictures](11-design.md#floating-pictures). Two-column entries break at block boundaries. After reflow, Kernfinch recomputes contents and page references until the entire anchor map stops moving. A cycle or twelve unsuccessful passes blocks production.

### Ask an agent to inspect a page

Start with `layout_schema` and `layout_edition_inspect`. Send `{"page":4}` for page-local source lines, type runs, art placements and table widths. Try `{"page":4,"design":{"band_rows":false,"table":9.5}}` with `layout_edition_preview` for a PNG. Each call reflows the book. Find a section's new page in the returned anchor map before comparing variants. Overrides are temporary. Only the launcher chooses the edition root and the project owner chooses the linked fonts. Save accepted settings to system.json and export through the CLI.

## Make a PDF to read on screen

```sh
./kernfinch reading-pdf my-book --cover cover/cover.json --out "My Book.pdf"
```

This builds the book and puts the cover in front as one file. The cover is a one-page page document or a finished PDF, with the same page size as the book. The command cuts the pages to the trim, stores the cover picture as a JPEG, and keeps the bookmarks and links. The viewer's page numbers match the printed ones, because the cover is page "i". Pages with a [turned picture](#maps-and-other-wide-pictures) open upright. Before it writes the file, it checks that the text of every page is unchanged and that every bookmark and link leads to the same page as before. Leave out `--cover` for the book alone. For a book built with a saved design, give the same file here with `--design design.json`. From MCP, `layout_edition_reading` does the same with a cover inside the edition folder.

The result is for reading, not for a printer. Use `press` for print.

## Compose a cover wrap

Run `./kernfinch wrap PATH --out output/wraps` on a separate directory containing system.json, [cover.json](../examples/illustrated/cover.json), art and any linked fonts. [examples/illustrated](../examples/illustrated) is a complete example: `./kernfinch wrap examples/illustrated --out output/wraps`. Its barcode images are placeholders marked as samples; its art is drawn by `tools/example_art.py`. Supply your own front painting and a barcode PNG for each binding, and replace the example identifiers with assigned ISBNs. Keys in the editions object become PDF filenames. Set an optional mark ID for a transparent imprint and use reverse_ink on a dark background.

For a perfect-bound book the sheet includes two trim widths, the supplied spine and the outside bleed. In the case setting each horizontal allowance is the turn-in plus the hinge. The vertical allowance includes the turn-in plus bleed. The turn-in must be at least as wide as the bleed when there is a hinge. The report gives the whole sheet as `size_mm` and the finished cover as `trim_mm`. Confirm the dimensions and the spine with the printer for that stock and page count. The face art reflects into the case margins. Inspect the turn-ins at full size.

The wrap command lays down the painting, back panel, spine type, imprint and barcode, then checks copy fit, the supplied ISBN checksum, the text inventory and the finished sheet size. A checksum cannot establish that an image encodes the correct number. Decode each rendered barcode separately. `spine_mm` may be anywhere from 1 to 60 mm. Below 6.35 mm (a quarter inch, roughly a 100-page book) the spine is left blank, since most printers refuse type on a spine that thin; the wrap report's `spine_text` says which was done. The current design supports one line of title type and a fixed back matter arrangement for trade-sized illustrated books.

## Verify a revision

Every export records the input digests, design, package versions, placement by source line, caption coverage, table row pages, anchor map, balancing trials and effective image resolutions. It checks live text bounds and approximate line collisions, then reads the PDF back to check page boxes, embedded Unicode fonts, bookmark destinations and each page's nonspace character inventory. The character check allows reordered text extraction. It cannot prove semantic reading order. Images below 300 ppi appear separately as warnings.

```sh
./kernfinch compare old/interior.pdf new/interior.pdf --out output/review --reports old/report.json new/report.json
./dev python tools/text_locations.py old/interior.pdf new/interior.pdf
```

Open the review folder's index.html. The report comparison uses named destinations and checks PDF fingerprints when provided. Check the original file separately when its report lacks a fingerprint. Text samples use nonoverlapping groups of 48 normalized letters and digits from each original page. Samples that occur more than once in the original are excluded. Page breaks, captions, furniture and changes in extraction order can all prevent a match. The comparison viewer's pixel metric uses previews at up to 126 dpi and flags any channel change greater than 12 levels. Raw text includes whitespace. Use `--lock` only for an exact text, geometry and bookmark regression check.

## Boundaries

The native compositor produces English, left-to-right RGB proofs by default. See [Composition and press proofs](08-composition.md) for the CMYK workflow and its limits. The illustrated edition format is a defined Markdown subset. The specialized cast, seven-stage spread, game statistics, map, handout, numbered document and card layouts rely on structured manuscript attributes. Their geometry needs testing for other trims and content. Type uses one-to-one nominal glyphs with kerning. Ligatures, complex script shaping and true small-cap font features are outside this release. The generic [0.2 book and document workflows](06-production.md) remain available separately.

Review page turns, art crops, color and legibility before printing. The engine does not certify PDF/X, CMYK output profiles, printer acceptance, tagged reading order, spine calculations, dust jackets or binding imposition.
