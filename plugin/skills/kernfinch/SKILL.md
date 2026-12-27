---
name: kernfinch
description: Turn a manuscript (Word or Markdown) into a finished book with Kernfinch - page design, cover, screen and print PDFs, InDesign files. Use when someone wants to lay out, typeset, design or format a book, novel, picture book, cookbook, game book, manual, zine or poetry collection, or a magazine, newsletter, flyer, poster, handout, brochure, menu or postcard, or asks for a Kernfinch style.
---

# Make a book with Kernfinch

## Check that it is installed

Run `kernfinch --version`. If the command is missing, tell the person and, once they agree, install it with the one line from the README:

```sh
curl -LsSf https://raw.githubusercontent.com/matthewadavid/kernfinch/main/install.sh | sh
```

## Make the first proof

1. Look at the manuscript: what kind of book is it, who reads it, does it have tables, boxes, stat blocks or pictures?
2. Run `kernfinch style-list "WHAT IT IS, WHAT IT IS ABOUT, WHO READS IT"`, such as `"a ghost story for ten year olds"`. It names three styles, why, what each is not for, and the page size. Check them against the manuscript: the command matches words and does not read the text. If it says that nothing points clearly to one style, run `kernfinch style-list` for the whole list or ask the person. Offer the two or three that fit, with a reason for each. If the person already named one, use it.
3. Ask for the author's name if the manuscript does not say. The cover needs it.
4. Make the book in a new folder:

```sh
kernfinch make story.docx --style lamplight --title "The Winter Tenant" --author "Iris Calloway" --out winter-tenant
```

5. Look at the pages yourself before you show them. Render `book.pdf` to images and check the cover, the first page of a chapter and any page with a table or picture.
6. Tell the person where `book.pdf` is and what you noticed.

`make` never changes the manuscript. Its folder holds:

| File | For |
| --- | --- |
| `book.pdf` | Reading on screen, with the cover |
| `print/` | The inside pages, and a report of what was checked |
| `cover.json` | The cover as an editable page |
| `project/` | The book as Markdown and settings, to go on with |
| `design.json` | The style and layout that were used |

## Change it

- Another style: run `make` again with another `--style` and `--out`.
- Another cover drawing: `--drawing ship`. A wrong name lists the drawings.
- A picture on the cover: `--cover picture.jpg`. It fills the cover; `--cover-look framed` (or `arch`, `band`, `medallion`, `label`, `full`) gives it a panel. A picture with a calm top third works best.
- Another page size: `--size 152.4x228.6` (millimetres), from 127x177.8 to 215.9x304.8. Never wider than high.
- Another page layout: `kernfinch templates` lists them; pass `--template KEY`.
- Text, breaks and pictures: edit `project/manuscript/*.md`, then run `kernfinch make project --style KEY --author "NAME" --out NEW-FOLDER`.
- For print, InDesign, live editing and everything else: `kernfinch --help`.

## Magazines, newsletters, flyers and other print pieces

`kernfinch start` lists the kinds: magazine, newsletter, flyer, poster, handout, brochure, menu, postcard. Get a text to fill in, write the person's words into it, and make it:

```sh
kernfinch start flyer --out flyer.md
kernfinch make flyer.md --style wildwood --out flyer
```

- The lines between the two `---` hold the title, date, place, price and `picture:`. Remove or empty the ones that you have no facts for. Never invent a date, price or address.
- `--style`, `--size` and `--drawing` work as they do for a book. An `overset` error means that the text is too long for the page: ask which part to cut.
- The folder holds `flyer.pdf`, `print.pdf` with bleed, and `layout.json`, which `kernfinch export-idml` turns into an InDesign file.
- Read `notes` in the result. It names pictures that are too small and a magazine whose pages cannot be stapled.

## Rules

- Do not rewrite the author's words to make them fit. Report the problem instead.
- Read an error's message: it names the file and the line, and says what to do.
- A clean report does not prove that a page looks right. Look at it.
- A screen PDF is not a printer's file. For a printer, ask which one and see `kernfinch press-profile --help`.
