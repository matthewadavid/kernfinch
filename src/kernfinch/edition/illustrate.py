"""Place supplied art at narrative cues during intake, with an auditable abstention path."""

import re
from collections import defaultdict
from pathlib import Path

from ..model import digest, require, strict_load
from ..pictures import open_picture, upright_size
from .source import Source


def words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _label(stem):
    """Remove catalog numbers and production labels, never an author-supplied cue."""
    s = words(stem)
    s = re.sub(r"^(?:[a-z]{0,3}\d{1,5} |(?:figure|fig|plate|image|img) \d+ )", "", s)
    s = re.sub(r"^(?:npc|head|identity|portrait|plate|opener|illustration|spot) ", "", s)
    return re.sub(r"(?: (?:final|print|rgb|cmyk|v\d+|\d+dpi|[24]k))+$", "", s)


def _fold(value):
    import unicodedata

    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c)
        ).split()
    )


def _passages(source):
    for chapter, _, blocks in source.chapters:
        if chapter == "front":
            continue
        heading = topic = None
        for i, b in enumerate(blocks):
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if b.kind == "section":
                heading = topic = b
            elif b.kind in ("h2", "h3"):
                topic = b
            if (
                not heading
                or heading.attr.get("family")
                in {"title", "toc", "copyright", "half-title", "epigraph", "map", "handout"}
                or heading.attr.get("layout")
                or heading.attr.get("cols") == "2"
            ):
                continue
            # Empty map sections may accept an exact heading match. Do not split a
            # list, a table introduction, a heading chain or a passage with linked art.
            empty = b is heading and (not nxt or nxt.kind == "section")
            # A section entirely composed of profile fields has no prose.
            # Anchor at the last field only, never inside a list.
            profile = (
                b.kind in ("bullet", "number")
                and (not nxt or nxt.kind == "section")
                and topic is heading
                and i
                and blocks[i - 1].kind == b.kind
            )
            if not empty and not profile and (b.kind != "body" or b.text.rstrip().endswith(":")):
                continue
            if nxt and nxt.kind in ("art", "table", "footnote", "dm", "sidebar"):
                continue
            labels = tuple(
                " " + _fold(words(v)) + " "
                for v in (heading.text, topic.text, b.text if b.kind == "body" else "")
            )
            yield chapter, heading, topic, b, nxt, labels


def assign(source, cues):
    """Rank explicit phrases, section and subheading matches before unique prose."""
    passages = list(_passages(source))
    following = {b.src: (b, nxt) for _, _, _, b, nxt, _ in passages}
    decisions = []
    candidates = []
    for file, cue in cues:
        phrase = words(cue.get("phrase", file.stem))
        section = cue.get("section")
        row = dict(file=file.name, phrase=phrase, status="review")
        decisions.append(row)
        label = phrase if "phrase" in cue else _label(file.stem)
        if label != phrase:
            row["label"] = label
        if len(label) < 4 or set(label.split()) <= {
            "cover",
            "artwork",
            "image",
            "title",
            "logo",
            "hero",
            "chapter",
            "opener",
            "art",
            "front",
            "back",
            "final",
            "map",
            "spot",
            "portrait",
            "plate",
            "page",
        }:
            row["reason"] = "Supply a specific narrative phrase"
            continue
        matches = {}
        needle = " " + _fold(label) + " "
        for chapter, h, topic, b, nxt, (title, sub, prose) in passages:
            if section and section != h.key:
                continue
            direct = needle in title
            local = topic is not h and needle in sub
            body = needle in prose
            if not (direct or local or body):
                continue
            heading = topic if local else h
            exact = needle == (sub if local else title)
            score = (8 if exact else 5 if direct or local else 0) + int(body)
            # An isolated multiword label is stronger evidence than a passing
            # mention elsewhere. Keep ambiguous section ties for review.
            standalone = needle == prose and len(label.split()) > 1 and not (direct or local)
            if standalone:
                score = 7
            if score > matches.get(heading.src, (-1,))[0]:
                evidence = "subheading" if local else "heading" if direct else "prose"
                if body and (local or direct):
                    evidence += " and prose"
                if standalone:
                    if not nxt or nxt.kind != "body" or nxt.src not in following:
                        continue
                    # Keep a portrait with its description, not between a name and its first line.
                    b, nxt = following[nxt.src]
                    evidence = "standalone label"
                matches[heading.src] = score, chapter, h, b, nxt, evidence, heading
        if not matches:
            row["reason"] = "No matching passage"
            continue
        best = max(x[0] for x in matches.values())
        choices = [v for v in matches.values() if v[0] == best]
        target = cue.get("target")
        if target:
            choices = [v for v in choices if v[6].src == target]
            if len(choices) != 1:
                row["reason"] = "Check the selected heading against the current matches"
                continue
        if len(choices) > 1 and not section and best == 0:
            # A unique, explicitly labelled index entry takes precedence over a passing mention.
            named = [
                v
                for v in choices
                if re.search(r"\b(?:NPCs|characters|bestiary|creatures)\b", v[2].text, re.I)
                and re.match(r"^" + re.escape(label) + r"(?: |$)", _fold(words(v[3].text)))
            ]
            if len(named) == 1:
                choices = named
        if len(choices) > 1:
            row.update(
                reason="Ambiguous section",
                sections=[x[2].key for x in choices],
                locations=[x[6].src for x in choices],
                options=[
                    dict(
                        target=x[6].src,
                        section=x[2].key,
                        chapter=x[2].text,
                        heading=x[6].text,
                        context=x[3].text[:140],
                    )
                    for x in choices
                ],
            )
            continue
        candidates.append((("phrase" in cue, best, len(label)), row, choices[0]))
    occupied = set()
    for _, row, (_, chapter, h, b, nxt, evidence, heading) in sorted(
        candidates, key=lambda c: c[0], reverse=True
    ):
        if b.src in occupied:
            row["reason"] = "Another illustration already uses this passage"
            continue
        occupied.add(b.src)
        row.update(
            status="placed",
            chapter=chapter,
            section=h.key,
            after=b.src,
            before_line=int(nxt.src.rsplit(":", 1)[1]) if nxt else None,
            evidence=evidence,
            matched_heading=heading.text,
            heading_source=heading.src,
        )
    return decisions


