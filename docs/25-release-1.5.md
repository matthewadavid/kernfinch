# Kernfinch 1.5

## Reviewed references

A manuscript can refer to an older edition whose page labels are missing or where a two-page map now fits on one page. Supply a reviewed JSON plan when importing that Word file. Kernfinch applies it before resolving automatic citations. The original Word file stays intact.

```sh
./kernfinch import-docx book/incoming/story.docx --edition-root book --name ch --split --references review.json
```

The following example assumes that `ch-02` contains a subheading named “The harbor” and that `ch-01` contains the indicated citation. Replace the example hash with the SHA-256 of the Word file. Use `shasum -a 256 book/incoming/story.docx` on macOS.

```json
{
  "source_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "anchors": {
    "harbor": {"chapter": "ch-02", "heading": "The harbor"}
  },
  "changes": [
    {"chapter": "ch-01", "old": "see page 17", "new": "see page {{page:harbor}}"}
  ]
}
```

- Each `old` string must identify one complete citation in a unique passage of the imported Markdown. Add just enough nearby wording to distinguish repeated citations. Each `new` string uses one or two live targets. Keep unrelated numbers outside the edit.
- Existing heading IDs need no new anchor. To address an imported illustration, prepend `picture-` to its slot. For example, change “across pages 6 and 7” to “on page {{page:picture-ch-pic-01}}” after checking that the map now occupies one page.
- A changed source, unknown target, ambiguous match or overlapping edit stops the import before it writes chapters or artwork. Recheck the plan if the source or naming convention changes. A reference plan is an editorial decision. It can rewrite nearby wording, so review it as carefully as a manuscript patch.
- MCP clients pass the same object as `references` on `layout_edition_import`. The response identifies each `reviewed` link, original pages and replacement text. Check `typed_pages` for remaining entries. Unplanned imports keep the conservative rules from 1.4.1.

## Fitting flagged paragraphs

For the 1.1 design model, the quality composer tries a final pass on paragraphs that still trigger the original spacing or ending checks. It considers additional dictionary breaks, punctuation in compounds and safe boundaries in URLs. It first tries to keep the number of lines. If a paragraph can lose one line cleanly, the engine checks that alternative as well. It preserves the source characters and baseline spacing. A paragraph protected by `keep_breaks` is excluded.

| Design setting | Default | Effect |
| --- | --- | --- |
| `copyfit_limit` | 0.025 | Limits the final size change to 2.5%. Zero turns off the pass. Values above 0.025 allow a larger reduction only when shortening a paragraph, up to 6%. |
| `copyfit_spacing` | 0 | Uses the design's rescue budgets. A higher value extends tracking in em and glyph scaling for this pass only, up to 0.025. |

Keep `composer` set to `quality` and enable optical settings, rhythm, expansion and ending refinement. The production report lists each accepted adjustment under `optical_fits` with `method` set to `copyfit`, the source, point sizes and line counts. Review the largest changes visually. A clean numeric result cannot tell you whether a line looks too dense. Compare the final page count and chapter destinations when pagination is critical. Pin a chapter's previous `scale` in its design to prevent automatic balancing from moving it.

## Portable InDesign files

```sh
./kernfinch export-idml examples/illustrated --package --out Handoff
./kernfinch check-idml Handoff --prepare Open.idml
```

The first command writes a new folder containing `Book.idml`, a manifest, the bundled faces used by the publication, their licences and copies of linked pictures. Repeated placements share one file. External project fonts must be supplied separately. The manifest records which faces were installed on the exporting machine.

Transfer the whole folder. Run the second command on the receiving machine to verify the assets and create a new `Open.idml` with image links resolved for its current location. Open that copy in InDesign. After another move, prepare a fresh copy under a new name. The portable master stays unchanged. For a verification-only check, omit `--prepare`.

For MCP, call `layout_edition_idml` with `portable=true` and a folder name. Then call `layout_edition_check_idml` with the same name and `prepare="Open.idml"`. Both operate under the project's `builds/` folder. The original single-file export remains available.

Review the manifest's `left_out` entries. InDesign may recompose text, substitute fonts, or show overset text. The IDML exporter writes page references as numbers. Use the reading PDF for live navigation. Review the fonts and links panels, overset text, page count and a PDF exported by InDesign before accepting a handoff.

## Release checks

The comparison used eight fresh Word imports and one native illustrated edition from the 1.4.1 review. It retained the 820 pages, original 323 anchor positions and 306 links. The reviewed plans resolved 37 entries into 39 additional links. With the recorded design adjustments, all 22 previous line flags cleared. All nine handoffs passed relocation and file checks. These are local software and proof checks. No Adobe rendering, printer acceptance or translation certification is claimed.

See the [Word and IDML guide](20-interchange.md) and [1.4.1 notes](24-release-1.4.1.md).
