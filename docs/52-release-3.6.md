# Kernfinch 3.6

23 December 2026. This release gives covers without artwork their own drawings and each page layout its own look. Saved designs do not change. Read the first section before you update a book that is close to print.

## Before you update

1. **Export books in an imprint for InDesign again.** In files from 3.5 and earlier, the page color can cover the page numbers. In one sample InDesign hid 18 of 25. Work you have already done in InDesign is not carried into the new file.
2. **Make a new proof of a book that names its layout.** A layout chosen by name gets its new look at the next build. This includes a name in a command, in publishing.json or in supplements.json. The number of pages can change, so check the cover again if it does.
3. **To keep the old look,** use the saved design.json, or add `@1` to the name, as in `hearth@1`.
4. **Look at covers, handouts and campaign pictures again** if you make them by name. All nine of these sheets have a new look too, with or without artwork.
5. **Restart every agent server** that uses your documents.
6. **Finish open editing sessions first.** Unsaved editor drafts and Template Library folders from 3.5 are refused with a message that the project or the manuscript has changed. Make the page or the library again.

Books without a layout or with a saved design keep their pages. Publishing libraries, sign-offs, proofs and brand kits from 3.5 open as before. A design saved with 3.6 does not open in 3.5.

## What is new

- **A drawing for the title.** Covers without artwork all had the same sun. There are now 32 drawings, and the first word of the title that names a subject picks one: The Lantern Keeper gets a lantern. Other titles get one of three ornaments. You can also choose a drawing by name. See [the guide](29-template-library.md#covers-without-artwork).
- **Six arrangements of a cover.** Framed, full, band, arch, medallion and label. Each imprint has its own, so its books look like a series, and any cover can use another.
- **The same drawings in the publishing workspace.** The Motif list has "drawing", which reads the title, and every drawing by name. Books you have already set keep their motif.
- **Layouts that look different.** Each of the 31 has its own mix of chapter opening, title size, headings, boxes, tables, stat blocks and page edges. Change any of these in the editor or with `--part`. See [the guide](29-template-library.md#what-sets-the-layouts-apart).
- **Parts in a brief.** "Framed boxes, banded tables and card stat blocks" now sets those parts.

## What is fixed

- **Page numbers in InDesign files of an imprint.** The page color now lies on the parent pages, under the numbers. In InDesign the same sample now shows all 25.
- **Table styles in an imprint.** A book in which a table uses the project's own table style could not be built with an imprint. The error was "invalid field(s) in Grid".
- **Frames that stayed behind in the cover editor.** Saving fixed the place of every frame, so a new title or arrangement did not move the rest. Now only the frames you moved keep their place.

## Checks

- All 1,745 tests pass, 76 of them new since 3.5, and the reference proof is unchanged.
- Twenty-one books and documents, 1,349 pages in all, were built with 3.5 and with this version. None of them names a layout, and every page is identical.
- Thirty-six saved designs, 1,934 pages in all, and the first versions of the nine cover, handout and campaign sheets in all five imprints also give the same pages as in 3.5.
- We made 1,120 covers and other sheets, with every arrangement, every drawing and seven sets of colors, though not in every combination. All their words can be read, and no drawing lies behind them.
- InDesign 2027 opened two sample books in an imprint, 52 and 8 pages, without a finding and saved them as PDF. Every page number is visible, and each page has the same text as in Kernfinch's own PDF.
- InDesign files of two sample books without an imprint are identical to those from 3.5. The 62 agent tools have the same names, descriptions and inputs. The test with an AI agent was not repeated.

## Limits

- Of the new InDesign files, only those two sample books were opened in InDesign. Lines can break in other places there than in Kernfinch's PDF, so read the pages before you send them to a printer.
- A title picks its drawing by English words. Compounds such as Clockmaker are not recognized. For these, and for titles in other languages, choose a drawing by name.
- The hardcover case keeps its design of letters and has no drawing.
- The drawings are flat shapes. They do not replace an illustrated cover.
- The bundled profiles name typefaces that do not come with Kernfinch. See [the guide](28-brand-studio.md#use-the-imprints-own-typefaces).
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
