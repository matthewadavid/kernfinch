# Unifying the two engines
17 December 2026 · Section 3 of the roadmap

Kernfinch has two compositors. The **core** lays out a JSON document of pages, frames, threaded stories and styles, with guarded edits, revision history and `fit`. The **edition** pipeline turns a Markdown manuscript and `system.json` into an illustrated book, with tables, art direction, a paragraph composer and hyphenation. They share fonts but not a model. Book work cannot use the precise edit-and-fit loop, and freeform documents get none of the edition's typesetting.

Merging them in one step would touch most of the code. This section moves shared machinery into one place, one piece at a time. Each stage must leave existing output unchanged, so the proof fixture keeps its hash, and must be usable by an agent, checked with the [agent evaluation](17-agent-eval.md).

## Stages

| Stage | What moves | Status |
|---|---|---|
| 1 | Hyphenation: one module used by both engines; core styles can hyphenate | Done |
| 2 | Paragraph composition: one set of line-quality rules for both engines; core justified text can be set a paragraph at a time | Done (glyph scaling, letter spacing and optical margins remain edition-only) |
| 3 | Tables: one column-fitting search for both engines; `table` is a core item | Done |
| 4 | Book bridge: the core's guarded edit loop for books, with project revisions, undo and redo, and a fit search over design settings | Done |
| 5 | One font registry for both engines, lifting the core's six-face limit | Done |

## Stage 1: shared hyphenation

`src/kernfinch/hyphenation.py` holds the one hyphenation implementation: Pyphen dictionaries (at least three letters before a break and three after), exception words written like `har-bour`, and splitting a word into pieces while keeping its punctuation. The edition's typesetter now uses it instead of its own copy; its output is unchanged.

In the core:

- A style can set `"hyphenate": true`. It is off by default, so existing documents, revisions and proofs are unchanged.
- A document can set `"language"` for the dictionary (default `en_US`).
- The line breaker can end a line inside a word. That line is one hyphen wider and slightly penalized, so it breaks a word only when the result is better. Each line ends in at most one hyphen.
- Coverage checking still proves every word is drawn exactly once: a hyphenated line is marked `"hyphen": true` in `inspect` output, and its word continues on the next line.
- Paragraphs with inline italics are not hyphenated yet.

Turn it on with one edit:

```json
{"edits": [{"kind": "style", "id": "body", "set": {"hyphenate": true}}]}
```

### Agent check

A new brief, `long-words`, gives a three-column story that overflows because of long words. The frame, type sizes, leading, spacing, wording and page count are locked, so hyphenation is the clean fix. Results: `output/agent-eval/engine-20261217/` and `engine-haiku-20261217/`.

| Model | Passed | Avg tool calls | Avg cost | How |
|---|---|---|---|---|
| Default | 3/3 | 4.3 | $0.20 | Every run set `hyphenate` on the body style in one edit |
| Haiku | 3/3 | 5.0 | $0.01 | The same |

The schema description was enough for both models to find the setting without a hint in the prompt.

## Stage 2: shared paragraph composition

The edition's composer is bound to its own typesetter: its font metrics, glyph scaling, letter spacing and design settings. What both engines can share is its judgement of a good line. `src/kernfinch/justify.py` now holds those rules, and the edition composer calls them; its PDF output is byte-identical to before.

- **Spacing cost:** word spaces tighter than natural cost more than looser ones, and spaces beyond 1.6 times natural cost more again.
- **Limits:** spaces may tighten to 0.84 of natural; beyond 2.35 a line is left ragged.
- **Neighbouring lines:** a jump from a tight line to a loose one is penalized, and hyphens may not end two lines in a row.
- **Endings:** a paragraph ending in a lone word or a very short line is penalized, as is a line holding one word.

In the core:

- A justified style can set `"composer": "paragraph"`. The default, `"line"`, keeps the existing breaker, so existing documents, revisions and proofs are unchanged.
- The paragraph composer chooses all of a paragraph's breaks together with those rules, and the line renderer then tightens or widens each line's word spaces to fill the measure. If no arrangement stays within the limits, it falls back to the line breaker.
- It works with `hyphenate`. Together they gave the clearest gain: on the starter page with three paragraphs, the average word-space deviation from natural fell from 0.29 to 0.05 and the loosest line from 1.59 times natural to 1.07.
- `layout_inspect` now reports `word_space` for justified frames (the loosest and tightest line, 1 = natural), and each line's `space` in detail, so an agent can see spacing instead of guessing.

