# Kernfinch 1.8 · Template Library

A template gives the pages their structure. A Brand Studio profile supplies the imprint’s colors, type and identity. Keep both choices together in a design file and try them on a fresh proof. Existing projects keep their previous behavior until you apply a template.

## Start with a book

From the project directory, run these two commands. Use a new folder for each library.

```sh
./kernfinch template-library --root examples/edition --out Library
./kernfinch live examples/edition --editor Library
```

Pick a layout and an imprint. **Page components** changes the opening, alignment, divider, running head, folio, title page, space, column count and gutter, and the look of headings, boxes, tables, stat blocks and page edges. Assign a different layout to a named section for a change of pace. Choose a page and click **Proof on book**. Check the changed page count, destinations, flags and art warnings. Close the enlarged preview to export the PDF or save the design. Changing any setting invalidates the previous proof. Rebuild the library if the manuscript changes.

Open Library/index.html directly for offline browsing. Its thumbnails use public samples and remain unchanged when you edit settings. Use the local server for live rendering. Save design downloads a JSON draft offline. After a successful live proof it includes the verified recipe checksum. Add your own Brand Studio JSON with **Load brand**, or repeat `--brand` when creating the library. Keep libraries that contain your manuscript metadata or logos private.

## What is in the library

| Collection | Layouts | Use |
| --- | ---: | --- |
| Fiction | 5 | Novels and literary chapters |
| Illustrated | 5 | Children’s books with art in the manuscript |
| Adventure | 8 | RPG adventures and sourcebooks |
| Profiles | 5 | Bestiary entries and character dossiers |
| Reference | 4 | Technical chapters and field manuals |
| Editorial | 4 | Features and magazine articles |
| Covers | 3 | Front cover, wrap and jacket |
| Handouts | 3 | Player handouts and supplements |
| Campaign | 3 | Kickstarter hero, square launch and portrait reward |

The first 31 layouts compose existing editions. Each entry specifies dimensions, required content, applicable brand properties and overflow handling. Interior templates preserve the source trim, margins, illustrations and story order. Two columns require at least 300 pt of usable width. They apply to sections with enough text. Short sections, special page families and sections with a `layout` of their own keep their full measure.

Inside a two-column section, pictures, stat blocks and wide tables go across the page, and the text above and below them stays in two columns. A box goes in a column when it takes up to 40% of the page depth, and a table does so when no word has to break and its rows stay short. A heading, a label or a line that introduces a block goes across with it, and so does a passage under about 440 letters between two such blocks. A box that would stand alone in a column, with nothing beside it, goes across as well. When notes are set at the foot of the page, the part under a heading that cites a note goes across, and the other parts keep their columns. Inspect `template.two_column_pages` and `template.wide_sections` in the edition report. A wide section is one with no part in two columns.

On the last page of a section, and above a block that goes across, the two columns end as close together as whole lines allow, with or without a baseline grid. On other pages a column can end early only to keep a heading with its first lines, or to keep a paragraph of three lines whole. No column starts or ends with a single line of a longer paragraph. When a paragraph of three lines misses a column by one line, the repair step first tries to make room for it by setting the lines of that page slightly closer.

## What sets the layouts apart

Each of the 31 interiors combines these parts in its own way. Change any of them under **Page components**, or with `--part`, as in `--part boxes=frame --part tables=bands`.

| Part | What it changes | Values |
| --- | --- | --- |
| `opener` | The top of a chapter | arch, banner, spine, crest, bar, folio, frame, steps, plain, rail, field, label |
| `scale` | The size of chapter titles | 0.8 to 2 times the size in the style |
| `headings` | Headings inside a chapter | caps, display, rule, bar, tab, center |
| `boxes` | Read-aloud text, asides and notes | tint, frame, side, band, double, corners, solid |
| `tables` | Lines and tints of tables | lines, head, open, grid, bands, ledger |
| `stats` | Stat blocks | open, card, plate, ledger, side |
| `page` | The edges of text pages | plain, edge, frame, head |

The colors and typefaces come from the imprint, as before. A table that has a style of its own keeps it. A page with a picture that reaches the edge has no edge decoration.

## Two versions of each layout

Every layout and single sheet has a second version, with the parts above and with the covers below.

- **A saved design keeps its version.** A design.json made with Kernfinch 3.5 or earlier gives the same pages as before.
- **A layout chosen by name gets the second version.** This includes each entry in supplements.json, which names its layout. Make a new proof before you print such a book again.
- **The first version is still there.** Write `hearth@1` for the first version of `hearth`, in a command, in supplements.json or through an agent.

## Reproduce a proof

```sh
./kernfinch templates "two column adventure" --collection adventure
./kernfinch template-plan expedition --brand emberkeep --part folio=wings \
  --section marks=field-manual > design.json
./kernfinch template-impact design.json examples/edition
./kernfinch template-build design.json examples/edition --out BookProof --idml
./kernfinch check-template BookProof
```

