# Kernfinch 1.6

## Keep the body size on difficult endings

An intact long word can occupy as much space as several short words. For an edition using the 1.1 design model and the quality composer, set `whole_word_endings` to `true` in `system.json` to allow this option. The default is off.

An ending qualifies only if it occupies at least 6 em and 18% of the measure. The composer checks for a complete word or compound, rejects a preceding hyphenated break and still tests spacing. The typography report marks the line with `"ending": "intact_word"` and counts it in `intact_word_ends`. A short word or a split suffix still raises `single_word_end`. The default size limit on the final fitting pass remains 2.5%.

In the one edition that used a 6% override, we removed that override and turned on the new rule. Two paragraphs returned to their normal sizes. Each ends with one substantial word. Review both at print size. The previous blanket rule would flag these two lines.

## Transfer an edition

```sh
./kernfinch export-idml examples/illustrated --package --out Review
./kernfinch check-idml Review --prepare Open.idml
```

Send the whole folder. Run the second command on the receiving computer after a move. Use a new output name for each run. Open the prepared copy. The portable master stays intact.

- Internal links and the outline are now native IDML hyperlinks and bookmarks. Kernfinch checks each target against the page proof, then reads the serialized references back. The manifest lists their source and destination pages.
- The links point to pages. Their printed numbers start with the values in the proof. The supplied InDesign script can refresh numeric labels after a page moves. It cannot infer that a heading moved to a different page during reflow. For that case, recompose the edition in Kernfinch or retarget the link in InDesign.
- Complete table rows now flow in one threaded table with a header. Tables split inside body cells retain the earlier per-page treatment. Text beside a contour uses an editable shaped frame. Annotated handouts use a tabbed story with spaces reserved for the markers. Check marker alignment after editing.
- Packaged illustrations use proof-rendered copies for soft edges and paper-white corrections. Original files stay unchanged. A single-file export still links the original artwork and reports omitted effects.
- Facing pages clip the inside bleed at the spine. For independent pages with mirrored spine bleed, add `--single-pages`. This changes the spread arrangement, keeping the same page sequence. The mirror is a clipped, reflected placement of the same image.
- RGB preserves the proof palette. To convert edition swatches and pictures with a printer-supplied CMYK profile, use `--package --icc /path/to/printer.icc`. The manifest records the profile name and hash. Use the same output profile in InDesign. This export does not certify a print standard.

For MCP, call `layout_edition_idml` with `portable=true` and optionally `single_pages=true` or an `icc` path within the edition. Then use `layout_edition_check_idml` with the same package name and `prepare="Open.idml"`.

## Check inside InDesign

1. Install the required faces and open the local copy. In the Scripts panel run `Kernfinch Proof.jsx` from the handoff on that active document.
2. The script checks page count, fonts, linked pictures, overset stories and cells, bookmarks and hyperlink pages. Save the findings as a new text file if needed. The optional refresh edits numeric link text only after confirmation. It never saves the document. Check the destinations and rerun the script before saving.
3. Export a PDF with links and bookmarks. Compare it to the Kernfinch proof with `./kernfinch words proof.pdf indesign.pdf --visual --out ReturnReview`. Inspect text changes, page breaks, artwork, table breaks, spine bleed and the Fonts and Links panels.

The script uses the [Adobe InDesign document model](https://developer.adobe.com/indesign/uxp/dom/api/d/document/). Navigation follows the [Adobe IDML specification](https://community.adobe.com/havfw69955/attachments/havfw69955/indesign/632652/1/idml-specification.pdf#page=75).

## Verification against 1.5

Nine editions kept their page counts across 820 pages. At 72 dpi, 813 pages matched exactly. All seven changed pages were in one novel. All 348 named destinations stayed on their pages. The PDF and IDML checks matched 345 hyperlinks and 207 bookmarks. Every package passed integrity and relocation checks. The host script ran against simulated document objects. Native Adobe recomposition remains unverified.

See the [interchange guide](20-interchange.md) and [1.5 release notes](25-release-1.5.md).
