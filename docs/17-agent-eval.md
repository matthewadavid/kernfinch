# Agent evaluation
17 December 2026 · How well can an AI agent do real layout work through the MCP tools?

Unit tests prove that each tool behaves as specified. They do not show whether an agent, given a plain request, can find the right tools, recover from errors and finish the job. This harness measures that.

## What it does

Each **brief** is a small editorial request, such as "the essay no longer fits; fix it without changing the wording" or "add a third chapter called Dusk". For each run the harness:

1. Prepares a fresh project folder: a document (`doc.json`) or a copy of the example book.
2. Starts a headless `claude -p` session that can use only the Kernfinch MCP server: no shell, no file tools.
3. Checks the actual outcome. For documents it reads the revision history the server stored in `.kernfinch/revisions`; for books it reads the project files and composes the book again. The agent's own claim of success is not trusted.
4. Records the result, the tool calls, every tool error by code, the turns, time and cost.

Each brief also has an **oracle**: a known-good solution. A test (`tests/test_agent_eval.py`) checks that every brief fails on the untouched project and passes on its oracle, so a failed agent run is never a broken checker.

## Briefs

| Brief | Project | Exercises |
|---|---|---|
| fit-overset | Soundings magazine | Finding overset text and fixing it with `fit` or a frame edit, with copy and styles locked |
| continue-on-new-page | Starter document | Adding a page and threading a frame to it |
| retitle-cover | Soundings magazine | Changing one label and the document title, leaving the rest |
| resize-a5 | Starter document | Changing page size and moving items that fall off the page |
| two-columns | Starter document | Frame columns and gutter |
| add-caption | Starter document | Creating a style and a label, placing it clear of the text |
| remove-rule | Starter document | Removing an item and exact positioning |
| reorder-pages | Soundings magazine | Moving a page |
| fix-typo | Example book | Reading and changing the manuscript against its hash |
| add-chapter | Example book | Creating a chapter file and registering it in `book.json` |
| build-book | Example book | Producing the finished interior PDF |
| heading-colour | Example book | Finding the right setting in `system.json` and changing it |

Five harder briefs, tagged `hard`, need judgement, several fixes at once or several tools together:

| Brief | Project | Exercises |
|---|---|---|
| copyfit | Starter, 11 paragraphs | Making overlong copy fit one page with type, wording and page count locked |
| repair-several | Starter with four planted errors | Finding and fixing a short label, colliding frames and a folio off the page, deleting nothing |
| picture-wrap | Starter, 9 paragraphs | Adding a colour, picture box and caption, then threading the story around them in two frames |
| restyle-contrast | Example book | Comparing library styles by heading contrast and applying the best one permanently |
| fix-diagnosed | Example book, hyphenation off and a paragraph of long words | Reading the diagnostics, finding the cause and fixing it without touching the wording |

Four multi-page briefs, tagged `multipage`:

| Brief | Project | Exercises |
|---|---|---|
| whole-issue | Starter, 30 paragraphs | Adding as many pages as the story needs, each threaded, with a running head and no empty pages |
| append-stable | Starter threaded over two full pages | Adding text while every approved line on pages 1 and 2 stays where it is |
| bigger-body | Starter, 9 paragraphs | A trade-off: larger body type either fits by rearranging the page or needs a second page; either is accepted if nothing shrinks |
| right-hand-opening | Example book | Making a chapter open on a right-hand page through the manuscript's heading attributes |

Engine briefs, tagged `engine`, check that agents find new compositor features (see [Unifying the engines](18-unify.md)):

| Brief | Project | Exercises |
|---|---|---|
| long-words | Starter in three columns, long words | Fitting with frame and type locked: hyphenation is the clean fix |
| even-spacing | Starter, justified | Even word spacing to at most 1.3 times natural: needs the paragraph composer and hyphenation together |
| add-table | Starter | Adding a styled table with decimal alignment below the story, making room without losing text |
| book-fit | Example book, lengthened to 8 pages | Fitting a book into 6 pages with the smallest type change, found with the book fit search |
| book-undo | Example book after a mistaken write | Undoing exactly the last write, using the project history |
| house-fonts | Starter with a project `fonts/` folder | Setting body text in a supplied face with its italic for emphasis |
| wrap-art | Starter with three paragraphs | Placing a box in the frame corner and wrapping text around it without moving the frame |
| char-styles | Starter with three paragraphs | First-line indents, no space after, and a character style on the opening words |
| word-chapter | Example book with a Word file in `incoming/` | Adding a Word chapter as the second chapter without touching the others |
| word-story | Starter with a heading style and a Word file | Replacing a story from Word, with headings mapped and bold set in semibold |

