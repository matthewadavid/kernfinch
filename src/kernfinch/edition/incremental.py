"""Process-local pagination cache. Never deserialize user-supplied layout objects."""

from copy import copy, deepcopy
from pathlib import Path
from time import perf_counter

from ..model import digest
from .source import LINK, NOTE, REF

# The caches of shaped words belong to Type. Only pagination output is replayed.
LISTS = "events typography grid_fits lettering fit_log meta_art wraps adjustments openings footnotes overruns".split()
MAPS = "anchors tables outline used_scale sources writing edges paragraph_args".split()
STATE = "w limit section family prev drop scale compact".split()


def apart(rows):
    """Rows of their own, so that a later change to a page does not reach the stored ones."""
    return [copy(row) if isinstance(row, dict) else row for row in rows]


def leaves(pages, types):
    for page in pages:
        leaf = copy(page)
        leaf.types = types
        leaf.anchors = page.anchors.copy()
        leaf.notes = page.notes.copy()
        leaf.paired = page.paired.copy()
        leaf.box = copy(page.box)
        # Operators are tuples. Furniture, page marks and art direction change the list.
        leaf.box.ops = page.box.ops.copy()
        yield leaf


class Session:
    """Use one instance per editing stream, serially. Retain only the last build."""

    def __init__(self):
        self._paragraphs = {}
        self._identity = None
        self._cache = {}
        self.metrics = {}

    def start(self, edition, patch):
        s = edition.s
        assets = {name: value for name, value in s.hashes.items() if not name.endswith(".md")}
        identity = digest(
            [
                str(Path(s.root).resolve()),
                patch,
                assets,
                edition.primary.face_info,
                s.design.model_dump(),
                s.meta,
                s.pins,
                s.notes,
            ]
        )
        if identity != self._identity:
            self._cache.clear()
            self._identity = identity
        self._old = self._cache
        self._cache = {}
        self._tokens = {}
        self._used = set()
        self._built = set()
        self._bypass = set()
        edition.session = self
        self._start = perf_counter()

    def finish(self):
        self.metrics = dict(
            reused=sorted(self._used - self._built),
            composed=sorted(self._built),
            uncached=sorted(self._bypass),
            seconds=round(perf_counter() - self._start, 5),
        )
        self._old = {}

    def compose(self, root, design=None):
        """Return the current inspection report. Revalidate all global page invariants."""
        from ..output import LOCK
        from .paragraph import repair_cache
        from .printpdf import compose_edition

        with LOCK:
            if (
                len(self._paragraphs) > 11000
                or len(self._paragraphs) > 0
                and any(len(v) > 16000 for v in self._paragraphs.values() if isinstance(v, dict))
            ):
                self._paragraphs.clear()
            token = repair_cache.set(self._paragraphs)
            try:
                return deepcopy(compose_edition(root, design, session=self)[1])
            except Exception:
                self._paragraphs.clear()
                self._cache.clear()
                self._old = {}
                raise
            finally:
                repair_cache.reset(token)

    def section(self, e, h, items):
        # A new independent page is required. Always recalculate front matter,
        # floating art, notes, shared frames and reference-dependent flows.
        label = h.key or h.src
        key = (h.src, tuple(b.src for b in items))
        if key not in self._tokens:
            text = repr([h, *items])
            safe = (
                h.key
                and h.attr.get("family", "reference") in {"literary", "reference", "chapter"}
                and not any(h.attr.get(name) for name in ("layout", "flow", "cols", "head", "lead"))
                and not e.s.notes.get(e.chapter)
                and all(b.kind not in {"art", "toc", "panel", "statblock"} for b in items)
                and not any(pattern.search(text) for pattern in (LINK, REF, NOTE))
            )
            self._tokens[key] = digest(text) if safe else None
        token = self._tokens[key]
        if (
            not token
            or e.column_gutter
            or e.deferred
            or e.collect is not None
            or (e.pg and e.pg.kind == "portrait")
            or e.d is not e.t.d
        ):
            self._bypass.add(label)
            return e.section_blocks(h, items)
        offset = len(e.pages)
        ids = set(key[1]) | {h.src}
        changes = [(k, v) for k, v in e.changes.items() if k in ids]
        stamp = (
            token,
            offset,
            e.chapter,
            e.fitted.get(h.key),
            repr(changes),
            tuple(sorted(ids & e.turn_before)),
            tuple(sorted(e.tighten.items())),
            tuple((k, v) for k, v in e.line_turns.items() if k in ids),
            tuple(sorted((k, v) for k, v in e.table_turns.items() if k[0] in ids)),
            tuple(sorted(n for n in e.recover_space if n > offset)),
            e.t.role,
        )
        record = self._cache.get(stamp) or self._old.get(stamp)
        if record:
            pages, lists, maps, state, role, wide = record
            e.pages.extend(leaves(pages, e.t))
            e.pg = e.pages[-1]
            for name, rows in lists.items():
                getattr(e, name).extend(apart(rows))
            for name, rows in maps.items():
                getattr(e, name).update(deepcopy(rows))
            for name, value in state.items():
                setattr(e, name, value)
            e.t.role = role
            e.wide_sections.update(wide)
            self._used.add(label)
            self._cache[stamp] = record
            return
        self._built.add(label)
        lengths = {name: len(getattr(e, name)) for name in LISTS}
        starts = {name: set(getattr(e, name)) for name in MAPS}
        refs, wide = e.refs.copy(), e.wide_sections.copy()
        e.section_blocks(h, items)
        if (
            len(e.pages) == offset
            or e.pg is not e.pages[-1]
            or e.deferred
            or e.refs != refs
            or e.column_gutter
            or e.d is not e.t.d
            or e.leading()  # The block after the section can still take its last heading along.
        ):
            return
        lists = {name: apart(getattr(e, name)[i:]) for name, i in lengths.items()}
        maps = {}
        for name, before in starts.items():
            data = getattr(e, name)
            # paragraph_args survives pass_once and is refreshed on each pass.
            keys = data.keys() - before if name != "paragraph_args" else ids & data.keys()
            maps[name] = deepcopy({k: v for k, v in data.items() if k in keys})
        state = {name: getattr(e, name) for name in STATE}
        self._cache[stamp] = (
            list(leaves(e.pages[offset:], None)),
            lists,
            maps,
            state,
            e.t.role,
            e.wide_sections - wide,
        )
