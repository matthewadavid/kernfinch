# Credits and third-party resources

Kernfinch itself has the [MIT License](LICENSE). What follows has licenses of its own.

## Typefaces

Every typeface has the SIL Open Font License 1.1. You may use them in books that you sell. They come from [Google Fonts](https://github.com/google/fonts), and each notice is in the package beside its fonts.

| Typeface | Notice |
| --- | --- |
| Abril Fatface | [abrilfatface-OFL.txt](src/kernfinch/fonts/abrilfatface-OFL.txt) |
| Alegreya | [alegreya-OFL.txt](src/kernfinch/fonts/alegreya-OFL.txt) |
| Alfa Slab One | [alfaslabone-OFL.txt](src/kernfinch/fonts/alfaslabone-OFL.txt) |
| Archivo Black | [archivoblack-OFL.txt](src/kernfinch/fonts/archivoblack-OFL.txt) |
| Bebas Neue | [bebasneue-OFL.txt](src/kernfinch/fonts/bebasneue-OFL.txt) |
| Big Shoulders | [bigshoulders-OFL.txt](src/kernfinch/fonts/bigshoulders-OFL.txt) |
| Bricolage Grotesque | [bricolagegrotesque-OFL.txt](src/kernfinch/fonts/bricolagegrotesque-OFL.txt) |
| Cinzel | [cinzel-OFL.txt](src/kernfinch/fonts/cinzel-OFL.txt) |
| Courier Prime | [courierprime-OFL.txt](src/kernfinch/fonts/courierprime-OFL.txt) |
| Crimson Pro | [crimsonpro-OFL.txt](src/kernfinch/fonts/crimsonpro-OFL.txt) |
| DM Serif Display | [dmserifdisplay-OFL.txt](src/kernfinch/fonts/dmserifdisplay-OFL.txt) |
| EB Garamond | [ebgaramond-OFL.txt](src/kernfinch/fonts/ebgaramond-OFL.txt) |
| Gelasio | [gelasio-OFL.txt](src/kernfinch/fonts/gelasio-OFL.txt) |
| Gloock | [gloock-OFL.txt](src/kernfinch/fonts/gloock-OFL.txt) |
| Grenze Gotisch | [grenzegotisch-OFL.txt](src/kernfinch/fonts/grenzegotisch-OFL.txt) |
| IBM Plex Mono | [ibmplexmono-OFL.txt](src/kernfinch/fonts/ibmplexmono-OFL.txt) |
| IBM Plex Sans | [ibmplexsans-OFL.txt](src/kernfinch/fonts/ibmplexsans-OFL.txt) |
| IBM Plex Serif | [ibmplexserif-OFL.txt](src/kernfinch/fonts/ibmplexserif-OFL.txt) |
| IM FELL English SC | [imfellenglishsc-OFL.txt](src/kernfinch/fonts/imfellenglishsc-OFL.txt) |
| Instrument Sans | [instrumentsans-OFL.txt](src/kernfinch/fonts/instrumentsans-OFL.txt) |
| Instrument Serif | [instrumentserif-OFL.txt](src/kernfinch/fonts/instrumentserif-OFL.txt) |
| Italiana | [italiana-OFL.txt](src/kernfinch/fonts/italiana-OFL.txt) |
| Kalam | [kalam-OFL.txt](src/kernfinch/fonts/kalam-OFL.txt) |
| Lora | [lora-OFL.txt](src/kernfinch/fonts/lora-OFL.txt) |
| Old Standard TT | [oldstandardtt-OFL.txt](src/kernfinch/fonts/oldstandardtt-OFL.txt) |
| Outfit | [outfit-OFL.txt](src/kernfinch/fonts/outfit-OFL.txt) |
| Poiret One | [poiretone-OFL.txt](src/kernfinch/fonts/poiretone-OFL.txt) |
| Rye | [rye-OFL.txt](src/kernfinch/fonts/rye-OFL.txt) |
| Spectral | [spectral-OFL.txt](src/kernfinch/fonts/spectral-OFL.txt) |
| Tektur | [tektur-OFL.txt](src/kernfinch/fonts/tektur-OFL.txt) |
| Uncial Antiqua | [uncialantiqua-OFL.txt](src/kernfinch/fonts/uncialantiqua-OFL.txt) |
| Work Sans | [worksans-OFL.txt](src/kernfinch/fonts/worksans-OFL.txt) |
| Young Serif | [youngserif-OFL.txt](src/kernfinch/fonts/youngserif-OFL.txt) |

## Software

The [Python project](pyproject.toml) declares dependencies installed separately. [The lockfile](uv.lock) records resolved versions and package hashes. Direct libraries include [Pyphen](https://github.com/Kozea/Pyphen) with its separately installed US English hyphenation dictionary, [ReportLab](https://www.reportlab.com/), [uharfbuzz](https://github.com/harfbuzz/uharfbuzz), [Pillow](https://github.com/python-pillow/Pillow), [pypdf](https://github.com/py-pdf/pypdf), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2), [Pydantic](https://github.com/pydantic/pydantic) and the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). Review their distribution notices, including native components, before redistributing a bundled runtime. The wheel includes the Kernfinch package and fonts, with runtime libraries resolved separately.

Adobe and InDesign are referenced for research and compatibility planning. Kernfinch is independent. No Adobe program, font or artwork is bundled. The research links to third-party projects. CoreIdml is used only by the optional research probe.

Pyphen is offered under the GPL, LGPL or MPL, and its hyphenation dictionaries have licenses of their own. It is installed separately and not changed.

The comparison and verification tools optionally use system installations of Poppler and qpdf.

## Pictures

- The pictures in [examples/styles](examples/styles/art), [examples/one-text](examples/one-text) and [examples/print](examples/print), and in the samples made from them, were generated with an AI image generator (OpenAI's GPT Image) through Runway. [What each was asked to show](examples/styles/pictures.json) is listed. They show no real people. The few that end in `.png` were drawn by a program in this project.
- The pictures of the [illustrated example](examples/illustrated) are drawn by [a program in this project](tools/example_art.py).
- The original [Kernfinch logo picture](brand/kernfinch-original.png) was generated with OpenAI's image generator, as its [notes](brand/creation.md) say.
- The small pictures in the [Lantern Tide test book](tests/fixtures/lantern-tide) were generated with an AI image generator through Runway. They are only for tests.

The names, people, places and books in the samples are invented.