## Running it

```bash
./dev python tools/agent_eval/run.py --list
```

```bash
./dev python tools/agent_eval/run.py --oracle
```

```bash
./dev python tools/agent_eval/run.py fix-typo two-columns --runs 3 --budget 0.75
```

Name briefs or tags (`structure`, `manuscript` and so on), or give none to run them all. `--model` picks the agent model. `--budget` caps the spend of each session in US dollars; agent runs use your Claude account. Results go to `output/agent-eval/<time>/`: `summary.md` for people and `results.json` for comparison between versions. Passing runs' project folders are deleted unless you pass `--keep`; failed runs keep theirs, with `transcript.jsonl`, for diagnosis.

## Reading the results

- A **pass rate** below 100% on a brief is a product problem, not an agent problem, until shown otherwise. Read the failed transcript: usually a tool description, schema or error message left the agent without the information it needed.
- **Tool errors** are listed by tool and code, for example `layout_edit:edit_result ×2`. Recovered errors still cost turns and money. A frequent code points at a confusing interface.
- **Tool calls and cost** per brief show efficiency. Compare them between versions with the same model.

Agent behaviour varies from run to run. Use `--runs 3` or more before drawing conclusions, and compare like with like: the same briefs, model and budget.

## Adding a brief

Add a `Brief` to `tools/agent_eval/briefs.py` with a setup, a prompt written as a person would ask, a checker that returns a list of problems, and an oracle. Run `./dev pytest tests/test_agent_eval.py` to confirm the checker fails before the work and passes after the oracle.

## Pilot, 17 December 2026

One run each of three briefs with the default model and a $0.75 cap per session.

| Brief | Result | Tool calls | Cost | Notes |
|---|---|---|---|---|
| fit-overset | Pass | 4 | $0.17 | Inspected, called `fit`, applied the recommendation, checked a preview. |
| add-caption | Pass | 5 | $0.22 | First edit refused: the agent gave the new label's ID inside `value`. Since fixed: `add` now accepts the ID there. |
| add-chapter | Pass | 8 | $0.12 | Read the files, wrote the chapter and `book.json` in one call, then inspected and previewed. |

Total $0.52. Three runs show the loop works; they are not a pass rate. Run every brief at least three times before comparing versions.

## Baseline, 17 December 2026

All twelve briefs, three runs each, default model, $0.75 cap per session. Results: `output/agent-eval/baseline-20261217/` (not in git).

**36 of 36 runs passed. Total $5.62.**

| Brief | Passed | Avg tool calls | Avg cost | Recovered tool errors |
|---|---|---|---|---|
| fit-overset | 3/3 | 3.7 | $0.13 | none |
| continue-on-new-page | 3/3 | 3.3 | $0.21 | `layout_edit:edit_result` ×1 |
| retitle-cover | 3/3 | 6.0 | $0.25 | `layout_edit:schema` ×2 |
| resize-a5 | 3/3 | 3.3 | $0.10 | `layout_edit:identity` ×1 |
| two-columns | 3/3 | 5.0 | $0.21 | none |
| add-caption | 3/3 | 4.0 | $0.22 | none |
| remove-rule | 3/3 | 2.3 | $0.07 | `layout_edit:schema` ×1 |
| reorder-pages | 3/3 | 5.3 | $0.25 | none |
| fix-typo | 3/3 | 3.7 | $0.07 | none |
| add-chapter | 3/3 | 7.7 | $0.13 | `layout_edition_write:heading` ×1 |
| build-book | 3/3 | 1.0 | $0.05 | none |
| heading-colour | 3/3 | 11.7 | $0.19 | six schema errors across styles, identity, review and write |

Every brief passes, so these briefs no longer separate a good version from a bad one on success alone. Tool calls, recovered errors and cost still do. Harder briefs are the next step (see below).

### Fixed from the baseline

Transcripts of the briefs with errors showed three avoidable round trips:

| Finding | Fix | Effect (2 runs each) |
|---|---|---|
| Agents sent the document's revision to `layout_edit` and left it out of the batch, which required it again. | `batch.revision` is optional and defaults to the document given. | — |
| Heading colour lives in a setting named `gilt` with no description. Agents spent about ten calls trying styles, directions and trial reviews before risking it. | The design's colour settings carry descriptions in the schema, and `layout_edition_files` points to them. | heading-colour 11.7 → 4.0 tool calls |
| Agents guessed the batch shape (properties beside `kind` instead of inside `set`), then read the schema and retried. | `layout_edit`'s description carries a short example batch. | remove-rule: schema errors gone, 2.0 calls |

