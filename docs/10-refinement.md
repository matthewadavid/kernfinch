# Proof review and automatic repair in Kernfinch 0.6

Start with the [native edition guide](07-native.md) to prepare a manuscript. The [visual editor](09-direction.md) and the CLI share the same JSON design. The new review tools let an agent test a design change across a whole book and explain what moved. All decisions run locally. The engine uses measured rules and bounded searches. An external AI agent can drive those searches through the CLI and MCP.

## Review a change

Run the small Estuary example from the project folder. Choose unused output paths.

```sh
./kernfinch review examples/edition
./kernfinch review examples/edition --design examples/columns.json
./kernfinch edition examples/edition --out output/reading
./kernfinch editor examples/edition --edition output/reading --out output/editor --page 4
./kernfinch live examples/edition --editor output/editor
```

**Repairs** shows which paragraph or spacing changes survived recomposition. In a live session, change a column and select **Check reflow**. The check compares all physical pages with the source design. It lists changed pages and any changes beyond the edited pictures or tables. The page numbers take you back to the editor. Select **Proof page** to see that page with the actual typesetting.

If an adjustment passes a second review, choose **Apply adjustment** to use it. Undo remains available. Select **Save design** before closing. **Build PDF** exports the current design. The comparison is advisory, so the operator can deliberately allow reflow. Native preflight still blocks an unsafe export. Start a new editor after changing the underlying manuscript or design. Stop the live session with Control-C.

For an agent, launch `./kernfinch mcp --edition-root examples/edition` and use the following sequence.

1. Call `layout_edition_review` without arguments. Keep its revision and read the accepted and rejected trials.
2. Get the relevant picture and grid keys with `layout_edition_direct`. Submit a `design` with `base_revision` and the proposed changes to `layout_edition_review`.
3. Examine `check.changed`, `check.indirect`, moved anchors, moved table rows, new isolated lines, the change in flagged lines, and image or preflight warnings. The engine compares native drawing instructions, crops and type scales. An instruction change can render identically at a particular resolution.
4. Where possible, the engine tries reduced grid padding, the original image zoom, or a caption panel. A proposal appears only when its second check clears. Use `proposal.design` for the next preview. The original `ok` value describes the submitted change. The retest has its own `retry.clear` field.
5. Inspect affected pages with `layout_edition_preview` before applying a saved revision through `edition --design` or `press --design`. The review tool leaves the source unchanged.

The indirect-page check applies to picture and table edits. A global design change can intentionally affect every page. The agent still receives the complete change list. A cleared comparison checks the listed conditions. Review typography, image content and print suitability separately.

## Optical spacing and page breaks

A first pass fits paragraphs using the existing word-space, tracking, punctuation and hyphenation controls. Only poorly fitted paragraphs enter the second search for alternative breaks and small glyph width changes. The compositor measures the scaled widths before placement and emits live PDF text. It preserves the original spelling and visible type size. The default horizontal scale ranges from 98.2% to 101.8%. The line records in `typography.json` include the applied `glyph_scale` factor.

Once destinations stabilize, the engine looks for single-line fragments of split paragraphs and residual spacing flags. It tries shorter settings, leading reductions of 1.5%, 3% or 4%, and keeping a paragraph together. In two columns it also tries those leading reductions when a paragraph of three lines misses a column by one line. It limits changes by checking the entire book after each trial. An accepted trial must reduce an issue count without moving a named destination, changing the page count, shifting table rows, adding isolated lines or increasing the flagged-line total. Individual lines can still move. The full record lives in `report.json` under `repairs`.

| Design key | Default in 0.6 | Purpose |
|---|---|---|
| `expansion` | 0.018 | Maximum fractional change in glyph width, between 0 and 0.025 |
| `repair` | true | Try pagination repairs after settling page references |
| `repair_limit` | 24 | Maximum number of repair trials, up to 80 |
| `keep_breaks` | [] | Exclude these manuscript source keys from targeted repair trials |
| `soft_edges` | true | Fade spots on all sides and portrait banners at the bottom |
| `mirror_binding` | true | Reflect the inner bleed for atlas maps and portrait banners |

To retain 0.5 prose breaks while trying new art treatments, use the following patch on the same source and paragraph settings.

```json
{"expansion": 0, "repair": false}
```

Existing projects explicitly marked 0.3, 0.4 or 0.5 retain their earlier defaults. To upgrade, duplicate the project and set the version in its system file to 0.6. Regenerate any saved editor revisions.

## Illustration edges

The compositor measures the fade from the clipped frame. It applies the effect to the rendered copy before CMYK conversion. The linked illustration stays intact. Choose `hard`, `soft`, `bottom` or `auto`. The fade goes to white paper. The editor provides an approximate overlay and native proof. The `inset` setting, in points, applies to spots and plates. Feather depth uses millimetres and is limited to 30% of the shorter frame dimension. Full-bleed openers and spreads keep hard edges.

```json
{
  "pictures": {
    "harbour": {"edge": "soft", "feather_mm": 5.5, "inset": 4.5}
  }
}
```

## Register artwork against a reference

For an existing book with corresponding physical pages, use a matching reference PDF. This optional CLI operation may take several minutes on an illustrated book.

```sh
./kernfinch register book original.pdf --out output/alignment
./kernfinch edition book --design output/alignment/design.json --out output/aligned
```

The search tries six small adjustments to artwork overdraw on eligible full-bleed illustrations and maps. Every trial renders native pages. It compares RGB previews, keeps linked halves of spreads together and checks the result after combining the selected settings. It requires equal page counts and compatible geometry on the measured pages. It also checks destination and table stability. The reference supplies measurements only. The resulting design file contains numeric settings and a source revision. It can be applied without the reference PDF.

Keep the source unchanged while applying the patch. To adopt settings permanently, merge the picture properties and any map overscan value into a copy of the project's system file. Omit the revision guard from that copy. The comparison log records the reference fingerprint, scores and choices. Validate the result at print size. Small changes in rasterization can change the score.

For a [three-way comparison](09-direction.md), put the new reading proof and report in the study's `edition` directory. The viewer checks the report against the candidate hash and adds groups for repaired paragraphs, softened illustrations, remaining type flags and low-resolution placements.
