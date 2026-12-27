# Kernfinch 1.4.1

## What changes for editors

1. **Numbers in prose.** In “See page 9 for armor class (10) and hit points (8)”, only 9 can become a link. A complete list of three or more named items can inherit a page marker. The optional `--short-page-lists` switch includes pairs. Check the `inferred` entries in `page_references` and the unresolved entries in `typed_pages`.
2. **Word tables.** Merged cells keep their position and occupy the correct number of columns. The importer also accounts for skipped cells at both ends of a row. It refuses inconsistent grids and nested tables. Merged cells become a value followed by empty cells.
3. **Drafts.** Import checks every requested chapter and front matter path. Existing unlisted files are protected. To replace a particular unlisted draft, pass the hash from an earlier read. A listed chapter always blocks import.
4. **Interrupted imports and edits.** Kernfinch stages chapter files, metadata, imported artwork and history under the project lock. If a replacement or composition fails, recovery restores the original files. Opening a project after a stopped process triggers recovery if the commit did not finish.
5. **Distribution.** Git now records `kernfinch`, `ilayout` and `dev` as executable. The tests launch the generated MCP command from another directory.
6. **Undo and redo.** Snapshots preserve CRLF and LF bytes. Only a verified restore can remove an optional `pins.json`. Undo can also restore the empty book before its first import. Redo uses the recorded chapter files. Artwork from a completed import stays available in `art/`.
7. **Rotated maps.** A hidden heading passes its requested page side and facing art to the map. Contradictory settings stop composition. Check left and right on the interior before adding the cover.
8. **Inline covers.** A reading PDF preserves an inline picture in its original PDF stream. The optional JPEG optimization skips those pictures.

The cast spread now prints its introductory caption below the lead paragraph. If there is insufficient space above the portraits, composition asks for a shorter introduction.

## Import and recovery

The usual import creates only new chapters. Put the source inside the project first.

```sh
./kernfinch import-docx my-book/incoming/story.docx --edition-root my-book --name story --split
```

For an intentional replacement of an unlisted draft, read the file using `layout_edition_files` and review it. Make a JSON object mapping the project-relative path (for example `manuscript/story-01.md`) to that file’s SHA-256. Pass the object as `expected` to `layout_edition_import` or save it as `hashes.json` and add `--expected hashes.json` to the command. The importer rejects stale hashes and paths outside the proposed import.

Keep a project backup. The recovery journal protects a single local project against interrupted Kernfinch operations. It does not coordinate editors outside Kernfinch or guarantee recovery from storage failure. If you save a file while Kernfinch is writing to it, your version is kept, the rest of that edit is undone, and the edit is refused with `stale_file`. Read the file again and repeat the edit. The text from before the edit is saved under `.kernfinch/edition/set-aside`, and the error names the folder. (Before 3.4.1, this left the project locked until the journal was repaired by hand.)

## Verification

The nine checks from the review of `ef34b50` are in `tests/test_release_141.py`. Additional checks interrupt each of nine replacements in an illustrated import, terminate a child process during history recording, test hash conflicts, inspect rendered table coordinates and sample the rendered inline cover. The stress fixture checks the printed cast caption.

An offline comparison with the reviewed checkout rebuilt eight Word manuscripts and one illustrated native project. All nine kept their pagination across 820 pages. Only the restored cast caption changed a page rendering at 72 dpi. All 306 internal link destinations and 323 named anchor positions were preserved. Private manuscripts and comparison outputs are excluded from the distribution.

These checks cover import fidelity, layout and PDF structure. Editorial review of inferred links, translations and typography remains necessary. IDML font substitution and printer acceptance require separate checks.

See the [Word and IDML guide](20-interchange.md) and [1.4 release notes](23-release-1.4.md).
