"""Offline citation decisions. Bind each review to the exact two input revisions."""

import json
from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..model import Model, digest, require
from .identity import Hash
from .semantic import PRINTED, bind, folios
from .source import Source

TYPES = {"section", "h2", "h3", "body", "bullet", "number", "quote"}


class Decisions(Model):
    format: Literal["kernfinch.reconciliation/1"]
    project: Hash
    folio_sha256: Hash | None
    citations: dict[str, str | list[str]]
    notes: dict[str, str] = Field(default_factory=dict)

    def validate_review(self, companion, blocks):
        require(
            self.folio_sha256 == companion, "stale", "Use the original companion for this review"
        )
        require(
            self.notes.keys() <= self.citations.keys()
            and all(len(n) <= 500 for n in self.notes.values()),
            "reference",
            "Attach short notes to existing decisions",
        )
        order = {k: i for i, k in enumerate(blocks)}
        for key, v in self.citations.items():
            if v == "":
                continue
            ids = [v] if isinstance(v, str) else v
            require(
                all(
                    i in blocks and blocks[i].kind in TYPES and i != key.rpartition(":")[0]
                    for i in ids
                ),
                "reference",
                "Choose an existing destination outside the citation itself",
                citation=key,
            )
            if isinstance(v, list):
                require(
                    len(v) == 2 and order[v[0]] < order[v[1]],
                    "reference",
                    "Select both range ends in reading order",
                )


def review(root, companion=None):
    source = Source(root)
    result = bind(root, folio_source=companion, verified_only=True)
    require(digest(source.hashes) == result["project"], "stale", "Source changed during review")
    blocks = {b.src: b for _, _, seq in source.chapters for b in seq}
    locations = defaultdict(list)
    evidence = {}
    if companion:
        sha, evidence = folios(companion, blocks)
        require(sha == result["folio_sha256"], "stale", "Companion changed during review")
        for n, sources in evidence.items():
            for src in sources:
                locations[src].append(n)
    targets = [
        dict(id=b.src, text=b.text[:380], kind=b.kind, order=i, folios=locations[b.src])
        for i, b in enumerate(blocks.values())
        if b.kind in TYPES
    ]
    allowed = {t["id"] for t in targets}
    rows = []
    for r in result["records"]:
        match = PRINTED.fullmatch(r["original"])
        pages = [match[2]] + ([match[4]] if match[4] else [])
        near = [src for n in pages for src in evidence.get(n, {})]
        rows.append(
            dict(
                r,
                arity=len(pages),
                nearby=near,
                suggested=[s for s in r["suggested"] if s in allowed],
            )
        )
    rows.extend(
        dict(item, id=f"manual-{i}", outside=True) for i, item in enumerate(result["outside_scope"])
    )
    return dict(
        title=source.meta["title"],
        project=result["project"],
        folio_sha256=result["folio_sha256"],
        records=rows,
        targets=targets,
    )


def studio(root, out, companion=None):
    root, out = Path(root).resolve(), Path(out)
    require(
        out.suffix.lower() == ".html"
        and not out.resolve().is_relative_to(root)
        and not out.is_symlink(),
        "path",
        "Choose a new HTML file outside the project",
    )
    data = review(root, companion)
    encoded = (
        json.dumps(data, ensure_ascii=True)
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    path = Path(__file__).with_name("references.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    require(not out.exists(), "exists", "Choose a new review filename")
    with out.open("x", encoding="utf-8") as f:
        f.write(path.read_text(encoding="utf-8").replace("__QUEUE__", encoded))
    return dict(
        path=str(out),
        project=data["project"],
        records=len(data["records"]),
        open=sum(not r.get("supported") for r in data["records"]),
        targets=len(data["targets"]),
    )
