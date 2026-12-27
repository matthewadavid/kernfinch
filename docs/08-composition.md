# Composition and press proofs in Kernfinch 0.4

Start with the [illustrated book example](../examples/edition). Use `diagnose` before changing a manuscript. It reports the design revision, paragraph statistics, physical pages to review and the reason for each warning. Add a page number for the source file, paragraph line, baseline, text, spacing, optical adjustment and any initial. The text on a line beginning beside a drop cap excludes that separately drawn letter.

```sh
./kernfinch diagnose examples/edition
./kernfinch diagnose examples/edition --page 3
./kernfinch diagnose examples/edition --page 3 --design examples/quality.json
./kernfinch edition examples/edition --out output/reading
```

In a stdio session started with `./kernfinch mcp --edition-root examples/edition`, call `layout_edition_diagnose`, then `layout_edition_inspect` and `layout_edition_preview` with the same page and design. Overrides last for that call. The client cannot change font files. Call `layout_edition_build` to write the native edition into a new folder under the project's `builds/` directory. Use the CLI to choose a print output profile.

## Choose the line breaks

The [design schema](../schemas/design.json) describes the controls in `system.json`. A version 0.3 project keeps its previous settings unless you override them. Use version 0.4 for a new book. For an existing design, explicitly set the composer and optical adjustment when upgrading.

| Composer | What changes | When to use it |
|---|---|---|
| `preserve` | Searches alternative breaks with the previous paragraph line count. | Reproofing a paginated edition. Still check all page references. |
| `quality` | Can shorten a paragraph or use up to two extra lines. | New manuscripts and flexible pagination. |
| `legacy` | Uses the 0.3 line-by-line algorithm. Set `optical` to false to retain the old initial alignment. | Reproducing an earlier edition. |

The search measures styled text with HarfBuzz, considers English dictionary hyphenation and scores spacing, letter spacing, consecutive hyphens, changes between tight and loose lines, short endings and broken words on the last line. It retains up to seven options per break and 48 states per row. This bounds runtime and can miss a better solution. For more than 900 words in one paragraph, an infeasible path or a character mismatch, the compositor reports the fallback and keeps the complete legacy setting.

- `space_min` and `space_max` default to 0.84 and 2.35 times a normal word space. A line that would exceed the maximum may end short. `letter_space` allows up to 0.014 em expansion and half as much contraction. Set zero to disable tracking changes.
- `hyphen_limit` defaults to one consecutive hyphenated ending. A legacy fallback may exceed this limit. The count also includes printed hyphens already in the text.
- `optical` adjusts punctuation at the margins and uses measured glyph bounds to align drop capitals. `opening_caps` sets the number of initial words drawn in reduced capitals. Styled or unusually tight openings may retain regular case.
- These controls cover native flowing prose, including quotations and lists. Table cells, headings, captions, cards and covers keep their dedicated fit rules. English left-to-right shaping and nominal glyphs remain the supported text model.

## Review a revision

An interior export includes `typography.json`. It lists every measured prose line and a review queue. A loose line exceeds 1.6 times normal spacing. A tight line falls below 0.82. A ragged nonfinal line ends over 0.4 em short. These editorial thresholds are independent of the search constraints. The mean spacing deviation averages absolute differences from 1.0 over nonfinal lines with at least two words. Low-resolution placements have a separate 300 ppi threshold. Warnings invite review and can coexist with a successful export.

```sh
./kernfinch compare old/interior.pdf output/reading/interior.pdf --out output/review \
  --reports old/report.json output/reading/report.json \
  --typography output/reading/typography.json
```

Open the local review page. Use **Next flagged page** to advance through the queue and **Inspect page** to see source locations, flagged lines and effective resolutions. Use Wipe and Differences to see which marks moved. The candidate report must match the PDF fingerprint and the typography revision, page count and line statistics. A guide can set a `before` label, `caption`, per-page `details`, `jumps` and relative links to other comparison pages. The viewer contains book previews and manuscript excerpts. Keep it with the private project.

## Produce a CMYK candidate

Get the output profile, binding specification and desired PDF standard from the printer. Supply a local CMYK printer ICC file. The software distribution contains no printer profile. Use a fresh output directory for each build.

```sh
./kernfinch press examples/edition --icc "$ICC" --out output/cmyk
./kernfinch preflight output/cmyk/interior.pdf --icc "$ICC"
./kernfinch press my-cover-project --wrap --icc "$ICC" --out output/covers
./kernfinch preflight output/covers/paperback.pdf --icc "$ICC"
```

LittleCMS normalizes tagged RGB art to the working sRGB space. Untagged art is assumed sRGB and counted in the report. Use RGB originals for illustrations. The export applies the design’s paper-white curves, which turn a picture’s own paper into the page color, and converts through the target profile with relative colorimetric intent and black point compensation. Default body ink, black marks and barcode bars use the K plate. Color images are resampled to at most 360 ppi and encoded as CMYK JPEGs. Profile conversion does not restore lost image detail. The report includes the profile digest, rendering settings, ink values and source profile counts by processed image.

The profile is embedded as an output intent. The export writes a PDF 1.6 candidate with PDF/X-4 identification, trim and bleed boxes, CMYK transparency groups, embedded TrueType fonts and deterministic metadata. The invariant timestamp is a build convention. The cover trim box holds both covers, the spine and any hinges, from the outer edge of the back cover to that of the front. For 178 × 254 mm covers with an 18 mm spine and 5 mm hinges it is 384 × 254 mm. Confirm this geometry with the binder, especially when a supplier expects the whole wrap to be the trim area.

### What passes preflight

Kernfinch reopens each file and checks its own restricted output subset, including identification, print boxes, output intent, font embedding, image spaces, masks and paint operators. With `--icc`, it compares the embedded profile byte for byte with the requested one. An RGB reading proof fails the CMYK check. Failure returns exit status 2 and a JSON report. The checker can reject other valid PDF/X workflows outside this subset.

A passing result is marked `candidate` and `independent_validation: false`. Run a standards-aware PDF/X-4 check such as [Acrobat Pro Preflight](https://helpx.adobe.com/lt/acrobat/using/pdf-x-pdf-a-pdf.html), review separations, ink limits, paper color and binding geometry, and obtain a physical proof. See the [PDF Association’s PDF/X overview](https://pdfa.org/technical-side-and-requirements-of-pdfx/) for the scope of the standard. [FOGRA39](https://www.color.org/fogra39/) describes a coated offset condition. Choose the printer’s actual condition for production.
