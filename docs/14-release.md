# Kernfinch 1.0 · Design and production

This release connects visual editing to the native book compositor. A book contains manuscript files, assets, fonts and editable design settings. The proof, image studies, comparisons and print reports are derived files. Save a revision to keep design work separate from the underlying manuscript.

## First proof

Use a fresh destination for each build. Run these commands at the project root with Python and uv installed.

```sh
./kernfinch edition examples/edition --out output/first
./kernfinch spreads examples/edition --pages 2 --out output/pairs
./kernfinch designer examples/edition --edition output/first --spreads output/pairs --out output/designer
./kernfinch live examples/edition --editor output/designer
```

The browser opens on a private loopback address. Use **Save draft** to download JSON. **Open** restores a draft from the same base revision. Undo, redo and reset work across tabs. **Recompose** runs the native engine for the current page. **Export PDF** builds a new complete reading proof. The original project stays intact. Stop the server with Control-C.

Opening the generated index.html directly gives offline access to the existing pages, controls and draft files. Base thumbnails, word locations and prepared style and spread studies refer to the edition used to build the workspace. A live preview lasts until another change or navigation. Rebuild the workspace from the updated project after committing changes to system.json.

```sh
./kernfinch review examples/edition --design draft.json
./kernfinch edition examples/edition --design draft.json --out output/revised
```

Read the review report before adopting a revision. Check page count, moved material, linked destinations and warnings. A locked pair that changes stops composition. The standalone page editor retains detailed table and subject tools.

## Connect additional views

Generate optional studies for the same project. Replace page numbers with physical pages in your book. The word comparison takes the earlier PDF first. Poppler provides text extraction.

```sh
./kernfinch style-studio book --pages 3,8,14 --out output/styles
./kernfinch spreads book --pages 4,12 --out output/turns
./kernfinch words earlier.pdf proof/interior.pdf --source book --report proof/report.json --visual --out output/words
./kernfinch designer book --edition proof --page 3 --studio output/styles --spreads output/turns --words output/words --out output/work
./kernfinch live book --editor output/work
```

- **Style** edits a book’s semantic palette, body and display faces, figures, captions, type scale, leading and margins. Save a reusable sheet independently. Font choices come from project fonts and the bundled families. A publisher hierarchy keeps chapter exceptions. When an approved hierarchy changes, review and renew its approval.
- **Art** shows source resolution and the placement. Click the thumbnail to set focus. Enter a normalized subject rectangle to protect an important region. The paper point affects all uses of that asset. Keep each channel at 200 or higher. Directed placements expose additional crop and edge settings.
- **Spreads** compares precomposed pairs, applies a paragraph break and can lock the resulting fingerprint. Several studies can be combined. Recompose to check interactions.
- **Proof** filters moved, shifted, replaced, inserted and removed words. A shift is more than two points on either axis. Check the old and new pages before treating a word boundary as a copy edit.
- **Panels** edits reading order, frame coordinates, balloon shape, placement, width and tail targets for existing illustrated sequences. Use the base proof to click the speaker. Review the live result after changes.

## Learn a house style

```sh
./kernfinch learn first.pdf second.pdf --name "Coast Library" --parent winter --root book --out output/learned
./kernfinch edition book --design output/learned/series.json --out output/series-proof
./kernfinch edition book --style output/learned/style.json --out output/full-study
```

Use two to twenty text PDFs. Avoid counting different exports of the same volume as independent evidence. Identical hashes are rejected. Each document has one vote. A field needs a majority. Continuous measurements use a median and a tolerance. Trim and extracted line metrics must agree for geometry settings. Font matching relies on extracted names and the available project fonts. Scans, unreliable text order and unusual display typography need human review.

Read evidence.json for votes, retained defaults and contrast. The conservative series.json supplies a publisher and the agreed colors. If you have an existing hierarchy, merge the series fields into it to keep local overrides. The full style.json also includes inferred type and geometry. Applying a full sheet can repaginate a book.

## Measure and improve art

```sh
./kernfinch improve book --out output/edges
./kernfinch improve book --reference original.pdf --out output/paper
./kernfinch improve book --align --reference original.pdf --out output/placement
./kernfinch review book --design output/paper/revision.json
```

Without a reference, the engine samples bright interior image borders against paper. With a reference, it compares corresponding native pages at the same geometry. It tests untreated artwork and two light paper points on up to 64 eligible assets. It skips locked pages and rejects a candidate if any affected page deteriorates beyond tolerance. The resulting revision must preserve destinations, page count, source placement and table geometry.

The alignment study tests unambiguous horizontal matches for single-use half-page illustrations and a binding treatment for handout pages. It records trials and exports a separate revision. Review the rendered result and generate the next study from the accepted base. Measurements guide decisions. PDF pages are never inserted as replacement book content. These searches cover defined layout parameters and cannot judge artistic merit or reconstruct an arbitrary publication.

## Typesetting

Use `"version": "1.0"` in system.json to opt into the new paragraph search. Existing versioned projects keep earlier paths. When ordinary composition, tracking and spacing adjustments leave a warning, the engine can try alternate hyphen positions and optical sizes in 0.4% steps up to 2%. It accepts a size change only if the line count holds, spacing flags clear, size stays at or above eight points and the leading constraint holds. See optical_fits in report.json.

```json
{
  "hyphen_language": "en_GB",
  "hyphen_exceptions": {"Discovery": "Dis-cov-ery", "Kestrel": "Kestrel"},
  "break_compounds": true,
  "paragraph_fit": {"chapter:42": 1.01}
}
```

