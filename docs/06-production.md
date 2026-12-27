# Book production with Kernfinch 0.2

An agent can now paginate chapters, generate a linked table of contents, check a proof against an earlier edition and inspect a specific revision. The local command line also supports illustrated books.

## Start with a manuscript

Use the included two-chapter example. Run each export into a fresh directory.

```sh
./kernfinch schema book
./kernfinch book examples/chapters.json --out output/chapters --previews
./kernfinch inspect output/chapters/layout.json --detail --page 3
./kernfinch export output/chapters/layout.json --out output/replay
./kernfinch compare output/chapters/proof.pdf output/replay/proof.pdf --out output/check --lock
```

The example produces six pages. The title and contents occupy pages 1 and 2. The first chapter starts on 3 and refers to the second on 5. The compiler leaves pages 4 and 6 blank. Changing the copy and rebuilding updates the contents, page reference, links, blanks and running heads together.

**Keep the book JSON as the editorial master.** Compiled `layout.json` freezes a particular pagination. It supports exact reprints and low-level adjustments. Direct edits to it bypass recalculation of chapter numbers and references. Return to the manuscript for copy, type size, trim or structural changes.

| Setting | Behavior |
|---|---|
| `version`, `title`, `author`, `chapters` | Use version `"0.2"`. Each ordered chapter needs a short unique ID, title and text. |
| `first`, `start` | The first printed folio defaults to 1. Odd folios are right-hand pages. Per chapter, use `recto`, `verso` or `next`. A left-hand blank can precede a right-hand start. |
| `title_page`, `contents`, `pad_even` | Enabled by default. Turn off for a short excerpt. Last-page padding makes the physical page count even. |
| `width`, `height`, `bleed` | Points at 72 per inch. Defaults give a 6 × 9 inch trim and an eighth of an inch of bleed. Export checks MediaBox, TrimBox and BleedBox on every page. |
| `inside`, `outside`, `binding_safe`, `edge_safe` | Mirror side margins and keep live type away from the spine and exposed edges. Supply the printer’s clearances. |
| `size`, `leading`, `accent` | Body size and baseline spacing are in points. The hex accent applies to headings, ornaments and page numbers. |
| `kicker`, `running` | A chapter kicker replaces its generic number. Short running titles at chapter and book level keep long headings off the running line. |
| `opener` | Give a relative PNG or JPEG `src`, an `alt` description and optional fractional `focus_x`, `focus_y`. The full-bleed illustration sits opposite a right-hand chapter. The compiler inserts any parity blank before the illustration. |
| `tailpiece` | A closing image uses `src`, `alt`, optional `width` and `height`. The compiler fits it beneath the final paragraph. If it cannot fit, it reports available space and stops. |

Use one paragraph per line. Begin a line with `## ` for a subheading, `> ` for a quotation, `~ ` for a credit or `* ` for a centered aside. Paired asterisks within body copy give inline italics. The reference `{{page:notes}}` inserts the printed starting folio of the chapter with ID `notes`. The compiler checks for missing targets and repeated pagination states and stops after twelve passes. The final contents links and PDF bookmark destinations are checked against the compiled book.

The renderer uses Spectral for text and DM Serif Display for titles. It measures type, indents consecutive body paragraphs, tries to keep headings with following text and avoids isolated opening and closing lines where possible. It never cuts copy to fit. Export includes a PDF, compiled document, report, matching linked artwork and optional page previews. Keep the output directory together.

## Agent workflow

Use `layout_schema` and send the book object as `spec` to `layout_book` over stdio MCP. Save its revision and starting folios. Preview the contents and every chapter start with `layout_preview`, then request `layout_export`. The page argument counts physical pages from 1 even when a different first folio is printed. For corrections, resubmit the book specification. The server retains eight recent documents. Start the server with `--root` set to the book folder so linked art resolves. Comparisons stay in the local CLI.

## Review changes before release

Open the comparison folder’s `index.html` locally. It supports side-by-side pages, wipe, a changed-pixel mask, zoom, direct page entry, arrow keys and links ending in `#17`. An optional `--guide FILE` takes JSON with `start`, `caption`, `note` and a `jumps` mapping of physical page numbers to labels. Use `--sample other.pdf --first 14` to add a separately composed excerpt beginning at original page 14. Only the two complete editions count toward the totals.

Pages pair by physical number. The comparison writes its measurements even if the optional lock fails. A locked comparison returns exit 2 for differences in extracted page text, page counts, page boxes or rotation, bookmark hierarchy, labels or destinations. It permits design changes. Text extraction uses Poppler raw UTF-8 when installed and PDFium otherwise. Geometry is compared at three decimal places in points. The pixel check uses PDFium at up to 126 dpi with a 1,800-pixel long-edge cap. Identical means exactly equal RGB samples. The change mask uses differences greater than 12 in any channel. Measurements precede WebP compression.

## Production boundaries

- Native work covers horizontal Latin text, single-column chapters, contents entries that wrap, illustrations and closing art. Complex tables, handouts and drop caps belong in an [edition](07-native.md). Multilingual shaping and hyphenation need additional development. Footnotes and endnotes are supported in edition manuscripts.
- Maximums include 200 chapters, 1,024 pages, 1.9 million input text characters, 4 MB per JSON input, 32 local linked images and 60 megapixels of decoded art. A complex book may hit a limit earlier. Split oversized illustrated projects into volumes.
- Proofs are RGB. This path does not certify PDF/X, validates separations or predicts physical output. Review art resolution, color conversion, bleed, binding and paper with the printer before replacing an approved edition.
