"""Bind references only to a unique destination and keep the original evidence.

A target gets an ID in the manuscript itself, so a reference still leads to it after lines
are added above it. A locator in book.json names a line instead, and has to follow it."""

import json
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryDirectory

from ..docx import slug
from ..model import digest, require, strict_load
from ..output import LOCK
from .brandbook import write
from .source import TEXT_KINDS, Source, anchored, bare, read_blocks, web_host

NAME = re.compile(r"\{\{(?!page\b)([\w][\w .,:/'’&()–—-]{1,144})\}\}", re.I)
PRINTED = re.compile(r"\((pp?\.\s*)(\d{1,4})(?:([–-])(\d{1,4}))?\)", re.I)


def normalize(label):
    return " ".join(bare(unicodedata.normalize("NFKC", label)).casefold().replace("’", "'").split())


def headings(blocks):
    index = defaultdict(list)
    parents = {}
    for b in blocks:
        if b.kind in ("section", "h2", "h3"):
            depth = ("section", "h2", "h3").index(b.kind)
            parents = {i: s for i, s in parents.items() if i < depth}
            label = normalize(b.text)
            parents[depth] = label
            index[label].append(b)
            if label.startswith("gm only. "):
                index[label[9:]].append(b)
            for parent in set(s for i, s in parents.items() if i < depth):
                index[parent.removesuffix(" entry") + "/" + label].append(b)
        elif b.kind == "body":
            first = b.text.splitlines()[0] if b.text else ""
            if re.fullmatch(r"(\*{2,3})[^*]+\1", first):
                index[normalize(first)].append(b)
        elif b.kind == "statblock":
            name = next((v[6:] for v in b.body if v.startswith("name: ")), "")
            if name:
                index[normalize(name)].append(b)
    return index


def target(b, used, locators, anchors):
    """The ID of a block. A new one is noted in anchors (source line -> ID) to write there,
    or in locators for a block whose first line may have no place for it, such as a table."""
    if b.key:
        return b.key
    for key, src in locators.items():
        if src == b.src:
            return key
    if b.src in anchors:
        return anchors[b.src]
    text = b.kind in (*TEXT_KINDS, "section", "h2", "h3")
    own = text or b.kind == "statblock"  # Whether its first line can carry the ID.
    stem, n = "ref-" + (slug(b.text) if text else b.kind), 2
    key = stem
    while key in used:
        key, n = f"{stem}-{n}", n + 1
    used.add(key)
    if own:
        anchors[b.src] = key
    else:
        locators[key] = b.src
    return key


def write_anchors(name, text, anchors):
    """Chapter text with the IDs noted for its lines."""
    lines = text.splitlines(keepends=True)
    for src, key in anchors.items():
        chapter, n = src.rsplit(":", 1)
        if chapter == name:
            line = lines[int(n) - 1]
            bare = line.rstrip()
            lines[int(n) - 1] = anchored(bare, key) + line[len(line.rstrip("\r\n")) :]
    return "".join(lines)


def moved_line(before, after, n):
    """Where line n of a text (from 1) is in the edited text, or None when it is gone."""
    old, new = before.splitlines(), after.splitlines()
    if not 0 < n <= len(old):
        return None
    i = n - 1
    for tag, a, b, c, d in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if a <= i < b:
            if tag == "equal":
                return c + i - a + 1
            # A line that was rewritten in place, perhaps with others added around it.
            close = [
                (SequenceMatcher(None, old[i], new[k]).ratio(), -k)
                for k in range(c, d)
                if new[k].strip()
            ]
            score, k = max(close, default=(0, 0))
            return 1 - k if score >= 0.5 else i - a + c + 1 if b - a == d - c else None
    return None


