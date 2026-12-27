# Kernfinch 3.3 | From review to a new proof

## Page turns

With page finishing enabled, the quality composer can try an existing hyphen inside an alphabetic compound when other exact fits fail. The check recombines every word before accepting a break. If an introduction or list entry still sits alone, the single-column finisher can move the group and adjust the receiving page. It checks pagination, anchors, artwork, row placement, footnotes, protected sections and new warnings. The report lists the trials under `finishing`. A complex passage may still need manual intervention.

## Approve an illustration edit

Use a fresh tagged proof from an intact ingested project. The following example assumes a local Markdown text and an illustration folder.

```sh
kernfinch ingest story.md --illustrations Art --title Harbour --out Book
kernfinch template-build hearth Book --brand emberkeep --out Proof
kernfinch proof-review Proof --out Read.html
```

Open the HTML locally. Choose keep to update an existing description. For a replacement, select a JPEG or PNG and review its description. Check the approval box for each change you want to apply. Export the notes, save them as notes.json and put the selected images together in Replacements. The notes store file names and checksums. They do not contain the image files.

```sh
kernfinch revise-proof Book Proof --answers notes.json --assets Replacements --out Candidate
kernfinch accessibility Candidate/proof/interior.pdf
```

Open Candidate/Changes.html to compare full page previews, image fit, descriptions and effective resolution. The new editable edition is in Candidate/project. The rebuilt PDF, reading order and fresh review are in Candidate/proof. The earlier edition, notes and proof are preserved. A replacement requires a matching checksum. An approved change must identify one placed image on one page. Moves, omissions and held images remain proposals. A new proof still needs review.

Use the same design JSON with `--design` if the proof predates stored designs. Rebuild older editions under 3.3 before applying edits. Keep pre-existing files, proof reports and review notes together and private. An editor's checkbox records a choice. It does not authenticate the editor or authorize publication.

## Bind a table kit

Use existing top-level heading IDs. Prepare kit.json from the current report revision and the exact assets you intend to show. A sample follows. Replace the placeholders with the revision from report.json and each file's SHA-256 digest.

```json
{
  "revision": "current revision",
  "maps": {
    "river": [
      {"file": "ford.png", "sha256": "file digest", "alt": "The shallow crossing lies west of the bridge."}
    ]
  },
  "worksheets": ["watch-record"]
}
```

```sh
kernfinch revise-proof Book Proof --kit kit.json --assets PlayerMaps --out TableKit
```

Each map section takes one to eight distinct images in reading order. A binding is explicit. Use player-safe source art and review the depicted information. The engine contains the complete image inside the text area. Check scale, panel order and small labels on the new proof. Any existing illustration in the section must be reconciled first. A worksheet reserves 18 points of ruled writing space after each list item on supported pages. Existing empty table cells keep their dimensions. Card imposition, duplex alignment and writing comfort require separate checks.

The MCP tool `layout_edition_revise_proof` takes a build name, new revision name and the answers or kit object. Keep image files in `review-assets` in the edition. Results go under `revisions`.

## Reading checks

Numeric section names can borrow opening text for an accessible link label. Subheading links now use their target text. The printed heading stays unchanged. Check the destination and context of each label. Production readers can disagree about link announcements, table headers and paragraph breaks.

Check a contents link, an inline reference, a table across a turn and the next heading in the destination PDF reader. Then repeat with a second screen reader. Record the platform, reader, proof digest and observed speech. Automated checks alone cannot establish PDF/UA compliance.
