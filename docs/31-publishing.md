# Kernfinch 2.0 · Publishing workspace

A publishing workspace brings multiple manuscripts, imprints and proof sets into one local library. A title opens on a facing spread. Move between design, illustration, review and production while keeping one saved recipe per revision.

## Start with one book

Run these commands in the Kernfinch folder. The bundled four-page project exercises a contents page, cross-references and two chapters. Its binding dimensions are for demonstration.

```sh
./kernfinch publishing examples/publishing.json --out MyLibrary --live
./kernfinch publishing-open MyLibrary
./kernfinch publishing-check MyLibrary
```

The first command creates a new directory and launches the editor. Close the server with Control-C before using the second command to reopen it. The third checks all saved file hashes and revision links. You can browse MyLibrary/index.html offline. Changes and new proof builds require the local editor. Keep that folder private. It contains manuscript proofs, local project paths, art previews and font information.

## Assemble a catalog

Paths in the catalog are relative to its JSON file. Use a separate lowercase ID for each book. For a new design, supply a Brand Studio key or brand JSON file, a brief and optionally an interior template key. The default engine uses local rules. Choose apple to interpret a brief with the available on-device model. A saved design already contains the imprint and template. Use its design field in place of brand and template.

```json
{
  "books": [
    {
      "id": "estuary",
      "project": "edition",
      "scope": "Sample",
      "brand": "lamplight",
      "template": "hearth",
      "brief": "A classic literary book with a centered arch opener",
      "binding": {"motif": "type", "caliper_mm": 0.1}
    }
  ]
}
```

To compare with an earlier release, set baseline to its edition directory with report.json and interior.pdf. Set proof to a matching, verified template publication directory to reuse a current composition and its InDesign handoff. The revision must match the current project, engine and design. Otherwise build a fresh proof. Set native to true to check it with local InDesign. Start a new workspace when the source manuscript changes. Keep the earlier edition directory as the baseline for that run.

## Work on a title

- **Art director** starts from a brief, a fixed or suggested template and the selected imprint. The optional Apple model receives a template list and brief. The compositor measures the brief and two rule-based variations, preserving section assignments and local edits. Ranking favors fewer flagged lines, low-resolution images, moved destinations and page changes, in that order. Try a proposal to preview its interior and set its suggested cover. The next build renders the covers. A recommendation is an editorial starting point.
- **Spread** lets you drag margin objects on a single page, set exact trim-relative points, add labels or rules, override a section layout and try available paragraph breaks. Use parent removes page overrides. The main story still flows through the compositor. Template Builder controls shared parent pages. A spread lock protects both composed pages against subsequent changes. Locking a spread changes nothing else: the rest of the book is still finished as before, and a build stops if a locked spread would change. The original manuscript locks remain in force.
- **Assets** records the available PNG and JPEG files in the project art folder, current placements and resolution, logo and typeface identities. Relink an illustration, adjust focus and zoom for an editable slot or change an eligible placement. A replacement pins the chosen image hash. Inset and structural art roles limit cropping or placement. Cover art is selected independently. Use Brand Studio to change an imprint logo.
- **Review** compares saved interiors by physical page at 72 dpi in uncompressed RGB. Page additions and removals are reported separately. The preview images use WebP. Review links show the earlier and current render. Check moved destinations, reflowed blocks and suggested changes before approving an edition. A changed folio counts as a changed page. Density, space and image prompts are editorial judgments. Missing sources, lost targets, invalid frames and failed brand preflight block builds.
- **Production** exposes the common print interior, a trimmed digital PDF with a cover and verified navigation, a paperback wrap, a hardcover case and a collector jacket with flaps. Choose an image, orbital drawing or typographic cover. For a cover without artwork, the motif `drawing` takes a [drawing from the title](29-template-library.md#covers-without-artwork), and the name of a drawing sets that one. The hardcover case keeps its typographic design. Adjust dimensions in millimeters and enter back cover text. Use Build all four proofs to save a new revision. The optional InDesign check runs on the interior. Extract the complete IDML ZIP with its links and instructions before using it.
- **History** keeps previous proofs and design checksums. Restoring an earlier design and binding creates a new revision. Reset discards unsaved changes. The browser submits the current revision number and design hash. A stale tab must reload before editing. Files are staged and checked before the new revision appears.

## Prepare a printer handoff

All four outputs are proofs. The reader PDF includes an additional cover page. Reader navigation is checked after inserting that page. The three print variants share the typeset interior. Wraps use the book trim, a paperback spine or case spine, and the requested edge allowances. The case adds board overhang and hinges. A jacket adds two flaps. The paperback and jacket use bleed. The case uses turn-in. Supply printer spine widths when available. Blank widths estimate the spine from leaf count and caliper, with an additional 4 mm for the case. Estimated and narrow spines omit lettering.

Check the actual printer template, page minimum, hinge, sheet stock, flaps, barcode region, illustration rights, copy, font licenses, color profile and PDF standard. Check crossover art on a physical proof. The family generator creates RGB cover concepts. Existing press tooling remains available for color-managed PDF/X workflows. A successful workspace check establishes file integrity, and an InDesign return check covers the interior only.

## Automate

```sh
./kernfinch template-create examples/edition "Classic literary book" --brand lamplight > design.json
./kernfinch art-direct examples/edition design.json --brief "Gothic novel with quiet folios"
./kernfinch editions examples/edition design.json --out ProofFamily
./kernfinch schema catalog
./kernfinch schema binding
./kernfinch schema template
```

The editions command accepts --binding, --baseline and --native. Use a branded book design with page parents. The MCP server exposes layout_art_direct and layout_editions under the configured edition root. The latter writes to a fresh project builds subdirectory. A template can carry optional book-specific edits, including frame overrides, relinked images, crop settings, manual breaks and spread locks. Sharing a reusable template removes these assignments. Older designs without edits retain their previous recipe checksums.