def follow(before, after):
    """book.json's settings after an edit, with each source line they name moved to where
    that line is now. before and after map project paths to texts. None if nothing moved."""
    book = "manuscript/book.json"
    if book not in before or book not in after:
        return None
    from .manuscript import settings

    old, meta = settings(before[book]), json.loads(after[book])
    moved = False
    for field, named in (("locators", dict.items), ("web_sources", lambda m: ((k, k) for k in m))):
        entries, earlier = meta.get(field), old.get(field)
        if not isinstance(entries, dict) or not isinstance(earlier, dict):
            continue
        out = {}
        for key, src in named(entries):
            value, at = entries[key], src
            chapter, sep, n = str(src).rpartition(":")
            path = f"manuscript/{chapter}.md"
            # An entry this same edit wrote already says where its line is.
            if (
                sep
                and n.isdecimal()
                and earlier.get(key) == value
                and path in before
                and path in after
                and before[path] != after[path]
            ):
                line = moved_line(before[path], after[path], int(n))
                require(
                    line is not None,
                    "locator",
                    "This edit removes a line that book.json names. Keep the line, or change "
                    "or remove that entry in the same edit",
                    field=field,
                    key=key,
                    source=src,
                )
                at = f"{chapter}:{line}"
            moved = moved or at != src
            if field == "locators":
                out[key] = at
            else:
                out[at] = value
        meta[field] = out
    return meta if moved else None


def named(chapters, meta, used):
    if not any(NAME.search(text) for _, text, _ in chapters):
        return chapters, []
    index = headings(b for key, text, _ in chapters for b in read_blocks(text, key))
    records = []
    anchors = {}
    output = []
    for key, text, head in chapters:

        def link(m):
            label = m[1].strip()
            candidates = index.get(normalize(label), [])
            record = dict(
                chapter=key,
                line=text.count("\n", 0, m.start()) + 1,
                label=label,
                candidates=[b.src for b in candidates],
            )
            records.append(record)
            if len(candidates) != 1:
                record["status"] = "ambiguous" if candidates else "missing"
                return label
            dest = target(candidates[0], used, {}, anchors)
            record.update(status="linked", target=dest)
            return label + " (p. {{page:" + dest + "}})"

        output.append((key, NAME.sub(link, text), head))
    output = [(key, write_anchors(key, text, anchors), head) for key, text, head in output]
    pending = [r for r in records if r["status"] != "linked"]
    if pending:
        meta["pending_references"] = pending
    return output, records


FOLIO = re.compile(r"(?mi)^<!--\s*p\.\s*(\d{1,4})\b[^\n]*?-->\s*$")


def words(value):
    return " ".join(re.findall(r"\w+", normalize(value)))


def folios(path, blocks):
    """Recover marked source pages with unique exact text in the current manuscript."""
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    marks = list(FOLIO.finditer(text))
    nums = [int(m[1]) for m in marks]
    require(
        nums and nums == sorted(nums) and nums[0] > 0,
        "reference",
        "Expected nondecreasing page markers",
    )
    by_start = defaultdict(list)
    for b in blocks.values():
        if b.kind in ("section", "h2", "h3", "body", "bullet", "number", "quote"):
            value = words(b.text)
            if len(value) >= (5 if b.kind in ("section", "h2", "h3") else 14):
                by_start[" ".join(value.split()[:3])].append((value, b))
    evidence = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        fragment = re.sub(r"<!--.*?-->", "", text[m.end() : end], flags=re.S)
        found = {}
        for line in fragment.splitlines():
            label = words(line)
            if len(label) < (5 if line.startswith("#") else 14) or line.strip().startswith("|"):
                continue
            candidates = [
                b
                for value, b in by_start.get(" ".join(label.split()[:3]), [])
                if value == label or (len(label) >= 24 and value.startswith(label + " "))
            ]
            if len(candidates) == 1:
                found[candidates[0].src] = label
        if found:
            evidence.setdefault(str(nums[i]), {}).update(found)
    return digest(raw), evidence


def page_target(found, before, blocks):
    # A directly named phrase wins over the page start. Reject ambiguous names.
    context = words(before).split()[-8:]
    for length in range(len(context), 1, -1):
        phrase = " ".join(context[-length:])
        if len(phrase) < 9:
            continue
        hits = [key for key, label in found.items() if (" " + phrase + " ") in (" " + label + " ")]
        if len(hits) == 1:
            return blocks[hits[0]]
    return blocks[next(iter(found))] if found else None


