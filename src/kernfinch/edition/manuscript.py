"""Read and change an edition's own text files, guarded by content hashes.

An agent reads a file with its SHA-256, then proposes the new text against that hash.
Every change in one call is written together, the book is composed, and if it cannot be
composed at all the files are put back exactly as they were."""

import errno
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from time import localtime, strftime

from pydantic import Field, model_validator

from ..model import LayoutError, Model, digest, require, strict_load
from ..wording import BACK, CONTENTS, COPYRIGHT, chapter_number, wording
from .shapes import BOOK, PROJECT, shaped
from .transaction import EDITABLE, exclusive, guarded, history_folder, recover, transaction

# What to print for symbols that a book's faces lack. Every substitution is recorded.
DISPLAY_MARKS = {
    "✧": "◇",
    "─": "—",
    "❧": "◆",
    "⁂": "◇",
    "▌": "■",
    "☿": "[Mercury]",
    "♀": "[Venus]",
    "♁": "[Earth]",
    "♂": "[Mars]",
    "♃": "[Jupiter]",
    "♄": "[Saturn]",
    "♅": "[Uranus]",
    "♆": "[Neptune]",
    "♇": "[Pluto]",
    "ᚨ": "[Ansuz]",
    "ᚱ": "[Raidho]",
    "ᚲ": "[Kenaz]",
    "ᛉ": "[Algiz]",
    "ᛒ": "[Berkano]",
    "ᛖ": "[Ehwaz]",
    "▶": ">",
    "↔": "<->",
    "☐": "[ ]",
    "‑": "-",
    "→": "->",
    "█": "■",
    "✂": "—",
    "⚠\ufe0f": "[!]",
    "⚠": "[!]",
    "⊕": "(+)",
    "★": "◆",
    "☆": "◇",
}


def drawable(root=None):
    """The symbols above that every text face of a book can draw."""
    from ..fonts import bundled, file_face

    files = [bundled(f"Spectral-{style}.ttf") for style in ("Regular", "Italic", "SemiBold")]
    try:
        if root is not None:
            named = strict_load((Path(root) / "system.json").read_text(encoding="utf-8"))
            files += [Path(root) / "fonts" / name for name in named.get("fonts", {}).values()]
        faces = [file_face(str(file))[0] for file in files]
    except (LayoutError, OSError, AttributeError, TypeError, ValueError):
        return set()  # The build names what is wrong. Until then, assume nothing.
    return {
        mark
        for mark in DISPLAY_MARKS
        if all(face.get_nominal_glyph(ord(c)) for c in mark for face in faces)
    }


def display_marks(line, kept):
    """A line with the symbols its faces lack replaced, and what was replaced: (the line,
    [(symbol, substitute, count)]). Headings can be set in a display face, which has none."""
    if line.lstrip().startswith(("#", "Table:")):
        kept = ()
    found = []
    for symbol, substitute in DISPLAY_MARKS.items():
        if symbol in line and symbol not in kept:
            found.append((symbol, substitute, line.count(symbol)))
            line = line.replace(symbol, substitute)
    return line, found


def diagram_marks(line):
    """The same for a line of a diagram, where each sign takes one place."""
    from ..fonts import bundled, file_face

    faces = [
        file_face(str(bundled(name)))[0]
        for name in ("IBMPlexMono-Medium.ttf", "Spectral-Regular.ttf")
    ]
    found = []
    for sign in sorted(set(line)):
        if not any(face.get_nominal_glyph(ord(sign)) for face in faces):
            name = unicodedata.name(sign, "")
            plain = DISPLAY_MARKS.get(sign, "").strip("[]()")[:1]
            for words, mark in SHAPES:
                if not plain and re.search(words, name):
                    plain = mark
            substitute = plain or "•"
            found.append((sign, substitute, line.count(sign)))
            line = line.replace(sign, substitute)
    return line, found


# What stands for a sign in a diagram when no face has it, by words in its Unicode name.
SHAPES = (
    ("RIGHTWARDS", ">"),
    ("LEFTWARDS", "<"),
    ("UPWARDS", "^"),
    ("DOWNWARDS", "v"),
    ("CHECK MARK", "√"),
    (r"CROSS\b|SALTIRE|BALLOT X", "×"),
    ("SQUARE|BOX|BLOCK", "■"),
    ("CIRCLE", "●"),
)


