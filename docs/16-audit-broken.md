# Audit: what is broken (Kernfinch 1.1)
16 December 2026 · Audit of the current source. Every item marked **confirmed** was reproduced; **suspected** items come from reading the code.

## Status

Fixed so far, each with a regression test:

- #1 (text measure after full-page art), #2 (Designer style fallback) and #6 (illustrations index after a plate).
- #3 (long titles wrap in the contents and are shortened with an ellipsis in running heads) and #4 (two links to one image file are packaged once).
- #7 (16-bit greyscale art is read as an 8-bit copy) and #17–#25: font, PDF and internal errors are reported clearly; missing glyphs become issues with page and item; manuscript whitespace is normalized and no-break spaces are allowed; `fit` scores impossible heights; a missing PDF/X-4 validator is named; the live server always answers with JSON; `mapspread` names its missing `cartouche`. CFF fonts are now converted to TrueType outlines with fontTools (roadmap section 4).
- #5 (justified lines with italics now reach the margin) and #26 (the 64-page proof limit names pages).
- #14 (edits add, remove and move pages, items, stories, styles, colours and parents, and change title, size and bleed) and #16 (`layout_read` always returns `{revision, value}`). Revisions and edit history now persist across restarts, and the manuscript can be edited over MCP.
- MCP: #10 (structured errors), #11 (edits to an already-edited revision fail as `superseded`; `branch: true` forks on purpose), #12 (previews render pages with errors; exports need `draft: true`), #13 (`--root`, defaulting to the `--source` folder) and #15 (`layout_edition_build`).

The project is now under git.

## Summary

The basics work. All 211 tests pass, ruff is clean, every command in the README runs, and the 22-tool MCP server responds. The rendered proofs look good. Path confinement and the live server's token, Host and Origin checks held up under adversarial input.

The problems appear as soon as input moves away from the bundled examples. The example edition contains **no images**, so the illustrated-book code paths the project is built around are never tested by the examples or the test suite. The worst defects are there. The MCP layer also has design gaps that matter specifically for an agent-first tool.

## 1. Broken: wrong output or a failed build

| # | Sev | Where | Defect | Repro / observed |
|---|---|---|---|---|
| 1 | Fixed | `edition/flow.py:202`, `:139-156`, `:94-101` | Text after a full-width illustration is set at the art page's width (371.6pt), then placed on a literary page whose measure is 337.6pt. After a `spread`, the build fails preflight and no PDF is written. After a `plate`, it passes but text runs 34pt into the outer margin. | Edition with a `spread` block followed by one paragraph → `ok:false`, `unsafe` edge issue. Confirmed. |
| 2 | Fixed | `edition/designer.html:137-138` | Designer falls back to the Winter style when a project has none. Editing any one colour then POSTs the whole Winter style, so recompose recolours the book. | Change Ink by one digit → headings turn gold (`#836727`) instead of the project's teal. Confirmed in a browser. |
| 3 | Fixed | `book.py:281`, `:363` | Chapter and book titles up to 180 characters pass the schema, but contents entries and running heads are single-line labels that never wrap or truncate. | A 79-character chapter title → `book_preflight` `line_width` +173.9pt. Confirmed. |
| 4 | Fixed | `output.py:207-216` | Book export crashes when two image links resolve to the same file (`./a.png` and `a.png`, or `A.png` and `a.png` on macOS). | `FileExistsError` reported as an `input` error. Confirmed. |
| 5 | Fixed | `typography.py:93-94`, `:131-141` | Justified lines that contain italics end 0.6–2.2pt short, giving a ragged right edge. Tracking and justification space are not added to the last glyph of each shaped run. | Plain lines land within 0.26pt; lines with emphasis do not. Confirmed. |
| 6 | Fixed | `edition/book.py:204` | `::: illustrations` directly after a full-page art block overflows. | `Illustration index overflow` with one entry. Confirmed. |
| 7 | Fixed | `edition/direction.py:65` | A 16-bit greyscale PNG aborts the whole book. | `image has wrong mode`, naming neither file nor slot. Confirmed. |
| 8 | Low-Med | — | `restyle` rejects the bundled styles on the bundled document. | `restyle examples/soundings.json --style soundings` → `style_fit` +19.6pt. Winter and press also fail. Confirmed. |
| 9 | Med | `flow.py:12-14`, `:113` | `flow` accepts 160,000 characters but caps output at 64 pages, so its own limit is unreachable. | 144,500 characters → `page_limit`. Confirmed. |

## 2. Broken for agents: the MCP layer

These matter most, because agents are the main users.

| # | Sev | Where | Defect |
|---|---|---|---|
| 10 | Fixed | `server.py` (all tools) | `LayoutError` is never caught, so agents receive plain message text with no `code` or context. A `stale_revision` error loses its `actual` revision, which is the information needed to recover. Pydantic errors arrive as raw text with links to the pydantic docs. Confirmed. |
| 11 | Fixed | `server.py:139-141`, `operations.py:23` | There is no "current" document. Two edits from the same base revision both succeed, and the second silently drops the first. The stale check only compares against the document passed in, so it proves nothing. Confirmed. |
| 12 | Fixed | `output.py:113`, `server.py:154-178` | `layout_preview` and `layout_export` refuse any document with errors ("Resolve errors before rendering"). An agent cannot see an overset or colliding page, which is when it most needs to. Confirmed. |
| 13 | Fixed | `cli.py:299-301`, `server.py:135,150,158,170` | `mcp --source` passes no root, so a document with linked images inspects fine in the CLI but fails over MCP with `asset_path`. Confirmed. |
| 14 | Fixed | `operations.py:47-51` | Guarded edits cannot add or remove pages, items or stories, and cannot change title, size or bleed. Every structural change means resending the whole document. |
| 15 | Fixed | `server.py` | The edition (book) pipeline has read-only MCP tools (inspect, preview, diagnose, critique), but there is no build or export tool. An agent cannot produce a finished illustrated book over MCP. |
| 16 | Fixed | `server.py:114-115` | `layout_read` returns the raw document for `kind="document"`, but `{revision, value}` for every other kind. |

