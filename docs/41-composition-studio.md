# Kernfinch 3.0 | Composition studies and release review

Compare complete book designs, place illustrations by story cues, reuse typeset sections and record a final human decision against the current printer files.

## Choose a layout

```sh
kernfinch composition-study BOOK design.json --brief "A quiet literary adventure" --out Study
```

Start with a full imprint recipe from Template Builder. Each study composes the existing treatment and two alternatives. Story opens chapters with centered headings and gives automatic illustrations an uncropped plate. Guide uses a left rail and a shorter opening space. Existing chapter overrides, brand, locked pages, manual picture settings, type and trim travel with the recipe. Inspect the costs, holds and input digest in `study.json`. Open the named PDFs to see a sample chapter page and apply the corresponding JSON to a **new** proof.

After rendering both full proofs, run `kernfinch composition-check Study OriginalProof ProposedProof`. It checks the selected revisions and PDF digests. An increase in visual, editorial, typography, resolution or preflight counts returns the original treatment for review.

The default engine uses local rules. It counts design cues in the imprint grid, decoration and brief, audits the resolved imprint and measures every page. Missing text or destinations, changes to table or illustration sequence, increased typography or resolution counts, new separated headings and new subject risks can disqualify a treatment. Eligible layouts compete on risk counts, sparse pages, added pages, moved destinations and brief alignment. Lower cost wins and a tie keeps the earlier choice. Review the actual art, pacing and visual hierarchy before publishing.

On a compatible Mac, `--engine apple` asks the on-device model for an additional treatment using the brief and imprint language. The model may suggest an opener, heading alignment, divider and inset. It receives no manuscript text. The same layout checks apply. A model error stops this mode. The MCP tool `layout_composition_study` returns measured choices and a recipe without writing proofs.

## Match a local art folder

```sh
kernfinch ingest story.md --title "Night Crossing" --illustrations Plates --out Illustrated
```

Use up to 100 JPEG or PNG files. By default a filename such as `Green Boat.jpg` searches for the phrase “green boat”. Supply optional `cues.json` in that folder for more precise direction.

```json
{
  "Green Boat.jpg": {
    "section": "crossing",
    "phrase": "the ferry",
    "alt": "The ferryman lowers a lantern over the green hull."
  }
}
```

A section ID restricts the search. Matching both heading and prose ranks above a heading alone, followed by prose alone. Kernfinch inserts a plate after a complete paragraph in the strongest unique section. It keeps the whole image in view. An ambiguous phrase, a missing match or a passage already assigned a new illustration goes to review. The cues are text instructions. There is no image recognition or generated alt text. Check `intake.json` under `details.narrative_art` for original passage positions, image hashes, evidence and unresolved alt text. Inspect low resolution warnings at actual size and verify which side of a page turn carries the illustration. Original manuscripts remain intact.

## Work through an edit

```python
from pathlib import Path
from kernfinch.edition.incremental import Session

session = Session()
report = session.compose(Path("Illustrated"))
# Save an edit to the manuscript, then compose again with this session.
updated = session.compose(Path("Illustrated"))
print(session.metrics)
```

MCP clients can call `layout_recompose` repeatedly with the current design. Use `reset=true` to start over. A process-local session caches paragraph solutions and independent section output. Section content, start page, global settings, typefaces and break choices control reuse. Shared frames, references, notes, front matter and art-dependent flows are recalculated. Page parity, tables, anchors and the final preflight still run. The counters separate composed, reused and uncached sections. Full proof export remains an independent build.

Intake also accepts rectangular grids up to 16 columns. Leading and trailing empty cells are preserved. For unsupported planetary glyphs, the manuscript keeps a readable bracketed name and the intake records the substitution. Check any symbol-dependent puzzle against the original.

## Inspect and release

```sh
kernfinch accessibility Reading.pdf
kernfinch press-profile Library example --printer bookvault --out Stock
kernfinch readiness Library example --printer bookvault --job Stock
```

The PDF screen checks marked structure, language, title, heading levels, figures, table headers, structural page coverage and backwards page jumps. It cannot establish PDF/UA conformance. Review reading order within a page, captions, language changes, links, contrast and alt text with assistive technology. Untagged layout proofs stay on hold.

For the final check use a verified publishing library with a tagged native return. Complete the [stock and supplier process](40-production-controls.md) for the exact revision and printer. Resolve the editorial and illustration checklist. Review the physical copy and record the measurements. The final evidence digest incorporates the revision, printer, reading copy, approval items and supplier inspection. The response includes a decision schema. Provide that evidence digest, the latest previous event hash (null initially), a reviewer, a reason, an action of `approve` or `return` and the human assistive review result.

```sh
kernfinch readiness Library example --printer bookvault --job Confirmed --decision review.json
kernfinch readiness Library example --printer bookvault --job Confirmed --decision review.json --record
```

The first command previews validation. Only the second appends a decision to the local history. A return can be recorded while checks are open. Approval requires all holds cleared and assistive review confirmed. Changed evidence invalidates an earlier decision. This is a local audit trail, without identity authentication, remote submission, printing or orders.
