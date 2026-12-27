# Style Studio and book proofing · 0.8

A style describes a family of books. The manuscript supplies the words, pictures and section roles. The edition supplies the trim, binding allowances, available fonts and production settings. Switching a style composes the book again so page breaks, links and the contents can change together.

The library, sample and customization workflow draws on [Lemo-Opuscar’s style collection](https://github.com/lemomo-ai/lemo-opuscar#the-styles). All six Kernfinch styles use native publishing controls and require no model or remote service.

## Try it on a manuscript

Run these from the project root with uv available. Use new output directories each time.

```sh
./kernfinch style-studio examples/edition --pages 1,3,4 --out output/library
./kernfinch live examples/edition --editor output/library
```

1. Pick a style to see pages rendered by the book compositor. The page selector refers to the base edition. The caption below the sample shows the new page number and the spacing warnings for the whole book. Samples follow the first destination on a page, then the first block that starts there, then physical order.
2. Select **Create from selection** and name the style. Edit its description, colors, typography, tab colors and page details. The small specimen uses browser fonts for immediate color and spacing feedback. The sheet keeps its last native proof until you recompose.
3. Choose **Proof page** for a fresh native rendering at the physical page number entered. **Export book** produces a reading PDF using the same style. Both operations run locally. Edited settings leave the source files unchanged.
4. Use **Save style** to download portable JSON. **Import style** opens it in a different book. **Keep in my library** stores up to 32 names where browser storage is available. A new live session uses a different local origin. Save a file before closing the session.
5. Stop the server with Control-C. The gallery also works offline for preset browsing and file editing. The live server supplies fresh proofs and exports.

## Choose a starting point

| Library key | Style | Type pairing and layout |
| --- | --- | --- |
| winter | Winter Folio | Project family with gold section labels, red accents and traditional folios |
| soundings | Soundings | Project text, IBM Plex Mono headings, alternating rows and outside folios |
| copper | Copperplate | Project text, DM Serif Display Italic headings and oldstyle figures |
| night | Night Edition | Spectral text, DM Serif Display headings and red marks for graphic fiction |
| grove | Orchard | Project text, DM Serif Display headings, green rules and wider margins |
| press | Newsprint | A single family, black headings and narrower text margins |

```sh
./kernfinch styles
./kernfinch styles winter > my-style.json
./kernfinch styles my-style.json
./kernfinch schema style
./kernfinch edition examples/edition --style my-style.json --out output/first
./kernfinch edition examples/edition --style winter --out output/second
./kernfinch check-style output/second/report.json --against output/first/report.json
```

For a permanent project default, set the top-level `style` in `system.json` to a library key or the complete style object. Only the local CLI accepts a file path through `--style`. A temporary style replaces the project default and is applied once to the underlying dimensions. Explicit design overrides, given with `--design` or by an agent, win and appear in `style_check.overrides` if they differ from the style. Settings in `system.json` beside a style do not: the style replaces the ones it covers, such as `title` or `gilt`, and the report lists them under `style_check.replaced`. Keep crop decisions, row breaks, print specifications and custom art outside the portable file. A saved style can be used with `press --style` on an interior. Bindings require their own project and a new spine calculation whenever pagination changes.

### What travels

- **Palette**. The text, heading, accent, rule and panel-paper roles use six-digit RGB colors. Paper tints panels and bands. Page numbers and running heads take the heading color. Section tabs can cycle through up to twelve additional colors. Text against the panel and white must reach 3 to 1 contrast. Values below 4.5 prompt review. These are screen checks. Inspect actual proofs for paper and ink behavior.
- **Type**. Body text uses the project files, falling back to bundled Spectral, or explicitly selects Spectral. Auto pair selects the body family for Heritage, Plex Mono for Nordic and DM Serif Display Italic for Ember. Override with a named display option. The engine records the actual face names, file hashes and OpenType information. This is a curated pairing rule. It does not identify an unknown font from a picture or redistribute linked fonts. Check OpenType availability when changing families.
- **Layout**. The native edition applies title size, body scale, relative leading, a side-margin adjustment in points, caption and figure choices, initials, table banding and outer folios. Layouts also control ornaments and title alignment. Individual specialized pages can have their own type sizes. A clear report covers the selected settings and does not guarantee all hand-drawn elements share a style.
- **Series checks**. Run `check-style` alone to detect conflicting overrides. With a second report it also compares the complete style hash, font binaries, body and literary type sizes, leading and title size. Names and descriptions are included in the hash. A mismatch exits with code 2. Compare matching product lines and inspect trim and binding settings separately.

### Other document types

```sh
./kernfinch flow examples/manuscript.txt --title Soundings --style copper > article.json
./kernfinch book examples/chapters.json --style night --out output/chapters
./kernfinch restyle examples/starter.json --style soundings > revised.json
./kernfinch inspect revised.json
```

Plain text and chapter projects accept the palette, bundled face pairing, body scale, leading and relative margins before pagination. Plain text also scales the title. Chapter books retain their own heading sizes and page architecture. Fixed frames retain their geometry. The restyle command applies shared color names and semantic text styles, measures the result and rejects overset or invalid layouts. Use `--roles roles.json` for custom style names, for example `{"banner":"display","copy":"body","fineprint":"keep"}`. Other roles are `heading` and `accent`. Shared color changes can affect artwork and styles that use those named colors. Return to the original source for each trial to avoid compounding size changes. Recompile chapter books from the specification for correct navigation.

### Agent workflow

Call `layout_edition_styles` to list styles, then pass a key or a full object back to validate it. Send `{"style":"soundings"}` as the design for `layout_edition_inspect`, `layout_edition_preview` or `layout_edition_critique`. Check page count, approved destinations, flag counts and the resolved faces before accepting. For guarded edits include the base revision of the unchanged project. The `layout_book` and `layout_flow` tools accept a style argument. Use `layout_restyle` on fixed document revisions.

## Facing pages and artwork

The 0.8 edition tries up to twelve alternate paragraph breaks on facing text pages. Pages set in two columns are left out, as their columns already fill each page. It rewards keeping an introductory paragraph with a quote or note, avoiding divided paragraphs and balancing the two depths. A trial must preserve page count, destination pages, table rows, image pages and source placement elsewhere. New detached notes or isolated lines, a heading left at the foot of a page, and increases in flagged spacing reject a trial. Inspect `report.spreads` for accepted and rejected changes and remaining separated notes. Use `keep_breaks` with manuscript block IDs to exclude individual candidates or set `facing` to false. The optimizer measures composition independently of reference PDFs.

A directed illustration can carry a normalized subject rectangle. The composer also estimates visual salience. With `proof_art` enabled it scores fractional subject area outside the crop, under a fading edge and near the binding. The binding zone uses `fold_mm` on each side. An automatic pan can reduce these risks without reducing coverage. Manual crops stay fixed. Risk regions can overlap. Inspect `direction[].subject.risk` and the visual review before signoff. Salience is a visual heuristic, especially on busy scenes. Flat images in fixed positions and comic panels use separate placement rules.

A blank `::: scene` directive with a closing `:::` marks a break in prose. Graphic sequences use one to six panels per page.

```text
::: panels {title="Night crossing"}
harbour | The last ferry.
rain | No lights on the pier.
:::
```

Put the named source images in the project art folder. The compositor searches one- and two-panel rows, preserves order and aspect ratio and sets dialogue below each image as selectable text. Long groups can require splitting across pages. The format does not position speech balloons.

## Word review

```sh
./kernfinch words output/first/interior.pdf output/second/interior.pdf \
  --source examples/edition --report output/second/report.json --out output/words
```

Open the new folder’s `index.html` to filter by physical page, word or change. Select a token for coordinates in PDF points from the upper left. The CSV contains every token, including same-page matches. The HTML displays exceptions. Both can include private manuscript content.

The command requires Poppler's pdftotext. It reads positioned tokens in PDF stream order, filters some running heads and folios, joins likely line-end hyphens and normalizes case, compatibility characters and punctuation. Three-word contexts anchor the comparison. The algorithm reconciles local gaps, recovers unique reordered runs and reports isolated replacements with matching neighbors. A moved word changes pages. A same-page match may still shift position. Tracked titles, sidebars, footers, repeated wording, ligatures and column order can distort the counts. The first fragment supplies a joined word’s box. Treat unmatched or changed entries as review candidates.

With both optional source arguments supplied, the report hash must match the candidate and its recorded manuscript inputs. A second check looks for the letters and numbers of each body paragraph, list item, quotation and panel caption on its assigned pages. The source ledger identifies unique matches, repeated or overlapping candidates and unresolved passages. A separate check uses the measured row and column boundaries to match text in each populated grid cell, including repeated table headings. Each cell lists its PDF word IDs. It excludes specialized treatments such as portrait cards, ruled artwork and clock diagrams. The source checker does not cover every heading or running title. It cannot certify punctuation, spelling, complete editorial equivalence or print readiness.

Versioned 0.3 through 0.7 projects retain their previous defaults. To adopt the new composition behavior, copy a project and set the design version to 0.8. Preserve a proof of the original and check the reflow before replacing production files.
