"""Bind reviewed page citations to stable headings or illustrations on Word import."""

import re

from pydantic import Field

from ..model import Model, require
from .pagerefs import HEADING, TYPED_PAGE

KEY = re.compile(r"[\w-]{1,120}")
LIVE = re.compile(r"\{\{page:([\w-]+)\}\}")


class Heading(Model):
    chapter: str
    heading: str


class Citation(Model):
    chapter: str
    old: str = Field(min_length=1, max_length=400)
    new: str = Field(min_length=1, max_length=500)


class ReferencePlan(Model):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    anchors: dict[str, Heading] = Field(default_factory=dict, max_length=1000)
    changes: list[Citation] = Field(min_length=1, max_length=5000)


def apply(made, used, plan, source_sha):
    """Match once against unmodified lines. Never cascade or partially apply an edit."""
    plan = ReferencePlan.model_validate(plan)
    require(
        source_sha == plan.source_sha256,
        "reference",
        "Reference plan belongs to a different Word file",
    )
    chapters = {k: md.split("\n") for k, md, _ in made}
    titles = {}
    pictures = {}
    heads = {}
    for chapter, lines in chapters.items():
        directive = False
        for n, line in enumerate(lines):
            if line.startswith(":::"):
                directive = line != ":::"
                if line.startswith(":::art ") and (slot := re.search(r'\bslot="([\w-]+)"', line)):
                    key = "picture-" + slot[1]
                    titles[key] = slot[1]
                    pictures[key] = (chapter, n)
            if not directive and (heading := HEADING.fullmatch(line)):
                if heading[3]:
                    titles[heading[3]] = heading[2]
                else:
                    heads.setdefault((chapter, heading[2]), []).append(n)
    for key, h in plan.anchors.items():
        rows = heads.pop((h.chapter, h.heading), [])
        require(
            KEY.fullmatch(key) and key not in used and key not in titles and len(rows) == 1,
            "reference",
            "Expected one unanchored heading and a new, unique ID",
            key=key,
            chapter=h.chapter,
        )
        chapters[h.chapter][rows[0]] += " {#" + key + "}"
        titles[key] = h.heading
        used.add(key)
    patches = {}
    linked = []
    for i, c in enumerate(plan.changes):
        require(
            c.chapter in chapters and "\n" not in c.new and "\r" not in c.new,
            "reference",
            "Invalid chapter or multiline change",
            change=i,
        )
        lines = chapters[c.chapter]
        hits = [
            (n, m.start(), m.end())
            for n, line in enumerate(lines)
            if not line.startswith(("#", ":::"))
            for m in re.finditer(re.escape(c.old), line)
        ]
        require(
            len(hits) == 1,
            "reference",
            "Use a unique passage from this chapter",
            change=i,
            matches=len(hits),
        )
        n, start, end = hits[0]
        matches = [m for m in TYPED_PAGE.finditer(lines[n]) if m.start() < end and m.end() > start]
        keys = LIVE.findall(c.new)
        require(
            len(matches) == 1 and start <= matches[0].start() and end >= matches[0].end(),
            "reference",
            "Each change must include exactly one complete citation",
            change=i,
        )
        m = matches[0]
        numbers = [int(m[g]) for g in ("first", "second") if m[g]]
        rest = LIVE.sub("", c.new)
        require(
            1 <= len(keys) <= len(numbers)
            and len(keys) == len(set(keys))
            and all(k in titles for k in keys)
            and not re.search(r"[\d{}]", rest)
            and not re.search(r"\d", TYPED_PAGE.sub("", c.old)),
            "reference",
            "Use known destinations and keep other numbers out of the change",
            change=i,
        )
        patches.setdefault((c.chapter, n), []).append((start, end, c.new))
        for number, key in zip(numbers, keys):
            linked.append(
                dict(
                    chapter=c.chapter,
                    text=c.old,
                    replacement=c.new,
                    page=number,
                    original_pages=numbers,
                    target=key,
                    heading=titles[key],
                    inferred=False,
                    reviewed=True,
                    change=i,
                )
            )
    for key in {entry["target"] for entry in linked} & pictures.keys():
        chapter, n = pictures[key]
        require(key not in used, "reference", "Picture anchor already exists", key=key)
        chapters[chapter][n] = chapters[chapter][n].replace(":::art {", ":::art {#" + key + " ", 1)
        used.add(key)
    for (chapter, n), changes in patches.items():
        text = chapters[chapter][n]
        right = len(text)
        for start, end, new in sorted(changes, reverse=True):
            require(end <= right, "reference", "Overlapping reference changes", chapter=chapter)
            text = text[:start] + new + text[end:]
            right = start
        chapters[chapter][n] = text
    return [(key, "\n".join(chapters[key]), title) for key, _, title in made], linked