## 3. Crashes and misleading errors

| # | Where | Defect (all confirmed) |
|---|---|---|
| 17 | Fixed · `edition/type.py:133-147`, `cli.py:504-525` | CFF/PostScript-flavoured `.otf` fonts, which covers most professional book faces, crash with a raw `TTFError` traceback (exit 1). Non-font files do the same. |
| 18 | Fixed · `cli.py:518-527` | `register` with an unreadable PDF crashes with a `PdfiumError` traceback. |
| 19 | Fixed · `typography.py:74-91` | A missing glyph stops the whole compose with no page or item id, so `inspect` returns no report at all. The display faces lack about 300 characters that the copy check accepts (for example Ĉ), and the error claims `unsupported_cluster`. |
| 20 | Fixed · `typography.py:42-56`, `flow.py:17-22` | Common manuscript characters are rejected: no-break space, tab, old-Mac `\r`, and trailing spaces. |
| 21 | Fixed · `operations.py:79-81` | One invalid height (for example `-5`) aborts `fit` entirely instead of being scored as a failed candidate. |
| 22 | Fixed · `cli.py:518-528` | Program bugs (`TypeError`, `KeyError`, `IndexError`) are reported as user `input` errors, which hides real defects. |
| 23 | Fixed · `edition/presscheck.py:159-160` | PDF/X-4 `press-check`/`print-job` always reports `independent_page_count` when the external pdfnative tool is missing, rather than saying the validator is unavailable. |
| 24 | Fixed · `edition/editor.py:207` | The live server sends no HTTP response for errors outside its caught list (curl exit 52). `designer.html:363` calls `.json()` on HTML error bodies. |
| 25 | Fixed · `edition/plates.py:139` | `mapspread` without `cartouche` returns `{"message":"'cartouche'"}` (a bare KeyError). |
| 26 | Fixed · `model.py:252-253` | A 0.1 document with more than 64 pages fails with a message about items and characters, not pages. |

## 4. Gaps against the goal: a headless InDesign

These are not bugs. They are the largest distances between the project and its stated goal.

- **Two separate engines.** In progress: see [docs/18-unify.md](18-unify.md). The core JSON document (frames, threads, guarded edits, `fit`) and the edition pipeline (Markdown to illustrated book) share fonts but not a model. Book work cannot use the precise edit and fit loop, and freeform documents get none of the edition's tables, art direction or paragraph composer.
- **The core object model is thin.** (Tables were added in section 3, stage 3; text wrap, character styles, space before, indents and negative tracking in section 4.) There is no rotation, opacity, gradient, dash, group, layer, anchored object or style inheritance. Colours are RGB hex only, with no CMYK or spot swatches. Both rotation and opacity are rejected as `extra_forbidden`.
- **Fonts.** Both engines accept TrueType only (see #17). The core's six-face limit was lifted in section 3, stage 5: documents can name bundled or project face files.
- **Scripts.** Latin only. CJK, Arabic and emoji are rejected, with no fallback.
- **Hyphenation.** Closed in section 3, stage 1: both engines share one hyphenation module, and a core style can set `hyphenate`. See [docs/18-unify.md](18-unify.md).
- **No interchange.** There is no IDML, DOCX or ICML import or export. `docs/feature-map.csv` lists 608 InDesign topics with no implementation-status column, so there is no way to measure parity. *Partly fixed in section 5: DOCX import, IDML export with a loss manifest, and a status column in the feature map ([20-interchange.md](20-interchange.md)). IDML import is still missing.*
- **Size limits.** A freeform document is capped at 64 pages.

## 5. Project hygiene

- **No version control.** This is not a git repository. With 16 releases in one day and no history, there is no way to bisect a regression or review a change. *Fixed: the project is in git, and `.github/workflows/ci.yml` runs lint, tests and the proof check. The project is pushed to a private GitHub repository; Actions is disabled on the account, so the workflow has not run yet.*
- **Disk.** `output/books` uses 20 GB and `.local` uses 1.9 GB. `dist/` holds every wheel and zip from 0.1 to 1.1 (33 MB). *Fixed: those folders and `tmp/` were moved to the Trash in section 6.*
- `mcp.example.json` hard-codes absolute `/path/to/...` paths. *Fixed: it uses placeholders, and `kernfinch mcp-config` prints settings for the checkout it runs from.*
- The examples do not exercise the main use case. There are no images in `examples/edition`, and `examples/cover.json` points at `art/harbour.png`, which does not exist, so `wrap` fails on the shipped example. *Fixed: `examples/illustrated` has half, inset and spread art plus cover art, all at 300 ppi or more, and a test builds its interior and both covers.*

## Suggested order of work

1. Put the project under git before changing anything.
2. Add an illustrated example edition (spread, plate and half art, plus a cover) and test against it. That covers #1, #6, #7 and the `wrap` example.
3. Fix the edition measure bug (#1) and the Designer style fallback (#2).
4. Make MCP errors structured, add a current-revision check, allow previews of failing pages, pass the root, and add an edition build/export tool (#10–#15).
5. Wrap or truncate contents entries and running heads (#3), and fix the export path collision (#4).
6. Turn raw tracebacks into structured errors (#17–#25).
