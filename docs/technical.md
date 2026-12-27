# Technical guide

Everything behind `kernfinch make`: the editors, the checks, the JSON documents and the server for agents. Run the commands from a copy of the project with `./kernfinch`. With an installed Kernfinch, leave out the `./`.

What changed in each release is in the [changelog](changelog.md).

## Designer

Edit a book in one workspace, compare proofs, fit difficult paragraphs and export a complete PDF. Learn a series style from multiple volumes, score paper and framing changes, or edit comic panels and speech balloons. Use a separate print profile and an independent PDF/X structural check for each component.

```sh
./kernfinch edition examples/edition --out output/first
./kernfinch designer examples/edition --edition output/first --out output/designer
./kernfinch live examples/edition --editor output/designer
```

See the [production guide](14-release.md) and [printer profile example](../examples/print-profile.json). Local edition data and private benchmark files stay outside the software package.

## Identity and spread editing in 0.9

Infer a style from a text PDF, set publisher and series defaults, and review exceptions for a book, chapter, table or character sheet. Compare page turns, lock an approved pair and draw protected areas on artwork. Inspect shifted words on the proof, including changes inside a page. Comic pages now support vector speech balloons with live text.

```sh
./kernfinch edition examples/edition --out output/estuary
./kernfinch extract-style output/estuary/interior.pdf --root examples/edition --out output/identity
./kernfinch spreads examples/edition --pages 2 --out output/turns
./kernfinch live examples/edition --editor output/turns
```

See the [0.9 guide](13-identity.md) for the full workflow. Install Poppler to inspect PDF text. The compositor works locally.

## Style Studio in 0.8

Create a reusable book style, test it against six native treatments and verify the fonts and type settings across a series. The new facing-page composer tests paragraph breaks and checks that linked destinations stay in place. The image review measures binding and fade risks. Compare proofs word by word or trace a manuscript passage back to the PDF.

```sh
./kernfinch style-studio examples/edition --pages 1,3,4 --out output/library
./kernfinch live examples/edition --editor output/library
./kernfinch edition examples/edition --style copper --out output/literary
./kernfinch styles winter > my-style.json
```

The [style guide](12-styles.md) covers JSON styles, CLI and MCP workflows, panel pages and word review. The offline gallery lets you browse native samples and save styles. The local server recomposes pages and exports the full reading PDF.

## Design studies in 0.7

Compose three complete editions, then compare the pages and review notes in a local gallery. The engine adjusts spacing on chapter openings, protects picture subjects, wraps paragraphs around irregular silhouettes and sets mixed-style captions with native small capitals. A local critic checks the rendered pages alongside the typography and image reports.

```sh
./kernfinch explore examples/edition --out output/studies --start 4
./kernfinch critique examples/edition --page 3
```

Open `output/studies/index.html` to compare the designs. For an agent, use `layout_edition_directions` to obtain the patches and `layout_edition_critique` to inspect a proposed design. See the [design guide](11-design.md) for examples and limitations.

## Proof review and repair

The compositor can rebalance word spacing, repair isolated lines, soften illustration edges and register artwork against an optional reference proof. The editor and the new `layout_edition_review` MCP tool check an edit for changes elsewhere in the book. If a proposed correction passes a second composition, you can apply it or keep your own settings.

```sh
./kernfinch review examples/edition
./kernfinch review examples/edition --design examples/columns.json
./kernfinch diagnose examples/edition --page 3
```

See the [review guide](10-refinement.md) for controls, limits and reproducibility.

## Visual editor and art direction

Choose illustration roles by aspect ratio and resolution, direct the crop, fit a caption to the artwork, or adjust a table in the [visual editor](09-direction.md). The same design edits work in the CLI and over MCP. Use a fresh output directory for each build.

```sh
./kernfinch edition examples/edition --out output/reading
./kernfinch direct examples/edition --page 4 --design examples/columns.json
./kernfinch editor examples/edition --edition output/reading --out output/editor --page 4
./kernfinch live examples/edition --editor output/editor
```

The last command opens a local session. Save a design file to keep the changes, then stop the server with Control-C. For offline editing, open `output/editor/index.html` directly. The [guide](09-direction.md) also explains the three-edition proof viewer and migration from earlier projects.

## Paragraph composition and color management

Native book production now supports paragraph-wide line breaking, optical punctuation, measured initials and a page review queue. Existing version 0.3 designs keep their previous composition defaults. Use the [0.4 guide](08-composition.md) to compare editions, inspect the resulting typography and export profile-managed PDF/X-4 candidates.

