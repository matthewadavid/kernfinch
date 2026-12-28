# What changed in each release

The newest release is first. Each guide says what to look at before you update.

## Not released yet

- **Better advice on styles.** `kernfinch style-list "a ghost story set in winter"` names three styles, why, what each is not for, and the page size. It knows many more words, reads "not scary" correctly, and says when nothing points to one style. `brand-suggest` and Brand Studio use the same advice, so they can rank the styles in another order than before.
- **Print pieces:** magazines, newsletters, flyers, posters, handouts, brochures, menus and postcards. `kernfinch start newsletter` gives you a text to fill in, and `kernfinch make` builds it. See the [samples](print/README.md).
- **Covers with a picture** keep more of it: the shade under the title is lighter, and a picture with a light head and a dark foot gets words in both colors.
- **Samples** have new pictures, and a page that shows [one text in many sizes and styles](formats/README.md).
- **Fixed:** a dollar sign in bold type stopped a book in *Greenhouse* and in other designs that use the typefaces Alegreya or Outfit.
- **Fixed:** after the one-line install on a new computer, a new terminal did not find the command `kernfinch`.
- **Fixed:** in a book folder, the empty line between two paragraphs of a quotation (`>`) printed as a ">" of its own, in the text and in boxes.

## New in 3.7

Boxes take a title, lists and tables, and there is a new sidebar. A heading can start a new page, and small stat blocks can stand side by side. An import reads the boxes of other tools and sets curly quotation marks in English text. A few books need a new proof: read [before you update](54-release-3.7.md#before-you-update).

## New in 3.6.1

A design copied from a PDF now has the page color of that PDF, and the layout with the same parts when Kernfinch has one. Before, every copy had white pages and one of two layouts. Books and designs you already have do not change. Read [before you update](53-release-3.6.1.md#before-you-update).

## New in 3.6

Covers without artwork get a drawing that fits the title, and each imprint has its own arrangement. The 31 page layouts now differ in their headings, boxes, tables, stat blocks and page edges. Saved designs keep the look they had. A book that names its layout gets the new look and needs a new proof. The page color in InDesign files no longer covers the page numbers, so export books in an imprint again. Read [before you update](52-release-3.6.md#before-you-update).

## New in 3.5

Imprints are set in their own typefaces when a project has the files, and the reports name the ones that are missing. The brand advisor uses the colors and typefaces that a brief names. Two-column layouts keep their columns around tables, boxes and pictures, and scanned art no longer has a white box on tinted pages. Books with those layouts, art or typefaces need a new proof. Read [before you update](51-release-3.5.md#before-you-update).

## New in 3.4.5

InDesign files of German, Spanish and Dutch books are divided by the rules of their own language. A word with ß among a chapter's opening capitals no longer stops the export. If you exported such a book before, export it again. Finished PDFs do not change. Read [before you update](50-release-3.4.5.md#before-you-update).

## New in 3.4.4

InDesign files match their Kernfinch pages. No text is hidden in the books tested, tables have their lines and spacing, and lists, opening letters and portraits look as they do in the PDF. A caption that the text wraps clear of is accepted. Finished PDFs do not change. Read [before you update](49-release-3.4.4.md#before-you-update).

## New in 3.4.3

Fixes for the faults found in an audit of the whole code. Asterisks and words in braces are no longer lost, photographs stand upright, and pictures keep their colours. A cover waits for its inside pages, the word check sees changed numbers, and agents are told when an argument is misspelled. Read [before you update](48-release-3.4.3.md#before-you-update).

## New in 3.4.2

No line, heading or bold label is left alone at the end of a page or column, and stat blocks no longer leave half a page empty. Markdown imports keep symbols, diagrams, tick boxes and written-out stat blocks. Tables fit their text better, and text files are the same on every system. Read [before you update](47-release-3.4.2.md#before-you-update).

## New in 3.4.1

Fixes for the faults found in a full audit and test of 3.4: captions, spine titles, two-column pages, Word and Markdown imports, final approval and clearer messages. Read [before you update](46-release-3.4.1.md#before-you-update) if you have open editing sessions, agent scripts or hardcover printer profiles.

## New in 3.4

Keep instructions with their text, review illustration choices by section and check figure descriptions. Use `kernfinch table-kit` to impose two-sided cards and tile scale maps with an offline text companion. [Try a deck](45-table-kits.md).

## New in 3.3

Use `revise-proof` to apply selected descriptions, local replacement images and table kit maps in a separate edition. Compare placement and print resolution on the new proof. Page finishing can recover stranded list introductions and break long compounds. PDF links can name subheadings and numeric destinations.

## New in 3.2

Kernfinch coordinates table and paragraph breaks, distinguishes intentional writing space from missing artwork and keeps a record of accepted and rejected changes. Run `kernfinch proof-review Proof --out Review.html` on a digital build to check illustration placements, resolution, alternative text, reading sequence and link wording.

## New in 3.1

New imports can rebalance short pages, repair page turns and fit long web addresses. Artwork matching now recognises catalog labels and subheadings. Native digital interiors carry reading structure. Use `accessibility` or the MCP tool `layout_edition_accessibility` to review a proof. See [Finishing and digital proofs](42-digital-proofs.md) for controls and limitations.

## New in 3.0

Compare whole-book treatments against an imprint brief with `composition-study`. Place local artwork with `ingest --illustrations`. Recompose independent sections in a live editing session. Use `accessibility` and `readiness` to review tagged reading copies, supplier evidence and final publisher decisions.

## New in 2.9

Review citations in a private browser window and bind selected ranges to a fresh copy. Balance facing text while keeping action sequences together. Preserve bibliography links through editable InDesign handoff, check tagged PDF returns and compare reading order within columns. Reuse printer stock profiles with fresh evidence for each edition. [Commands and limits](40-production-controls.md).

## New in 2.8

Redistribute short continuations using whole paragraphs. Reuse measurements during pagination and record search time. Check citations against original folios, turn standalone web sources into reading links and compare saved paperback, case and jacket wraps with supplier PDFs. Wide tables support twelve columns.

## New in 2.7

Compare competing page turns, bind references to manuscript destinations, inspect spacing on rendered pages and fit illustrated covers, cases and dust jackets to supplier sheets. Commercial proofing stays local until you authorize the next step.

## New in 2.6

Preserve table and stat-block line breaks in editable page proofs, fit chapters across page turns and review artwork against a specific revision. Import a supplier cover sheet, check the stock estimate and prepare a local inspection form for a matching paperback. See the [production guide](37-production.md).

## New in 2.5

Keep editable InDesign stories on their proof pages, review targeted typography and page-turn repairs, check incomplete manuscripts and prepare a local paperback inspection with the supplier’s measurements. See the [page proof guide](36-page-proof.md).

## New in 2.4

Import a complete Word manuscript or ordered Markdown files with `ingest`. Inspect illustration sizes with `art-check`, review page turns and prepare printer-specific bound proof packets with `qualify`. The [full manuscript guide](35-full-books.md) covers source checks, proposed changes and physical inspection.

## New in 2.3

Lock manuscripts and design instructions before comparing releases. Inspect changed pages and failed attempts, protect subheadings during reflow and preview three-edge crops using existing artwork. Record visual and measured printer checks separately from physical book inspections.

## New in 2.2

Test new manuscripts with paragraph-level reflow, optical alignment and optional crop alternatives. Word callouts retain their paragraphs. InDesign checks include measured table fitting. Paperback profiles recover available bleed from source artwork, and a separate inspection sheet connects a measured physical copy to its exact print files. See the [2.2 proofing guide](33-proofing.md).

## New in 2.1

Use the [book production tools](32-production.md) to test reversible typography repairs, resize flowing text frames and direct illustrated or typographic covers. Build local paperback proofs for BookVault, KDP and IngramSpark. Existing recipes keep their original layout until edited.

## New in 2.0

Open a [publishing workspace](31-publishing.md) to compare imprint directions, edit facing pages, track illustration placements and build a reader PDF, paperback, hard case and collector jacket from one interior. Review the visual changes and restore earlier designs from the same library. Try `./kernfinch publishing examples/publishing.json --out MyLibrary --live`.

## New in 1.9

Design parent pages and grids, move sheet frames, draft from a brief and study PDF or InDesign references. Publish coordinated families and record a review of the exact proof. See the [Template Builder guide](30-template-builder.md).

## New in 1.8

Browse 40 layouts across nine collections. Combine chapter styles, apply a Brand Studio identity and check a fresh PDF or InDesign proof. Open the [Template Library guide](29-template-library.md) to get started.

## New in 1.7

Compare five imprint directions in Brand Studio, create versioned identity kits and check their effect across books. InDesign return proofs now include a navigation check on the actual Adobe PDF. Try the [Brand Studio guide](28-brand-studio.md).

## New in 1.6.1

Add `--native` to an edition IDML export on macOS for measured story fitting and a second check in Adobe InDesign. See the [native proofing guide](27-native.md).

## New in 1.6

Keep substantial final words at body size and review them separately. Export internal links, bookmarks, shaped text frames and threaded tables to InDesign. Portable packages carry corrected artwork and an InDesign check script. Separate pages can carry mirrored spine bleed. A supplied printer profile enables CMYK conversion.

See the [1.6 guide](26-release-1.6.md) for book settings and checks.

## New in 1.5

Apply reviewed page references during Word import, fit difficult paragraphs with visible limits and send an editable InDesign project with its artwork and bundled fonts. Check the package after a move and create a local copy with verified image links.

```sh
./kernfinch export-idml examples/illustrated --package --out Handoff
./kernfinch check-idml Handoff --prepare Open.idml
```

See the [1.5 guide](25-release-1.5.md) for the citation plan, typography controls and handoff workflow.

## New in 1.4.1

Word imports preserve table columns and leave ambiguous quantities for review. New chapter paths are create-only by default. Interrupted edits recover the manuscript, imported artwork and history together. The release also fixes undo, hidden map headings, inline PDF covers and the launchers in a clean checkout.

Read the [release notes](24-release-1.4.1.md) and the [Word import guide](20-interchange.md) before automating an import.

## New in 1.4

Contents entries and page references are links. One command joins a book and its cover into a [PDF to read on screen](07-native.md#make-a-pdf-to-read-on-screen). A Word import turns typed page numbers into [references that follow their target](20-interchange.md#translated-manuscripts).

```sh
./kernfinch reading-pdf my-book --cover cover/cover.json --out "My Book.pdf"
```

See the [release notes](23-release-1.4.md) for what is and is not tested.

## New in 1.3

Set a translated edition in French, German, Spanish or Portuguese, and export a whole book to InDesign with live, threaded text.

```sh
./kernfinch export-idml my-book --out my-book.idml
```

See the [release notes](22-release-1.3.md) for what is and is not tested.

## New in 1.2

Turn a Word manuscript into a finished book with one command. Novels, verse, stat blocks, pictures, notes, title pages and contents come across, and the import lists anything it left out.

```sh
./kernfinch import-docx my-book/incoming/novel.docx --edition-root my-book --name ch --literary
./kernfinch edition my-book --out output/my-book
```

See the [release notes](21-release-1.2.md) and the [Word guide](20-interchange.md).

## New in 1.1

Review a paragraph ending, inspect the balance of a spread or typeset a letter with its own font, indent and baseline settings. Designer includes the supplied Kernfinch artwork and works offline. Learn an editable design system from several PDFs. Use a printer profile to select a PDF/X format and check one component before release.

The former iLayout launcher and versioned style files still work. Python clients should import `kernfinch`. Read the [migration notes and examples](15-kernfinch.md).
