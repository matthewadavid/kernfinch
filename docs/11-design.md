# Design studies and visual review · 0.7

Use one manuscript to explore three editorial treatments. Each study composes the book again, resolves its page references, reads the PDF back and produces an offline gallery. Run these commands from the project folder.

```sh
./kernfinch explore examples/edition --out output/studies --start 4
./kernfinch critique examples/edition --page 3
./kernfinch edition examples/edition --out output/selected \
  --design output/studies/ember/design.json
```

Open `output/studies/index.html`. Choose a page, move with the arrow keys or use **Next review page** to visit a page flagged in any of the three studies. Click a proof to enlarge it. Each column links to its PDF, a reusable JSON patch and detailed measurements. Selecting a patch leaves the manuscript, artwork and original design untouched. Use new output directories for subsequent builds.

| Direction | Editorial treatment |
| --- | --- |
| Heritage | Keeps the source palette and folio preference, with small-cap caption labels, fine double ovals and traditional chapter ornaments. |
| Nordic | Uses bold titles, blue horizontal rules, outer folios, striped tables and tabular lining figures. |
| Ember | Uses italic titles centered where space allows, small copper ornaments, narrow tabs and oldstyle figures. |

The gallery aligns physical page numbers. A larger heading can move content, so inspect the destinations in each report before selecting a design. Each file is built from the same source. The source font selection stays with the book owner. Run the selected design through the press command separately.

## How page decisions work

After pagination settles, the compositor measures the free space below eligible openings and the distance between title and first line. It tests a finite set of title shifts and paragraph gaps in two-point increments. The objective penalizes crowding and unnecessary displacement. Portrait openings can gain up to 24 points above the title. Additional space below the heading is capped at 10 points. At least two spare points must remain. Text and table coordinates move together. The pass skips literary and in-flow headings and avoids moving other artwork. A page with a wrapped portrait omits an optional closing ornament.

Set `page_balance` to false to bypass this pass. The report lists the winning adjustments and number of candidates. Existing 0.3 through 0.6 files keep their original defaults. For migration, edit the version in your own copy of the system file or use an exploration preset. A partial patch is merged over the already resolved source design.

## Type and captions

The `features` mapping controls HarfBuzz kerning, lining or oldstyle numerals, tabular or proportional spacing, slashed zero and stylistic sets 01–04. Don’t enable both members of a mutually exclusive pair. Disabled substitution tags leave the font’s default glyphs in place. The `opentype` section records supported requests by face and lists unavailable requests. Inspect the final text when changing fonts.

```json
{
  "features": {"kern": true, "onum": true, "pnum": true},
  "caption_style": "small_caps",
  "caption_tracking": 0.65
}
```

For a caption such as `**Low tide.** The last boat at the quay.`, the label and italic text share measured baselines. The label uses the bold face’s native small capitals when available, with reduced uppercase as a fallback. The rubric option uses tracked capitals in the accent color. Classic retains the earlier setting. Text over a picture uses the selected contrast treatment. Tracking is in points. The compositor uses one-to-one substitutions and embedded Unicode text. Ligatures and context-sensitive multi-glyph transformations remain outside this font path.

## Protect a subject

Automatic analysis uses local detail, difference from the border tone and connected regions. It can mistake texture for the subject. Supply a normalized rectangle in left, top, width, height order to protect a specific feature. The origin is the upper left of the uncropped original.

```json
{
  "subject_focus": true,
  "pictures": {
    "sail": {"subject": [0.42, 0.08, 0.23, 0.46], "zoom": 1.08}
  }
}
```

A manual focus takes precedence. With an unlocked crop, the engine shifts the previous framing just enough to include the subject and a little padding when possible. It keeps near-exact automatic fits stable. If the box cannot fit at the chosen scale, review the retained fraction and reduce magnification. The value measures rectangle coverage before soft edges. It cannot establish what a reader will see in the fold. The editor identifies whether the region came from a user or a saliency estimate. The optional `spread_overscan_mm` sets a shared allowance for facing art, including endpapers. Individual picture values take precedence.

## Wrap irregular pictures

Place a cameo inside a chapter, followed by a body paragraph. Use a PNG with transparency or white background for a silhouette. Artwork stays at its original aspect ratio within a 96 × 118 point area.

```markdown
::: art {slot="sail" layout="cameo" name="The crossing" wrap="contour" side="left"}
:::

A shadow crossed the painted hull as the boat turned in the channel.
```