## Harder briefs, 17 December 2026

The five `hard` briefs, three runs each, default model, $1 cap per session. Results: `output/agent-eval/hard-20261217/`.

**15 of 15 runs succeeded. Total $2.78.** The first report showed 14: one picture-wrap run failed only because the checker hard-coded the text frame's original top. The agent had moved the picture, caption and text up together after removing the rule, keeping the picture flush with the frame as asked. The checker now measures against the frames as they end up, and that run passes.

| Brief | Passed | Avg tool calls | Avg cost | Recovered tool errors |
|---|---|---|---|---|
| copyfit | 3/3 | 5.3 | $0.13 | none |
| repair-several | 3/3 | 4.3 | $0.11 | `layout_edit:schema` ×1 |
| picture-wrap | 3/3 | 6.7 | $0.28 | `layout_edit:schema` ×1, `layout_edit:edit_result` ×1 |
| restyle-contrast | 3/3 | 6.3 | $0.28 | none |
| fix-diagnosed | 3/3 | 6.3 | $0.13 | none |

### Fixed from these runs

| Finding | Fix | Effect (2 runs) |
|---|---|---|
| An agent tried to add a colour through a document edit; the error listed the document fields without saying where colours go. | The error names the other kinds and gives an example colour edit. | — |
| A new text frame added without `order` made the story's frame order invalid. | A new frame without `order` continues its story: it takes the next free position. | picture-wrap: no tool errors, 6.7 → 5.5 calls, $0.28 → $0.15 |

## Multi-page briefs, 17 December 2026

The four `multipage` briefs, three runs each, default model, $1.50 cap per session. Results: `output/agent-eval/multipage-20261217/`.

**12 of 12 runs passed. Total $1.58.**

| Brief | Passed | Avg tool calls | Avg cost | Recovered tool errors |
|---|---|---|---|---|
| whole-issue | 3/3 | 4.3 | $0.12 | `layout_edit:edit_result` ×2 |
| append-stable | 3/3 | 4.7 | $0.17 | none |
| bigger-body | 3/3 | 5.3 | $0.13 | none |
| right-hand-opening | 3/3 | 7.0 | $0.10 | none |

In bigger-body all three agents kept one page: they removed spare space above the text and enlarged the frame instead of adding a page, and explained why.

**Fixed:** two whole-issue agents gave the new frames inside the new page's own `items`, without `order`, and were refused. Frames inside a new page now continue their story too, numbered in the order listed. Two reruns: no tool errors, 4.0 calls.

## Smaller model, 17 December 2026

All 21 briefs, three runs each, with `--model haiku` and a $0.75 cap per session. Results: `output/agent-eval/haiku-20261217/` and, after the fixes below, `output/agent-eval/haiku-after-20261217/`. The cost is as reported by the Claude CLI.

| Run | Passed | Recovered tool errors | Tool calls | Cost |
|---|---|---|---|---|
| Haiku, before fixes | 63/63 | 59 | 414 | $0.43 |
| Haiku, after fixes | 62/63 | 12 | 415 | $0.43 |
| Haiku, restyle-contrast after its fix | 3/3 | 2 | 24 | $0.03 |

Haiku also finishes every brief, at a small fraction of the default model's cost, but it trips over the interface far more often. Its errors were almost all about the shape of arguments:

| Finding | Count | Fix |
|---|---|---|
| The document reference sent as a quoted string (`"\"source\""`) | 23 | References are unquoted before lookup |
| The document reference sent as `{"revision": "…"}` | 13 | An object holding only a revision is read as a reference |
| Edition tools called in a session with no book | 7 | Without `--edition-root`, edition tools are not offered |
| A `set` edit with its properties under `value` | 3 | Accepted as `set` |
| `document: "source"` with a batch written against a newer revision | 3 | The batch's revision is used when the reference is the `source` alias; two explicit revisions that disagree are still refused |
| restyle-contrast run 3: the agent chose the right style but copied its colours into `system.json` by hand, without its fonts and layout | 1 failure | The `style` setting is described in the schema, and `layout_edition_styles` says how to apply a style permanently |

The remaining errors are ordinary corrections: an unknown target, a page out of range, an edit to a revision that was already edited.

### What this shows

Agents finish every brief in this set, including those that need judgement. Failures so far came from the interface (unclear errors, missing defaults) or from the checker, not from agents giving up. Remaining differences are efficiency: tool calls and cost. Further briefs that would still separate versions: multi-page jobs (a whole issue, a chapter of spreads), work that has to keep earlier pages stable, and requests that conflict and need a stated trade-off.
