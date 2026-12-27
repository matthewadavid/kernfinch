# Kernfinch 1.4

18 December 2026. Version 1.4 is about books read on screen: links, one finished PDF with its cover, and page references that look after themselves. It was tested on the five language editions and three other manuscripts used for 1.3.

## Links

Contents entries and page references are links in the PDF. A click goes to the page. In the contents the whole line is a link; in the text it is the page number. Links have no underline or colour, so pages look as they did.

- Each link has a label for screen readers in the book's language, such as "Page 22" or "Seite 22".
- Every build checks that each link leads to the right page, and stops if one does not. The report counts them under `verification.links`.
- PDF/X files from `press` have no links, because the standard does not allow them inside the page.

## One PDF to read

```sh
./kernfinch reading-pdf my-book --cover cover/cover.json --out "My Book.pdf"
```

The new command builds the book and puts its cover in front, cut to the page size, with the bookmarks and links kept. The viewer's page numbers match the printed ones. Agents can use `layout_edition_reading`. See [Make a PDF to read on screen](07-native.md#make-a-pdf-to-read-on-screen).

## Page references from Word

Some Word files carry another edition's page numbers, both in the text ("S. 18") and as labels on the headings ("PDF 18"). The import now matches the two, and turns each typed number into a reference that follows its heading. See [Translated manuscripts](20-interchange.md#translated-manuscripts).

- `page_references` lists each number that was linked, with the words around it and where it leads.
- `typed_pages` lists each number left as typed, with the words around it. Before, the import only counted them.

## Upgrading

Existing books need no changes, and design files stay at `"version": "1.1"`. In the books compared, no word moved. Build a book again to add its links. File hashes differ from 1.3.

Import a Word file again only if you want its typed numbers linked. A new import does not keep references or other changes made by hand in the manuscript.

## Not tested

- **Links in PDF viewers.** The links were checked by reading the files. They were not clicked in each viewer.
- **Label matching on other books.** It was tested on one adventure in German, Spanish and Portuguese, where 17 of 18 references in each were linked to the right chapter.
- The limits on InDesign and on translations listed for [1.3](22-release-1.3.md#not-tested) still apply.

## Not yet

- A matched number leads to the first page of its chapter unless the sentence names a section. Where a chapter now runs to two pages, three or four references in each test book were a page early.
- A file without heading labels gets no automatic references, only the list.
- In InDesign, footnotes, page references and contents entries are plain text.
- The Spanish spelling dictionary is small and flags many correct words.
- PDF/X files still need checking with an independent validator.

The [feature map](feature-map.csv) lists the state of every topic.
