# Kernfinch 3.4.4

23 December 2026. This release makes InDesign files match their Kernfinch pages. Books and page documents were opened in InDesign itself, and the faults that showed are corrected. It also accepts a caption that the text wraps clear of. No command or agent tool was added or removed, and finished PDFs do not change.

## Before you update

1. **Restart every agent server** that uses your documents.
2. **Finish open editing sessions first.** Unsaved editor drafts from 3.4.3 are refused with a message that the project has changed. Make the page again.
3. **Export your InDesign files again.** A file made with an earlier version keeps its faults. Work you have already done in InDesign is not carried into the new file.

Publishing libraries, sign-offs and proofs from 3.4.3 open as before.

## What is fixed

### Books in InDesign

- **No text is hidden.** In the 52-page sample the last words of four boxes did not fit, so InDesign did not show them. A paragraph may now tighten in InDesign as much as it did in Kernfinch.
- **Tables have their lines.** The lines between rows were missing, and tables sat 6 points too low.
- **Letter spacing is right.** Some table headers were spaced so widely that a table ran onto the text below it, and two lines on the title page had lost their spacing.
- **Opening letters are the right size** where small capitals follow. They were a third too large.
- **Lists match the page.** Bullets have their colour, the second level has a dash, and numbers line up on their right.
- **Portraits have both rings.** One was missing.
- **Titles, contents and ruled handouts** are at the right height on the page.

### Page documents in InDesign

- **Tables look like the Kernfinch page.** InDesign drew a black line around every cell, moved the text and made rows the wrong height. One table lost its last two rows.
- **Captions and tables beside a wrapped picture** stay in place. InDesign hid such a caption and moved such a table.

### Page documents

- **A caption inside a text frame is accepted** when the text wraps clear of it. It used to be reported as an overlap every time. The [typesetting guide](19-typesetting.md#text-wrap) says what is allowed.

## Checks

- All 1,580 tests pass, 43 of them new since 3.4.3, and the reference proof is unchanged.
- Eighteen books and documents, 1,325 pages in all, were built with 3.4.3 and with this version. Every page is identical.
- Three sample books and two longer test books were opened in InDesign 2027 with their fonts. None has hidden text. In the sample books, every page has the same letters as the Kernfinch PDF. The [interchange guide](20-interchange.md#books-tested-in-indesign) has the details.
- The test with an AI agent was not repeated. The agent tools are the same as in 3.4.3.

## Limits

- InDesign still breaks some lines in other places, so a paragraph can be a line shorter or longer. Check for hidden text after you open a file.
- Other fonts, languages other than English and books with footnotes were not tested in InDesign.
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