class Replace(Model):
    old: str = Field(min_length=1, max_length=20000)
    new: str = Field(max_length=200000)


class Change(Model):
    path: str
    sha256: str | None = Field(
        default=None,
        pattern="^[0-9a-f]{64}$",
        description="Hash of the text you read. Omit only to create a new file",
    )
    text: str | None = Field(default=None, max_length=2000000)
    replace: list[Replace] | None = Field(default=None, min_length=1, max_length=64)
    delete: bool = False

    @model_validator(mode="after")
    def one_action(self):
        actions = sum([self.text is not None, self.replace is not None, self.delete])
        if actions != 1:
            raise ValueError("Give exactly one of text, replace or delete")
        if self.sha256 is None and (self.replace or self.delete):
            raise ValueError("Replacing or deleting needs the sha256 you read")
        return self


def locate(root, rel):
    require(
        EDITABLE.fullmatch(rel), "path", "Edit system.json, pins.json or manuscript files", path=rel
    )
    root = Path(root).resolve()
    path = root / rel
    require(
        not path.is_symlink() and path.resolve().is_relative_to(root),
        "path",
        "Linked files cannot be edited",
        path=rel,
    )
    return path


def files(root):
    recover(root)
    root = Path(root).resolve()
    found = [root / "system.json", root / "pins.json", *sorted((root / "manuscript").glob("*"))]
    return [
        {
            "path": p.relative_to(root).as_posix(),
            "sha256": digest(p.read_bytes()),
            "bytes": p.stat().st_size,
        }
        for p in found
        if p.is_file() and not p.is_symlink() and EDITABLE.fullmatch(p.relative_to(root).as_posix())
    ]


