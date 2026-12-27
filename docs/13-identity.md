# 0.9 · Book identity and page turns

A publisher can use one design across a series, keep the manuscript independent, and record exactly where a book departs from the house rules. All exports go into fresh folders. The commands below run from the project root.

## Start from a reference

```sh
./kernfinch edition examples/edition --out output/estuary
./kernfinch extract-style output/estuary/interior.pdf --root examples/edition --name "Coast" --out output/identity
./kernfinch edition examples/edition --style output/identity/style.json --out output/derived
```

The reference needs selectable text and local Poppler tools. The sampler estimates predominant type and line spacing from text runs and looks for recurring RGB paints. It matches family names against local project and bundled font options. No PDF page or font file is imported. Check the actual embedded faces in the edition report. Outlined type, subset names, scans, CMYK-only colors, varied margins, headers and multiple columns can defeat inference.

Read `evidence.json` with `style.json`. The evidence includes the input hash, family match, typical baseline interval, median text width and left position in points, samples, assumptions and contrast ratios. Type sizes can be rounded. Proof the whole book before adopting inferred spacing. If pagination matters, start by transferring just the palette. See [Style Studio](12-styles.md) for the six starting styles and reusable JSON files.

## Set a hierarchy

Save this as `coast.json` and pass it as a design patch. You can also put the hierarchy in the project's system.json file. Use a single style or a hierarchy in a given input.

```json
{
  "hierarchy": {
    "publisher": "winter",
    "series": {"name": "Coastal Library", "headings": "#1A4C50"},
    "book": {"name": "Estuary", "title": 22},
    "chapters": {"02_marks": {"accent": "#8D4034", "display_font": "dm-italic"}}
  }
}
```

```sh
./kernfinch edition examples/edition --design coast.json --out output/coast
./kernfinch schema hierarchy
./kernfinch style-diff output/identity/style.json coast.json > changes.json
```

A publisher is a preset key or a complete portable style object. Each successive layer replaces individual properties. Chapter keys match manuscript filenames without the extension. The change log records resolved values before and after, including the consequences of inherited changes. The report lists overridden fields, contrast, style hashes and chapter faces.

For object exceptions add `tables` and `sheets` inside `hierarchy`. Use source IDs from the edition report. This example assumes the named objects exist.

```json
{
  "tables": {"02_marks:5": {"balance": true, "banded": true, "header": "plain"}},
  "sheets": {"03_cast:18": {"accent": "#173E44", "paper": "#E4F0F1"}}
}
```

A table entry supplies a complete grid for a measured table, with default settings for omitted fields. Sheets are native stat blocks or handout sections. They inherit chapter type and color and accept ink, headings, accent, rule, paper, body_font and figures. Review source IDs after manuscript edits.

To pin reviewed rules, copy the change log's `after` hash into `hierarchy.approved`. Edits to those resolved rules now fail validation. Make further edits in a copy with that field removed, compare again, and replace the hash only after review. This hash covers declared styles and object exceptions. It carries no signature and gives no assurance about the resulting pages. Pin actual composition separately with page locks.

## Edit a page turn

```sh
./kernfinch spreads examples/edition --pages 2,3 --out output/turns
./kernfinch live examples/edition --editor output/turns
```

An even start selects facing pages. An odd start selects a turn from the front to the back of a leaf. Request up to 16 pairs starting at page 2 or later. Only pairs with a suitable paragraph give alternative breaks. Click a thumbnail to try one. Click the large pair to magnify. The offline editor saves a JSON revision. The loopback service also builds a PDF. Load the saved file with `./kernfinch edition examples/edition --design spread-revision.json --out output/revised`.

Each option is recomposed and checked for page count, destinations, table rows, art positions, isolated lines and changes outside the pair. A lock covers the two pages' composition, including linked assets and fonts. A change under a lock stops export and reports the starting page. Individual alternatives are verified separately. Check the combined proof especially when pairs overlap. The base revision guards against stale edits. After changing the manuscript, rebuild the editor and review the new breaks.

In JSON, `breaks` maps paragraph source IDs to a line count. Use -1 for natural flow, 0 to turn before the paragraph or a legal split with at least two lines on each side. `locks` maps starting physical page numbers, as strings, to fingerprints in choices.json. Include the chosen break when applying its lock.

## Guide the crop

```sh
./kernfinch editor examples/edition --edition output/estuary --out output/desk
./kernfinch live examples/edition --editor output/desk
```

On illustrated projects select a picture and **Show guides**. Teal marks the subject, rose the binding zone and amber the feather. Choose **Draw subject** and drag across the visible image. The draft stores x, y, width and height as fractions of the uncropped source. Inspect the native preview after changing the crop. A guide can expose a conflict even when the frame cannot retain everything.

## Typography

The 0.9 paragraph composer tries another search for flagged paragraphs, balancing neighboring word spaces. Default rescue limits are 0.021 em tracking and 2.2% glyph expansion. Set `rhythm` to false to retain the earlier limits, or tune `rescue_tracking` and `rescue_expansion`. Earlier versioned designs default to the earlier behavior. Inspect the line metrics and remaining flags in typography.json. The journal text-flow mode compares actual final baselines when balancing columns.

## Illustration index

The native illustration list now uses the next section heading for a captionless portrait when they are consecutive in one chapter. The page number comes from the portrait's anchor. Set `index="omit"` on a decorative art directive to leave it out. Captioned illustrations continue to use their own text. Earlier versions retain their previous index behavior.

## Graphic novel lettering

Add a panel directive to a manuscript with matching artwork. Each spoken part is separated by a spaced middle dot.

```text
::: panels {title="The quay"}
harbour | Can you hear it? · The tide.
:::
```

```json
{
  "lettering": true,
  "voices": {"harbour": ["bal", "off"]},
  "speakers": {"harbour/1": [0.36, 0.56]},
  "pictures": {"harbour": {"subject": [0.24, 0.38, 0.24, 0.38]}}
}
```

Use bal for speech, off for an unseen voice, cap for narration, card for a title, shout for emphatic dialogue and sfx for sound effects. A speaker point is normalized to panel artwork with the origin at top left. Index voices from one. The compositor tries positions against local image detail and marked subjects and can fall back to a caption. Text stays selectable. Check faces, tails and reading order manually, especially when the speaker is estimated.

## Proof words in context

```sh
./kernfinch words output/estuary/interior.pdf output/coast/interior.pdf --source examples/edition --report output/coast/report.json --visual --out output/words
```

Open visual.html. Search, step with the arrow keys and magnify the selected region. Gold marks the current word. All marks shows the surrounding matches. A shift means the same normalized word moved over two points on either axis on one page. A move crosses a page boundary. A number whose sign, decimal point or currency changed counts as changed, as in 1.5 and 15 or +5 and -5; other punctuation is not compared. Source matching uses nearby text to resolve repeated passages. It looks for paragraphs, headings, lists, quotations, boxes, verse, tables and notes. A block it cannot follow, such as a stat block or a caption, is listed in source.json as `not checked` and counted in the summary: read those yourself. Headers, ligatures, hyphenation and PDF reading order can create false differences. Review the word ledger and original pages before changing copy.

## Agent workflow

Launch `./kernfinch mcp --edition-root examples/edition`. Use `layout_edition_identity` to resolve a hierarchy and inspect contrast. Use `layout_edition_spread` with the starting page to retrieve options, rejected attempts and locks. Supply the chosen design and base revision to the existing edition tools. `layout_edition_build` writes the interior PDF under the project's `builds/` folder. Print exports stay under CLI or local editor control. No press approval is implied by a passing internal preflight.
