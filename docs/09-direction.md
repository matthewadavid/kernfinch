# Art direction and visual editing in Kernfinch 0.5

The manuscript supplies the copy and the order of illustrations. A design file controls how the compositor fits them on the page. The editor and an AI agent can exchange a small JSON file containing proposed changes. The input manuscript, fonts and images stay intact.

## Try the editor

From the project folder, build the four-page Estuary sample. Use fresh output folders.

```sh
./kernfinch edition examples/edition --out output/reading
./kernfinch direct examples/edition --page 4
./kernfinch editor examples/edition --edition output/reading --out output/editor --page 4
./kernfinch live examples/edition --editor output/editor
```

The last command opens the editor on a private loopback address. Drag a divider in the harbour table. Use **Proof page** for a native render, then **Build PDF** to download the recomposed RGB interior. Save your design file before closing the session. Stop the local server with Control-C.

You can also open `output/editor/index.html` directly. This offline view supports single and facing pages, zoom, crop adjustments, caption controls, table settings, undo, redo and design import and export. Select the changed-pages filter to review pending edits. The base proof remains available for comparison. Draft overlays approximate type and line breaks. A tinted overflow cell calls for review. The native proof includes the real fonts, image transforms and any pagination changes.

The editor accepts its own picture and table edits for the same base revision. If the project changes, regenerate the proof and editor. Keep advanced settings in the project or apply them separately via the CLI. A visual session has no automatic save. The proof and editor folders contain book content and should stay private.

## Exchange edits with an agent

Use the supplied table example or replace `examples/columns.json` with your saved design file. Check the page count, placements, warnings and page references before exporting.

```sh
./kernfinch direct examples/edition --page 4 --design examples/columns.json
./kernfinch edition examples/edition --design examples/columns.json --out output/revised
./kernfinch diagnose examples/edition --design examples/columns.json
./kernfinch mcp --edition-root examples/edition
```

Call `layout_edition_direct` to get picture decisions, table keys and the current revision. Use `layout_edition_preview`, `layout_edition_inspect` and `layout_edition_diagnose` with the same design object. Include `base_revision` from the initial call to prevent stale edits. Overrides cannot substitute fonts. To make approved settings permanent, merge the relevant fields into a copy of `system.json`, omitting the revision guard, and rebuild. The [composition guide](08-composition.md) covers the press workflow. The interior press command also accepts `--design`.

## Choose an illustration role

Place the linked artwork in the project's art folder. A manuscript block for an asset named `harbour.png` might read as follows.

```markdown
::: art {slot="harbour" layout="auto"}
**First light.** Fishing boats tied up along the quay.
:::
```

Auto placement scores an inline half-page illustration, a dedicated plate and a facing spread. A lower score means a better fit. The score accounts for proportions, lost image area and a penalty below 230 effective ppi. A spread needs at least 2,100 source pixels across and cannot have a right-only placement hint. These thresholds select layouts. They do not certify print resolution.

Adaptive fitting uses spare depth after pagination to enlarge spots and portraits. It estimates detail from local contrast, respects a supplied focus and treats the two sides of a spread as one image. The opener can extend reflected pixels into the binding bleed. Check faces and important details near the gutter manually. For captions on spreads, openers and frontispieces, the compositor tests light and dark type at the corners, estimating contrast from local luminance. In automatic mode it can use a pale panel if neither treatment reaches 4.5 at a candidate corner. Inspect the actual type over textured areas.

A design override can change a single placement without editing the manuscript.

```json
{
  "pictures": {
    "harbour": {
      "placement": "spread",
      "focus": [0.32, 0.44],
      "zoom": 1.08,
      "caption": "reverse",
      "corner": "ne"
    }
  }
}
```

Crop coordinates run from zero to one, left to right and top to bottom. Zoom runs from 1 to 2. Set placement to `source`, `auto`, `half`, `plate` or `spread`. Openers, portraits and frontispieces keep their structural roles. Caption options are `auto`, `ink`, `reverse` and `panel`. Corner options are `auto`, `nw`, `ne`, `sw` and `se`. A forced treatment can lose contrast. Maps, decorations and specialized handouts keep their own composition rules.

## Fit a table

Use the key returned by `direct`. The chapter and source line identify the table. Recheck keys after editing the manuscript. The following patch works with the sample.

```json
{
  "grids": {
    "02_marks:5": {
      "widths": [1, 2, 2],
      "align": ["left", "left", "left"],
      "padding": 3,
      "header": "plain",
      "balance": true,
      "banded": false
    }
  }
}
```

Omit widths for automatic fitting. The solver trades column space to reduce line breaks, hyphens and very short last lines. Widths are relative weights. Manual columns need at least 26 points each. Padding specifies vertical space in points per side. Alignment supports left, center, right and decimal. Markdown alignment markers take precedence over numeric detection unless a design override is present. Headers can be plain or caps. The compositor keeps rows together and repeats headers across pages.

In `preserve` mode the solver strongly penalizes additional row height. It can retain a plain heading to protect the original fit. A balanced table can reflow and prefers similar widths unless explicitly sized. Manual widths or changed padding can also move rows. Use `table_mode` set to `flow` to relax the row-height penalty throughout the book. It also fits narrow columns, such as one of numbers, to their text and gives the rest of the width to the longer ones. Books made with `ingest` start with `flow`, as they have no earlier fit to protect. Review page references after changing any of these settings.

