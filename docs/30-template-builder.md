# Kernfinch 1.9 · Template Builder

Start with a book, describe the design, and recompose it locally. The builder uses the same edition engine and IDML path as the Template Library. No existing project changes until you explicitly apply a design.

## Open the builder

Run these commands from the Kernfinch directory. Use fresh output folders.

```sh
./kernfinch template-create examples/edition "Two column adventure with a rail opener, indexed pages and gutter 12 pt" --brand emberkeep > design.json
./kernfinch template-builder examples/edition --design design.json --out Workspace --live
```

Choose a template and imprint. Drag the green margin handles to change the text area, or change the regular and literary margins separately in the inspector. Set the guide count and snap step in points. Set the actual prose column count and gutter under Chapter & title. The existing composition restrictions on wide blocks still apply. Chapter and title controls also offer per-section layouts.

Select a parent component to move or resize it. Arrow keys move a point at a time. Add running text, book and section titles, page numbers, imprint names, rules or short labels. A new part goes to the first free place in the header or footer band, and the page says so when there is none. Parent pages can apply to left pages, right pages, chapter openings or continuations. The same component ID can occur on multiple parents. Left pages mirror the placement and alignment unless you clear Mirror. Parent elements stay in the header and footer bands. The flowing story occupies the central measure. InDesign exports the placed instances as editable page objects.

**Recompose** refreshes the proof. **Proof** hides the editing guides. The movement count in the builder compares with the brand alone. Use an archived report for release comparisons. Recheck text, folios, notes, links and art after changing the grid. Save design writes the current settings. Save new revision records the parent checksum and increments the version. Undo and redo are local to the session. A change to the manuscript invalidates the live proof.

Run `./kernfinch live examples/edition --editor Workspace` to reopen a local workspace. The offline HTML also works for arranging and saving a draft. Proofing, generation and revision checks use the local server. The workspace embeds a proof page, project metadata and brand data, so keep it private.

## Generate a layout

Local rules understand common book families, running styles, one or two columns, opening treatments, alignment and numeric measurements. Use phrases such as “inner margin 22 mm”, “gutter 14 pt” and “top margin 70 pt”. The rules also know the [parts that set the layouts apart](29-template-library.md#what-sets-the-layouts-apart), as in “framed boxes”, “banded tables”, “card stat blocks” or “framed pages”. The rules provide deterministic defaults. The name of a template chooses it, and a size can come before or after its name, in points, millimeters, centimeters or inches. The selected template and inspector show the resolved choices. The rules do not understand everything a brief can say. The builder and `template-create` list the parts they did not understand, such as “3 columns”, so you can set those yourself.

On a supported Mac with Swift and Apple Intelligence available, choose **Apple Intelligence** in the editor or add `--engine apple` to template-create. The bundled Swift script sends the brief and template names to the on-device model. It creates a structured proposal for an interior. Explicit settings in the brief take precedence. The command reports unavailable models. Use local rules as a separate option. Save the proposal because model responses can change across systems.

An MCP client can use `layout_template_builder` and `layout_template_reference` with an edition root. Each returns the design under `design`. Pass that to `layout_edition_template` for review or publishing. `layout_template_builder` also lists the parts of the brief it did not understand under `ignored`. A structured builder object can supply custom page components and grids. Use `./kernfinch schema template` for the full contract.

## Study an existing publication

```sh
./kernfinch template-extract output/pdf/soundings/proof.pdf --root examples/edition --brand starfall --out Study
./kernfinch template-builder examples/edition --design Study/design.json --out StudyEditor --live
```

Use a portrait, live-text PDF, IDML package or INDD document. PDF inspection needs Poppler. Native INDD inspection uses InDesign on macOS to export a temporary copy. The MCP reference tool accepts project-local PDFs and IDML only.

Study/design.json is reusable. Study/evidence.json records measured and estimated properties, source fingerprint, type and trim. Extraction estimates margins and column structure from up to 64 pages or spreads and reads available styles. A supplied brand takes precedence over inferred colors and fonts. The project controls trim and local font sources. Verify measurements, type substitutions, complex transforms, decorative assets and line breaks. Image-only pages cannot provide reliable typography. Extraction is a starting point for a fresh composition.

From a PDF, the copy also gets these:

- **The color of the paper.** A paper with a texture gives its middle color, not the texture. A book with dark pages gets white pages, and the evidence says so.
- **The layout.** Kernfinch looks at the chapter openings, the line below the title, the heads, the page numbers and the page edges. If a stock layout has all of these parts, the copy uses that layout, with its boxes, tables and stat blocks. If none has, the copy uses only the parts that the pages show. `layout` in evidence.json lists the parts and the number of pages behind them. `--base` chooses a layout by name instead.

The PDF needs a few pages of running text and chapter openings, and one page of the book on each page of the file. Kernfinch does not recognize boxes, tables or stat blocks by themselves. From an IDML or INDD file, only the type, colors, margins and columns are copied, and the pages are white. Export a PDF from InDesign to copy the paper and the layout too.

## Build a family

```sh
./kernfinch template-build design.json examples/edition --family --idml --out Family
./kernfinch check-template Family
./kernfinch template-builder examples/edition --design Family/supplements/cover/design.json --sheet Family/supplements/cover/sheet.json --out CoverEditor --live
```

A family includes the interior, a front cover, a campaign hero and a square announcement. Metadata supplies draft copy and the imprint supplies identity. Choose final art and review copy. The front cover, the hero and the square share one drawing until you supply art. See [Covers without artwork](29-template-library.md#covers-without-artwork). Drag or resize named text and image frames in the sheet editor. Only the frames that you moved are saved. The others follow the title, the imprint and the arrangement. Save the sheet values alongside the design. Use template-build with `--sheet` to render them. For an explicit set, supply `--supplements` in place of `--family`, as below. Each named sheet also accepts an optional builder object containing frame overrides. Fixed decorations, trim constraints and fold geometry remain template controlled. Use `--native` for a local InDesign return.

To change the wording or drop a sheet before building, print the family's draft sheets, edit them, and build from the edited file. The design needs an imprint, from `--brand`, and an interior template.

```sh
./kernfinch template-family design.json examples/edition > sheets.json
./kernfinch template-build design.json examples/edition --supplements sheets.json --out Family
```

## Review and reuse

Save new revision in the editor, or run `./kernfinch template-revise design.json candidate.json > revised.json`. The previous recipe must include its checksum. Retain both files for the history.

Share layout exports a standalone JSON recipe. The equivalent command is `./kernfinch template-share design.json > shared.json`. This removes the brand payload, section assignments and revision history. Imprint labels become book labels. Check custom names and literal text before giving the file to others. Add `--brand` when deliberately attaching a new profile. The command writes locally and never sends a file.

After a reviewer has approved an exact publication, record the decision in a separate file.

```sh
./kernfinch template-approve Family --reviewer "Reviewer's name" > approval.json
./kernfinch check-template Family --approval approval.json
```

The record identifies the reviewed file manifest and recipe. A changed proof needs a new review. This is a local record of the named decision. It does not authenticate a reviewer, approve the imprint itself or grant printer acceptance. Keep trusted copies of the records. Treat the printed PDF and Adobe return as separate visual checks.
