# Kernfinch 3.4.3

23 December 2026. This release fixes the faults found in an audit of the whole code: text that went missing, pictures printed sideways or in the wrong colours, and checks that missed a problem. No command or agent tool was added or removed.

## Before you update

1. **Restart every agent server** that uses your documents.
2. **Finish open editing sessions first.** Live pages and unsaved editor drafts from 3.4.2 are refused with a message that the project or manuscript has changed. Make the page again.
3. **Check your scripts and agent instructions.** An agent tool now refuses an argument it does not know. Some commands refuse an option that would do nothing. Before, both were ignored without a word.
4. **A chapter can be refused where it used to print wrongly.** The message names the line. The causes are a misspelled attribute in braces, such as `{kiker="Night"}`, and a footnote on a chapter or section heading. Cite the note in the text below the heading.
5. **Expect some pages to look different.** Page numbers take the heading colour of the design, photographs stand upright, pictures with a colour profile change colour, and asterisks that used to vanish are printed. Look through the new proof before you replace an approved one. PDFs you already have stay as they are.
6. **Import a Word or Markdown manuscript again** to get the changes listed under Imports. A book already imported keeps its text.

## What is fixed

### Text

- **Asterisks print.** `2d6 * 10` used to print as `2d6 10`, and a mark such as `Bless *` was lost. An asterisk without a partner is now printed. Write `\*` to be sure of one. The exception is one left over at a quotation mark in a paragraph with other italics, which is taken as a slip and left out.
- **Words in braces stay.** `The Key {of Night}` lost its last two words at the end of a heading or caption.
- **Text on special pages is kept or refused.** Text on quick reference, illustration list and logo pages could be left out without a message.
- **Line breaks stay** in verse on front pages, such as a dedication or an epigraph.
- **Numbers too wide for a table cell** are cut without an added hyphen, and a column of prices no longer stops a build on a narrow page.
- **Taglines and lines ending in a colon** are not left at the foot of a page when facing pages are evened out.

### Pictures and colours

- **Photographs stand upright.** One that a phone or camera had saved on its side printed sideways.
- **Pictures keep their colours.** A picture with its own RGB or grey colour profile printed as if it had none.
- **Page numbers and running heads take the heading colour** in every look. Two of the standard looks ignored it.
- **A closing picture no longer covers the page number.**

### Printing and approval

- **A case or jacket waits for its pages.** A cover job could be approved while the inside pages for the same printer were held back.
- **The word check sees changed numbers,** such as 1.5 and 15 or +5 and -5. It now looks at boxes, notes and tables too, and lists what it could not check.
- **Colour at the page edge runs into the bleed.** A colour band stopped at the cut line, where a white sliver could show.
- **Jacket art ends at the fold.** It ran 3 mm onto the flap.
- **A picture across two pages no longer blocks final approval.**

### Imports

- **Stat blocks end where they should.** Plain text after a creature's last action was set as part of the creature.
- **One asterisk in a Word paragraph** no longer removes all its bold and italics.
- **More is reported.** The import record lists underlining, capitals set as formatting and hidden text, which were lost without a word.
- **Invisible characters**, such as soft hyphens, are left out. They used to stop an import or split a word.
- **Footnotes on a heading** move to the paragraph below it.
- **Damaged files and files in another encoding** are named, with what to do.

### Agents and fixed pages

- **A misspelled argument is refused** with the valid names. The agent used to believe that it had worked.
- **One file in another encoding** no longer blocks every edit to a book, and an undo that did not finish is no longer reported as done.
- **Two builds at the same moment** get folders of their own.
- **A document's language can be changed** with an edit.
- **Hyphenation keeps an opening quotation mark or bracket,** and decimal tables fit their numbers.

## Checks

- All 1,537 tests pass, 190 of them new since 3.4.2, and the reference proof is unchanged. They also pass with the text setting that Windows uses, and on a disk that tells capitals apart, as Linux does.
- Seventeen books and samples were built with 3.4.2 and with the fixes. Every one kept its page count and has no layout problem.
- Two long adventure manuscripts were imported again. Both kept their page count, 226 and 572, with no layout problem.
- An AI agent did all 31 test tasks on this version, and every result is right. Two were marked wrong at first, because the checkers refused a valid way to do the task. The checkers were corrected and the same work was marked again.

## Limits

- These books have not been printed, and no printer has checked the files. Order one bound copy and have the printer check the PDF before selling a book.
- Kernfinch has not been run on a real Windows or Linux computer.
- InDesign files are checked by structure. Open one in InDesign before relying on its line breaks.
- A caption inside a frame counts as an overlap, even where the text runs around it. Give the text linked frames that leave the caption free.
- Dice such as `2d6 + 3` can break across two lines.
- The bundled fonts have no bold italic. Bold inside italics is set in upright bold.
- A diagram that fits on one page is never cut, so a tall one can leave space on the page before it.