def insert(root, pool):
    from .intake import copy_image

    pool = Path(pool)
    require(pool.is_dir(), "art", "Choose an illustration folder")
    manifest = pool / "cues.json"
    hints = strict_load(manifest.read_bytes()) if manifest.is_file() else {}
    files = sorted(
        p
        for p in pool.iterdir()
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"} and not p.name.startswith(".")
    )
    require(
        0 < len(files) <= 100 and isinstance(hints, dict) and set(hints) <= {f.name for f in files},
        "art",
        "Choose 1–100 images and use their exact filenames in cues.json",
    )
    cues = [(file, hints.get(file.name, {})) for file in files]
    for file, cue in cues:
        require(
            isinstance(cue, dict)
            and set(cue) <= {"phrase", "section", "alt", "target"}
            and all(isinstance(v, str) and v.strip() and len(v) <= 500 for v in cue.values())
            and not re.search(r'[{}\r\n"\\]', cue.get("alt", "")),
            "art",
            "Use plain phrase, section and alt text",
            file=file.name,
        )
    source = Source(root)
    decisions = assign(source, cues)
    additions = defaultdict(list)
    (root / "art").mkdir(exist_ok=True)
    for row, (file, cue) in zip(decisions, cues, strict=True):
        if row["status"] != "placed":
            continue
        slot = "story-" + digest([file.name, row["after"]])[:20]
        image = copy_image(file, pool, root / "art", slot)
        alt = cue.get("alt", "")
        with open_picture(file) as im:
            size = upright_size(im)
            row.update(size=list(size), source_ppi_at_6in=round(size[0] / 6))
        row.update(slot=slot, sha256=image["sha256"], alt_pending=not bool(alt), fit="contain")
        # A plate with native aspect ratio preserves map labels and face boundaries.
        description = f' alt="{alt}"' if alt else ""
        insert_text = (
            f'\n:::art {{slot="{slot}" layout="plate" resolution="print"{description}}}\n:::\n'
        )
        additions[row["chapter"]].append((row["before_line"], insert_text))
    for chapter, changes in additions.items():
        path = source.path(f"manuscript/{chapter}.md")
        lines = path.read_text(encoding="utf-8").splitlines()
        for n, text in sorted(changes, key=lambda x: x[0] or len(lines) + 1, reverse=True):
            lines.insert(n - 1 if n else len(lines), text)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return decisions
