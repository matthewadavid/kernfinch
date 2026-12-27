# Kernfinch 3.4.2

22 December 2026. This release stops lines, headings and labels being left alone at a page or column end, reads two more forms of Markdown, and writes the same files on every system. The commands and agent tools are the same.

## Before you update

1. **Restart every agent server** that uses your documents.
2. **Finish open editing sessions first.** Live pages and unsaved editor drafts from 3.4.1 are refused with a message that the project or manuscript has changed. Make the page again.
3. **Expect some pages to change.** A book built again can have text in different places where a line, heading or label used to be left alone, around stat blocks and long diagrams, and where bold text sits inside italics. Look through the new proof before you replace an approved one. PDFs you already have stay as they are.
4. **Import a Markdown manuscript again** to get the changes listed under Markdown imports. A book already imported keeps its text and its settings.

## What is fixed

### Page and column ends

- **No line is left alone in two-column pages.** A paragraph of three lines could leave its last line at the top of the next column. It now moves whole, or that page's lines are set 1.5 to 4 percent closer to make room for it.
- **Headings stay with the text below them.** A heading or an ornament could be left at the foot of a column when another heading followed. In one-column pages the same happened above a table, a diagram or a second heading.
- **Bold labels stay with the text they introduce.** A label such as **Rewards:** could be the last line of a page or column. The same holds for a line that ends with a colon, a line in italics under a heading, and labels in a quotation.
- **Stat blocks no longer leave half a page empty.** One that did not fit moved to the next page whole. If that would leave more than a third of the page empty, it now starts there and goes on overleaf, below its name and the word Continued.
- **Long diagrams start on the open page.** One longer than a page used to wait for a new page. It is now cut at an empty row or at the end of a part.

### Text and tables

- **Bold inside italics shows.** The bundled fonts have no bold italic, so a bold name in an italic line or a quotation looked like the words around it. It is now set in bold.
- **Lists inside a stat block have bullets,** and a section label such as Reactions no longer stands alone below the first column.
- **List numbers line up** when an item starts with a quotation mark.
- **Long words in table cells break where you expect.** A word too wide for its cell was cut at any letter. It is now cut after its own slash or hyphen, or at a syllable with a hyphen.
- **Tables in newly imported books fit their text.** A narrow column of numbers could take a third of the page, some rows had an empty line, and headers changed between two styles. To get this in an older book, set `table_mode` to `flow` (see [tables](09-direction.md)).

### Markdown imports

- **`___` is a scene break**, as `---` and `***` already were. It used to print as three underscores. Three to nine underscores count. A longer row still prints as a line to write on, and the import record now lists it.
- **Symbols print as written.** Arrows, tick boxes and signs such as ≠ and ≤ used to become `->`, `[ ]` and `!=`. They now stay wherever the text fonts have them, in Word imports too. Headings still use the substitutes.
- **Diagrams keep their lines and columns.** Box lines used to become `+`, `-` and `|`, and boxes to tick pushed the text beside them out of line.
- **Lists and tables inside a quotation** are set as lists and tables. They used to print as typed.
- **Fourth-level headings differ from third-level ones.** Both looked the same. One under a third-level heading is now a bold label.
- **The book's title is not repeated.** A title at the top of the file used to get an empty page and a line in the contents. A scene break with no scene after it is left out as well.
- **Stat blocks written out in Markdown are set as stat blocks**, as they already were from Word. See [how a block is recognised](20-interchange.md#stat-blocks).
- **A spell list stays in its stat block.** Plain paragraphs between the traits and the first action section used to end the block, in Word imports too, so the actions printed outside it.

### Systems and agents

- **Text files are the same on every system.** Kernfinch now always reads and writes UTF-8 with plain line ends. It used the system's own setting in some places, so on Windows a dash or a curly quote could stop an import or a build. File paths in reports use forward slashes everywhere.
- **The agent server gives its own version.** Clients used to be told the version of the MCP library.

## Checks

- All 1,347 tests pass, and the reference proof is unchanged. The tests also pass with the text setting that Windows uses.
- Twelve books were built with 3.4.1 and 3.4.2, five of them in two columns as well. Ten kept their page count, and the pages that look different have bold inside italics or a line that used to be left alone. The other two are long adventures in which 70 headings and labels stood alone at a page foot. None does now, and one of the two is two pages longer.
- Two long adventure manuscripts were imported again and all 808 pages were read. No words were lost. The faults found are fixed above.

## Limits

- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows computer.
- InDesign files are checked by structure. Open one in InDesign before relying on its line breaks.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