```sh
./kernfinch diagnose examples/edition --page 3
./kernfinch diagnose examples/edition --page 3 --design examples/quality.json
```

For CMYK export, set `ICC` to a local printer profile. These commands build and recheck the example.

```sh
./kernfinch press examples/edition --icc "$ICC" --out output/press
./kernfinch preflight output/press/interior.pdf --icc "$ICC"
```

## Compose an illustrated book

Use the [annotated manuscript](../examples/edition) and [design rules](../schemas/design.json) to generate a verified interior and a source-to-page report. The separate `wrap` command builds paperback and case proofs from [cover copy](../examples/illustrated/cover.json), linked art and binding dimensions. [examples/illustrated](../examples/illustrated) is a short book with a half-page picture, an inset, a two-page spread and a cover, all at print resolution: `./kernfinch edition examples/illustrated --out output/illustrated` and `./kernfinch wrap examples/illustrated --out output/illustrated-wraps` build it. The native edition command handles facing art, live captions, repeated table headers, style runs, page references and balancing. No external templates are required.

```sh
./kernfinch edition examples/edition --out output/estuary
./kernfinch mcp --edition-root examples/edition
```

Use `layout_edition_diagnose` for a review queue, `layout_edition_inspect` for measurements and `layout_edition_preview` for a PNG with temporary design changes. [The native production guide](07-native.md) explains the project structure, fitting controls and checks.

## Make a book from JSON

Start with the [book manuscript](../examples/chapters.json) and [schema](../schemas/book.json). Run the commands below with uv from this directory. The [production guide](06-production.md) covers illustrated chapters, mirrored margins, linked contents, checked page references, and edition comparisons.

```sh
./kernfinch book examples/chapters.json --out output/chapters --previews
./kernfinch inspect output/chapters/layout.json --page 3 --detail
./kernfinch export output/chapters/layout.json --out output/replay
./kernfinch compare output/chapters/proof.pdf output/replay/proof.pdf --out output/review --lock
```

Open the resulting review directory’s `index.html`. The local production study and book assets stay outside the source distribution. For a chaptered book over MCP, submit the same JSON object as `spec` to `layout_book`.

## In a terminal

Use a recent uv and Python 3.13. The shell launchers use the project's lockfile and create environments in `~/.cache/kernfinch` by default. On a Mac with uv installed in the user's bin folder, ensure that folder is on the launching client's PATH. Run from this directory. Cached installations can run offline with `UV_OFFLINE=1`.

```sh
./kernfinch --help
./kernfinch new
./kernfinch schema
./kernfinch schema batch
./kernfinch inspect examples/soundings.json --page 2 --detail
./kernfinch export examples/soundings.json --out output/first-proof --previews
./dev python examples/repair.py
```

For a new publication, use a fresh path for every redirection. The two designs are `book` (6 × 9 in) and `journal` (7.5 × 10 in). Plain text uses one paragraph per nonempty line. Any line ending is accepted. A blank line separates paragraphs. Tabs and repeated or edge spaces become single spaces. A no-break space keeps two words on one line. Unsupported scripts raise errors. A character the chosen font lacks is reported as `missing_glyph` with its page and item, and the rest of the document is still measured.

```sh
./kernfinch flow examples/manuscript.txt --title 'A road under the sea' --design journal > first-journal.json
./kernfinch export first-journal.json --out output/first-journal --previews
```

Run `uv build --wheel` to make an installable wheel in `dist/`. A wheel installation requires compatible dependencies. Prefer the lockfile for reproducibility. The source folder also works under `uv run --locked kernfinch` on a filesystem that supports normal virtual environments.

## Authoring contract

- See the [starter](../examples/starter.json) and [schema](../schemas/document.json). All measurements are points, 72 per inch. Positive x runs right and positive y runs down from top-left trim. Page art may extend into bleed. Text frames must stay inside trim. A page paints its parent items first and then local items in array order. Use unique item IDs throughout the source.
- Styles address the bundled faces `display`, `displayItalic`, `roman`, `italic`, `semibold`, `mono`. Choose size, leading, named color, tracking in points, paragraph space after, and alignment left, center, right or justify. A label is one line. The tokens `{page}` and `{pages}` expand in labels.
- A story consists of styled paragraphs. Thread its frames with explicit order 1 through N, independent of page and paint order. Frames support columns and gutter. Inspect uses 1-based page, paragraph and column numbers. The word interval [start, end) is zero-based within the paragraph. An overset issue identifies the next word and how much remains.
- Rectangles and ellipses use a bounding box. Path points are fractions of that box between zero and one. Filled paths require a closed polygon. Linked PNG and JPEG files use `src` under the source directory, `alt`, `fit` of cover or contain, and optional `focus_x` and `focus_y` between zero and one. Keep a new revision beside its linked assets. Only the local CLI resolves image paths.
- Use `inspect` after every change. The source revision is a canonical SHA-256 of the validated document including defaults. The build identity additionally includes engine version, fonts, packages and linked assets. Never use a source revision alone to approve output after assets change.