Not shared yet: the edition's glyph expansion, letter-spacing adjustments and optical margin protrusion. They need the core renderer to scale glyphs and to allow punctuation to hang outside the frame.

### Agent check

The `even-spacing` brief asks for justified text with no line looser than 1.3 times natural spacing, with wording, frame, font, size, leading and paragraph spacing locked. Neither setting alone meets it; both together do. Results: `output/agent-eval/composer-20261217/` and `composer-haiku-20261217/`.

| Model | Passed | Avg tool calls | Avg cost | How |
|---|---|---|---|---|
| Default | 3/3 | 5.7 | $0.26 | Set `composer`, read `word_space`, then set `hyphenate` |
| Haiku | 3/3 | 7.3 | $0.01 | The same |

Every run used the new `word_space` readout to see that the first change was not enough.

## Stage 3: tables

`src/kernfinch/grid.py` holds the table fitting both engines now use:

- **Starting widths:** each column starts at its longest word and takes a share of the rest weighted by its typical cell width.
- **Search:** width moves between columns in shrinking steps (9, 5, 3 and 1.5 points) while the table gets shorter.
- **Score:** each row costs its tallest cell plus a share of every cell's lines, with small costs for hyphenated cell lines and short last words.
- **Alignment:** columns of numbers align right, or on the decimal point when any value has one.

The edition's table code calls it, and the example book's PDF is byte-identical to before.

In the core, `table` is a new item kind:

```json
{"kind": "table", "id": "marks", "x": 42, "y": 390, "w": 348, "h": 200,
 "rows": [["Station", "Height (m)"], ["North quay", "4.25"], ["Old pier", "12.75"]],
 "style": "body", "header_style": "head", "rule": "accent", "band": "pale"}
```

- The first row is the header, set in `header_style` (default `style`). Rows must all have the same number of cells, 2 to 10.
- Column widths are fitted to the content. `widths` pins relative proportions instead, such as `[2, 1]`. `align` sets each column to `left`, `right`, `decimal` or `auto`.
- `rule` draws a heavier rule under the header and thin rules under each row. `band` shades every other body row. `padding` is the space inside each cell (default 3).
- Cell text hyphenates when its style has `hyphenate`.
- Rows that do not fit are reported as `table_overset`, with how many were placed. A word wider than its column is reported as `table_width`. Tables take part in text collision checks like frames.
- `layout_inspect` reports the fitted widths, alignment, row heights, rows placed and free space. Each line in detail carries its `row` and `column`.

Not yet: tables that continue across pages, spanning cells, and per-cell styles.

### Agent check

The `add-table` brief gives five rows of tide marks to add below the story: a semibold accent header, accent rules, heights on the decimal point, story kept whole, no errors. Results: `output/agent-eval/tables-20261217/` and `tables-haiku-20261217/`.

| Model | Passed | Avg tool calls | Avg cost | Tool errors |
|---|---|---|---|---|
| Default | 3/3 | 5.0 | $0.26 | none |
| Haiku | 3/3 | 5.0 | $0.01 | none |

## Stage 4: the book bridge

The plan was to open a book's pages as a core document so the core's tools would work on them. That turned out to be the wrong bridge. Every position on a book page is computed from the manuscript and `system.json`, so an edit to a frame in a translated core document has nothing in the source to map back to. A moved frame would be lost on the next composition.

What agents need from the core is its loop: look, make a guarded change, see what it did, and step back if it went wrong. Books already had inspect, preview, diagnose and hash-guarded writes. Stage 4 adds the two missing parts.

### Project revisions, undo and redo

`layout_edition_write` now records the whole project before and after each write: `system.json`, `pins.json` and every manuscript file. Its result carries `project: {revision, previous}`. Snapshots live in `.kernfinch/edition` inside the project, beside the core's revision store.

- `layout_edition_history` returns the current project revision, the earlier ones newest first, and later ones after an undo.
- `layout_edition_restore(revision, expect)` puts every editable file back as one guarded write. Restoring `previous` undoes; restoring the first of `later` redoes. Moving through the history is not a new step, so redo stays available until the next ordinary write. `expect` refuses the restore with `superseded` if the project changed since you looked.
- A new write after an undo starts another line. The undone one is listed under `branches` as `{"from": where it started, "current": its latest revision}`; restore `current` to go back to it. `others` lists recorded revisions that have no known place, with the time each was saved. These are writes from before someone changed the files by hand, or a branch made with 3.4.0 or earlier.

### Fitting a book to a goal

`layout_edition_fit(goal, settings)` is the book counterpart of `layout_fit`:

