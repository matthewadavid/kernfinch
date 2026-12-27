# Interchange with Word and InDesign

Roadmap section 5 lets Kernfinch take manuscripts from Word and hand page documents to InDesign. Each direction reports what it could not carry, so nothing is lost without notice. IDML import is not part of this section.

## Word manuscripts in

Kernfinch reads `.docx` files directly. No Word install or converter is needed.

### What is read

| Word | Becomes |
|---|---|
| Title style | title |
| Heading 1 to 3 (deeper headings count as 3) | headings |
| Quote, Intense Quote, Block Text, and styles based on them | quotation |
| List Bullet, List Paragraph and bullet numbering | bullet item |
| List Number and any other numbering format | numbered item |
| List levels, from numbering or from styles such as List Number 2 | nested items, up to three levels; deeper ones are set at the third and reported |
| Any other paragraph style | body |
| Italic and bold, directly or through a character style | emphasis |
| Tables | tables |
| Pictures, and Caption paragraphs next to them (into a book) | art blocks with captions |
| Paragraphs with tab stops and tab characters, set directly or by their style | tabs blocks |
| Paragraphs with line breaks in a verse, poem or lyric style, or three or more short lines | verse blocks; following verse paragraphs become stanzas |
| Other line breaks within a paragraph | spaces, and reported |

#### Stat blocks

A fifth edition stat block written out in Word in the usual way becomes a statblock directive. Nothing has to be styled specially. The import recognises a block from:

- a Heading 2 or 3 with the creature's name;
- a type line straight after it, such as *Large beast, unaligned*, in italic, or plain when the labels follow directly;
- bold-label lines, among them **Armor Class** and **Hit Points**, or **AC** and **HP**. Several labels may share a line, as the 2024 layout has them (`**AC** 12 **Initiative** +2 (12)`); each becomes a line of its own;
- an ability table, in either of two layouts: a STR, DEX, CON, INT, WIS, CHA table whose second row gives each score with its modifier, such as `17 (+3)`, or the 2024 table with one row for each ability and the columns Ability, Score, Mod and Save. The 2024 table keeps each saving throw as a `saves:` line of the block (`saves: −2 +2 +0 −4 +0 −3`), drawn under each score.

Traits follow, under a Traits heading or none, then sections headed Actions, Bonus Actions, Reactions, Legendary Actions, Lair Actions or Mythic Actions. A list inside the block, such as a spell list, becomes lines of the block, and so do plain paragraphs between the traits and the first action section. The block ends at any other heading (*Description*, for example), a table, a picture, a rule after the last action, or a plain paragraph that no action follows. So a description below a creature stays in the text. Text that misses any of the four parts stays as ordinary headings, paragraphs and tables, and so does a block with a footnote, because a stat block has no place for one.

The imported blocks use `page="flow"`, described below, so a bestiary sets one creature after another instead of starting each on a new page. A block that fits on a page is kept whole, unless moving it would leave more than a third of a page empty. It then starts there, with at least one trait or action in each column, and goes on overleaf below its name and the word Continued.

Stat blocks written in Markdown are read the same way. There the name can also be a level 4 heading or a line in bold, and the `___` or `---` rules between the parts are left out. A name with an ID of its own, such as `### Warden {#warden}`, keeps its heading, and the block stays as ordinary text.

Labels, ability names and section headings are also recognised in French, German, Spanish and Portuguese, as in *Classe d’armure*, *Rüstungsklasse* or *Clase de Armadura*.

#### Translated manuscripts

Set `hyphen_language` in `system.json` to the book's language first, such as `fr_FR`, `de_DE`, `es_ES` or `pt_BR`. The words the book adds itself then follow it: Contents, Notes, Continued, Page, and the ability names and saving throws in stat blocks. With `--literary`, chapter headings such as "Chapitre un", "Kapitel 3" or "Capítulo primeiro" are read as chapter numbers. The PDF names its language for screen readers. A regional code with no hyphenation patterns of its own uses the general ones for the language. Languages other than these four and English keep the English words. Japanese and other scripts without spaces between words are not supported.

