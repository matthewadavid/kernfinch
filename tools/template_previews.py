"""Build all forty previews from the engine with public fixtures only."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from kernfinch.edition.brands import catalog
from kernfinch.edition.publication import check, publish
from kernfinch.edition.sheets import sample
from kernfinch.edition.templates import library, plan

ROOT = Path(__file__).resolve().parents[1]
PREVIEWS = ROOT / "src/kernfinch/edition/previews"
PAIRS = {
    "fiction": ("goldleaf", "The Last Crossing", "Chapter seven"),
    "illustrated": ("ravenwood", "The Boat in the Mist", "An estuary tale"),
    "adventure": ("lamplight", "The Drowned Town", "Encounter three"),
    "profiles": ("undertow", "The Lantern Keeper", "Ally 04"),
    "reference": ("starfall", "Tidal Measurements", "Survey log"),
    "editorial": ("undertow", "A Vanishing Coast", "Field notes"),
    "campaign": ("starfall", "", ""),
    "covers": ("ravenwood", "", ""),
    "handouts": ("lamplight", "", ""),
}
COPY = """At low water a second town appears along the quay. Its streets run out to sea, past the iron rings where boats once tied up, then vanish into channels of black mud.

My father could tell the hour from the green line on the wall. I have to use a notebook, and the notebook has its own habits. It fills from the back when I am cold and from the front when I am patient.

The gulls know the timetable better than any of us. They arrive a quarter of an hour before the sand does and stand in a line along the wall, facing the wind, as if the tide were a ship that had promised to dock.

By the time the slipway is dry the town has two kinds of street. One runs between houses and has names. The other runs between sandbanks and has none, though everyone who walks it knows exactly where it goes.

Children cross it to the far bank for a dare. Dogs cross it because the children did. Nobody crosses it after the church clock strikes the half, because by then the water is already turning in the deep channel and only the gulls can see it."""


BOX = """:::read-aloud
The bell sounds once. Along the wall every boat turns to face the sea, although there is no wind and the water has gone.
:::"""
CHANCES = """Table: What the mud gives back
| d6 | Find | Worth |
| --- | --- | --- |
| **1–2** | A brass button with an anchor on it | 1 sp |
| **3–4** | A lantern that still smells of oil | 2 gp |
| **5** | The church key, bent | 15 gp |
| **6** | A boot, with its owner some way behind | A story |"""
KEEPER = """:::statblock {page="flow"}
name: Lantern Keeper
type: Medium humanoid, neutral good
Armor Class: 13 (oilskin coat)
Hit Points: 27 (5d8 + 5)
Speed: 30 ft.
abilities: 12 (+1) 14 (+2) 12 (+1) 11 (+0) 16 (+3) 13 (+1)
Skills: Perception +5, Survival +5
Senses: passive Perception 15
Languages: Common and the signals of the quay
Challenge: 1 (200 XP)
*Knows the Tide.* The keeper always knows how long the streets stay dry.
### Actions
*Boat Hook.* Melee attack: +4 to hit, reach 10 ft., one target. Hit: 6 (1d8 + 2) piercing damage.
*Raise the Lantern.* Every creature in the light can see through mist until the keeper's next turn.
:::"""


def fixture(root, t):
    group = t.collection
    _, title, kicker = PAIRS[group]
    m = root / "manuscript"
    m.mkdir(parents=True)
    (root / "system.json").write_text(
        json.dumps(dict(version="1.1", composer="quality", whole_word_endings=True)),
        encoding="utf-8",
        newline="\n",
    )
    (m / "book.json").write_text(
        json.dumps(
            dict(
                title="The Quiet Estuary",
                author="Mariner Press",
                parts=[],
                chapters={"tide": {"running": title}},
            )
        ),
        encoding="utf-8",
        newline="\n",
    )
    family = "literary" if group in ("fiction", "illustrated") else "reference"
    text = f'# {title} {{#ebb family="{family}" kicker="{kicker}"}}\n\n'
    if group == "illustrated":
        (root / "art").mkdir()
        shutil.copyfile(ROOT / "examples/illustrated/art/quay.png", root / "art/quay.png")
        text += ':::art {slot="quay" layout="half"}\nBoats moored beside the seawall.\n:::\n\n'
    if group == "reference":
        text += (
            COPY.split("\n\n")[0]
            + "\n\nTable:"
            + (ROOT / "examples/edition/manuscript/02_marks.md")
            .read_text(encoding="utf-8")
            .split("Table:")[1]
            .rstrip()
            + "\n\n:::dm\nThe marks were read by the same person on the same morning.\n:::"
        )
    elif group in ("adventure", "profiles", "editorial"):
        # Enough of each part that tells these layouts apart: a box, a table, a stat block.
        first, second, gulls, slipway, _ = COPY.split("\n\n")
        if group == "profiles":
            text += (
                "The keeper knows which streets flood first. Offer a dry match and she will "
                f"lend you her lantern.\n\n{KEEPER}\n\n## At the seawall\n\n{gulls}"
            )
        elif group == "adventure":
            text += f"{first}\n\n{BOX}\n\n## At the seawall\n\n{gulls}\n\n{CHANCES}\n\n{slipway}"
        else:
            text += f"{first}\n\n{second}\n\n## At the seawall\n\n{gulls}\n\n{BOX}\n\n{slipway}"
    else:
        text += COPY
    (m / "tide.md").write_text(text + "\n", encoding="utf-8", newline="\n")


def generate(out, native=False):
    PREVIEWS.mkdir(exist_ok=True)
    with TemporaryDirectory() as tmp:
        for k, t in library().items():
            root = Path(tmp) / k
            root.mkdir()
            if t.parts:
                fixture(root, t)
            recipe = plan(k, catalog()[PAIRS[t.collection][0]])
            dest = out / k
            if not dest.exists():
                publish(
                    recipe,
                    root,
                    dest,
                    sheet=None if t.parts else sample(t),
                    idml=True,
                    native=native,
                )
            check(dest)
            assert json.loads((dest / "design.json").read_bytes()) == recipe.patch()
            with pdfium.PdfDocument(
                dest / ("edition/interior.pdf" if t.parts else "sheet.pdf")
            ) as pdf:
                page = pdf[0]
                bitmap = page.render(scale=min(740 / page.get_width(), 920 / page.get_height()))
                bitmap.to_pil().convert("RGB").save(PREVIEWS / (k + ".webp"), quality=89, method=4)
                bitmap.close()
                page.close()
            print(k, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    generate(args.out, args.native)