def supported_target(before, number, index, evidence, blocks):
    """Corroborate a named destination against the old page. No topic guessing."""
    context = words(before).split()[-10:]
    on_page = evidence.get(number, {})
    # Look at the longest matching heading first. Numbered appendix labels can
    # disambiguate two similarly titled sections using the marked source page.
    for length in range(len(context), 0, -1):
        phrase = " ".join(context[-length:])
        if len(phrase) < 5 or phrase in {
            "chapter",
            "section",
            "table",
            "appendix",
            "notes",
            "rules",
        }:
            continue
        matches = index.get(phrase, {})
        if not matches:
            continue
        local = [b for key, b in matches.items() if key in on_page]
        if len(local) == 1:
            return local[0], "heading_on_folio", phrase
        if len(matches) > 1:
            return None, "ambiguous_heading", phrase
        if not evidence:
            return next(iter(matches.values())), "unique_heading", phrase
        return None, "heading_outside_evidence", phrase

    # A distinctive prefix must start a heading or an emphasized label.
    # Ordinary prose and passing mentions are not sufficient evidence.
    if on_page:
        for length in range(len(context), 1, -1):
            phrase = " ".join(context[-length:])
            if len(phrase) < 10:
                continue
            hits = [
                key
                for key, label in on_page.items()
                if (label == phrase or label.startswith(phrase + " "))
                and (
                    blocks[key].kind in {"section", "h2", "h3"} or blocks[key].text.startswith("**")
                )
            ]
            if len(hits) == 1:
                return blocks[hits[0]], "label_on_folio", phrase
            if hits:
                return None, "ambiguous_label", phrase
    return None, "location_only" if on_page else "no_evidence", None


def subject_index(index):
    result = defaultdict(dict)
    for label, candidates in index.items():
        for b in candidates:
            result[words(label)][b.src] = b
            simple = re.sub(r"^(?:[a-z]\.\d+|\d+(?:\.\d+)*)\s+", "", label)
            if simple != label:
                result[words(simple)][b.src] = b
    return result