- **Goal:** `pages`, `max_pages` or `min_pages`, optionally with `clean: true` (no issues and no flagged lines).
- **Settings:** design keys with values to try, such as `{"literary": [10, 10.5], "literary_leading": [13.5, 14]}`. At most 48 combinations.
- **Ranking:** every combination is composed in memory. Those that meet the goal are ranked by fewest settings changed, then smallest relative change. Values the design does not allow are listed with their error. Font, style and hierarchy choices are refused: those belong to `layout_edition_styles`.
- **Writes nothing:** the agent keeps the best change by writing it into `system.json`, which records it in the history.

A book composes in a few hundredths of a second, so 48 tries take about a second on the example. A long book will take longer.

### Agent check

| Brief | What it tests |
|---|---|
| book-fit | An 8-page book must fit in 6 pages without wording changes, type no smaller than 9.5 pt, and comfortable leading |
| book-undo | The last write changed settings and text by mistake; put the project back exactly, keeping the write before it |

Results: `output/agent-eval/book-20261217/` and `book-haiku-20261217/`.

| Model | book-fit | book-undo | Cost | Tool errors |
|---|---|---|---|---|
| Default | 3/3, 14.3 calls | 3/3, 3.0 calls | $1.64 | one: 72 combinations asked, retried with fewer |
| Haiku | 3/3, 11.7 calls | 3/3, 5.3 calls | $0.04 | none |

Every book-fit run used `layout_edition_fit` before writing. Every book-undo run used `layout_edition_history` and `layout_edition_restore`.

Not done: chapter openings on right-hand pages absorb small savings, so the fit search only sees page counts change in two-page steps, and it does not try manuscript-level changes such as pins or keep settings.

## Stage 5: one font registry

`src/kernfinch/fonts.py` now holds the font handling both engines share:

- **Bundled faces:** where the files that ship with Kernfinch live.
- **Checks:** a face must be TrueType outlines (`.ttf`, or `.otf` with glyf outlines), with the same error in both engines.
- **Registration:** each file is registered with the PDF writer once, under a name taken from its content. The edition's OpenType feature handling, which maps stylistic alternates into a private subset, moved here unchanged.

The edition calls it, and the example book's PDF is byte-identical.

### Fonts in core documents

A document can now name faces beyond the six built-in ones:

```json
"fonts": {
  "harbour": {"file": "Harbour-Text.ttf", "italic": "harbourItalic"},
  "harbourItalic": {"file": "Harbour-Text-Italic.ttf"}
},
"styles": {"body": {"font": "harbour", "size": 11, "leading": 15, "color": "ink"}}
```

- **Where files come from:** the `fonts/` folder under the document's root (`--root`, or the source's folder) first, then the bundled faces. File names only: no paths, no links out of the folder.
- **Italics:** `italic` names the face used for inline emphasis. Emphasis in a paragraph whose face has no italic is refused, as before for anything other than roman.
- **Rules:** keys cannot reuse a built-in name. A file that cannot be found is the `font_missing` error.
- **Edits:** fonts are a batch kind, as in `{"op": "add", "kind": "font", "id": "harbour", "value": {...}}`, and `layout_read` reads them.
- **Listing:** the new `layout_fonts` tool lists the built-in names and every face file available, with family, style, origin (bundled or project) and SHA-256.
- **Output:** the composition report's dependencies list each face's SHA-256 under the document's name for it, and the PDF embeds every face used. Documents that use only the built-in faces compose and export exactly as before.

### Agent check

The `house-fonts` brief supplies a publisher's face and its italic in the `fonts/` folder. The agent must set the body in it, with the italic for emphasis, and leave the title and wording alone. Results: `output/agent-eval/fonts-20261217/` and `fonts-haiku-20261217/`.

| Model | Passed | Avg tool calls | Avg cost | Tool errors |
|---|---|---|---|---|
| Default | 3/3 | 4.0 | $0.12 | none |
| Haiku | 3/3 | 5.7 | $0.00 | none |

Every run started with `layout_fonts` and made the change in one edit.

Not done: weights beyond one face per key (a font key is one file), OpenType features such as small caps for core styles, and fonts in `layout_book` styles, which still choose from the built-in faces.

## Section 3 summary

| Stage | Commit |
|---|---|
| 1 Shared hyphenation | 57efbb5 |
| 2 Shared line quality and the paragraph composer | 7b0b52e |
| 3 Shared table fitting and core tables | 73bbb3f |
| 4 The book bridge: project history, undo and fit | d6502ce |
| 5 One font registry | this commit |