def plain(data, rel):
    """The text of a project file."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise LayoutError(
            "encoding",
            "This file is not UTF-8 text. Save it as UTF-8, or move it out of the project's "
            "manuscript folder if the book does not use it",
            path=rel,
        ) from None


def read(root, rel):
    recover(root)
    path = locate(root, rel)
    require(path.is_file(), "missing", "No such file", path=rel)
    data = path.read_bytes()
    return {"path": rel, "sha256": digest(data), "text": plain(data, rel)}


def write(root, changes, record=True):
    """Apply changes together, then compose. Returns the edition summary and new hashes."""
    return _write(root, changes, record=record)


@guarded
def _write(root, changes, *, record=True, restoring=False, pictures=()):
    from .printpdf import produce
    from .semantic import follow

    changes = [Change.model_validate(c) for c in changes]
    require(changes, "changes", "Give at least one change")
    require(len({c.path for c in changes}) == len(changes), "duplicate", "One change per file")
    plan = []
    for n, c in enumerate(changes):
        path = locate(root, c.path)
        before = path.read_bytes() if path.is_file() else None
        if c.sha256 is None:
            require(
                before is None, "exists", "This file exists. Read it first", path=c.path, edit=n
            )
        else:
            require(before is not None, "missing", "No such file", path=c.path, edit=n)
            require(
                digest(before) == c.sha256,
                "stale_file",
                "The file changed since you read it",
                path=c.path,
                actual=digest(before),
                edit=n,
            )
        if c.delete:
            require(
                c.path.startswith("manuscript/") or (restoring and c.path == "pins.json"),
                "path",
                "Only manuscript files can be deleted",
            )
            after = None
        elif c.text is not None:
            after = c.text.encode("utf-8")
        else:
            text = plain(before, c.path)
            for k, r in enumerate(c.replace):
                count = text.count(r.old)
                require(
                    count == 1,
                    "replace",
                    "Each old text must occur exactly once",
                    path=c.path,
                    edit=n,
                    replacement=k,
                    occurrences=count,
                )
                text = text.replace(r.old, r.new)
            after = text.encode("utf-8")
        if after is not None and path.suffix == ".json":
            try:
                data = json.loads(after)
            except ValueError as exc:
                raise LayoutError("json", "Not valid JSON", path=c.path, reason=str(exc)) from None
            if c.path in PROJECT:
                shaped(data, c.path)
        if c.path == "system.json" and before is not None and after is not None:
            old, new = settings(before), json.loads(after)
            require(
                all(old.get(k) == new.get(k) for k in ("fonts", "hand_font")),
                "fonts",
                "Font sources are selected by the project owner",
            )
        plan.append((path, before, after))

    before_state = snapshot(root)
    after_state = before_state.copy()
    hashes = {}
    for change, (_, before, after) in zip(changes, plan):
        rel = change.path
        require(
            before == (before_state[rel].encode() if rel in before_state else None),
            "stale_file",
            "File changed during preparation",
            path=rel,
        )
        if after is None:
            del after_state[rel]
        else:
            after_state[rel] = after.decode()
        hashes[rel] = digest(after) if after is not None else None
    followed = None if restoring else follow(before_state, after_state)
    if followed is not None:
        # Lines were added or taken away above a line that book.json names.
        rel = "manuscript/book.json"
        text = json.dumps(followed, ensure_ascii=False, indent=2) + "\n"
        after_state[rel] = text
        hashes[rel] = digest(text.encode())
        path = locate(root, rel)
        plan = [row for row in plan if row[0] != path]
        plan.append((path, before_state[rel].encode(), text.encode()))

    for path, data in pictures:
        require(not path.exists(), "exists", "Artwork already exists", path=path.name)
        plan.append((path, None, data))
    previous = revision_of(before_state)
    current = revision_of(after_state)
    folder = history_folder(root)
    for rev, state in {previous: before_state, current: after_state}.items():
        path = folder / f"{rev}.json"
        if path.exists():
            require(
                not path.is_symlink() and json.loads(path.read_bytes()) == state,
                "history",
                "Existing snapshot differs from its revision",
                revision=rev,
            )
        else:
            plan.append((path, None, json.dumps(state, ensure_ascii=False).encode()))
    if record and previous != current:
        chain, forks = links(root), links(root, "forks")
        # An edit made after stepping back takes the place of the one that was undone. Keep
        # where that one started, so its line can still be found.
        if chain.get(previous, current) != current:
            forks[chain[previous]] = previous
        forks.pop(current, None)
        chain[previous] = current
        for name, data in (("successors", chain), ("forks", forks)):
            path = folder / f"{name}.json"
            old = path.read_bytes() if path.exists() else None
            if data or old is not None:
                plan.append((path, old, json.dumps(data).encode()))

    with transaction(root, plan):
        # The revision before a first import has no chapters to compose.
        if restoring and json.loads(after_state["manuscript/book.json"]).get("chapters") == {}:
            summary = dict(ok=True, pages=0, empty=True, issues=[])
        else:
            summary = produce(root)
        require(snapshot(root) == after_state, "stale_file", "The project changed during the write")
        summary.pop("report", None)
        summary["files"] = hashes
        summary["issues"] = summary["issues"][:20]
        if missing := unlisted(root):
            summary["unlisted_chapters"] = {
                "files": missing,
                "note": "These manuscript files are not in book.json chapters, so the book "
                "leaves them out. Add them there to include them",
            }
        summary["project"] = {"revision": current, "previous": previous}
    return summary


# Project revisions ----------------------------------------------------------------------
#
# A project revision names the content of every editable file together. Each successful
# write records the revision before and after it, so an agent can see what came before,
# step back, or return to any recorded state. Snapshots live in .kernfinch/edition inside
# the project, beside the core document store.


def snapshot(root):
    root = Path(root).resolve()
    return {f["path"]: plain((root / f["path"]).read_bytes(), f["path"]) for f in files(root)}


def revision_of(state):
    return digest(sorted((path, digest(text.encode("utf-8"))) for path, text in state.items()))


def links(root, name="successors"):
    """What each revision was edited into, or for forks, where an edit that was undone and
    then replaced started: {revision: its base}."""
    path = history_folder(root) / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def history(root):
    """The current project revision, the recorded revisions before it, and any after it.
    branches are lines left by an undo followed by a new edit. others are recorded revisions
    with no known place, newest first."""
    root = Path(root).resolve()
    try:
        with exclusive(root):
            return trace(root)
    except OSError as exc:
        if exc.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise
    # Nobody can write to this folder, so there is nothing to wait for either.
    if (root / ".kernfinch/edition").is_dir():
        return trace(root)
    now = revision_of(snapshot(root))
    return dict(revision=now, previous=None, earlier=[], later=[], recorded=False)


def trace(root):
    current = revision_of(snapshot(root))
    chain, forks = links(root), links(root, "forks")
    back = {**forks, **{after: before for before, after in chain.items()}}
    earlier, rev = [], current
    while rev in back and back[rev] not in earlier and len(earlier) < 200:
        rev = back[rev]
        earlier.append(rev)
    later, rev = [], current
    while rev in chain and chain[rev] not in later and len(later) < 200:
        rev = chain[rev]
        later.append(rev)
    placed = {current, *earlier, *later}
    branches = []
    starts = [(base, child) for child, base in forks.items()] + list(chain.items())
    while found := next(((b, c) for b, c in starts if b in placed and c not in placed), None):
        base, tip = found
        placed.add(tip)
        while chain.get(tip, tip) not in placed:
            tip = chain[tip]
            placed.add(tip)
        branches.append({"from": base, "current": tip})
    saved = sorted(
        (p.stat().st_mtime, p.stem)
        for p in history_folder(root).glob("*.json")
        if re.fullmatch("[0-9a-f]{64}", p.stem) and p.stem not in placed
    )
    others = [
        {"revision": rev, "saved": strftime("%Y-%m-%d %H:%M", localtime(when))}
        for when, rev in reversed(saved[-50:])
    ]
    known = (history_folder(root) / f"{current}.json").is_file()
    return {
        "revision": current,
        "previous": earlier[0] if earlier else None,
        "earlier": earlier,
        "later": later,
        "recorded": known,
        **({"branches": branches} if branches else {}),
        **({"others": others} if others else {}),
    }


@guarded
def restore(root, revision, expect=None):
    """Return every editable file to a recorded revision, as one guarded write."""
    path = history_folder(root) / f"{revision}.json"
    require(
        re.fullmatch("[0-9a-f]{64}", revision or "") and path.is_file(),
        "unknown_revision",
        "No recorded project revision with that name. See layout_edition_history",
        revision=revision,
    )
    target = json.loads(path.read_text(encoding="utf-8"))
    require(revision_of(target) == revision, "history", "The recorded revision has changed")
    now = snapshot(root)
    if expect is not None:
        require(
            revision_of(now) == expect,
            "superseded",
            "The project changed since you looked. Check layout_edition_history again",
            current=revision_of(now),
        )
    changes = []
    for rel in sorted(set(target) | set(now)):
        if target.get(rel) == now.get(rel):
            continue
        sha = digest(now[rel].encode("utf-8")) if rel in now else None
        if rel not in target:
            changes.append(dict(path=rel, sha256=sha, delete=True))
        else:
            changes.append(dict(path=rel, sha256=sha, text=target[rel]))
    require(changes, "unchanged", "The project is already at that revision", revision=revision)
    # Moving within the history is not itself a step: earlier and later stay as they were.
    return _write(root, changes, record=False, restoring=True)


def settings(raw):
    """A project file's settings, or none when it is damaged, so that it can be repaired."""
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def unlisted(root):
    """Manuscript chapters on disk that book.json does not list, so the book leaves out."""
    root = Path(root).resolve()
    try:
        listed = set(
            json.loads((root / "manuscript/book.json").read_text(encoding="utf-8"))["chapters"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return sorted(p.stem for p in (root / "manuscript").glob("*.md") if p.stem not in listed)


def title_part(part, meta):
    """A part that is only the document's title page, as the book.json entries it gives
    the title page, or None. That is a title (or a level 1 heading that is book.json's own
    title) with at most two short lines under it, such as a subtitle and a level line, and
    perhaps a cover picture. None, too, when book.json already fills those entries."""
    known = str(meta.get("title", "")).strip().lower()
    title = part[0]["text"] if part[0]["role"] in ("title", "heading1") else ""
    if (
        not title
        or (known or part[0]["role"] == "title" and title.lower()) != title.strip().lower()
    ):
        return None
    lines = [b for b in part[1:] if b["role"] != "image"]
    if len(lines) > 2 or any(b["role"] != "body" or len(b["text"]) > 90 for b in lines):
        return None
    slots = ["subtitle", "descriptor"][2 - len(lines) :]
    if any(meta.get(slot) for slot in ["descriptor", *slots]):
        return None
    return {"title": meta.get("title") or title, **{k: b["text"] for k, b in zip(slots, lines)}}


COVER = "cover picture left out: make the cover with the cover tools"


def words(block):
    """All the text of a Word block, also that in table cells, tab fields and verse."""
    cells = [c for row in block.get("rows", ()) for c in row]
    fields = [t for t, _, _ in [*block.get("fields", ()), *block.get("lines", ())]]
    return "\n".join([block.get("text", ""), *cells, *fields])


def split_parts(blocks):
    """Divide Word blocks into one part per title or level 1 heading. Text before the
    first such heading is a part of its own. Each note goes with the part that cites it."""
    parts = [[]]
    for block in blocks:
        if block["role"] == "note":
            continue
        if block["role"] in ("title", "heading1") and any(b["role"] != "note" for b in parts[-1]):
            parts.append([])
        parts[-1].append(block)
    parts = [part for part in parts if part]
    for note in (b for b in blocks if b["role"] == "note"):
        marker = f"[^{note['key']}]"
        home = next((part for part in parts if any(marker in words(b) for b in part)), parts[-1])
        home.append(note)
    return parts


USABLE = {"PNG": ".png", "JPEG": ".jpg"}


def place_pictures(root, blocks, name):
    """Give each Word picture an art slot, <name>-pic-01 and on, skipping names the
    book's art folder already has. Returns [(path, bytes)] to save. Pictures the book cannot
    use stay unslotted and are reported: by name when one is damaged or too large, and as a
    count when its format (EMF, WMF, SVG...) has no place in a book."""
    from io import BytesIO

    from ..pictures import PIXELS, open_picture, sound, turned, upright

    out, n = [], 0
    for block in blocks:
        if block["role"] != "image":
            continue
        kind = None
        try:
            with open_picture(BytesIO(block["data"])) as im:
                kind = im.format
                if im.width * im.height >= PIXELS:
                    block["fault"] = "picture of 36 megapixels or more"
                    continue
                im.load()
                data, ext = block["data"], USABLE.get(kind, ".png")
                if kind not in USABLE or not sound(data) or turned(im):
                    # A PNG can have all its pixels and still lack its end. Save it again.
                    buffer = BytesIO()
                    upright(im).save(buffer, "PNG")
                    data, ext = buffer.getvalue(), ".png"
        except (OSError, ValueError):
            if kind in USABLE:
                block["fault"] = "damaged picture"
            continue
        while True:
            n += 1
            slot = f"{name}-pic-{n:02d}"
            if not any((root / "art" / (slot + e)).exists() for e in (".png", ".jpg", ".jpeg")):
                break
        block["slot"] = slot
        out.append((root / "art" / (slot + ext), data))
    return out


def back_matter(blocks):
    """Blocks with each back matter title typed as a plain paragraph made a heading. Only
    paragraphs after the first chapter heading count."""
    out, started = [], False
    for b in blocks:
        started = started or b["role"] == "heading1"
        if started and b["role"] == "body" and BACK.fullmatch(b["text"].strip()):
            text = b["text"].strip()
            if text.isupper():
                small = {"The", "By", "And", "Of"}
                words = text.lower().split()
                words = [w[:1].upper() + w[1:] for w in words]
                text = " ".join(w.lower() if n and w in small else w for n, w in enumerate(words))
            b = dict(b, role="heading1", text=text, italic=[], bold=[])
        out.append(b)
    return out


def fiction_chapter(part):
    """Set a part that opens with a level 1 heading as a fiction chapter. "Chapter One"
    above a level 2 heading, or "Chapter One: The Road", becomes a line over the title."""
    head = part[0]
    if head["role"] not in ("title", "heading1"):
        return part
    title, attr, rest = head["text"], {"family": "literary"}, part[1:]
    if found := chapter_number(title):
        number, named = found
        under = rest[0] if rest and rest[0]["role"] == "heading2" else None
        if named or under:
            attr["kicker"] = number
            title = named or under["text"]
            rest = rest if named else rest[1:]
    return [dict(head, text=title, attr=attr), *rest]


def front_pages(part, meta):
    """Sort the pages before a Word book's first chapter, divided by its page breaks, into
    {"copyright": [...], "dedication": [...], "epigraph": [...]} lines. Returns the pages,
    the blocks that fit none of them, and what was left out because the book makes its
    own: the cover picture, the title page and the contents heading."""
    from ..docx import marked, scene_break

    # Lines broken within one paragraph count as lines of their own here.
    part = [
        line
        for b in part
        for line in (
            [
                dict(role="body", text=t, italic=i, bold=d, page=b.get("page") and not n)
                for n, (t, i, d) in enumerate(b["lines"])
                if t
            ]
            if b["role"] == "verse"
            else [b]
        )
    ]
    groups = [[]]
    for block in part:
        if block.get("page") and groups[-1]:
            groups.append([])
        groups[-1].append(block)
    pages, rest, dropped = {}, [], Counter()
    known = {str(meta.get(k, "")).strip().lower() for k in ("title", "subtitle", "author")}
    for n, group in enumerate(groups):
        plain = [b for b in group if not scene_break(b)]
        words = [b for b in plain if b["role"] != "image"]
        texts = [b.get("text", "").strip() for b in words]
        simple = all(b["role"] in ("title", "body", "quote") for b in words)
        joined = " ".join(texts)
        title = n < 3 and (
            bool(texts)
            and (
                words[0]["role"] == "title"
                or texts[0].lower() == str(meta.get("title", "")).strip().lower()
            )
        )
        if simple and not COPYRIGHT.search(joined) and (title or not texts) and len(texts) <= 8:
            if len(plain) > len(words) and n > 1:
                rest += group
                continue
            for _ in range(len(plain) - len(words)):
                dropped[COVER] += 1
            for text in texts:
                if text.lower() not in known:
                    dropped[f'title page line left out: "{text[:60]}"'] += 1
            continue
        if len(plain) > len(words) or not simple:
            rest += group
        elif COPYRIGHT.search(joined) and "copyright" not in pages:
            pages["copyright"] = unwrapped([marked(b, Counter()) for b in words])
        elif texts[0].lower() in CONTENTS and len(texts) == 1:
            dropped["contents heading left out: the book makes its own"] += 1
        elif len(joined) <= 700 and len(texts) <= 8:
            # A quotation and the line naming its source make the epigraph.
            source = next((k for k, t in enumerate(texts) if k and t[0] in "—–"), None)
            quote = source is not None and texts[source - 1][0] in '“"‘'
            if quote and "epigraph" not in pages:
                pages["epigraph"] = texts[source - 1 : source + 1]
                texts = texts[: source - 1] + texts[source + 1 :]
            if texts and "dedication" not in pages:
                pages["dedication"] = texts
            elif texts:
                rest += [b for b in words if b["text"].strip() in texts]
        else:
            rest += group
    return pages, rest, dropped


def unwrapped(lines):
    """Paragraphs typed as one Word paragraph per line, joined again: a line that does not
    end a sentence continues in one that starts in lower case."""
    out = []
    for line in lines:
        if out and line[:1].islower() and not re.search(r"[.!?:][”\"’*]*$", out[-1]):
            out[-1] += " " + line
        else:
            out.append(line)
    return out


def front_chapter(title, pages, used, words):
    """The front chapter's Markdown: title page, any copyright, dedication and epigraph
    pages, and contents."""
    from ..docx import escape_start, unmarked

    def key(label):
        name = label
        while name in used:
            name = "front-" + name
        return name

    out = [f'# {title} {{#{key("title")} family="title"}}']
    for label in ("copyright", "dedication", "epigraph"):
        if label not in pages:
            continue
        out.append(f'# {getattr(words, label)} {{#{key(label)} family="{label}"}}')
        if label == "epigraph":
            out.append("\n".join([":::epigraph", *pages[label], ":::"]))
        elif label == "dedication":
            # Its lines are set as typed, like verse.
            out.append("\\\n".join(escape_start(t) for t in pages[label]))
        else:
            out += [escape_start(t) for t in pages[label]]
    out += [f'# {words.contents} {{#{key("contents")} family="toc"}}', ":::toc\n:::"]
    return unmarked("\n\n".join(out)) + "\n"


@guarded
def import_docx(
    root,
    source,
    name,
    after=None,
    running=None,
    split=False,
    front=None,
    literary=False,
    *,
    short_lists=False,
    references=None,
    expected=None,
    external=None,
):
    """Turn a Word file inside the project into a manuscript chapter and list it in
    book.json, as one guarded write. With split, each title or level 1 heading starts a
    chapter of its own, named name-01, name-02... with its heading as running head.
    With front, or by default when book.json lists no chapters yet, a "front" chapter
    with a title page and contents goes first; a split document's own title page (its
    Title paragraph and a short line under it) moves onto that title page.

    literary sets the book as fiction: it splits at chapters, sets each in the literary
    family with its number above its title, and, with a front chapter, sorts the Word
    file's own copyright page, dedication and epigraph into it. Returns the write summary
    with what was left out."""
    from ..docx import literal, plain_heading, to_markdown
    from ..docx import read as read_docx
    from .pagerefs import TYPED, link, unlabelled

    split = split or literary
    root = Path(root).resolve()
    path = (root / source).resolve()
    require(
        source.lower().endswith(".docx")
        and path.is_relative_to(root)
        and path.is_file()
        and not (root / source).is_symlink(),
        "path",
        "Name a .docx file inside the project",
        path=source,
    )
    require(
        re.fullmatch(r"[A-Za-z0-9][\w-]{0,%d}" % (57 if split else 60), name or ""),
        "name",
        "Name the chapter file with letters, digits, dash or underscore, e.g. 03_dusk",
    )
    original = digest(path.read_bytes()) if references is not None else None
    blocks, losses = read_docx(path, notes=True, images=True)
    blocks, labels = unlabelled(blocks)
    if labels:
        losses.append(
            {"what": "page labels of another edition left out of headings", "count": labels}
        )
    if literary:
        blocks = back_matter(blocks)
    parts = split_parts(blocks) if split else [blocks]
    book = read(root, BOOK)
    meta = shaped(strict_load(book["text"].encode(), BOOK), BOOK)
    if front is None:
        front = not meta["chapters"]
    # A title page in the Word file (its title and a line under it) joins the front
    # chapter's title page instead of taking a page of its own.
    titled = front and split and len(parts) > 1 and title_part(parts[0], meta)
    if titled:
        for _ in (b for b in parts[0] if b["role"] == "image"):
            losses.append({"what": COVER, "count": 1})
        parts = parts[1:]
        meta.update(titled)
    pages = {}
    if literary:
        if front and len(parts) > 1 and all(b["role"] != "heading1" for b in parts[0]):
            if parts[0][0]["role"] == "title":
                meta.setdefault("title", parts[0][0]["text"])
            pages, rest, dropped = front_pages(parts[0], meta)
            losses += [{"what": k, "count": v} for k, v in dropped.items()]
            parts = ([rest] if rest else []) + parts[1:]
        if parts[0][0]["role"] not in ("title", "heading1"):
            heading = dict(role="heading1", text=meta.get("title") or name, italic=[], bold=[])
            parts[0] = [heading, *parts[0]]
        parts = [fiction_chapter(part) for part in parts]
    pictures = place_pictures(root, [b for part in parts for b in part], name)
    require(len(parts) <= 99, "split", "More than 99 chapters; split the document first")
    # Heading IDs already in the book's chapters, so imported ones never repeat them.
    used = {
        key
        for chapter in (root / "manuscript").glob("*.md")
        for key in re.findall(r"\{#([\w-]+)", chapter.read_text(encoding="utf-8"))
    }
    made = []
    kept = drawable(root)
    for n, part in enumerate(parts, 1):
        title = next((b["text"] for b in part if b["role"] in ("title", "heading1")), None)
        key = f"{name}-{n:02d}" if split else name
        # Text above the first heading of a book opens under the title of the book.
        opening = meta.get("title") if split and front and n == 1 else None
        markdown, losses = to_markdown(
            part, chapter=title or opening or name, losses=losses, used=used
        )
        # Keep the original Word bytes. Substitute only unsupported display symbols
        # after applying Word spans so that character ranges never shift.
        lines, counts = [], Counter()
        for line in markdown.split("\n"):
            line, found = display_marks(line, kept)
            lines.append(line)
            for symbol, replacement, count in found:
                counts[symbol, replacement] += count
        markdown = "\n".join(lines)
        for (symbol, replacement), count in counts.items():
            what = f"Word symbol {symbol} rendered as {replacement} in {key}"
            losses.append(dict(what=what, count=count))
        head = (title if split else running or title) or opening or name
        for symbol, replacement in DISPLAY_MARKS.items():
            head = head.replace(symbol, replacement)
        made.append((key, markdown, literal(re.sub("[{}]", "", head).strip()[:78]) or name))
    # A labelled title that moved onto the title page is no longer a heading of a chapter.
    labels = [
        (plain_heading(b["text"]), b["pages"]) for part in parts for b in part if "pages" in b
    ]
    reviewed = []
    if references is not None:
        from .reference_plan import apply

        require(
            original == digest(path.read_bytes()), "reference", "Word file changed during import"
        )
        made, reviewed = apply(made, used, references, original)
    made, linked, left = link(made, labels, used, short_lists=short_lists)
    linked += reviewed
    resolved = []
    if external:
        from .intake import resolve_references

        made, resolved = resolve_references(made, external)
    if left:
        losses.append({"what": TYPED, "count": len(left)})
    for key, _, _ in made:
        require(
            key.casefold() != "front",
            "exists",
            "The name front is reserved for front matter",
            name=key,
        )
        require(
            key not in meta["chapters"], "exists", "The book already has this chapter", name=key
        )
    require(
        after is None or after in meta["chapters"],
        "unknown_target",
        "after names a chapter in book.json",
        after=after,
    )
    if front:
        require(
            "front" not in meta["chapters"],
            "exists",
            "The book already has a front chapter",
            name="front",
        )
        title = plain_heading(meta.get("title") or "")
        design = json.loads(read(root, "system.json")["text"])
        words = wording(design.get("hyphen_language", "en_US"))
        require(title, "front", 'A title page needs a "title" in book.json')
        made.insert(0, ("front", front_chapter(title, pages, used, words), title))
    added = {key: {"running": head} for key, _, head in made if key != "front"}
    chapters = {}
    if after is None:
        chapters = {**meta["chapters"], **added}
    else:
        for key, value in meta["chapters"].items():
            chapters[key] = value
            if key == after:
                chapters.update(added)
    if front:
        chapters = {"front": {"running": title}, **chapters}
    meta["chapters"] = chapters
    targets = {f"manuscript/{key}.md": markdown for key, markdown, _ in made}
    if expected is None:
        expected = {}
    require(
        isinstance(expected, dict)
        and expected.keys() <= targets.keys()
        and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in expected.values()),
        "expected",
        "Give only generated chapter paths and the SHA-256 you read",
    )
    # Missing hashes are create-only, including the automatically generated front.
    changes = [
        dict(path=path, text=markdown, sha256=expected.get(path))
        for path, markdown in targets.items()
    ]
    changes.append(
        dict(
            path="manuscript/book.json",
            sha256=book["sha256"],
            text=json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        )
    )
    result = _write(root, changes, pictures=pictures)
    result["imported"] = {
        "chapter": next(key for key, _, _ in made if key != "front"),
        "front": "front" if front else None,
        "chapters": [dict(name=key, running=head) for key, _, head in made if key != "front"],
        "blocks": len(blocks),
        "pictures": [p.relative_to(root).as_posix() for p, _ in pictures],
        "left_out": losses,
        "page_references": linked,
        "typed_pages": left,
        "external": resolved,
    }
    return result
