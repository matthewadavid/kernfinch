# Kernfinch 2.3 · From manuscript trial to printed sample

Run unfamiliar manuscripts through the existing design process before changing any settings. Compare the same projects across releases, inspect the real output files and record observations from paper. Automatic reflow also protects subheadings from a break immediately before their first paragraph.

## Run a controlled comparison

Start with a publishing catalog. Give each book a unique ID, its project folder and a short scope note. Use a saved design to hold the recipe fixed, or a brand, template and brief to test the rules-based design process too. Save any on-device design as a recipe first.

```sh
./kernfinch trial-lock examples/publishing.json --refocus --out output/cohort.json
./kernfinch trial-run examples/publishing.json output/cohort.json --out output/trial-a
./kernfinch trial-run examples/publishing.json output/cohort.json --out output/trial-b
./kernfinch trial-compare output/trial-a output/trial-b
```

Use separate output folders and the same lock. Running twice with one installation tests reproducibility. For release testing, run once under each build and retain both build IDs. Version 2.2 predates these commands. To test that version with the same harness, run the compatibility script from the 2.3 source tree using an interpreter with the older package installed.

```sh
python tools/trial_compat.py examples/publishing.json output/cohort.json output/trial-older
./kernfinch trial-compare output/trial-older output/trial-b
```

- Keep the lock outside the projects. It records hashes of project files except hidden paths and the top-level builds directory. It pins the design or the brand and instructions, scope, book IDs and the choice to allow crop proposals. Keep source conversions, import errors and the original documents alongside the trial records. The trial starts at a valid Kernfinch project.
- Each run verifies inputs before and after composition. Each book gets an initial attempt followed by one automatic proposal. Inspect the stage and error for any failed title. A completed batch can contain failed books. Read the finished count.
- The comparison checks the recorded file hashes. It reports initial and final changed pages at 72 dpi, anchor movement, page counts, review suggestions and comparability. Pixel equality at this resolution cannot establish print equivalence. A different starting recipe deserves investigation even when the brief is the same.
- Never replace a failed attempt with a converted source. Create a separate cohort for a new scope or a fallback design. Keep measurements before and after fixes distinct. A lock exposes changes to ordinary files. It is a local record, without third-party certification.

## Inspect the physical output

Open **Production** in a publishing workspace. Use **Check the printer** to open the Letter or A4 sheet. Printing is a separate, explicit action. Select actual size, disable fitting and print one side. Check the four corner crosses, small type, line detail, tone steps and colors. Measure the horizontal and vertical rulers between the long end marks with an independent metric ruler. Both targets are 100 mm.

Use **Record device check** in the live editor. An overall visual result can be saved without a measurement. To check scale, enter the paper stock, both readings in millimetres and your tolerance. Review deviations for each axis and complete all visual checks. History is shared across the library. Read the printer, stock and date for each entry. An inkjet sheet cannot confirm commercial color, cutting, duplex alignment or binding.

```sh
./kernfinch press-sheet --paper letter --out output/device
./kernfinch press-measure output/device
./kernfinch press-measure output/device --record output/device/measurement.json
```

The kit includes a PDF and a blank JSON form. Complete the form before using the last command. Leave numeric values null for a visual-only observation. The command checks the exact sheet, preserves the readings and reevaluates the ledger. The MCP tool `layout_edition_press_sheet` creates a kit under the configured edition root or reads an existing one. It does not print or enter observations.

## Resolve a bleed shortage

```sh
./kernfinch bleed-fit project design.json --profile kdp > proposal.json
```

The command and `layout_edition_bleed_fit` return the original recipe, proposed design, affected pages, displacement and remaining blocked pages. The proposal uses surplus pixels on the opposite side of a single full-page image. It keeps the image size, resolution and frame fixed. Review the crop at both edges. A change of focus can affect important details. The operation leaves the project untouched.

The command supports the KDP and Ingram three-edge profiles. It skips locked, reused, masked, explicitly focused and unsupported art. It requires a clean recheck of the new coverage, extent, references, table positions and visual suggestions. If any page remains blocked, keep the interior withheld and request more original artwork. Low resolution still requires higher-resolution originals.

## Inspect a bound proof

```sh
./kernfinch proof-check output/my-library/books/estuary/000001
./kernfinch publishing-check output/my-library
```

Every new paperback profile reopens the serialized wrap and available interior. The checks cover file hashes, page count, page units, rotation, trim, media, crop, bleed, annotations, spine geometry and the ticket identifier. Review any printer warnings separately. Check current templates and stock-specific measurements with the printer.

Keep the inspection ticket outside the book. Match it to the delivered files and physical sample. Follow the bound-copy procedure in [the 2.2 proofing guide](33-proofing.md). A different sample ID cannot clear an earlier failure. Each sample retains its full history. A reinspection with the same ID supersedes its previous status for that print pair. A new revision starts without inspections. Catalog verification recalculates recorded outcomes. No file check, device record or sample status orders a proof or authorizes production.