Supply an installed Pyphen dictionary and real source IDs. An unbroken exception suppresses discretionary hyphens. Explicit breaks in compounds keep the original hyphen. Paragraph leading may vary by three percent. The new optical search requires rhythm, expansion and optical settings. Language-specific hyphenation does not establish complete support for complex scripts.

## Proofing

Every build adds two proofing lists to `report.json`.

**`spelling`** lists words that are not in the dictionary or the book's own word list, with how often each occurs and the pages it is on. `words` holds lower-case words, the likely typos, each with a `suggestion` where the dictionary has one. `names` holds capitalised words, which are often names. Acronyms are skipped: words in capitals only, and capitals with a plural "s", such as "NPCs". So are web and email addresses. Contractions such as "might’ve" and parts of hyphenated words such as "pre-existing" pass when the word they belong to does. The check reads paragraphs, lists, quotations, headings, boxed text, table cells, tab lines, notes and picture captions. It does not read stat blocks or running heads. For English, `mixed` lists words the book spells both ways, such as "colour" and "color", with a count for each, whichever language is set.

```json
{
  "hyphen_language": "en_GB",
  "spelling_language": "auto",
  "spelling_words": ["Elspeth", "Gotobed", "wildfowler"]
}
```

- `spelling_language` is `auto` by default, which follows `hyphen_language`. Set a language code to choose one, or `off` to skip the check. Dictionaries cover English, Arabic, Basque, Dutch, French, German, Italian, Latvian, Persian, Portuguese, Russian and Spanish. A code with no dictionary stops the build with an error. With `auto`, a language that has no dictionary skips the check, and the report's `language` is `null`.
- The English dictionary uses American spelling. With `en_GB`, British forms of the words it knows are accepted too, such as colour, organised, centre, travelled, catalogue and grey.
- `spelling_words` lists words to accept, matched regardless of capitals. Add names and specialist words here. A word followed by `'s` is checked without it.
- French and Italian elisions such as *l’heure* are checked by the word after the apostrophe. When a dictionary lacks many of a book's ordinary words, as the Spanish one does, the list has a `note` saying so: read it as a list of rare words, not of mistakes.

**`hyphenation`** lists every word broken at the end of a line, with its page, as it was broken (`remem-bered`). A compound word broken at its own hyphen appears with that hyphen. Read the list and fix a bad break with `hyphen_exceptions` (see [Typesetting](#typesetting)): `"remembered": "re-mem-bered"` allows only those breaks, and `"Kestrel": "Kestrel"` never breaks the word. To keep two words on one line, use an automatic style with `nobreak` ([direction guide](09-direction.md#style-text-automatically)).

Neither list changes the layout or stops the build.

## Graphic fiction

Use a unique artwork key for each editable panel and one dialogue fragment per voice. A spaced middle dot separates fragments. Set lettering and voices as in the [panel guide](13-identity.md). Reference the source ID reported for the panel block. Each panel occurs once in reading order. If frames are present, specify every panel using left, top, width and height as fractions of the available page area. Frames must fit and cannot overlap. Without frames the compositor searches for suitable rows.

```json
{
  "panel_plans": {
    "chapter:17": {
      "order": ["harbour", "boat"],
      "frames": {"harbour":[0,0,1,0.55], "boat":[0,0.57,1,0.43]}
    }
  },
  "balloons": {
    "boat/1": {"shape":"cloud", "width":0.4, "position":[0.04,0.04], "tail":[0.52,0.67]}
  }
}
```

Number dialogue fragments from one. Choose auto, rounded, box, cloud or burst. Balloon and tail coordinates use the contained artwork. A custom tail tip lies above or below the balloon. Set hide_tail to true to suppress the pointer and omit its tip. Unplaceable automatic lettering can fall back to captions. Explicit lettering that cannot fit stops the build. Dialogue remains searchable. The editor works with existing art and manuscript text. Draw new artwork or revise the dialogue in the source.

Use `./kernfinch mcp --edition-root book` to give an agent access to one local project. The new `layout_edition_panels` tool reports trim-relative art, cells, balloons and tails for one page. Use the same design patch with `layout_edition_preview`, `layout_edition_inspect` and `layout_edition_review` to verify a revision before export.

## Print profiles and independent checks

The optional external checker needs Node 22 or later, Poppler, qpdf and Ghostscript. Install the pinned [pdfnative CLI](https://github.com/Nizoka/pdfnative-cli) separately. The example profile uses test dimensions and a specific Coated FOGRA39 fingerprint. Replace the dimensions, page count, allowed formats, target resolution and ICC digest with the actual job specifications. The printer supplies the production color condition.

```sh
npm ci --ignore-scripts --prefix tools/validator
./kernfinch schema printer
./kernfinch press book --icc stock.icc --out output/press
./kernfinch press-check output/press/interior.pdf --profile printer.json --validator tools/validator/node_modules/.bin/pdfnative
```

The checker reads the PDF without altering it. It verifies the internal checks, independent PDF/X-4 structural result, page count, trim and minimum bleed, output intent, syntax, raster processing and effective placement resolution. Each component has a separate profile. In 1.0 the hardcover’s reflected outer turn-in keeps the painting at its original scale.

A missing checker, invalid file or failed requirement blocks the gate. Low resolution, checker warnings or a format preference mismatch require review. Only checks_passed returns success. These results do not confer certification or printer acceptance. Obtain the approved PDF standard and ICC profile, verify binding and stock, and inspect a physical proof. For Bookvault see [file formats](https://help.bookvault.app/what-format-do-my-files-need-to-be-in) and [resolution guidance](https://help.bookvault.app/what-dpi-should-my-images-be).
