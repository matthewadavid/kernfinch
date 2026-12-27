# Kernfinch 3.5

23 December 2026. This release improves the template and branding tools. Some books get new pages, so read the first section before you update a book that is close to print.

## Before you update

1. **Make a new proof of these books.** Their pages change, and the number of pages can change with them:
   - books in a layout with two columns;
   - books with scanned art that has a `paper_white` value, on a page color other than white;
   - books in an imprint, if the project's `fonts` folder already has the typefaces that the imprint asks for.
2. **Check the cover again** if the number of pages changed. The spine depends on it.
3. **Export those books for InDesign again.** Work you have already done in InDesign is not carried into the new file.
4. **Restart every agent server** that uses your documents.
5. **Finish open editing sessions first.** Unsaved editor drafts from 3.4.5 are refused with a message that the project has changed. Make the page again.

Other books keep their pages. Publishing libraries, sign-offs, proofs and brand kits from 3.4.5 open as before.

## What is new

- **Imprints in their own typefaces.** A profile has always named the typefaces it prefers, but every book was set in the bundled ones. Pages, headings, covers and handouts now use the imprint's own files when the project's `fonts` folder has them.
- **Missing typefaces are named.** A build without them goes on in the bundled typefaces. The build summary, the brand reports, Brand Studio and the agent tools say which one is missing, and which style of it.
- **A command to bring them in.** `brand-fonts IMPRINT --root PROJECT` shows what a project has. With `--copy` it copies the files from this computer. It never replaces a file, and it refuses fonts that may not be copied, such as those from Adobe Fonts. See [the guide](28-brand-studio.md#use-the-imprints-own-typefaces).
- **A heading font without the rest.** A project can name a heading font alone, with the key `display` under `fonts` in system.json.
- **An advisor that reads colors and typefaces.** "Headings #7A1020 on cream paper, text in Georgia" now shapes all three directions of `brand-suggest` and Brand Studio. The advisor keeps type easy to read, and it lists what it did not use and why. See [the guide](28-brand-studio.md#colors-and-typefaces-in-a-brief).

## What is fixed

- **Two columns that fell back to one.** One table, box, picture or footnote used to keep a whole section in one column. Wide blocks now go across the page, and the text above and below them stays in two columns. Short boxes and narrow tables go in a column. See [the guide](29-template-library.md).
- **White boxes behind scanned art.** The paper of a scanned picture with a `paper_white` value takes the color of the page. On a dark page the picture keeps white paper, so that its lines still show.
- **A missing letter.** When a font lacks a letter of the book, the error names the font and the letter.

## Checks

- All 1,669 tests pass, 82 of them new since 3.4.5, and the reference proof is unchanged.
- Twenty-one books and documents, 1,349 pages in all, were built with 3.4.5 and with this version. None of them uses two columns, scanned art on a tinted page or an imprint’s own typefaces, and every page is identical. So are the nine cover and handout layouts in all five imprints.
- Two sample books in two columns were opened in InDesign 2027. No text is hidden, and every page has the same letters as the Kernfinch PDF.
- Lantern Tide, the 52-page sample, was set in Charter with headings in Baskerville. Its InDesign file names both typefaces.
- The test with an AI agent was not repeated. One agent tool, `layout_brands`, has a longer description and returns notes.

## Limits

- The bundled profiles name typefaces that do not come with Kernfinch. Without their files these imprints look as they did in 3.4.5.
- Body text needs a regular, an italic and a bold file of its typeface.
- The advisor reads plain English phrases. It does not convert Pantone or CMYK numbers.
- An InDesign file with an imprint's own typefaces was not opened in InDesign. The package does not include these fonts, so install them on the computer that opens it.
- In one two-column sample, InDesign moved a list item to the other column and left a small gap. Check line breaks and look for hidden text after you open a file.
- The 31 interior layouts still look much alike, and covers without art share one drawing.
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
