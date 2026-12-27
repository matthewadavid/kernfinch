# Kernfinch 3.4.5

23 December 2026. This release corrects the InDesign files of books in German, Spanish and Dutch. No command or agent tool was added or removed, and finished PDFs do not change.

## Before you update

1. **Export German, Spanish and Dutch books for InDesign again.** Files made with an earlier version have the wrong language. Work you have already done in InDesign is not carried into the new file. To keep it, leave the file as it is and set the language in its paragraph styles, under Advanced Character Formats.
2. **Restart every agent server** that uses your documents.
3. **Finish open editing sessions first.** Unsaved editor drafts from 3.4.4 are refused with a message that the project has changed. Make the page again.

Publishing libraries, sign-offs and proofs from 3.4.4 open as before. InDesign files in English, French, Italian and Portuguese do not need a new export.

## What is fixed

- **The language of the text in InDesign.** InDesign did not know the names that the export used for German and Spanish. It gave no warning and divided those books as US English, for example *Sal-zblöcke* in place of *Salz-blöcke*. Dutch books had the old spelling rules.
- **The letter ß in opening capitals.** When a word such as *Straße* was among the capitals that open a chapter, the export stopped with "Text on the pages is missing from the export". The word is now live text, shown as STRASSE.

## New samples

Three small books are in [`examples/interchange`](../examples/interchange): *The Salt Road* in English with 27 footnotes, *Die Salzstraße* in German and *La Route du sel* in French.

## Checks

- All 1,587 tests pass, seven of them new since 3.4.4, and the reference proof is unchanged.
- Twenty-one books and documents, 1,349 pages in all, were built with 3.4.4 and with this version. Every page is identical.
- The German sample, and a page each in Spanish and Dutch, were opened in InDesign 2027 with their fonts. The words are divided by the rules of each language, no text is hidden, and every page has the same letters as the Kernfinch PDF.
- *The Salt Road* and *La Route du sel* were checked the same way. The footnotes are on the right pages. With endnotes in place of footnotes, a few lines and one note move to the next page. The [interchange guide](20-interchange.md#books-tested-in-indesign) has the details.
- The test with an AI agent was not repeated. The agent tools are the same as in 3.4.4.

## Limits

- InDesign still breaks some lines in other places, so a paragraph can be a line shorter or longer. Check for hidden text after you open a file.
- Footnotes are ordinary text at the foot of the page in InDesign. They do not move when you edit the text above.
- Other fonts, and Italian and Portuguese books, were not checked page by page in InDesign. It does know the names of those two languages.
- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
