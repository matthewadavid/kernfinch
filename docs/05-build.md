# Kernfinch 0.1 · Build notes
16 December 2026 · Local pre-release · [Source guide](../README.md) · [Proof PDF](../output/pdf/soundings/proof.pdf) · [Editable specimen](../examples/soundings.json) · [Measurements](../output/pdf/soundings/report.json)

## Try it

On this Mac, open Terminal in the Kernfinch folder. The project uses Python 3.13 and uv with a lockfile. The included launchers keep environments on the internal drive because the project volume is ExFAT. Initial dependency installation needs network access unless the packages are cached. Composition runs locally. No Adobe installation or model key is required.

```sh
./kernfinch inspect examples/soundings.json --page 3 --detail
./kernfinch export examples/soundings.json --out output/my-proof --previews
./dev python examples/repair.py
```

Use a fresh destination for each export. To make a book from UTF-8 text, give each paragraph its own line. Blank lines act as separators. Replace book with journal for two columns. Save redirected JSON to a new file, since shell redirection can overwrite an existing file before the program runs.

```sh
./kernfinch flow examples/manuscript.txt --title 'A road under the sea' --design book > my-book.json
./kernfinch inspect my-book.json
./kernfinch export my-book.json --out output/my-book --previews
```

## Agent access

Run `./kernfinch mcp --source examples/soundings.json` as a stdio server from an MCP client. It waits for an MCP handshake. `./kernfinch mcp-config` prints client settings with the absolute paths of this checkout; [mcp.example.json](../mcp.example.json) shows their shape. Failed calls return JSON with an error `code`. Use `layout_inspect` with the preloaded source and pass the returned revision to `layout_read`, `layout_edit`, `layout_fit`, `layout_preview` or `layout_export`. Start from `layout_new` or `layout_flow` and consult `layout_schema` for authoring. A client can also run the CLI directly. No global client settings were changed.

## What shipped

- A strict, versioned document with explicit frame order, reusable background parents, automatic folios, named styles and RGB swatches. Plain-text import can generate a one-column book or two-column journal and trial-balance the final journal page. The result is editable JSON.
- HarfBuzz measures and kerns supported characters. A paragraph line breaker minimizes squared rag and penalizes single-word endings. Soft break rules try to avoid an isolated first or last line. The PDF writer uses the measured advances. Page reports include baselines, ink bounds, source word intervals and spare vertical space.
- Editable rectangles, ellipses and polygonal paths. CLI-linked PNG and JPEG with crop or contain, adjustable focal position, alternate description and a low effective resolution warning. CLI resolves links relative to the document folder. MCP client submissions have no filesystem access.
- A revision-checked edit batch and a fit search limited to explicit frame heights. Inspection reports the first unplaced word and range. Export blocks errors and generates a new proof directory with PDF, measurements and optional page PNGs. All output is for visual review.
- [Document schema](../schemas/document.json), [edit schema](../schemas/batch.json), [small template](../examples/starter.json), [repair evidence](repair-result.json), [artwork source](../examples/soundings.py) and a Python wheel for the original 0.1.0 build.

## Evidence from this build

| Check | Observed result |
|---|---|
| Automated suite | 41 passed on this Apple silicon Mac. Includes real MCP subprocess, valid and broken layouts, image links and traversal, stale revisions, readback mismatches, multicolumn and reverse-order threads. |
| CLI and MCP repair | A 100 pt final frame lost room for 62 of 353 words. Both interfaces blocked export. The CLI tried 125, 160, 188, 220 and 275 pt. Two overflowed, two fit, one collided with the footer. The smallest valid change restored the exact original source revision and PDF hash. |
| Artifact inspection | Four pages, no reported errors or warnings. Media and bleed boxes 498 × 678 pt. Trim 480 × 660 pt inset by 9 pt. Five embedded subset fonts with Unicode mappings. Poppler independently matched each non-whitespace page transcript. qpdf found no syntax or stream encoding issues. All four pages were visually reviewed. |
| Fresh installation | Built an installable wheel, installed it into an isolated Python 3.13 environment and exported from outside the checkout. The output compared byte for byte with the delivered specimen. |
| Manuscript flow | The 353-word sample yielded two book pages or one journal page. Repeating it eight times yielded ten book pages with all 2,824 words accounted for. |
| Local warm timings | Medians across ten in-process runs after warm-up were 8.6 ms to compose and summarize the four-page specimen, 40.8 ms to compose, serialize and read back its PDF, and 39.1 ms to lay out the repeated ten-page manuscript. These exclude process startup, model calls, raster previews and disk output. This is a smoke benchmark on repeated content. |

## What still needs evidence

The first build demonstrates the architecture. It is short of the qualified Gate A pilot in the [revised plan](04-plan.md). It has no onboard language model, paid image service, high-level taste evaluator or desktop editor. A connected agent supplies design judgment. It is for trusted local use. A hosted service would need stronger resource isolation, access controls and parser hardening.

The proof renderer handles a horizontal Latin subset, one glyph per character, precomposed accents and selected punctuation. It has no rich inline runs, automatic hyphenation, full complex shaping, optical margin control, editable arbitrary fonts, advanced tables, linked book management, notes or index. The current limit is 64 pages and 160,000 story characters including generated title copy. A single paragraph can contain at most 20,000 characters. Break protection is heuristic. An impossible keep falls back to normal flow. Page transcripts ignore whitespace on PDF readback. They cannot prove that every glyph is unobscured. Collision tests cover text boxes and later opaque rectangles or image bounds. Other shapes, transparency, optical detail and aesthetic quality need human proof review.

Device RGB, explicit page boxes and embedded fonts are useful in a design proof. This build has no ICC output intent, separation verification, certified PDF/X or PDF/UA, screen-reader tags, IDML/INDD or EPUB export. No print submission, distribution, or external publishing was performed. Exact reproducibility was observed on this Mac with the recorded dependencies. Cross-platform rendering, third-party reader compatibility, licensing review and specialist design evaluation remain open.
