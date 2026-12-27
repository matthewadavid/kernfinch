<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/kernfinch-logo-dark.svg">
    <img src="brand/kernfinch-logo.svg" alt="Kernfinch" width="320">
  </picture>
</p>

<h3 align="center">Turn a manuscript into a finished book.</h3>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#install">Install</a> ·
  <a href="docs/styles/README.md">All 25 styles</a> ·
  <a href="#magazines-newsletters-flyers-and-more">Print pieces</a> ·
  <a href="#make-a-style-your-own">Your own style</a> ·
  <a href="docs/technical.md">Technical guide</a>
</p>

<p align="center">
  <a href="docs/styles/README.md"><img src="docs/styles/shelf.webp" alt="Fourteen book covers made with Kernfinch, each in another style"></a>
</p>

Give Kernfinch a Word or Markdown file and the name of a style. It sets the pages, makes a cover and gives you a PDF. Every cover above came out of one command: a picture went in, and Kernfinch shaded it and placed the title. Without a picture, it draws one.

It runs on your own computer. Your manuscript is not uploaded and is never changed. Kernfinch is free, and so are the typefaces, for books that you sell too.

## How it works

**1. Write.** Use Word, or plain text with a few marks in it.

**2. Pick a style.** There are 25, from picture books to pirate gazetteers.

**3. Make the book.**

```sh
kernfinch make examples/styles/saffron.md --style saffron --out my-cookbook
```

<p align="center">
  <img src="docs/styles/before-and-after.webp" alt="The text of a recipe on the left. On the right, the cover and two pages that Kernfinch made of it">
</p>

To try this one yourself, download [saffron.md](examples/styles/saffron.md) first, or use a text of your own. The folder `my-cookbook` now holds `book.pdf` to read or send, the inside pages in `print/`, and everything you need to go on working.

## One text, many books

The same words, in the same file. Only the size changes:

<p align="center">
  <a href="docs/formats/README.md"><img src="docs/formats/sizes.webp" alt="One book in five page sizes, from pocket to letter, each with its cover and a page"></a>
</p>

Or only the style:

<p align="center">
  <a href="docs/formats/README.md"><img src="docs/formats/styles.webp" alt="One text in eight styles, from a novel to a zine, each with its cover and a page"></a>
</p>

Kernfinch sets the book again each time, so the type stays easy to read and the margins follow the page. [See how, with the samples](docs/formats/README.md).

## Magazines, newsletters, flyers and more

<p align="center">
  <a href="docs/print/README.md"><img src="docs/print/pieces.webp" alt="A poster, a magazine, a menu, a newsletter, a brochure, a flyer and a handout made with Kernfinch"></a>
</p>

There are templates for a magazine, newsletter, flyer, poster, handout, brochure, menu and postcard. Take one, fill in your words, and make it in any of the 25 styles:

```sh
kernfinch start newsletter --out my-news.md
kernfinch make my-news.md --out my-news
```

You get a PDF to send and one with bleed for a printer. [See all eight, with their texts](docs/print/README.md).

## Install

On a Mac or Linux, paste this line into a terminal:

```sh
curl -LsSf https://raw.githubusercontent.com/matthewadavid/kernfinch/main/install.sh | sh
```

