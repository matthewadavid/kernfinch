# Kernfinch 3.6.1

24 December 2026. This release corrects the design that Kernfinch copies from a PDF. No command or agent tool was added or removed, and the pages of books you already have do not change.

## Before you update

1. **Copy a design again if its pages came out white or its layout looked wrong.** A design you saved with an earlier version keeps the look it has.
2. **Suggest a brand again if you gave a PDF as the reference.** The new suggestion has the color of the paper. A brand you saved does not change.
3. **Restart every agent server** that uses your documents.
4. **Finish open editing sessions first.** Unsaved editor drafts and Template Library folders from 3.6 are refused with a message that the project or the manuscript has changed. Make the page or the library again.

Publishing libraries, sign-offs, proofs, brand kits and saved designs from 3.6 open as before.

## What is fixed

- **The color of the paper.** Every copy had white pages. The copy now has the page color of the PDF. A paper with a texture gives its middle color. A book with dark pages still gets white pages, and the evidence says so.
- **The layout.** A copy always had one of two layouts. Kernfinch now looks at the chapter openings, running heads, page numbers and page edges. If a stock layout has the same parts, the copy uses it, with its boxes, tables and stat blocks. If none has, the copy uses only the parts that the pages show.
- **Two columns read as one.** One line that hung into the gap between the columns was enough to hide them.
- **The inner margin.** A copied margin could lie exactly on the limit for the binding, and letters that hang into the margin were then reported as unsafe. Copies now keep 3 points more.
- **Pages cut from a spread.** Such a file can still hold the text of the page beside it. That text is now left out when the layout is measured.
- **Brands suggested from a PDF.** They now have its page color too.
- **PDFs saved as two-page spreads.** They are still refused, but the message now asks for single pages.

See [the guide](30-template-builder.md#study-an-existing-publication).

## Checks

- All 1,760 tests pass, 15 of them new since 3.6, and the reference proof is unchanged.
- We copied the design of 36 sample books: one in each of the 31 layouts, and one in the first version of Expedition for each of the five imprints. All 36 copies have the right page color and layout. With 3.6, 7 of the 36 had the right page color and 7 the right layout.
- Another 53 sample books, with mixed parts or very little text, also gave copies that build without an issue. Four very short ones were read as one column in place of two, and two short ones got a different running head.
- Three PDFs saved by InDesign gave the right page color and layout.
- We also tried 292 PDFs of 16 pages or more from finished and unfinished books, including proofs and previews. 266 gave a copy that builds without an issue, and the others were refused with a message. This shows that copies build, not that each one looks like its book. We looked at four of them beside the original.
- Five sample books and 36 saved designs, 2,016 pages in all, were built with 3.6 and with this version. Every page is identical. So is a book in a design that 3.6 copied from a PDF.
- The test with an AI agent was not repeated.

## Limits

- A book made with another program seldom has all the parts of a stock layout. Its copy is a starting point, not a twin.
- Boxes, tables and stat blocks are not recognized by themselves. Paper textures and tabs with words are not copied.
- A PDF with few chapter openings gives a less certain copy. In one book with only two among the pages that were read, the titles came out on the wrong side. `layout` in evidence.json says how many pages were used.
- PDFs whose pages are pictures have no text to measure and are refused. So are a few with text that Poppler cannot write out correctly, such as the System Reference Document 5.2.1.
- A copy from an IDML or INDD file still has white pages and a default layout. Export a PDF from InDesign to copy both.
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