## Editing loop

1. Run `./kernfinch inspect examples/soundings.json`. Get the revision from the response. The checker returns exit 2 for errors and still provides useful structured feedback.
2. Write a [batch](../schemas/batch.json) using that revision. Each change has an `op` (default `set`), a `kind` and an ID:

   - `set` makes shallow property updates to an item, style, story, page or colour, or (with `kind: "document"` and no ID) changes the title, width, height or bleed.
   - `add` creates a page, item, story, style, colour or parent from `value`. Items go `into` a page or parent ID.
   - `remove` deletes one.
   - `move` reorders pages, or moves an item to another page or parent.

   Pages and items take `before` or `after` a sibling ID, and go at the end otherwise. A batch is applied as a whole: if the result is not a valid document, nothing changes and the error is `edit_result` with the problems listed.
3. Run `./kernfinch edit examples/soundings.json change.json`. It prints a structurally validated **candidate** on stdout. Capture successful output in a fresh file. It may still overflow. Always check exit status before saving or replacing anything. The CLI does not write to the source.
4. Run `./kernfinch fit candidate.json last 125 160 188 220 275`. It ranks clean fits by issue count and then absolute change in height. If none fit, the recommendation is null. Apply the recommended batch against that candidate, inspect the result, then export to a new directory. [The repair demo](../examples/repair.py) automates the full loop.

```json
{
  "revision": "3fca2598b01aebc6e7b757f07cb9327fb4bcdf20057b99b714dd61e6182885ed",
  "edits": [{"kind": "item", "id": "last", "set": {"h": 100}}]
}
```

## MCP

`./kernfinch mcp-config --source FILE --edition-root FOLDER` prints client settings with this checkout's absolute paths; [mcp.example.json](../mcp.example.json) shows the shape. The client starts the launcher with `mcp` and optional `--source FILE`. With that argument, first call `layout_inspect` with no arguments. Without it, call `layout_new` for a template or `layout_flow` with text, title and design. Use `layout_schema` when authoring. Pass a complete document, a recently returned revision string or the preloaded string `source` in the document parameter.

With `--source`, revisions and the edit history are kept in `.kernfinch/revisions` beside the file. Several servers can use the same folder at once, for example two agents working on one document. Each sees the other's edits, and an edit to a revision that was already edited is refused with code `superseded` and the newest revision. `branch: true` starts a second line from an older revision, and `layout_history` lists the other lines under `branches`. Use `--history` for another folder or `--no-history` to keep them in memory only.

Every failed call returns `{"ok": false, "error": {"code", "message", ...}}`. `schema` means an argument, or a setting in one of the book's files, is missing or of the wrong kind. `issues` names it, and `file` says which file. `input` is a file or value that cannot be read. `internal` is a fault in Kernfinch, with the place it happened. Tools that work on a book are listed only when the server starts with `--edition-root`.

Paragraph styles take `before`, `indent`, `left` and `right`; pictures and shapes take `wrap` to push text aside; `char_styles` with paragraph `spans` change face or colour within a paragraph. See [docs/19-typesetting.md](19-typesetting.md). `layout_import_docx` fills a story from a Word file and `layout_export_idml` returns an IDML package for InDesign, each with a list of what was left out; the CLI has `import-docx` and `export-idml`, which also takes a book folder (`layout_edition_idml` over MCP). With `--edition-root`, `layout_edition_import` adds a Word file to the book as a chapter. See [docs/20-interchange.md](20-interchange.md). Use `layout_read` for one object or the full editable source. `layout_fonts` lists the face files a document can use: the bundled ones and any in a `fonts/` folder under `--root`. Add one as a font and set a style's font to its key. It always returns `{revision, value}`. Use `layout_edit` for guarded changes and `layout_fit` for suggestions. `layout_preview` returns a PNG page, even when the page still has errors, so an agent can see an overset or colliding page. `layout_export` returns the checked PDF as an embedded resource. A document with errors exports only with `draft: true`, and the PDF is marked as a draft. Failed calls return JSON with an error `code` and its context, as the CLI prints it. Edit the newest revision: an edit to a revision that was already edited fails with `superseded` and names the current revision, unless you pass `branch: true`. Linked images resolve under `--root`, which defaults to the folder of `--source`. With `--edition-root`, `layout_edition_build` writes the finished interior PDF to a new folder under the project's `builds/` directory. With `--source` or `--root`, every revision and the edit history are stored in `.kernfinch/revisions` in that folder, so they survive a restart. Use `--history` for another folder or `--no-history` to keep only the eight most recent revisions in memory. `layout_history` shows what a revision was edited from and which revision is current. With `--edition-root`, `layout_edition_files` lists or reads the manuscript and settings files with their SHA-256, and `layout_edition_write` changes them against those hashes. All changes in one call are written together, and if the book can no longer be composed they are put back. Each write is recorded: `layout_edition_history` lists project revisions and `layout_edition_restore` undoes or redoes. `layout_edition_fit` tries design settings in memory against a page-count goal and ranks the smallest change that meets it. The client saves artifacts. Archive the source, linked assets, report and PDF together.