## Style tables

A table style is a reusable look for tables, and a cell style is a look for a group of cells. Define both in `system.json`:

```json
{
  "cell_styles": {
    "label": {"weight": "bold"},
    "total": {"weight": "bold", "fill": "pale"},
    "inverse": {"fill": "ink", "color": "#ffffff", "weight": "bold"}
  },
  "table_styles": {
    "ledger": {
      "header": "plain",
      "header_cells": "inverse",
      "first_column": "label",
      "last_row": "total",
      "rule": "accent",
      "banded": true,
      "band": "#eef3f2"
    },
    "quiet": {"based_on": "ledger", "banded": false, "rule": "none"}
  }
}
```

Give a table its style at the end of its caption line: `Table: Lamp oil bought, by quarter {style="ledger"}`. Set `table_style` in `system.json` to style every table that names no style.

**Table styles** set `header` (`caps` or `plain`), `padding`, `banded`, `balance`, the band colour `band`, the rule colour `rule`, `rule_weight` for body rows and `header_rule_weight` for the header, and `column_rule_weight` for rules between columns, which run the full height of every row (none by default). Set a weight to 0 to drop a rule. They also name the cell styles for `header_cells`, `body_cells`, `first_column` and `last_row`, and for each column in order in `columns` (use `null` to skip one).

**Cell styles** set `fill`, text `color`, `weight` (`regular` or `bold`), `italic` and `align` (`left`, `right`, `center` or `decimal`). Body cells take `body_cells`, then their column's style, then `first_column`, then `last_row`. A later style wins only for the fields it sets. A column style's alignment applies to the whole column. Alignment from `header_cells`, `first_column` or `last_row` applies to those cells only, and cannot be `decimal`.

Colours are hex values or a design colour name: `ink`, `gilt`, `rule`, `pale` or `accent`. Use `none` for no colour.

A style can be `based_on` another and set only what differs. A name that does not exist, or styles based on each other in a loop, stop the build with an error. A grid set for one table (see above) overrides the style field by field. The report lists each table's `style`.

## Style text automatically

Automatic styles set every match of a pattern or a list of words, so you don't mark each one in the manuscript. List them in `system.json`:

```json
{
  "auto_styles": [
    {"words": ["Grey Heron", "Lantern Tide"], "italic": true},
    {"pattern": "^Note:", "bold": true},
    {"pattern": "\\b\\d+ (?:miles|feet|fathoms)\\b", "nobreak": true}
  ]
}
```

Each rule has either `pattern`, a Python regular expression, or `words`, a list of words and phrases matched whole. Then it has one or more of these:

- `bold` and `italic` set the match in that face.
- `nobreak` keeps the words of the match on one line, as for a number and its unit.
- `small_caps` sets the match in all small capitals, using the body font's own small-cap letters, as for acronyms (`{"pattern": "\\b[A-Z]{3,}\\b", "small_caps": true}`). It cannot be combined with `bold` or `italic`, and a match inside italic or bold text is left alone. A body font with no small capitals stops the build with an error. Colour is not yet an automatic style.

Set `case` to `false` to match regardless of capitals. `places` limits where a rule applies: `text` (paragraphs, lists and quotations), `tables`, `tabs`, `boxes` (boxed text) and `notes` (footnotes and endnotes). By default a rule applies in all of them. Headings, captions and running heads are never changed.

Rules apply in order, and where two matches overlap, the earlier rule wins. A match already set in the style the rule adds is left alone, so a ship name already in italics stays italic rather than switching back. So is a match that crosses `*` or `**` markup. A pattern that does not compile or matches empty text stops the build with an error.

The report's `auto_styles` lists each rule with the number of matches in the manuscript. A rule with 0 matches usually has a mistake in its pattern. Styled text is part of the check that every word of the manuscript reaches the PDF.

## Upgrade a project

Explicit 0.3 and 0.4 projects keep source art direction and legacy table defaults. To try the new settings on a copy, change the version in `system.json` to `0.5`, set `art_direction` to `adaptive` and `table_mode` to `preserve`. Existing illustration roles stay in place until you request automatic placement. For a 0.3 project also review paragraph composition settings. Keep the old PDF for comparison.

## Compare three editions

Create three pairwise comparisons using the same original, previous proof and new proof. Give each comparison a fresh directory. Keep the new pairwise reviews and optional editor together in the same folder.

```sh
./kernfinch compare original.pdf previous.pdf --out output/baseline
./kernfinch compare original.pdf current.pdf --out output/study/review
./kernfinch compare previous.pdf current.pdf --out output/study/previous
./dev python tools/three_way.py output/study output/baseline --previous "Earlier" --candidate "Revised" --start 1
```

The tool checks all three PDF fingerprints and requires corresponding physical pages. Open `output/study/index.html` for side-by-side pages and filters, or inspect `page-comparison.csv`. A lower difference measures closer visual reproduction at the comparison resolution. Even a slight text offset can change many pixels. Examine content, legibility and print suitability separately.
