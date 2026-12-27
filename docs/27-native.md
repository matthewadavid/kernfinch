# Kernfinch 1.6.1 · Adobe proofing

Run the native pass on a Mac with Adobe InDesign installed and the book's fonts available. First launch Adobe and complete its setup. A macOS automation prompt may appear. The release was tested with InDesign 2027 (22.0.1.10).

```sh
./kernfinch export-idml examples/illustrated --package --native --out Review
./kernfinch check-idml Review --prepare Open.idml --native-pdf Adobe.pdf
```

Open the prepared copy in Review. Check the returned PDF against the Kernfinch proof, especially the paragraphs listed in the native fit report. Transfer the entire package. On a receiving Mac use a new prepared filename and run the native check again.

- Ordinary export remains headless and cross-platform. Terminal headings release their keep-with-next setting. Tables use compatible cell insets, a small insertion point and extra clearance on threaded frames.
- With `--native`, InDesign opens a private copy. The checker verifies counts, fonts, art links, overset stories and cells, bookmarks, hyperlink sources, destination pages and numeric labels. The original manuscript and any open working documents stay untouched.
- Only stories with overflow or a displaced hyperlink source enter a bounded second pass. Their character width and leading are set to 98 percent. Default tracking is tightened by 3 thousandths of an em, or 12 in a contour. Custom tracking and point sizes are preserved. All frames remain editable. The manifest records the original findings, adjusted story IDs and final check. The export fails without publishing the package if any check still fails.
- Use `check-idml Review --native` for a read-only check. A failing check returns a nonzero exit status. The optional `--native-pdf` requests a new PDF using Adobe's current PDF settings. The export is for inspection and does not certify a print standard. Opening and recomposing a document can change individual line breaks, spacing and page turns even if it passes all checks.
- Kernfinch uses only its bundled verification program. It never executes a script supplied by a package. Use trusted publications and linked files.

For the editable navigation and package format see the [1.6 handoff guide](26-release-1.6.md).
