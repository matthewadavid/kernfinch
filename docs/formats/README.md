# One text, many books

Every book on this page has the same words. They come from one file, [lighthouse.md](../../examples/one-text/lighthouse.md), and nobody touched it between one book and the next.

## One book in five sizes

The style stays the same, here *Saltwind*. Only `--size` changes. The pictures share one scale.

![The same book in five page sizes, with its cover above and a page below](sizes.webp)

Kernfinch does not shrink or stretch a page. It sets the book again: the type stays easy to read, the margins follow the page, and a page that is wide enough gets two columns.

| Size | Inches | Often used for | Add | Sample |
| --- | --- | --- | --- | --- |
| Pocket | 5 × 7 in | Gift books and poetry | `--size 127x177.8` | [7 pages](size-pocket.pdf) |
| Novel | 5.5 × 8.5 in | Fiction and memoir | `--size 139.7x215.9` | [5 pages](size-novel.pdf) |
| Trade | 6 × 9 in | Most paperbacks | `--size 152.4x228.6` | [5 pages](size-trade.pdf) |
| Square | 8.3 × 8.3 in | Children's and photo books | `--size 210x210` | [5 pages](size-square.pdf) |
| Letter | 8.5 × 11 in | Manuals and game books | `--size 215.9x279.4` | [5 pages](size-letter.pdf) |

```sh
kernfinch make lighthouse.md --style saltwind --size 127x177.8 --out pocket
kernfinch make lighthouse.md --style saltwind --size 215.9x279.4 --out letter
```

Any size from 127 × 178 mm to 216 × 305 mm works, as long as the page is not wider than it is high. Ask your printer which sizes it offers before you choose.

## One text in eight styles

Now only `--style` changes. A lighthouse keeper's guide becomes a novel, a picture book, a rulebook, a manual, a ghost story, a newspaper, a zine and a gentle handbook.

![The same text in eight styles, each with its cover and a page](styles.webp)

| Style | Made for | Add | Sample |
| --- | --- | --- | --- |
| Lamplight | Literary novels, memoirs and essays | `--style lamplight` | [PDF](style-lamplight.pdf) |
| Jellybean | Picture books and early readers | `--style jellybean` | [PDF](style-jellybean.pdf) |
| Emberkeep | Fantasy adventures and rulebooks | `--style emberkeep` | [PDF](style-emberkeep.pdf) |
| Blueprint | Technical manuals, kits and how-to guides | `--style blueprint` | [PDF](style-blueprint.pdf) |
| Ravenwood | Gothic, horror and ghost stories | `--style ravenwood` | [PDF](style-ravenwood.pdf) |
| Broadsheet | Newspapers, journals and annual reviews | `--style broadsheet` | [PDF](style-broadsheet.pdf) |
| Riot | Zines, music and youth culture | `--style riot` | [PDF](style-riot.pdf) |
| Greenhouse | Gardening, craft and wellbeing | `--style greenhouse` | [PDF](style-greenhouse.pdf) |

To see your own text in every style, run this in the folder with your story:

```sh
for style in lamplight jellybean emberkeep blueprint; do
  kernfinch make story.md --style $style --author "Your Name" --out try-$style
done
```

The [gallery](../styles/README.md) has all 25 styles.
