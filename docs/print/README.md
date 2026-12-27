# Magazines, newsletters, flyers and more

Kernfinch makes more than books. Each piece on this page came from a short text and one command.

![A poster, a magazine, a menu, a newsletter, a brochure, a flyer and a handout](pieces.webp)

## Start with a template

Pick a kind, and Kernfinch writes a text for you to fill in:

```sh
kernfinch start newsletter --out my-news.md
```

Open `my-news.md`, put your own words in, then make it:

```sh
kernfinch make my-news.md --out my-news
```

The folder `my-news` holds `newsletter.pdf` to read or send, `print.pdf` with 3 mm of bleed for a printer, and `layout.json` for InDesign.

| Kind | What you get | Usual size | Text to fill in | Finished text | Sample |
| --- | --- | --- | --- | --- | --- |
| Magazine | A cover, contents, articles with their pictures and a back cover | 8.5 × 11 in | [template](../../src/kernfinch/edition/starters/magazine.md) | [text](../../examples/print/magazine.md) | [PDF](magazine.pdf) |
| Newsletter | A masthead, a lead story, news in columns and boxes | 8.5 × 11 in | [template](../../src/kernfinch/edition/starters/newsletter.md) | [text](../../examples/print/newsletter.md) | [PDF](newsletter.pdf) |
| Flyer | One side with a picture, the facts and what to do | 5.5 × 8.5 in | [template](../../src/kernfinch/edition/starters/flyer.md) | [text](../../examples/print/flyer.md) | [PDF](flyer.pdf) |
| Poster | One picture, a large title, the date and the place | 11 × 17 in | [template](../../src/kernfinch/edition/starters/poster.md) | [text](../../examples/print/poster.md) | [PDF](poster.pdf) |
| Handout | Notes, steps, tables and lines to write on | 8.5 × 11 in | [template](../../src/kernfinch/edition/starters/handout.md) | [text](../../examples/print/handout.md) | [PDF](handout.pdf) |
| Brochure | A sheet with two sides that folds into three | 11 × 8.5 in | [template](../../src/kernfinch/edition/starters/brochure.md) | [text](../../examples/print/brochure.md) | [PDF](brochure.pdf) |
| Menu | Dishes and prices under their headings | 7 × 11 in | [template](../../src/kernfinch/edition/starters/menu.md) | [text](../../examples/print/menu.md) | [PDF](menu.pdf) |
| Postcard | A picture side, and a side for the message and address | 6 × 4 in | [template](../../src/kernfinch/edition/starters/postcard.md) | [text](../../examples/print/postcard.md) | [PDF](postcard.pdf) |

Leave `picture:` empty and Kernfinch draws one in the colors of the style.

## Change the look

All 25 [styles](../styles/README.md) work with every kind. Here is one newsletter in five of them. Only `--style` changed.

![One newsletter in five styles](looks.webp)

The size changes the same way. `--size 210x297` gives A4, and `--size 420x594` turns the poster into A2. Kernfinch says so when a picture is too small for that.

## The samples

### Magazine: Verdant

[![Magazine in the style greenhouse](magazine.webp)](magazine.pdf)

The first article gets the cover and the most room. The contents page writes itself. A tall picture under a title fills a page, and a wide one opens the article.

Style `greenhouse`, 8 pages. [Text](../../examples/print/magazine.md) · [PDF](magazine.pdf)

### Newsletter: The Quayside Post

[![Newsletter in the style broadsheet](newsletter.webp)](newsletter.pdf)

The first story leads. Boxes above it stand at the side, under a list of what is in the issue.

Style `broadsheet`, 2 pages. [Text](../../examples/print/newsletter.md) · [PDF](newsletter.pdf)

### Flyer: Campfire Night

[![Flyer in the style wildwood](flyer.webp)](flyer.pdf)

The date, time, place and price come from the lines at the top of the text.

Style `wildwood`, 1 page. [Text](../../examples/print/flyer.md) · [PDF](flyer.pdf)

### Poster: Loud Night

[![Poster in the style riot](poster.webp)](poster.pdf)

The picture fills the sheet, and Kernfinch shades it until the title is easy to read.

Style `riot`, 1 page. [Text](../../examples/print/poster.md) · [PDF](poster.pdf)

### Handout: Sharing a cake fairly

[![Handout in the style chalkboard](handout.webp)](handout.pdf)

Steps, tables, boxes and lines to write on, with room for a name and a date.

Style `chalkboard`, 1 page. [Text](../../examples/print/handout.md) · [PDF](handout.pdf)

### Brochure: The Heron Path

[![Brochure in the style fieldbook](brochure.webp)](brochure.pdf)

Two sides that fold into three. The panel that folds in is a little narrower, and the result says where to fold.

Style `fieldbook`, 2 pages. [Text](../../examples/print/brochure.md) · [PDF](brochure.pdf)

### Menu: Sunday Table

[![Menu in the style saffron](menu.webp)](menu.pdf)

Type `- Dish | what is in it | price`. A small page gets smaller type.

Style `saffron`, 1 page. [Text](../../examples/print/menu.md) · [PDF](menu.pdf)

### Postcard: Wish You Were Here

[![Postcard in the style dustline](postcard.webp)](postcard.pdf)

A picture side, and a side for your message, a stamp and an address.

Style `dustline`, 2 pages. [Text](../../examples/print/postcard.md) · [PDF](postcard.pdf)

## Marks you can use in the text

| Type | To get |
| --- | --- |
| `# Title` | An article, a story or a section |
| `*A sentence*` under the title | The line below the title |
| `By Name` | The name of the writer |
| `## Heading` | A heading |
| `> Words` | A quote in large type |
| `- Point` or `1. Step` | A list |
| `:::box {title="Title"}` to `:::` | A box |
| `![What it shows](picture.jpg)` | A picture |
| `![What it shows](picture.jpg){top}` | A picture that keeps its top when it is cut |
| `___` | A line to write on |

## Edit it in InDesign

```sh
kernfinch export-idml my-news/layout.json --out my-news.idml
```

The pictures on this page were made with AI. The people, places and events are invented.
