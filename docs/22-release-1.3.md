# Kernfinch 1.3

18 December 2026. Version 1.3 sets translated editions and exports whole books to InDesign. It was tested on one adventure in five languages (30 pages each) and on the four manuscripts used for 1.2.

## Translated editions

Set `hyphen_language` to the book's language before importing the Word file. French, German, Spanish and Portuguese are supported alongside English. See [Translated manuscripts](20-interchange.md#translated-manuscripts).

- Stat blocks are recognised with their labels and ability names in each language.
- With `--literary`, chapter headings such as "Chapitre un" or "Kapitel 3" are read as chapter numbers.
- The words the book adds itself, such as Contents, Notes and Page, follow the language.
- Page numbers of the original edition left in the text are counted and listed, so they can be replaced with live references. Page labels in headings, such as "PDF 02", are removed.
- The PDF names its language for screen readers.
- The spelling report checks French and Italian elisions by the word after the apostrophe, and says when a dictionary is too small to rely on.

## Books to InDesign

```sh
./kernfinch export-idml my-book --out my-book.idml
```

`export-idml` now takes a book folder as well as a page document. Agents can use `layout_edition_idml`. See [Books to InDesign](20-interchange.md#books-to-indesign).

- Running text is live text in threaded frames, with named paragraph styles.
- Tables, boxed text, stat blocks and pictures keep their places. Page numbers are InDesign's own.
- Each export lists the fonts to install and what was left out.

## Novels

- The contents page shows chapter numbers.
- The tail of a large "Q" no longer touches the line below it.

## Fixed since 1.2

- A linked picture in an IDML export of a page document sat half a page too high inside its frame. Export those documents again.
- A regional language code with no hyphenation patterns of its own uses the general ones for the language.
- A blank line made with two line breaks in Word starts a new paragraph.

## Upgrading

Existing books need no changes, and design files stay at `"version": "1.1"`. The contents page of a book with numbered chapters changes, because it now shows the numbers. PDFs record the Kernfinch version, so file hashes differ from 1.2 even where the pages are the same.

## Not tested

- **InDesign with the right fonts.** A 52-page sample was opened in InDesign Server, which did not have the Spectral font. Line breaks with Spectral installed are unknown.
- **Linked pictures in InDesign.** The test used pictures embedded in the file. A normal export links to files on disk.
- **The translations themselves.** The layout was checked, not the language. A fluent reader should read each edition before it is published.

## Not yet

- In InDesign, footnotes, page references and contents entries are plain text. Soft picture edges are cut straight.
- The Spanish spelling dictionary is small and flags many correct words.
- Japanese and other scripts without spaces between words are not supported.
- PDF/X files still need checking with an independent validator.

The [feature map](feature-map.csv) lists the state of every topic.
