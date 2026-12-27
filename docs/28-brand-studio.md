# Kernfinch 1.7 · Brand Studio

Compare imprint designs on a manuscript, inspect the effects on the whole edition, then keep the profile with the proof that informed the decision. Projects made in earlier releases continue to use their own design unless a new design is requested.

## Try it locally

Run the following from the Kernfinch directory. Choose a new output name for each build.

```sh
./kernfinch brand-studio examples/edition --pages 1,3 --out Studio
./kernfinch live examples/edition --editor Studio
```

Select one of the starting profiles and turn on **Compare original**. Use the left pane to create from a brief and the right pane to edit the colors, typography, marks, usage notes or locks. Recompose to see a revised page and its effect on the whole book. Download the profile, design patch, guide or interior PDF before switching profiles. A new version forks the selected draft. Loading a profile replaces current edits.

You can open the generated index.html directly to review stored pages, save draft changes as JSON or download the original guide. Use the live command for new proofs. The server binds to loopback, checks the page origin and project revision and exits on Control-C. Proof folders can contain manuscript pages, marks, file names and brand data. Keep them private.

## Make an identity

```sh
./kernfinch brands
./kernfinch brand-suggest "An illustrated literary winter folktale" --name Northwind
./kernfinch brand-studio examples/edition --brief "A science fiction field manual" --name Meridian --out Concepts
./kernfinch brand-studio examples/edition --brand foxglove --brand ravenwood --out Pair
./kernfinch schema brand
```