def bind(
    root, mapping=None, out=None, folio_source=None, *, verified_only=False, web_sources=False
):
    """Resolve local printed citations into a new project. Never use current pagination as evidence."""
    from .intake import verify_intake

    root = Path(root).resolve()
    with LOCK:
        source = Source(root)
        fingerprint = digest(source.hashes)
        plan = (
            strict_load(Path(mapping).read_bytes())
            if mapping
            else {"project": fingerprint, "pages": {}}
        )
        require(
            isinstance(plan, dict) and plan.get("project") == fingerprint,
            "stale",
            "Use a map for this project revision",
        )
        review = None
        if plan.get("format") == "kernfinch.reconciliation/1":
            from .reconciliation import Decisions

            review = Decisions.model_validate(plan)
            verified_only = True
            plan = dict(project=fingerprint, pages={}, citations=review.citations)
        require(
            not set(plan) - {"project", "pages", "citations"},
            "reference",
            "Unsupported keys in reference map",
        )
        overrides = plan.get("citations", {})
        require(
            isinstance(overrides, dict)
            and (review is not None or all(isinstance(ref, str) for ref in overrides.values())),
            "reference",
            "Map citation IDs to destination IDs or names",
        )
        visited = set()
        pages = plan.get("pages")
        require(
            isinstance(pages, dict)
            and all(
                re.fullmatch(r"[1-9]\d{0,3}", k) and isinstance(v, str) for k, v in pages.items()
            ),
            "reference",
            "Map old page numbers to heading names or source IDs",
        )
        blocks = {b.src: b for _, _, seq in source.chapters for b in seq}
        index = headings(blocks.values())
        subjects = subject_index(index)
        used = source.ids | source.generated
        locators = dict(source.meta.get("locators", {}))
        anchors = {}
        records = []
        companion, evidence = folios(folio_source, blocks) if folio_source else (None, {})
        if review is not None:
            review.validate_review(companion, blocks)
        outside = []
        web = {}
        targets = {}
        for n, ref in pages.items():
            matches = [blocks[ref]] if ref in blocks else index.get(normalize(ref), [])
            require(len(matches) == 1, "reference", "Choose one unambiguous destination", page=n)
            targets[n] = matches[0]
        files = {}
        cited = set()
        for name, _, seq in source.chapters:
            filename = "manuscript/" + name + ".md"
            raw = (root / filename).read_text(encoding="utf-8")
            permitted = {
                int(b.src.split(":")[1])
                for b in seq
                if b.kind in {"body", "number", "bullet", "quote", "table"}
            }
            lines = raw.splitlines(keepends=True)
            for b in seq:
                if b.kind == "table":
                    i = int(b.src.split(":")[1])
                    while i < len(lines) and lines[i].strip().startswith("|"):
                        i += 1
                        permitted.add(i)
            for line_no, line in enumerate(lines, 1):
                if "<!--" in line or "-->" in line:
                    continue
                if line_no not in permitted:
                    for m in PRINTED.finditer(line):
                        outside.append(
                            dict(
                                source=f"{name}:{line_no}",
                                original=m[0],
                                context=line.strip()[:140],
                                reason="unsupported_structure",
                            )
                        )
                    continue

                def link(m):
                    before = normalize(line[: m.start()]).rstrip()
                    nums = [m[2]] + ([m[4]] if m[4] else [])
                    cited.update(nums)
                    matches = [
                        (len(label), bs)
                        for label, bs in index.items()
                        if len(label) >= 4 and (before == label or before.endswith(" " + label))
                    ]
                    exact = max(matches, key=lambda row: row[0], default=(0, []))[1]
                    dest = [targets.get(n) for n in nums]
                    method = "folio"
                    if len(nums) == 1 and not dest[0] and len(exact) == 1:
                        dest = exact
                        method = "heading"
                    if evidence and not all(dest):
                        dest = [
                            b or page_target(evidence.get(n, {}), before, blocks)
                            for n, b in zip(nums, dest, strict=True)
                        ]
                        method = "marked_source"
                    key = f"{name}:{line_no}:{m.start()}"
                    if review is not None and key in overrides:
                        ref = overrides[key]
                        visited.add(key)
                        method = "editor"
                        require(
                            ref == "" or (isinstance(ref, list) == (len(nums) == 2)),
                            "reference",
                            "Match each citation to its number of destinations",
                            citation=key,
                        )
                        dest = (
                            ([blocks[v] for v in ref] if isinstance(ref, list) else [blocks[ref]])
                            if ref
                            else [None]
                        )
                    elif key in overrides:
                        require(len(nums) == 1, "reference", "Map both folios of a range together")
                        ref = overrides[key]
                        visited.add(key)
                        method = "citation"
                        if ref:
                            dest = [blocks[ref]] if ref in blocks else index.get(normalize(ref), [])
                            require(
                                len(dest) == 1,
                                "reference",
                                "Choose a unique citation destination",
                                item=key,
                            )
                        else:
                            dest = [None]
                    match = None
                    phrase = None
                    if key in overrides:
                        reason = "citation_override" if overrides[key] else "withheld"
                    elif len(nums) > 1:
                        reason = (
                            "mapped_range"
                            if all(n in targets for n in nums) and int(nums[0]) <= int(nums[1])
                            else "review_range"
                        )
                    elif nums[0] in targets:
                        reason = "mapped_page"
                    else:
                        match, reason, phrase = supported_target(
                            before, nums[0], subjects, evidence, blocks
                        )
                        if match and match.src == f"{name}:{line_no}":
                            match, reason = None, "self_reference"
                        if match:
                            method = "corroborated" if evidence else "heading"
                            dest = [match]
                    if folio_source and not evidence and reason == "unique_heading":
                        reason = "no_alignment"
                        match = None
                    approved_map = reason in ("citation_override", "mapped_page", "mapped_range")
                    supported = approved_map or bool(match)
                    item = dict(
                        evidence=reason,
                        phrase=phrase,
                        supported=supported,
                        suggested=[b.src for b in dest if b],
                        id=key,
                        source=f"{name}:{line_no}",
                        offset=m.start(),
                        original=m[0],
                        context=line[max(0, m.start() - 60) : m.end()],
                        status="review",
                    )
                    records.append(item)
                    if not all(dest) or (verified_only and not supported):
                        return m[0]
                    refs = [target(b, used, locators, anchors) for b in dest]
                    item.update(
                        status="linked",
                        method=method,
                        destinations=[b.src for b in dest],
                        targets=refs,
                    )
                    return (
                        "(" + m[1] + (m[3] or "").join("{{page:" + key + "}}" for key in refs) + ")"
                    )

                src = f"{name}:{line_no}"
                if (
                    web_sources
                    and src in blocks
                    and blocks[src].kind == "bullet"
                    and not PRINTED.search(line)
                ):
                    external = re.fullmatch(
                        r"- \[([^\[\]\n]+)\]\((https://[^\s()]+)\)", line.strip()
                    )
                    if external:
                        title, url = external.groups()
                        label = title + " · " + web_host(url)
                        web[src] = dict(label=label, url=url)
                        lines[line_no - 1] = line.replace(line.strip(), "- " + label)
                        continue
                lines[line_no - 1] = PRINTED.sub(link, line)
            cooked = "".join(lines)
            if cooked != raw:
                files[filename] = cooked
        for name in {src.rsplit(":", 1)[0] for src in anchors}:
            filename = "manuscript/" + name + ".md"
            text = files.get(filename) or (root / filename).read_text(encoding="utf-8")
            files[filename] = write_anchors(name, text, anchors)
        require(
            not set(pages) - cited,
            "reference",
            "Unused folio mapping",
            unused=sorted(set(pages) - cited),
        )
        require(not set(overrides) - visited, "reference", "Unused citation ID")
        result = dict(
            folio_sha256=companion,
            recovered_folios=len(evidence),
            verified_only=verified_only,
            outside_scope=outside,
            web_sources=web,
            evidence_counts=dict(Counter(r["evidence"] for r in records)),
            supported=sum(r["supported"] for r in records),
            citations=overrides,
            project=fingerprint,
            pages=pages,
            linked=sum(r["status"] == "linked" for r in records),
            records=records,
        )
        if review is not None:
            result["review_map_sha256"] = digest(review.model_dump())
            result["review_notes"] = review.notes
        result["pending"] = len(records) - result["linked"]
        if out:
            dest = Path(out)
            require(
                not dest.exists()
                and not dest.is_symlink()
                and not dest.resolve().is_relative_to(root),
                "exists",
                "Choose a new directory outside the source project",
            )
            require(
                not any(p.is_symlink() for p in root.rglob("*")),
                "path",
                "Use a self-contained project",
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=dest.parent) as tmp:
                folder = Path(tmp) / "edition"
                shutil.copytree(root, folder)
                require(
                    Source(folder).hashes == source.hashes, "stale", "Source changed during binding"
                )
                for path, value in files.items():
                    (folder / path).write_text(value, encoding="utf-8", newline="\n")
                if locators or web:
                    meta = dict(source.meta)
                    if locators:
                        meta["locators"] = locators
                    if web:
                        meta["web_sources"] = source.web_sources | web
                    write(folder / "manuscript/book.json", meta)
                updated = Source(folder)
                result["revision"] = digest(updated.hashes)
                write(folder / "reference-bind.json", result)
                if (folder / "intake.json").is_file() and verify_intake(root)[
                    "status"
                ] == "Verified":
                    intake = strict_load((folder / "intake.json").read_bytes())
                    intake["project"] = updated.hashes
                    intake["details"]["reference_binding"] = digest(result)
                    write(folder / "intake.json", intake)
                folder.rename(dest)
        return result