A saved design pins the component values, section overrides and optional brand profile. To make changes, generate a fresh plan. Use `--mode palette` to retain the project's typography. The impact command compares the same manuscript and brand with and without the template. Add `--baseline PATH/TO/report.json` for a second comparison with an archived edition. Check source and brand identity before attributing differences to a layout.

The build writes a new folder containing design.json, impact.json, a SHA-256 manifest, the edition and any requested handoff. Validation rejects lost sources or targets and failed layout checks. Inspect typography flags, low-resolution art and fixed references separately. The check command verifies listed files and reports whether the chosen template still matches the stock definition. A component override can legitimately change that match. Keep a trusted copy of the manifest.

## Single sheets

Select a cover, handout or campaign layout and edit **Sheet contents**. Save both the design and the sheet data to reproduce it. Try the included jacket example.

```sh
./kernfinch template-build jacket examples/templates --brand foxglove \
  --sheet examples/templates/jacket.json --out JacketProof --idml
```

### Covers without artwork

A sheet without an `art` path gets a drawing in the colors of the imprint. Two fields in the sheet JSON decide how it looks, and the editor has a list for each.

- **`drawing`** is the picture. With `auto`, the first word of the title that names a subject decides: The Lantern Keeper gets a lantern, and The Long Voyage gets a ship. A title without such a word gets one of three ornaments. The words are English, so choose a drawing by name for a title in another language. With `auto`, a cover, its wrap, its jacket and its campaign pictures share the drawing.
- **`arrangement`** is the place of the title and the picture on a front cover: framed, full, band, arch, medallion or label. With `auto`, the name of the imprint decides, so all books of an imprint look like a series.

The 32 drawings are lantern, ship, bridge, tide, snow, forest, mountain, city, tower, orbit, moon, compass, maze, door, flame, bird, key, crown, sword, eye, clock, house, tree, flower, skull, mask, bottle, bell and book, and the ornaments rosette, fan and tiles. They are flat shapes that stay editable in InDesign. A title is set as large as its place allows, and a long one gets smaller type before the build refuses it.

### Fields and measurements

The nine fixed layouts produce editable document.json, sheet.json, PDF and PNG. Supply a project-relative `art` path with `alt` text in the sheet JSON to include your own image. A layout prints only the fields it lists under `requires`. Text in `body`, `callout` or `flap_copy` that a layout has no place for stops the build, and the message names the layouts that print it. The paperback wrap and the jacket set the title on the spine, reading from top to bottom. A spine under 6.35 mm stays blank, and so does any spine that cannot hold the title at 7 points or more. The report then has a `blank_spine` warning. Digital presets use fixed pixel dimensions. Print sheets use millimeters. Get the trim, bleed, flap and measured spine from the printer. The example values are illustrative. Check folds, barcode placement, art and color against the printer’s specification before submission. Text that cannot fit within the allowed sizes stops the build.

## Publish companion pieces with a book

Use a publication set to keep a book, detachable player sheets and promotional material together. Each named entry in supplements.json contains a sheet template ID and its field values. The interior supplies the imprint and application mode. A separate proof for each sheet preserves the pagination of the book.

```sh
./kernfinch template-build expedition examples/edition --brand emberkeep \
  --section marks=field-manual --supplements examples/templates/supplements.json \
  --out Publication --idml
./kernfinch check-template Publication
```

Each sheet has its own editable files in the supplements folder. The outer manifest covers all of them. The build requires every part to pass before publishing the set to the requested directory. Give the MCP publishing tool the same object through `supplements`. Use the manuscript’s project directory as the base for all artwork.

## InDesign and agent control

Use `--idml` for a portable structural check. Use `--native` on a Mac with InDesign for actual Adobe composition, checking and PDF return. See the [InDesign guide](27-native.md). An Adobe check covers the measured document and its navigation. It cannot establish editorial approval, exact line wrapping or printer acceptance.

The MCP tools `layout_templates`, `layout_template_plan` and `layout_edition_template` expose discovery, planning, impact and publishing. Use the template and sheet schemas for structured inputs. Templates are data. This release supports combining and adjusting components. Freeform drawing and custom sheet geometry are outside the editor’s scope.

## Release checks

Forty example designs went through Adobe InDesign. One storybook example required native fitting before the final pass. Five matching imprint proofs and three additional complete books were compared with 1.7. The five imprint projects also ran under all five profiles in the compositor. Nine editions were rebuilt without a template to check the default path. Their 820 page renders matched 1.7 at 72 dpi. The distribution contains public fixtures and preview images only. Private manuscripts, brand profiles and proof comparisons stay in the local workspace.
