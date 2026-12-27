# Kernfinch 1.1

Kernfinch is the new name for iLayout. The compiler, Python distribution, command line, local workspaces and MCP server now use Kernfinch. Use the existing manuscript files and project directory in place. The old command is an alias and the old project reader redirects locally. Change Python imports to `kernfinch` and point MCP to the absolute path of your new launcher. Archived proofs and releases keep their original names.

The light and reversed wordmarks, square app icon and finch mark come from the supplied kit. Workspaces embed their assets for offline use. The logo belongs to the software. It never gets stamped on a book.

## Make a proof and edit it

```sh
./kernfinch edition examples/edition --out output/sample
./kernfinch spreads examples/edition --pages 2 --out output/breaks
./kernfinch designer examples/edition --edition output/sample --spreads output/breaks --out output/desk
./kernfinch live examples/edition --editor output/desk
```

Use a new output directory for each run. Open the offline Designer to inspect the base pages, try prepared alternatives and save a draft. Live mode serves the editor on the loopback interface. Use **Recompose** to see how combined edits affect a page. **Export PDF** builds the entire reading edition. Check the revised proof before approving it.

## Type, letters and baselines

With a version 1.1 design, optical composition can look for a stronger ending at the same line count. It tries an additional path for unusually short endings or flagged spacing when rhythm, optical alignment and expansion are enabled. The second path has to improve the warning count or the ending within a bounded spacing cost. Some paragraphs still need an editor. Check the number of hyphens as well as the last line.

A baseline grid is optional. A value of zero disables it. A grid of 4–26 points can move an eligible paragraph down to the next baseline within the tolerance and available space. A line that would overflow stays on its original baseline. See `baseline_fits` in the edition report. Set the grid to the body leading for continuous alignment.

For a letter or note, select its page, open **Style** and adjust the writing controls. The following project settings target a handout with the anchor `letter`.

```json
{
  "version": "1.1",
  "refine_endings": true,
  "baseline_step": 14.2,
  "baseline_tolerance": 0.6,
  "writing": {
    "letter": {
      "face": "i", "size": 14.5, "leading": 23.2,
      "title": 22, "title_leading": 37,
      "before": 12.45, "after": 0, "indent": 16,
      "offset": 4.86, "align": "justify"
    }
  }
}
```

Supply a licensed TrueType font inside the project's `fonts` directory, set `hand_font` to its filename and select `hand` to use a handwriting face. No handwriting is synthesized. Fixed forms and annotated layouts have separate placement rules. Review the proof for legibility and safe margins.

## Choose a page break

Each edition includes a critique of facing pairs. The reviewer checks heading contrast, flagged spacing, paragraph splits, empty paper, ink distribution and the last baselines. An illustrated or sparse opening can have intentionally unequal fill. Only comparable text pages pay the balance penalties. The numbers rank local alternatives and have no absolute quality scale.

Use **Spreads** to review the base and prepared alternatives. A star identifies the suggestion. It must preserve the page count, anchor destinations, table and art placement, outside pages and source coverage. A new break must reduce the penalty by at least one point without increasing heading or spacing penalties. A lock checks the chosen pair after reflow. An odd starting page describes a page turn.

Agents can use `layout_edition_critique` for the book or `layout_edition_spread` for a specific pair. Inspect the suggested option, alternatives, rejection reasons and fingerprint before applying a change.

## Learn a house style

```sh
./kernfinch learn book-a.pdf book-b.pdf --name "Field library" --root examples/edition --out output/house
./kernfinch edition examples/edition --design output/house/design.json --out output/house-proof
```

Choose two to twenty distinct, text-based PDFs. Each book receives one vote. Check the inferred trim, leading, body and small type sizes, initial treatment, folio placement, palette and face match in `evidence.json`. A tied measurement keeps a fallback. Review inferred values and defaults before adoption. The references do not supply font files or license rights.

| File | Use |
| --- | --- |
| style.json | Load the editable full style in Designer or Style Studio. Earlier `ilayout.style/1` files are accepted. |
| series.json | Try the conservative series palette. |
| design.json | Apply a broader override to the project used during learning. Review existing approvals and exceptions. |
| system.json | Start a separate project with proposed physical sizes and no source book exceptions. Link the intended fonts there. |
| evidence.json | Inspect measurements, votes, fallbacks and reference hashes. |

Test a long table, an illustrated opening, an ordinary spread and a letter. Compare the resulting page count and breaks before locking the system.

## Keep citations usable after reflow

Add a `locators` object to `manuscript/book.json`. A mapping such as `{"old-42":"chapter:17"}` targets the source block on line 17 of chapter.md. Place `{{page:old-42}}` in prose or a page finder table to insert its composed page. The compiler rejects missing blocks and duplicate labels. Edits made through Kernfinch move these line numbers with their text. Edits made in another program do not, so check the mapping after those. For a paragraph, list item or quotation, an ID in the text is safer: end it with `{#old-42}` and leave it out of `locators`. Plain printed numbers stay literal. Standalone JPEG and PNG illustrations can use the `inset` art layout to preserve the whole image.

## Prepare a printer candidate

Use a printer's component dimensions and page count, minimum bleed, target resolution, ordered acceptable formats and exact ICC SHA-256. See [the profile example](../examples/print-profile.json). The supplied example is illustrative. Confirm all values for the actual stock and binding. For a cover, `trim_mm` is the finished cover laid flat, which the wrap report gives as `trim_mm`.

```sh
./kernfinch print-job my-book --profile printer.json --icc "$ICC" --out output/interior-job
./kernfinch print-job my-covers --profile paperback.json --icc "$ICC" --out output/wrap-job
./kernfinch press my-book --standard PDF/X-3:2002 --icc "$ICC" --out output/test-print
```

The job selects the first supported format. Choose PDF/X-4 for the existing workflow, or PDF/X-1a:2001 or PDF/X-3:2002 for opaque CMYK output with a version 2 ICC profile. The classic paths share a restricted CMYK subset. They do not preserve live transparency. Inspect flattened artwork, small black type, spines and barcodes.

Install Poppler, qpdf and Ghostscript. PDF/X-4 also needs the external pdfnative validator. Classic jobs use a second qpdf object inspection. A missing check or structural error blocks publication. A resolution warning keeps the candidate and report for review with exit code 2. A clear local check returns 0. No command submits a file to a printer. Obtain independent PDF/X validation, printer confirmation and a proof before production.