The contour option scans the full height of each line plus vertical clearance, reserves the outermost ink and flows text on the free side. The oval option follows a clipped medallion. The box option reserves the complete frame. A short second paragraph can fill unused space beside the picture. When a preceding third-level heading matches the portrait name, it prints once. Text inside the block is a caption: it goes under the picture, in the same width, and the paragraph runs around both. The wrapped text has the size and line spacing of the rest of its chapter. `wrap_gap` sets clearance in points and `contour_wrap` restores the previous fixed-width treatment when disabled. Long passages still need to be divided into blocks that fit a page. The exported wrap records list the exclusions in points. Wrapped paragraphs are separate from the paragraph optimizer’s spacing statistics.

## What the critic sees

Every native edition includes `critique.json`. The visual pass reduces a render of the trimmed page to 72 × 96 cells. It measures unprinted space, average darkness and the center of the ink. It compares these measurements with the page family, type sizes, spacing warnings, image resolution, estimated caption contrast and clipping. A chapter and a full-page illustration have different checks. Each flag includes a suggested inspection or correction. The near-white share is a coarse visual measure and average darkness is grayscale, independent of actual ink coverage on press.

### Sparse pages

A handout section needs a background picture and its writing area as four numbers in inches from the edges, top, right, bottom and left: `# A letter {#letter family="handout" bg="paper" inset="1 1 1 1"}`. It holds paragraphs, headings, lists, quotations, verse and boxes. Tables, pictures and stat blocks belong in another section, and the build names the line to move.

Some pages always start on a fresh page: spreads, panel pages, statblocks, handouts, maps, new sections and headings with [`page="new"`](07-native.md#start-a-heading-on-a-new-page). A statblock written `:::statblock {page="flow"}` is the exception: it follows the text before it, and moves to the next page only when it does not fit whole on this one. In a two-column layout, `page="column"` sets a statblock in one column where it fits, so two small ones can stand side by side. A larger one crosses the page, as with `flow`, which is also what a one-column layout does. The headings directly above a statblock go to its page with it, and a page that so far holds only those headings counts as fresh. A section may hold several statblocks; the first is anchored at `<section>-stats` and later ones at `<section>-stats-2`, `-stats-3` and so on. A statblock taller than a page fills both columns and carries on overleaf, with its remaining rows balanced across two columns there. A section label such as *Actions* never ends a column. When the text before one of them is short, it leaves a page that is mostly empty. The report's `sparse_pages` list names every text page that is less than half full where the next page in the same chapter starts for one of these reasons, not because the text ran over. Each entry gives the page, its section, how full it is and the kind of page that follows. The build summary and `layout_edition_inspect` list the same pages, and `critique.json` adds a `sparse_page` note to each one. These are warnings: they do not block export.

A short last page of a chapter is not reported, and neither is back matter or a two-column index, where each section normally starts its own page. To fix a sparse page, add material to the section, move a short section beside it, or reorder the book so the forced page follows fuller text.

### Floating pictures

Kernfinch fixes some sparse pages itself. When the forced page is a full-page picture (a plate, spread or map spread), the engine tries moving the picture after one to eight of the paragraphs, lists or tables that follow it. Those blocks then fill the sparse page and the picture comes after them. It keeps the move that most reduces empty space on sparse pages without adding pages, and otherwise leaves the picture where the manuscript put it. A picture never moves past a section heading, a heading with `page="new"` or another picture, or to a place directly below a heading. The report's `floats` list records each move: the picture, the page it filled and how many blocks moved ahead of it.

Moving a picture changes reading order, so words that point at it by position can become wrong. Each move's `check` list names the phrases found in the paragraph before the picture and in the blocks it moved past, such as "overleaf", "the map below" or "on the following spread", and the critique flags each one as `moved_picture` on the page where it appears. Page references written as `{{page:id}}` are always right and are not flagged. To pin one picture where it is, add `float="no"` to its `:::art` line. To turn floating off for the whole book, set `"float_art": false` in `system.json` or in a temporary design.

The critic is deterministic and runs locally. It cannot judge narrative intent, identify faces or certify a print job. Use the [review tools](10-refinement.md) to check copy movement, the [visual editor](09-direction.md) for changes and the [press guide](08-composition.md) for output conditions.

## Agent workflow

Start `./kernfinch mcp --edition-root examples/edition`. Call `layout_edition_directions` and pass a returned design object to `layout_edition_preview` and `layout_edition_critique`. The optional page argument limits the rendered review. Use `layout_edition_direct` to see the source rectangle, OpenType choices, wraps and page adjustments. Check the final proposal with `layout_edition_review` before persisting it with the CLI. These MCP calls leave source files unchanged.