- The [25 styles](styles/README.md) are the starting points, and each one is editable. Supply the actual marks separately. Any complete brand.json can take the place of a preset.
- The local advisor ranks three options by the words of the brief. A telling word such as "ghost" counts more than a common one such as "story", the words that say what the thing is count more than its subject, and "not scary" does not count as scary. `avoid` says what each style is not for, `make` has a page size and the commands, `piece` names a print piece such as a menu, and `clear` is false when nothing points to one style. For the same advice as plain text, use `kernfinch style-list "a ghost story set in winter"`. The advisor also gives all three the colors and typefaces that the brief names. The results explain their matches. See [Colors and typefaces in a brief](#colors-and-typefaces-in-a-brief). Add `--logo mark.png` to sample a primary pigment or `--reference previous.pdf` to measure type and color frequencies with Poppler. The advisor uses rules and the existing style library. A connected agent can refine the returned JSON and request real proofs. No network model, new illustration or logo generation is built in.
- The primary PNG is used where the manuscript includes a title page. Full mode removes the previous automatic title mark if the new profile has none. The reverse PNG travels with the kit. Supply a still PNG up to 25 megapixels and about 950 KiB per variant. The minimum width is checked against the title slot. Review spacing visually. Explicit illustrations and manuscript text remain under editorial control.
- Ink, headings, accent, rule and paper affect the book. Paper is the panel tint. Ground is the page color through bleed. Transparent areas and soft edges of pictures take the ground, or the panel behind the picture, on screen and in both press formats. The paper of a scanned picture that has a `paper_white` value becomes the ground too. On a dark ground the picture keeps white paper, so that its lines still show. Frame is a reference color for supporting artwork. The RGB palette can include printer-specific CMYK values with `--icc`. The guide uses its own consistent specimen typography. For the typefaces of an imprint, see [Use the imprint's own typefaces](#use-the-imprints-own-typefaces).
- The style hierarchy accepts series, book, chapter, table and sheet exceptions. Locked style fields cannot change in child layers. Follow [the identity guide](13-identity.md) for override keys. Trim, columns and editorial content remain project settings. Grid, imagery, decoration and clear-space notes guide the designer. The renderer applies the structured style values.
- Front covers of an imprint share one arrangement of title and picture, chosen by its name, so that they look like a series. Set `arrangement` on a sheet for another one. See [Covers without artwork](29-template-library.md#covers-without-artwork).
- Palette mode keeps the original metrics and title mark and substitutes colors. Full mode applies the entire identity and can change pagination. Check small text, chapter exceptions and every page reference after a font change.

## Colors and typefaces in a brief

```sh
./kernfinch brand-suggest "Gothic horror, headings #7A1020 on cream paper, text in Georgia, titles in Cinzel" --root PROJECT
```

Put a color or a typeface beside the part it is for.

| Part | Words the advisor knows |
| --- | --- |
| Text | text, ink, body |
| Headings | headings, headlines, titles, headers |
| Accents | accents, labels, highlights |
| Rules | rules, lines, borders, dividers |
| Panels | panels, boxes, sidebars, tints |
| Pages | pages, paper, background |
| Frame | frame |

- A color can be a code such as `#7A1020`, `#712` or `rgb(122, 16, 32)`, or a common name such as navy, oxblood or cream. A name gets a muted shade that prints well. Use a code for an exact color. Pantone and CMYK numbers are not converted.
- In a list with no parts, such as "navy and gold", dark colors go to the headings, those between to the rules and light ones to the pages.
- Text has to stay easy to read. A color that is too pale for headings or accents goes to the rules. A page color that is too dark for dark type is left out. The reasons beside each direction say so.
- A typeface can be any family. If its name is also a place or a person, such as Georgia, write "text in Georgia".
- `notes` lists what was not used and why, and each typeface that the project does not have yet. Brand Studio shows the same notes under the three directions.
- The advisor reads plain English phrases. It does not follow long descriptions such as "the blue of a winter sea". Check the result, and edit it in the studio.

## Keep a style of your own

Save a profile (`brand.json`) as `~/.kernfinch/styles/NAME.json` and use `NAME` wherever a style is asked for, as in `kernfinch make story.docx --style NAME`. It stays on your computer: it is not part of Kernfinch or of a project. To keep the folder elsewhere, set `KERNFINCH_STYLES` to it. A file with the name of a built-in style takes its place.

Beside the fields of a profile the file may have `group`, `suits` and `words` for the list and the advisor, and `template`, `parts`, `trim_mm`, `type` and `arrangement` for `make`: the page layout, its changes, the page size, the text sizes and the arrangement of the cover.

## Use the imprint's own typefaces

A profile names two typefaces: `preferred_body` for text and `preferred_display` for headings. The pages, covers and handouts use them when they come with Kernfinch, as those of the 25 styles do, or when the project's `fonts` folder has their files. Until then they keep the bundled typefaces, and the reports say which one is missing.

```sh
./kernfinch brand-fonts emberkeep --root PROJECT
./kernfinch brand-fonts emberkeep --root PROJECT --copy
```

The first command shows whether each typeface comes with Kernfinch, is in the project or is on this computer. With `--copy` it copies the files from this computer into the project's `fonts` folder, and takes single faces out of font collections. It never replaces a file. It does not copy a font whose maker forbids embedding, or one from Adobe Fonts, whose terms do not allow it. Check that your license covers the book.

- Body text needs a regular, an italic and a bold file. Without all three it stays in the bundled typeface. Where there is no bold italic, that text is italic.
- Headings need one file. A name can include the weight, as "Baskerville Semibold" does.
- The family can have a longer name, as EB Garamond has for "Garamond". Cinzel Decorative is not used for "Cinzel", and a condensed cut is not used for the plain one.
- A chapter, series or sheet with a `display_font` or `body_font` of its own keeps it. Choose `body_font` `spectral` to keep Spectral for text.
- Palette mode leaves the typefaces of the book alone.
- Other typefaces change line breaks and can change the number of pages. If the `fonts` folder of a project already has the typefaces of its imprint, its next build uses them. Look at a new proof.
- A build stops with a `glyph` error if a font lacks a letter of the book. It names the font and the letter.
- An InDesign package names these fonts and does not include them. Install them on the computer that opens it.

`report.json` lists the typefaces under `brand.fonts`: what the imprint asks for, what the pages use and a note where the two differ. `edition`, `check-brand`, `brand-kit`, `brand-studio` and the agent tools show the same notes. They never stop a build.

## Check and release a kit

```sh
./kernfinch brand-impact once examples/edition examples/illustrated
./kernfinch brand-kit once --root examples/edition --out North
./kernfinch check-brand North
./kernfinch check-brand North/brand.json --report North/edition/report.json
./kernfinch edition examples/edition --design North/design.json --out Interior
./kernfinch export-idml examples/edition --design North/design.json --package --native --out Handoff
./kernfinch check-idml Handoff --prepare Open.idml --native-pdf Returned.pdf
```

The kit includes a reusable profile, a renderer patch, a vector guide, font inventory, swatches, any supplied marks and a file manifest. The guide sets your wording in the bundled fonts. If they lack a letter of the imprint, style name, art direction or details, the kit stops with a `glyph` error that names the field and the letter. Supplying the project adds a PDF, reports and impact.json. Add `--baseline previous/report.json` to compare the same manuscript with a saved edition. The impact report lists changed page compositions, page totals, anchor moves, line warnings, resolution and drift. A composition change can be as small as a different rule color. Review the actual PDFs. The brand audit checks the report and cannot detect arbitrary edits made to a standalone PDF.

After reviewing a full proof, pass its impact.json `review` value to `brand-kit` with `--approve`, the same source and a new destination. Changes to the proof or brand invalidate the review. Production issues, low-resolution art and flagged lines block approval. Approving an identity records a reproducible fingerprint. It is a local review record, not a digital signature or approval of future manuscripts. Use New version to revise an approved profile. Keep unapproved experiments separate from production kits.

## AI control and Adobe verification

Use `layout_brands` to list or propose profiles. With an edition root, `layout_edition_brand` measures a preset or brand object in full or palette mode. Give it a new name to save a kit under builds. Pass the contents of design.json to the preview, inspect, build and IDML tools. For a new brand use a design object with a brand object and mode. For Adobe checks, request portable and native on the IDML tool.

Native fitting requires a working local InDesign installation on macOS. Use a portable package for any new mark. The [native guide](27-native.md) describes the bounded fitting pass. In 1.7 the temporary proof also makes bundled faces available beside the document. The Adobe PDF export requests all pages as single pages with bookmarks and hyperlinks, disables web optimization and automatic opening, and restores these preferences afterward. The remaining Adobe PDF settings still apply. Kernfinch verifies the actual page count, bookmark titles and destinations, and hyperlink source and target page pairs in the returned PDF. Inspect any mismatch reported by pdf_navigation. Review line endings, art and table appearance even on a clean return. These checks do not certify a printer standard.
