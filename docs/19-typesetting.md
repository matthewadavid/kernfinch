# Typesetting basics

Roadmap section 4 adds the paragraph and text features page documents lacked, measured against what a book or magazine page needs every day. Every new field is off by default: documents that do not use them compose and export exactly as before. The core proof fixture and the example book's PDF are unchanged.

Hyphenation, the first item on the list, was done in section 3, stage 1 ([18-unify.md](18-unify.md)).

## Spacing and indents

Paragraph styles have four new settings, in points:

| Setting | Effect |
|---|---|
| `before` | Space above each paragraph. It adds to the previous paragraph's `after`, and is left out at the top of a frame or column |
| `indent` | First-line indent. It applies to every paragraph in the style, so use a second style for paragraphs that should not indent, such as the first after a heading |
| `left`, `right` | Indents for every line, for block quotations and lists |

`tracking` can now be negative, down to −2 pt, to tighten display type. Inline italics and character styles still need a style with no tracking.

## Text wrap

Pictures and shapes (`rect`, `ellipse`, `path`, `image`) take `wrap`, a gap in points. Text in any frame on the same page then flows around the item's box, enlarged by the gap:

- **Which side:** each line takes the wider side of the item within its column. Text does not jump across an item to fill both sides.
- **Narrow bands:** a band narrower than three times the type size is left empty, and the line moves down.
- **Shape:** an item wraps by its bounding box, so a circle leaves a square opening. Contour wrap is not done.
- **Breaks:** lines beside an item break one at a time to their narrower width. Lines past it go back to the frame's usual line breaker, the paragraph composer included.
- **Scope:** items on a page's parent wrap that page's frames too. Tables and labels do not wrap.
- **Captions:** a label or table can lie inside a story's frame where the wrap keeps the story away. That is in the gap, on the side the lines leave empty, or past the gap by less than one line of the story. No line may touch its box. A caption that starts 4 points below a picture and is 14 points high is clear with a `wrap` of 18 or more.
- **Overlaps:** text on a frame anywhere else is a `text_collision` error, even if no line reaches it yet, because longer text would. Two frames that overlap with no wrap there are always reported. For a caption, make `wrap` larger or move the caption closer to the picture.

```json
{"kind": "rect", "id": "art", "x": 250, "y": 170, "w": 140, "h": 110, "fill": "accent", "wrap": 10}
```

## Character styles

A character style changes the face, the colour or both for part of a paragraph. Size and leading stay the paragraph's.

```json
"char_styles": {"opening": {"color": "accent"}, "name": {"font": "semibold"}},
"stories": {"main": {"paragraphs": [{
  "style": "body",
  "text": "At low water a second town appears along the quay.",
  "spans": [{"start": 0, "end": 12, "style": "opening"}]
}]}}
```

- **Spans:** offsets are characters, `[start, end)`, ordered and not overlapping. They cannot overlap `emphasis`; use a character style with the italic font for text that needs both. Spans on spaces at either end are refused, as for emphasis.
- **Fonts:** a character style can use any font the document can: a built-in name or a key of `fonts`.
- **Edits and reports:** character styles are a batch kind (`char_style`) and `layout_read` reads them. In inspect detail, a line lists its `spans` by style name, apart from `emphasis`.
- **Glyphs and output:** missing glyphs are checked in the face each character is actually set in. The PDF changes fill colour only where a span's colour starts or ends.
- **Hyphenation:** as with emphasis, paragraphs with spans are not hyphenated.

## CFF OpenType fonts

Most professional book faces are `.otf` files with CFF (PostScript) outlines, which the PDF writer cannot embed. Both engines now convert them as they load. `fontTools` turns each cubic outline into quadratic TrueType curves within one font unit, keeping the glyph order, advance widths, kerning and OpenType features. A test checks that a converted face sets with exactly the advances of the TrueType original. A file that cannot be converted is the `font` error.

`fonttools` is a new dependency.

## Agent check

| Brief | What it tests |
|---|---|
| wrap-art | Place a 140 × 110 pt box in the top-right corner of the story's frame and wrap text around it with a 10 pt gap, without moving or resizing the frame |
| char-styles | Indent first lines by 14 pt, remove space after, and colour the opening words with a reusable character style |

Results: `output/agent-eval/typeset-20261217/` and `typeset-haiku-20261217/`.

| Model | wrap-art | char-styles | Cost | Tool errors |
|---|---|---|---|---|
| Default | 3/3, 3.7 calls | 3/3, 4.3 calls | $1.27 | one run guessed a `paragraph` edit kind and a `first_indent` setting, then corrected both from the errors |
| Haiku | 3/3, 5.0 calls | 3/3, 6.0 calls | $0.05 | none |

## Not yet

- Contour wrap, and wrap on both sides of an item.
- Edits to a single paragraph. A span is added by setting the story's whole paragraph list.
- Character styles that change size, tracking or baseline shift.
- Style inheritance (based-on styles).