A translated file often cites the pages of the original edition, as in "Voir page 16". Those numbers are typed, so they do not follow the new pages. The import lists them under `left_out` for you to check or replace with references. To replace one, give the section it means an ID, as in `## Rompre l’invitation {#break-welcome}`, and write `{{page:break-welcome}}` in place of the number. A picture takes an ID the same way: `:::art {#village-map slot="map" layout="inset"}`. The `inset` layout shows the whole picture with straight edges, which suits maps: `auto` can crop a picture or fade labels at its edge. For a wide map with small labels, `turned` [fills a page](07-native.md#maps-and-other-wide-pictures).

If the original page labels are missing or a spread has become one map, [use a reviewed citation plan](25-release-1.5.md) with `--references`. The plan must match the exact Word source.

Where three or more headings end with a label such as "PDF 02" or "PDF 06–07", the import uses the labels and then removes them. A typed page number that matches a label becomes a reference to that heading, so it follows the new pages and works as a link. If the sentence names a section of that chapter, as in "„Das lange Jahr“ (S. 18)", the reference goes to the section. In a complete list such as "Tests (S. 10), Glocke (13), Gast (16 und 17)", the bare numbers can follow the first reference. This requires a named first entry with the page marker in parentheses and at least two more named entries separated by commas or semicolons. Pass `--short-page-lists` or `short_lists=true` in MCP to include two-item lists. A bare quantity after an ordinary page citation remains literal: in "page 6 and 8 goblins" only the 6 is a page. The 8 is listed under `typed_pages` as an "ambiguous quantity". Write "pages 6 and 8" when both are pages. Review every inferred destination before publication.

The import returns two lists:

- `page_references` holds each number that became a reference, with the words around it and the heading it leads to. An entry with `inferred: true` came from a named list. Check these. A chapter that filled one page in the original can take two here, and the reference leads to its first page. To be exact, give the right section an ID and name that instead.
- `typed_pages` holds each number left as typed, with the words around it. This includes unmatched explicit references, ambiguous quantities near a reference, numbers no label covers, and pairs such as "pages 6 and 7" that now mean one place.

The labels must count pages the same way as the typed numbers do. If the labels count from the cover and the text does not, every reference is off by the same amount, so compare a few first.

Two line breaks in a row within a paragraph start a new paragraph.

#### Scene breaks

A paragraph of ornaments only, such as `* * *`, `• • •`, `---` or `#`, becomes a `:::scene` break. One directly under a heading or at the end of a chapter divides nothing, so it is left out and counted. Entries in Word's TOC styles are left out too.

#### Tab stops

A body paragraph with tab stops, set on the paragraph or by its style, and at least one tab character becomes a line of a `tabs` block. Consecutive lines with the same stops share one block. Each stop keeps its kind (left, right, centre or decimal) and its leader (dots, or a rule for an underscore leader). Its position becomes a percentage of the Word page's text width, so the columns keep their proportions in the book's measure. A paragraph with more tabs than stops, or with a part longer than 60 characters, stays a paragraph with spaces for its tabs, as does a tab in a paragraph with no stops.

Styles are followed through `basedOn`, so a house style such as *Epigraph* based on *Quote* reads as a quotation. Numbered items keep the numbers Word shows, including a list that carries on after a paragraph between its items and one that restarts. Where the manuscript would count differently, the import writes `<!-- new list -->` above the item (see [Lists](07-native.md#lists)).

Numbers that were typed rather than made by Word stay exactly as typed. Consecutive paragraphs typed as `1.`, `2.`, `3.` become a numbered list. Any other typed number, dash or symbol that would mean something in the manuscript gets a backslash before it, so `3)` at the start of a paragraph is imported as `\3)` and prints as `3)`.

Raised and lowered digits become the matching characters, as in 10³ and H₂O. Other raised or lowered text is set on the line and reported. Text in a text box becomes a paragraph after the paragraph the box belongs to. Struck-out words are kept, because dropping them could reverse a sentence. Check each one.

Tabs and runs of spaces become single spaces.

### What is reported

The `left_out` list counts each kind of loss. Where the words matter, an entry also has `text`, with examples to search for:

- footnotes and endnotes, when importing into a core story (chapter imports keep them as `[^f1]` and `[^e1]` notes; see [Footnotes and endnotes](07-native.md#footnotes-and-endnotes)), and any note reference whose text is missing from the file
- images and drawings, when importing into a core story; into a book, only shapes, charts, pictures in tables or notes, and pictures in a format the book cannot use (EMF, WMF, SVG)
- comments, hidden text, equations, symbols from a symbol font and empty content controls
- web addresses behind linked words (the words are kept)
- italic and bold inside table cells
- automatic numbers on headings
- tracked deletions, including deleted table rows
- any other Word element the import does not know, by name
- pictures that are damaged or have 36 megapixels or more, by file name
- horizontal merges, which keep the text in the first column of the span and leave the other slots empty. Explicit omitted columns keep their positions. Nested tables and inconsistent row grids stop the import.

Some things are kept in a changed form, and these are reported too:

- tracked insertions are kept as plain text
- fields (dates, cross-references) are kept as their last result
- text boxes, struck-out words, and raised or lowered text, as described above
- list numbers in a style the book does not use, such as "One" or "A)"

Asterisks in the text are removed and reported, because the book manuscript uses them for emphasis.

### Into a book

```bash
./kernfinch import-docx incoming/dusk.docx --edition-root my-book --name 03_dusk --after 02_marks
```

From MCP, use `layout_edition_import(path, name, after)`. The chapter becomes `manuscript/<name>.md`:

- headings get `{#id}` anchors
- pipe tables are used when a table has 2 to 10 columns
- the chapter is added to `book.json` after the chapter you name, or at the end
- pictures become `:::art` blocks (see below)

#### Pictures

Each picture in the body of the Word file is saved into the book's `art` folder as `<name>-pic-01`, `<name>-pic-02` and so on, skipping names the folder already has. PNG and JPEG files are kept as they are; GIF, TIFF, BMP and WebP are saved as PNG. Each becomes `:::art {slot="..." layout="auto"}`, so the book chooses its size and place. Change `layout` to any other art treatment to place it yourself.

A paragraph in Word's Caption style becomes the picture's caption: the caption below a picture, or else the one above it. A caption with no picture next to it stays as a paragraph. Alt text is kept as the block's `alt` attribute. The result lists the saved files under `imported.pictures`. If the import fails, the files it saved are removed again.

A whole book in one Word file can become one chapter per part. Add `--split` (or `split: true` from MCP), and each title or Heading 1 starts a new chapter:

```bash
./kernfinch import-docx incoming/winter-gods.docx --edition-root my-book --name 01_winter --split
```

- The chapters are named `01_winter-01`, `01_winter-02` and so on, in order, and listed together in `book.json`.
- Each chapter's running head is its heading, so the odd-page head changes with each part.
- Text before the first heading becomes a chapter of its own, titled with the name you gave. Rename it in its Markdown file.
- Each footnote goes into the chapter that cites it.
- Heading IDs stay unique across the chapters.
- The chapter ID `front` is reserved for front matter. Names already in `book.json` are refused. A draft on disk, including `front.md`, also stops the entire import by default. To replace a specific unlisted draft, read its SHA-256 first and supply a JSON map from manuscript path to that hash with `--expected hashes.json` or the MCP `expected` argument. A stale hash, an extra path or a listed chapter stops the import. See [recovery and import safety](24-release-1.4.1.md).

The result lists the chapters made under `imported.chapters`.

The first import into a book whose `book.json` lists no chapters also adds a `front` chapter, placed first. It holds a title page, set from the book's `title`, `subtitle` and `author`, and a contents page listing every chapter. Add `--no-front` (or `front: false`) to leave it out, or `--front` to add it to a book that already has chapters. The result names it under `imported.front`. With `--split`, a title page in the Word file itself, meaning a paragraph in the Title style with at most one short line under it, such as "Kestrel Games • Level 2", does not become a chapter of its own: the title goes into `book.json` if it has none, and the line becomes the title page's `descriptor`, printed in small capitals under the subtitle. When `book.json` already has a different title or a descriptor, the Word page stays a chapter. Edit `manuscript/front.md` to add a half-title, copyright page, dedication or epigraph.

#### Novels and story collections

Add `--literary` (or `literary: true` from MCP) for fiction:

```bash
./kernfinch import-docx incoming/novel.docx --edition-root my-book --name ch --literary
```

It implies `--split`, and each chapter gets `family="literary"`: indented paragraphs with no space between them, a centred heading and a drop cap. "Chapter One" above a Heading 2, or "Chapter One: The Road" in one heading, becomes a small line above the chapter's title, and the title alone is used for the running head. The contents page shows the chapter number in a column before each title.

When the front chapter is added, the pages before the first Heading 1 are sorted into it by the Word file's own page breaks:

- A page with a copyright notice or ISBN becomes the copyright page. Lines typed as separate paragraphs are joined.
- A quotation followed by a line starting with a dash becomes the epigraph. Other short text becomes the dedication.
- The cover picture, the title page and the contents heading are left out, because the book makes its own. Anything on them that `book.json` does not have is listed in `left_out`.
- Any other page stays in a chapter of its own before chapter one.

A paragraph that is only "About the Author", "Acknowledgements", "Afterword", "Author's Note" or "Also by…" starts a chapter of its own, even when Word gives it no heading style.

The ornament on the title page and under fiction headings is `ornament` in `system.json`: "&" by default, any one to three characters, or empty for none.

Heading IDs never repeat one already in the book: a second "Contents" heading becomes `contents-2`.

This is one guarded, recorded write: if the book no longer composes it is put back, and `layout_edition_restore` undoes it. The .docx must be inside the book project.

A Markdown file that is not listed in `book.json` is not part of the book. Every manuscript write now warns about such files under `unlisted_chapters`.

Without `--edition-root`, `import-docx` prints the Markdown and the loss list and writes nothing.

### Into a page document

`layout_import_docx(document, path, story, roles, bold)` replaces a story's paragraphs with the Word text, as one guarded edit.

- **roles** maps Word roles to paragraph styles, for example `{"heading1": "heading", "body": "body"}`. Without it, each role uses the document style of the same name when there is one, and `body` otherwise.
- **bold** names a character style for bold text. Without one, bold is reported as left out, since page documents have no bold of their own.
- Tables and list markers are reported. Add a table item for a table.

## IDML out

```bash
./kernfinch export-idml examples/soundings.json --out soundings.idml
```

From MCP, use `layout_export_idml(document)`. It returns the manifest and the package as an embedded resource.

This section is about page documents. For a book made with `kernfinch edition`, see [Books to InDesign](#books-to-indesign).

### What carries over

- **Pages and parents:** each page is a one-page spread, and each parent is a master spread. Boxes keep their exact positions in points.
- **Stories:** frames are threaded in order, with columns and gutters.
- **Paragraph styles:** size, leading, alignment, tracking (converted to thousandths of an em), space before and after, indents, hyphenation on or off, colour and composer (Adobe Paragraph or Single-line).
- **Character styles:** spans keep their character styles. Emphasis becomes a local italic font style.
- **Fonts:** built-in faces are named by family and style (Spectral, DM Serif Display, IBM Plex Mono). Project fonts use the names inside the font file. IDML names fonts but cannot carry them, so InDesign needs the same fonts installed (see [Fonts to install](#fonts-to-install)).
- **Colours:** RGB swatches.
- **Shapes:** rectangles, ellipses and paths.
- **Pictures:** linked by absolute file path, with Kernfinch's crop and scale.
- **Wrap:** bounding-box text wrap with the same gap. Only story frames make room for it: the frames of labels and tables are set to ignore text wrap, so a caption beside a wrapped picture stays in its place.
- **Tables:** IDML tables with the fitted column widths, row heights, header row, padding, rules, bands and column alignment. A table without `rule` has no lines. In a column that lines up on the decimal point, each value is right-aligned with its own right indent. If you change such a value in InDesign, change its indent too. When the rows fill the box, the frame is half a point taller, because InDesign hides a last row whose rule does not fit.
- **Labels:** `{page}` becomes InDesign's live page-number marker on parents.

### Manifest

The manifest names each loss, for example:

- `{pages}`, which is written as a number
- table columns that line up on the decimal point, which are written with indents, not a decimal tab
- the book outline
- the document language

### Fonts to install

The manifest's `fonts` list names every face the document uses, with the file it comes from and `installed`: whether this computer has that face. Kernfinch looks in the usual font folders for the platform, including fonts activated from Adobe Fonts. Each face that is not installed also appears in `warnings` with the code `font_not_installed`.

Install those files on the computer that will open the IDML before opening it. Otherwise InDesign substitutes another font, often Myriad Pro, and the text reflows in the replacement. The check only covers the computer that made the export, so on another computer, install the listed files anyway.

### What is checked, and what is not

Each export is checked before it is returned:

- the package is a valid zip with `mimetype` first and stored
- every part parses as XML
- every reference resolves: parts, styles, swatches and stories
- IDs are unique
- frame threads link both ways
- each story's text reads back exactly as the document's

These checks do not open the file in InDesign.

### Tested in InDesign

On 17 December 2026 the Soundings export was opened and exported to PDF by Adobe InDesign 22.0 (InDesign Server, through the Adobe cloud rendering service). Compared page by page with the Kernfinch proof:

- **Matched:** page count and size, page numbers, parent items (running heads, rules, folios), box positions, colours, the chart shapes, the ellipses, and the essay threading from page 2 to page 3.
- **Different:** the fonts. The server had none of Spectral, DM Serif Display or IBM Plex Mono, so InDesign used Myriad Pro and the text reflowed inside the same frames. With the fonts installed this difference goes away. The manifest now warns about such fonts (see [Fonts to install](#fonts-to-install)).
- **Fixed by the test:** the first file opened with three blank pages in front. `PagesPerDocument` is the page count of a new document, and InDesign adds the spreads after those pages, so the export now writes 1.

InDesign also recomposes text with its own composer and its own metrics, so line breaks can differ from the Kernfinch proof even when everything carried over. Treat the IDML as a starting point for InDesign work, not as a second proof.

On 23 December 2026 five tables were opened in InDesign 2027 (22.0.1), with the fonts installed, and compared with the Kernfinch page: with and without rules and bands, with decimal columns, with wrapped text, and with rows that fill the box. Every row was there at the same height, lines broke at the same words, and text was within half a point of its place. Before that test, tables opened with a black line around every cell and with rows of the wrong height, and one lost its last two rows.

Soundings has no linked pictures, so the test did not cover them. An earlier version of this page said that it did. Until 1.3, the export placed a linked picture half a page too high inside its frame. That is corrected and a test now checks the position. Books place pictures the same way, and that was checked in InDesign (see [Books tested in InDesign](#books-tested-in-indesign)).

## Books to InDesign

```bash
./kernfinch export-idml path/to/book --out book.idml
```

For a portable folder with bundled fonts, licences, verified images and a separate local copy, use [the 1.6 handoff workflow](26-release-1.6.md). The single-file command above keeps the original image paths.

Give the book's folder instead of a document. From MCP, `layout_edition_idml` writes the file to the book's `builds/` folder. A book with preflight issues is refused, as it is for the PDF.

### What you get

- **Running text** is live text in threaded frames: paragraphs, lists, quotations, verse, subheadings and scene breaks. Each paragraph is whole, without the line breaks and hyphens of the PDF. A story ends where a table, boxed text or picture interrupts it, so the text after a table stays after it. A novel's chapter without pictures is a single story.
- **Paragraph styles** are named for what they set: Body, Body first, Heading 2, Quote, Bullet, Number, Verse, Scene break, Chapter title, Caption, Stat block, Running head and so on. Large initials, opening capitals, keep rules, hyphenation and the language are part of the text and its styles.
- **Justified text** may tighten in InDesign as much as it does on the Kernfinch page, paragraph by paragraph. Punctuation hangs over the margin and words divide by the same rules. This keeps the number of lines close to the page, so text is not cut off at the end of its frame.
- **Lists** have coloured markers, a dash on the second level, and numbers that line up on their right.
- **Tables** are InDesign tables with the fitted column widths, header row, row tints and rules.
- **Headings over a chapter, boxed text, stat blocks, captions, maps and panels** are text frames where Kernfinch put them. Rules and tints are shapes.
- **Contents and tab lines** are paragraphs with tab stops. The rule between a title and its page number becomes the tab's leader.
- **Pictures** are linked files with their crop. Oval portraits have oval frames, with their rings as separate shapes.
- **Pages** face each other, with the first on the right. Page numbers are InDesign's own, on a parent page where their place is the usual one. The page color of an imprint is on the parent pages too, under the number.

### What to expect in InDesign

InDesign sets the running text again with its own composer, so a chapter can end a line earlier or later and text can run short or over in its last frame. Check the overset-text warning after opening. Install the fonts in the manifest first. With InDesign on the same Mac, `export-idml --package --native` looks for text that does not fit and tightens it before it writes the package.

Kernfinch 1.6 writes native hyperlinks and bookmarks. The printed numbers describe the proof. Use the packaged InDesign check script to review them after reflow. The [1.6 guide](26-release-1.6.md) covers shaped frames, linked tables, artwork treatments, CMYK and independent pages with mirrored spine bleed.

Review the manifest’s `left_out` list. Footnotes stay at the foot of the page, list numbers remain typed, split body cells can require separate tables and some speech balloons use simplified shapes. Facing pages clip the inside bleed. The portable package carries picture corrections that a single file linked to the original art cannot include.

### Checked, and not checked

Each export has the structural checks listed above, and every letter drawn on the pages is checked against the text in the stories. The frames of the sample book and of two real books were compared with their PDF pages by drawing one over the other.

### Books tested in InDesign

On 18 December 2026 the 52-page sample book was opened and exported to PDF by Adobe InDesign 22.0 (InDesign Server), three times, with faults corrected in between. In the last run:

- The page count matched, and every letter and digit of the Kernfinch PDF was in InDesign's. Two page breaks inside a paragraph moved, each by a word or two.
- Headings, tables, stat blocks, boxes, contents, map labels, panels and page numbers were in place on the pages compared.
- Pictures were replaced by numbered grids of the same size and embedded for the test. Their position, crop and oval frames matched the PDF on the pages compared.

The test exposed four faults, now corrected: InDesign ignores a size or leading set on a paragraph range, so some titles were tiny; the contents heading was off centre; bleed past the spine showed on the facing page; and a line too wide for its frame lost a word.

The server did not have Spectral, so InDesign used Myriad Pro without italic or bold, and that test could not show line breaks or linked pictures.

On 23 December 2026 three sample books of 4, 8 and 52 pages were opened in InDesign 2027 (22.0.1) with their fonts and with pictures linked from disk. Every link, bookmark and picture was right. In the 52-page book the text did not fit in four places, so its last words were hidden. Other faults: lines between table rows were missing, tables sat 6 points low, some text had the letter spacing of another paragraph in its style, opening letters before small capitals were a third too large, list bullets were black, and portraits had one ring instead of two. All of these are corrected.

After the corrections:

- No text is hidden, with or without `--preserve-pages`, and every page of the three books has the same letters as the Kernfinch PDF.
- Lines still break in other places, so a paragraph can be a line shorter or longer. The 52-page book has 826 lines in InDesign and 828 in Kernfinch.
- A 76-page test book with one long chapter also has no hidden text. In a 28-page test of plain prose, the text ran at most a third of a page ahead of the PDF.

The same day three small samples in [`examples/interchange`](../examples/interchange) were checked: *The Salt Road* in English with 27 footnotes, *Die Salzstraße* in German and *La Route du sel* in French. *The Salt Road* was also built with endnotes, and a page each was made in Spanish and Dutch.

- **Footnotes** are on the right page, and every page has the same letters as the PDF. They are ordinary text at the foot of the page, so they do not move when you edit the text above.
- **Endnotes** follow the text, so a few lines and one note moved to the next page. Nothing was hidden.
- **Languages:** words are divided by the rules of the book's language. Until 3.4.4, InDesign did not know the names the export used for German and Spanish, gave no warning, and divided those books as US English. Dutch had the old spelling rules. Export such a book again.
- **The letter ß in capitals:** a word such as *Straße* among the opening capitals of a chapter stopped the export until 3.4.4. It is now exported as live text and shown as STRASSE.

**Not tested:** other fonts, and languages other than these. InDesign can still break a line differently in your book, so check for overset text.

## Feature map status

`docs/feature-map.csv` now has `status` and `kernfinch` columns for its 608 InDesign topics:

| Status | Topics | Meaning |
|---|---|---|
| done | 75 | Works headlessly today |
| partial | 82 | Some of the topic; the note says which part |
| none | 318 | Not implemented |
| n/a | 133 | Desktop interface, installation or support topics with no headless equivalent |

The table is generated by `tools/feature_status.py`. Edit `STATUS` there and run it again when a feature lands.

## Agent evaluation

Two new briefs, each run three times on the default model and on Haiku:

| Brief | Default | Haiku |
|---|---|---|
| word-chapter: add a Word chapter as the book's second, unchanged existing chapters | 3/3 | 3/3 |
| word-story: replace a story with a Word file, headings mapped, bold in semibold | 3/3 | 3/3 |

On the default model, the word-chapter agent tried twice to read `book.json` through `layout_edition_files` and was refused. It recovered on its own.