On Windows, install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv tool install --python 3.13 "kernfinch @ https://github.com/matthewadavid/kernfinch/archive/refs/heads/main.zip"
```

You do not need Python, and you do not need administrator rights. Type `kernfinch` to see the first steps. To remove it, run `uv tool uninstall kernfinch`.

### Use it by talking to Claude

In [Claude Code](https://claude.com/claude-code), add the plugin:

```
/plugin install kernfinch --marketplace matthewadavid/kernfinch
```

Then ask in your own words: *“Make a book of story.docx. It is a ghost story, so make it look like one.”* Claude picks a style with you, makes the book, looks at the pages and changes what you ask for.

Kernfinch also works with other agents through [MCP](docs/technical.md#mcp).

## The styles

Click a picture to open the sample book. The [gallery](docs/styles/README.md) shows all 25 at full size, with the text behind each one.

### Fiction

<table><tr>
<td width="20%" align="center" valign="top"><a href="docs/styles/lamplight.pdf"><img src="docs/styles/covers/lamplight.webp" alt="Cover in Lamplight" width="150"></a><br><b>Lamplight</b><br><sub>Literary novels, memoirs and essays</sub><br><code>lamplight</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/foxglove.pdf"><img src="docs/styles/covers/foxglove.webp" alt="Cover in Foxglove" width="150"></a><br><b>Foxglove</b><br><sub>Romance, sagas and book-club fiction</sub><br><code>foxglove</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/undertow.pdf"><img src="docs/styles/covers/undertow.webp" alt="Cover in Undertow" width="150"></a><br><b>Undertow</b><br><sub>Thrillers, crime and suspense</sub><br><code>undertow</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/ravenwood.pdf"><img src="docs/styles/covers/ravenwood.webp" alt="Cover in Ravenwood" width="150"></a><br><b>Ravenwood</b><br><sub>Gothic, horror and ghost stories</sub><br><code>ravenwood</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/goldleaf.pdf"><img src="docs/styles/covers/goldleaf.webp" alt="Cover in Goldleaf" width="150"></a><br><b>Goldleaf</b><br><sub>Historical fiction, glamour and golden-age mysteries</sub><br><code>goldleaf</code></td>
</tr></table>

### Children and folk tales

<table><tr>
<td width="20%" align="center" valign="top"><a href="docs/styles/jellybean.pdf"><img src="docs/styles/covers/jellybean.webp" alt="Cover in Jellybean" width="150"></a><br><b>Jellybean</b><br><sub>Picture books and early readers</sub><br><code>jellybean</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/paper-boat.pdf"><img src="docs/styles/covers/paper-boat.webp" alt="Cover in Paper Boat" width="150"></a><br><b>Paper Boat</b><br><sub>Bedtime stories and gentle picture books</sub><br><code>paper-boat</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/wildwood.pdf"><img src="docs/styles/covers/wildwood.webp" alt="Cover in Wildwood" width="150"></a><br><b>Wildwood</b><br><sub>Folk tales, myths and fables</sub><br><code>wildwood</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/stargazer.pdf"><img src="docs/styles/covers/stargazer.webp" alt="Cover in Stargazer" width="150"></a><br><b>Stargazer</b><br><sub>Science and nature for young readers</sub><br><code>stargazer</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/treehouse.pdf"><img src="docs/styles/covers/treehouse.webp" alt="Cover in Treehouse" width="150"></a><br><b>Treehouse</b><br><sub>Activity books, camps and clubs</sub><br><code>treehouse</code></td>
</tr></table>

### Games and adventure

<table><tr>
<td width="20%" align="center" valign="top"><a href="docs/styles/emberkeep.pdf"><img src="docs/styles/covers/emberkeep.webp" alt="Cover in Emberkeep" width="150"></a><br><b>Emberkeep</b><br><sub>Fantasy adventures and rulebooks</sub><br><code>emberkeep</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/starfall.pdf"><img src="docs/styles/covers/starfall.webp" alt="Cover in Starfall" width="150"></a><br><b>Starfall</b><br><sub>Science fiction games and space opera</sub><br><code>starfall</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/gumshoe.pdf"><img src="docs/styles/covers/gumshoe.webp" alt="Cover in Gumshoe" width="150"></a><br><b>Gumshoe</b><br><sub>Mysteries to solve, case files and puzzle hunts</sub><br><code>gumshoe</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/saltwind.pdf"><img src="docs/styles/covers/saltwind.webp" alt="Cover in Saltwind" width="150"></a><br><b>Saltwind</b><br><sub>Pirates, sea voyages and island gazetteers</sub><br><code>saltwind</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/dustline.pdf"><img src="docs/styles/covers/dustline.webp" alt="Cover in Dustline" width="150"></a><br><b>Dustline</b><br><sub>Westerns and frontier adventures</sub><br><code>dustline</code></td>
</tr></table>

### Know-how

<table><tr>
<td width="20%" align="center" valign="top"><a href="docs/styles/fieldbook.pdf"><img src="docs/styles/covers/fieldbook.webp" alt="Cover in Fieldbook" width="150"></a><br><b>Fieldbook</b><br><sub>Nature guides, walks and local history</sub><br><code>fieldbook</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/blueprint.pdf"><img src="docs/styles/covers/blueprint.webp" alt="Cover in Blueprint" width="150"></a><br><b>Blueprint</b><br><sub>Technical manuals, kits and how-to guides</sub><br><code>blueprint</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/saffron.pdf"><img src="docs/styles/covers/saffron.webp" alt="Cover in Saffron" width="150"></a><br><b>Saffron</b><br><sub>Cookbooks and food writing</sub><br><code>saffron</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/greenhouse.pdf"><img src="docs/styles/covers/greenhouse.webp" alt="Cover in Greenhouse" width="150"></a><br><b>Greenhouse</b><br><sub>Gardening, craft and wellbeing</sub><br><code>greenhouse</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/chalkboard.pdf"><img src="docs/styles/covers/chalkboard.webp" alt="Cover in Chalkboard" width="150"></a><br><b>Chalkboard</b><br><sub>Textbooks, courses and workbooks</sub><br><code>chalkboard</code></td>
</tr></table>

### Magazines, art and poetry

<table><tr>
<td width="20%" align="center" valign="top"><a href="docs/styles/broadsheet.pdf"><img src="docs/styles/covers/broadsheet.webp" alt="Cover in Broadsheet" width="150"></a><br><b>Broadsheet</b><br><sub>Newspapers, journals and annual reviews</sub><br><code>broadsheet</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/gridline.pdf"><img src="docs/styles/covers/gridline.webp" alt="Cover in Gridline" width="150"></a><br><b>Gridline</b><br><sub>Design books, reports and portfolios</sub><br><code>gridline</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/gallery.pdf"><img src="docs/styles/covers/gallery.webp" alt="Cover in Gallery" width="150"></a><br><b>Gallery</b><br><sub>Art catalogs, photography and exhibitions</sub><br><code>gallery</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/riot.pdf"><img src="docs/styles/covers/riot.webp" alt="Cover in Riot" width="150"></a><br><b>Riot</b><br><sub>Zines, music and youth culture</sub><br><code>riot</code></td>
<td width="20%" align="center" valign="top"><a href="docs/styles/stillwater.pdf"><img src="docs/styles/covers/stillwater.webp" alt="Cover in Stillwater" width="150"></a><br><b>Stillwater</b><br><sub>Poetry, prayers and short pieces</sub><br><code>stillwater</code></td>
</tr></table>

## Your first book

```sh
kernfinch style-list "a ghost story set in winter"
kernfinch make story.docx --style ravenwood --title "The Winter Tenant" --author "Iris Calloway" --out winter-tenant
```

The first line names three styles that suit your words, why, and what each is not for. Without a description it lists all 25.

Then try changing one thing at a time. Give each version a new folder with `--out`.

| To change | Add |
| --- | --- |
| The style | `--style undertow` |
| The drawing on the cover | `--drawing ship` |
| The cover, with a picture of your own | `--cover my-picture.jpg` |
| The page size, in millimetres | `--size 152.4x228.6` |
| The page layout | `--template atlas` (list them with `kernfinch templates`) |
| The pictures | `--illustrations my-pictures` |

A cover picture fills the page. Kernfinch shades it in the colors of the style until the title is easy to read. For a picture in a frame, add `--cover-look framed`, `arch`, `band`, `medallion`, `label` or `full`.

A Markdown file can also carry its own title, author and style, as the [sample texts](examples/styles) do. Then `kernfinch make story.md --out my-book` is enough.

## Make a style your own

Copy a style, change its colors and typefaces, and keep it on your computer:

```sh
mkdir -p ~/.kernfinch/styles
kernfinch brands lamplight > ~/.kernfinch/styles/my-press.json
```

Edit the file, and `--style my-press` works like any other style. Styles in that folder are yours alone: they are never part of this project. The [Brand Studio guide](docs/28-brand-studio.md) explains each setting, and how to add a logo or take a style from a PDF.

## When you need more

Kernfinch is a full layout program underneath.

- **Pages:** facing pages, footnotes, contents, cross-references, tables across pages, sidebars, stat blocks and pictures that text flows around.
- **Print:** paperback covers, hard cases and dust jackets with spines, bleed, CMYK and checks for common printers.
- **InDesign:** export a whole book as an editable file.
- **Checks:** lines left alone, pictures that are too small, missing characters and colors that are hard to read.
- **Editing:** a visual editor in the browser, with every version kept.

Start with the [technical guide](docs/technical.md). What is new is in the [changelog](docs/changelog.md).

A PDF for the screen is not a printer's file. Order one printed copy before you print many, and read the [production notes](docs/06-production.md) first.

## License

Kernfinch is free to use, change and share under the [MIT License](LICENSE). The typefaces have the SIL Open Font License. [Credits](THIRD_PARTY.md) lists them, and says where the pictures come from.
