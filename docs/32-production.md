# Kernfinch 2.1 · Book production

Start with a saved 2.0 catalog or create a local library. The [publishing guide](31-publishing.md) describes the catalog, revision history and InDesign workflow. Existing editions retain their original covers and composition until you opt into changes.

```sh
./kernfinch publishing examples/publishing.json --out MyLibrary --live
./kernfinch publishing-check MyLibrary
./kernfinch publishing-open MyLibrary
```

Close the editor with Control-C before reopening. Keep the project, generated proofs, font information and linked assets private.

## Test a repair before keeping it

Open a book and choose **Review → Test automatic repairs**. The review list describes the saved proof. The test measures the current draft, including unsaved changes. Inspect the proposed changes and choose **Preview on spread**. Use Reset to discard the draft or **Build revision** to retain a new edition. Restoring an earlier revision from History creates a new copy. Building a revised proof requires a fresh native check if you want an InDesign return.

The agent tool `layout_repair_design` takes a design object. The equivalent command writes a JSON proposal to standard output.

```sh
./kernfinch repair-layout examples/edition MyLibrary/books/estuary/000001/design.json > proposal.json
```

Use the catalog's book ID in place of `estuary` for another project. The proposal includes `original`, `design`, counts before and after, trials, changes and, on success, the page and category of each resolved finding. An applied proposal changes only the returned design. No source or saved proof is overwritten.

Kernfinch tests contents numerals, subject-safe picture edges, paragraph keeps, line spacing, story measure and the distribution of long stat blocks. Up to five candidates can run. Long books may take several minutes. Every candidate is recomposed and rendered. It must reduce suggestions without adding another page and category pair. Checks include source coverage, page count, reference targets, outline, table rows, illustration pages, spread locks and split-paragraph fragments. Rejected trials leave the previous design available. Review the actual pages for meaning, pacing and print legibility.

The visual reviewer now measures contrast against the selected imprint paper. On tinted stock, an older density reading can disappear and a previously masked short page can emerge even with exactly the same pixels. Reopen the old design in the new engine for an equivalent comparison. This is a reduced-resolution heuristic, separate from physical ink coverage and printer preflight.

## Edit a threaded section

In **Spread**, enable **Flowing text frames**. Use the upper handle to move or the lower one to resize. Click a handle to choose its page, or enter dimensions and select **Reflow**. Coordinates are points inside trim. The horizontal offset runs from the binding and mirrors on left pages. Blank leading inherits the section style. **Inherit frame** removes that override.

The frame belongs to one eligible section and applies across its chapter and continuation pages. Editing may change pagination. Check the preview for new page counts and moved references. Lock approved spreads first. Fixed panels, special sheets and manually joined sections retain their own layouts. Page labels and rules remain separate margin components.

An agent can provide the same values in `edits.stories` keyed by heading ID. A single paragraph can use `paragraph_leading` keyed by source ID. `toc_pt` sets chapter numerals and `balance_stats` requests complete-entry splits by physical page. Generate a new revision when changing an existing signed recipe. Avoid reusing the old checksum.

```json
{
  "stories": {
    "ebb": {"x": 80, "y": 70, "w": 330, "h": 565, "leading": 17}
  },
  "toc_pt": 7.3
}
```

## Direct the cover

In **Production**, choose a treatment, set the title scale, capitalization and imprint line, then **Preview cover**. The preview renders the draft paperback. Saved PDFs change only on build.

| Treatment | Composition |
| --- | --- |
| Classic | The 2.0 plate, type or orbit motif |
| Atlas | Complete framed illustration for maps and diagrams |
| Arch | A focal crop behind an arched mask |
| Panorama | A wide illustrated band |
| Poster | A large upper plate above a bold title |
| Celestial | A vector star field, planet and orbits |
| Rosette | An initial within a variable number of petals |

Use a project asset ID for the four illustrated treatments. Focus X and Y run from zero to one, starting at the top left. They apply where the artwork extends beyond the crop. Check actual placement resolution for each binding. Preview the title in the chosen face and inspect folds and barcode clearance. Use the binding schema for supported ranges.

## Make paperback profile proofs

Select profiles in Production or add this binding object to a catalog book. You can also pass the object as a file to `editions --binding` or through `layout_editions`.

```json
{
  "treatment": "celestial",
  "title_scale": 1.05,
  "uppercase": true,
  "profiles": ["bookvault", "kdp", "ingram"]
}
```

Each profile writes a wrap and, when there is enough bleed, a separate interior under `production/printers`. The saved specifications in `production/production.json` include dimensions, issues, checked page counts and file hashes. The profile interiors remove interactive annotations, retain trim coordinates and check output MediaBox, CropBox, BleedBox and TrimBox on every page. A wider paper background can be rendered from source. A colour band placed at the edge of the page runs on into the bleed. If edge artwork lacks bleed, Kernfinch withholds that interior, and a case or jacket job for the same printer waits with it. Extend the artwork, recompose at the required bleed and inspect the crop.

| Profile | Geometry used for this proof |
| --- | --- |
| [BookVault full bleed](https://help.bookvault.app/hubfs/Guide%20To%20PDFs%20-%20Digital%20Version%20.pdf?hsLang=en#page=5) | 3 mm on four edges. Confirm stock and spine against the printer template. |
| [KDP paperback](https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6) | 0.125 in on the top, bottom and outside. The text check uses page-count-dependent inside margins. The [premium color calculation](https://kdp.amazon.com/en_US/help/topic/G201953020) uses 0.002347 in per page and suppresses spine text below 80 pages. Confirm the [specific trim limit](https://kdp.amazon.com/en_US/help/topic/G201834180). |
| [IngramSpark perfect bound](https://www.ingramspark.com/hubfs/downloads/file-creation-guide.pdf) | 0.125 in on the top, bottom and outside. Omit spine text below 48 pages. Confirm the template and final page count. |

All three are **local design proofs**. No upload, purchase, proof approval or printer validation occurs. The profile checks cover paperback geometry and selected production constraints. A selected profile preserves the requested trim and never inserts pages. Check custom trim eligibility, stock, minimum and maximum extent, spine, color space, output intent, barcode, safe areas and the latest vendor template before submission. The generic case and jacket proofs still require bindery dimensions. An excerpt cannot establish the final spine.