A useful agent request is “Inspect the supplied publication. Keep all copy, styles and art fixed. Change the last story frame to 100 points tall. Explain why the proof fails. Try heights 125, 160, 188, 220 and 275. Apply the smallest valid change. Show page three and return the recovered source and PDF.”

## Development

```sh
./dev pytest -q
./dev ruff check
./dev python tools/check_proof.py
./dev python tools/review.py
uv build --wheel
```

The proof check also needs qpdf and Poppler. The optional project reader rebuild needs Pandoc. The proof check is deliberately strict about fixture hashes on the recorded dependency set. The specimen generator prints JSON with `./dev python examples/soundings.py`. It creates editable geometry and story content using no external images. [Third-party notices](../THIRD_PARTY.md) cover bundled type and linked software.

Use Kernfinch with trusted local projects. The default output is an RGB proof. CMYK candidates from `press` still need independent PDF/X validation and printer approval. Set `KERNFINCH_TEST_ICC` to a CMYK printer profile to exercise the optional press tests on machines without a recognized system profile. Read the [production boundaries](06-production.md) before use.

## All guides

[What is new in 3.7](54-release-3.7.md) · [3.6.1](53-release-3.6.1.md) · [3.6](52-release-3.6.md) · [3.5](51-release-3.5.md) · [3.4.5](50-release-3.4.5.md) · [3.4.4](49-release-3.4.4.md) · [3.4.3](48-release-3.4.3.md) · [3.4.2](47-release-3.4.2.md) · [3.4.1](46-release-3.4.1.md) · [3.4](45-table-kits.md) · [3.3](44-revising-proofs.md) · [3.2](43-production-review.md) · [3.1](42-digital-proofs.md) · [3.0](41-composition-studio.md) · [2.9](40-production-controls.md) · [2.8](39-binding-and-references.md) · [2.7](38-production-review.md) · [2.6](37-production.md) · [2.5](36-page-proof.md) · [2.4](35-full-books.md) · [2.3](34-validation.md) · [2.2](33-proofing.md) · [2.1](32-production.md) · [2.0](31-publishing.md) · [1.9](30-template-builder.md) · [1.8](29-template-library.md) · [1.7](28-brand-studio.md) · [1.6.1](27-native.md) · [1.6](26-release-1.6.md) · [1.5](25-release-1.5.md) · [1.4.1](24-release-1.4.1.md) · [1.4](23-release-1.4.md) · [1.3](22-release-1.3.md) · [1.2](21-release-1.2.md) · [Kernfinch 1.1](15-kernfinch.md) · [Agent evaluation](17-agent-eval.md) · [Unifying the engines](18-unify.md) · [Audit of what is broken](16-audit-broken.md) · [1.0 Designer and production guide](14-release.md) · [Identity and spread editor](13-identity.md) · [Style Studio](12-styles.md) · [Design studies](11-design.md) · [Proof review and repair](10-refinement.md) · [Visual editor and art direction](09-direction.md) · [Composition and CMYK](08-composition.md) · [Native illustrated books](07-native.md) · [Book production](06-production.md) · [Offline project reader](../Kernfinch.html) · [Soundings PDF](../output/pdf/soundings/proof.pdf) · [Original 0.1 build report](05-build.md)

[Research](01-research.md) · [First plan](02-initial-plan.md) · [35-point audit](03-audit.md) · [Revised plan](04-plan.md) · [608-topic scope](feature-map.csv)
