# Kernfinch 3.7

24 December 2026. This release comes from laying out a full game book from its manuscript, and corrects what went wrong on the way. Boxes can hold more, stat blocks can stand side by side, boxes from other tools can be imported, and a heading can start a new page. No command or agent tool was added or removed.

## Before you update

1. **Make a new proof of a book if one of these is true.** The pages of other books stay as they are.
   - It has a contents page, a title font of its own and a layout from the library. The word *Contents* is now set in the title font.
   - A box in it has lines that start with `- `, a number, `#` or `|`. They were printed as typed. They are now a list, a small heading or a table.
   - A box in it has a `title`. It was left out, and is now printed.
   - A stat block that runs on overleaf starts its text with a label such as *Actions*. The label now stays with what it introduces, which can move the block.
2. **Take `page` off a heading if you gave it another value than `new`.** It had no effect before, and now it stops the build with a message.
3. **Import a manuscript again only if you want the changes below.** A book that you imported earlier keeps its text, with its quotation marks as they are.
4. **Restart every agent server** that uses your documents.
5. **Finish open editing sessions first.** Unsaved editor drafts and Template Library folders from 3.6.1 are refused with a message that the project or the manuscript has changed. Make the page or the library again.

Publishing libraries, sign-offs, proofs, brand kits and saved designs from 3.6.1 open as before.

## What is new

- **Boxes with a title, lists and tables.** Text to read aloud, notes to the game master and the new `sidebar` take a `title`, and hold lists, small headings and tables. A sidebar never looks like the text to read aloud. `tone="alert"` puts it in a heavy frame. See [the guide](07-native.md#boxes).
- **Headings that start a new page.** Write `### The keeper {page="new"}`. Use it to give each character a page to hand out. See [the guide](07-native.md#start-a-heading-on-a-new-page).
- **Stat blocks in a column.** With `page="column"`, small stat blocks stand side by side in a two-column layout. A larger one crosses the page.
- **Boxes from other tools.** An import now reads boxes such as `::: note Title` and `:::tip[Title]`. A name that Kernfinch does not know becomes a sidebar, and the import lists it. Before, the import stopped there.
- **Stat blocks written out in a box.** The import reads them with the 2024 ability table, whatever their headings are called.
- **Curly quotation marks.** The import turns straight marks in English text into curly ones. Marks for feet and inches stay, and so does text in code and addresses.
- **A saved design for the copy to read on screen.** `reading-pdf` now takes `--design`, as the agent tool did. Without it, that copy could look different from the printed book.

## What is fixed

- The heading of the contents page did not use the title font.
- A label such as *Actions* could stand alone at the foot of a column in a stat block.
- HTML tags such as `<div>` on a line of their own were printed. The import now leaves them out.
- A message about a block with a wrong name now says what to write.

See [importing a manuscript](35-full-books.md).

## Checks

- All 1,850 tests pass, 90 of them new since 3.6.1, and the reference proof is unchanged.
- Five sample books and 36 saved designs, 2,016 pages in all, were built with 3.6.1 and with this version. The five books are identical. In each of the 36 designs one page differs, and only in the word *Contents*.
- A game book of 162 pages in two columns, with a cover and files for a printer, was made from its manuscript without a layout issue. Its text was compared with the manuscript, and no words were lost. Its handouts are pictures, so their words were not compared.
- A publishing library, a proof and a brand kit from 3.6.1 were opened with this version. An editor draft and a Template Library folder were refused, as described above.
- The test with an AI agent was not repeated, and no export was opened in InDesign for this release.

## Limits

- A box is not divided between pages, so a long one can leave space on the page before it. A box on a handout cannot hold a table.
- In a narrow box, a line in the middle of a paragraph can end short.
- The command that extends pictures to the bleed, `bleed-fit`, does not work with a design that names its parts itself.
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
