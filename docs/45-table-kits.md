# Kernfinch 3.4 · Page turns and table kits

## Keep the instruction with the passage

For flowing single columns, the compositor looks ahead before a short read-aloud cue, section label or list introduction. It budgets for the first lines and groups short entries where room allows. Explicit breaks and locked pages take priority. Inspect detached cues, short continuations and the final page count in a new proof before reusing a cover.

Reference layouts give long paragraphs and list entries more leading within a bounded range. Additional punctuation break opportunities preserve the original characters. Long books retain more paragraph measurements during pagination. The extra spacing can add pages.

Intake recognizes simple pipe diagrams in fenced blocks, checklists and a narrow form of split difficulty checks. Compare the intake record with the original before accepting a recovery. Box drawing characters can change to printable equivalents. Diagrams are fixed pitch. Unknown or ambiguous structures can still stop intake.

## Make a deck

Save this example as `plan.json` and make an empty directory named Media.

```json
{
  "format": "kernfinch.table-kit/1",
  "paper": "a4",
  "deck": {
    "columns": 2, "rows": 2, "flip": "long",
    "cards": [
      {"id": "Tide", "front": "The tide turns at dusk.", "back": "Clue one"},
      {"id": "Bell", "front": "Ring once.", "back": "Clue two"}
    ]
  }
}
```

```sh
kernfinch table-kit plan.json --assets Media --out Sheets
```

Use a new output directory. Open Read.html for the text version and print links. Cards.pdf alternates fronts and mirrored backs. Set duplex to the declared edge, print at actual size, measure and hold the two sides to the light before cutting. Width, height and inset default to 63, 88 and 6 millimetres. Blank backs are allowed. Text that cannot fit at 9 points stops the job.

## Tile a map

Add a top-level `maps` array with a record like this one. Replace the digest with the SHA-256 of your local image. A deck is optional when supplying maps.

```json
{
  "id": "Quay", "title": "East quay",
  "image": {"file": "quay.png", "sha256": "REPLACE_WITH_64_LOWERCASE_HEX_DIGITS"},
  "columns": 18, "rows": 12, "square_mm": 25.4, "units": "5 feet",
  "description": "North is up. The quay runs along the southern edge. Stairs in the west wall lead up to the bridge."
}
```

Leave out `columns` and `rows` for two by two cards, which fit A4 and Letter paper. Use JPEG or PNG artwork. A photograph that a camera saved on its side is turned upright. An optional fractional crop is [left, top, right, bottom]. Match it to the declared grid. The same image format works for `front_art` and `back_art` in the deck. Set `overlay` to false for a pre-gridded map. Verify the origin against the artwork. Print Maps.pdf single sided at 100 percent. Check the tile coordinates, effective resolution, file hashes and physical status in sheets.json. The PDFs are cutting proofs. Read.html carries the descriptions, card text and links to each tile. A digital geometry check cannot confirm printer scaling or duplex registration.

Agents can call `layout_edition_table_kit(name, plan)` with images in the edition's review-assets directory. Each result is written to a new directory under table-kits.

## Resolve competing illustrations

Inspect the candidate headings and context in the art review. For a tie, copy the exact desired source location into the corresponding cues.json entry and ingest a fresh edition.

```json
{"ranger.png": {"phrase": "The ranger", "target": "chapter1:1"}}
```

A stale target requires review. Check the rebuilt placement and effective resolution. Intake can reduce a picture's footprint when sufficient space remains for a legible image. Inspect figure_review in the accessibility results for missing or weak descriptions. A meaningful map description should explain orientation, paths and barriers. Human review of image selection, reading order and description accuracy remains necessary.

See [revising proofs](44-revising-proofs.md) for the image replacement workflow.

The faults found in 3.4 after its release are fixed in [3.4.1](46-release-3.4.1.md).
