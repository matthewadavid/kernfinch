"""Publisher decisions for one immutable proof, separate from printer measurements."""

import json
import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..model import Model, digest, require, strict_load
from ..output import LOCK
from ..pictures import open_picture, whole
from .identity import Hash


class Decision(Model):
    revision: Hash
    item: Hash
    previous: Hash | None
    reviewer: str = Field(pattern=r"\S", max_length=100)
    action: Literal["approve", "return", "supply", "approve-replacement", "confirm-intent"]
    reason: str = Field(pattern=r"\S", max_length=1400)


def checklist(book, revision):
    result = {}

    def add(code, source, pages, summary, **extra):
        key = digest([revision, code, source, summary, extra])
        result[key] = dict(
            item=key,
            code=code,
            source=source,
            pages=pages,
            summary=summary,
            status="open",
            previous=None,
            **extra,
        )

    review = book["review"]
    completion = review.get("completion") or {}
    for row in completion.get("findings", []):
        add(
            row["code"],
            row["source"],
            row["pages"],
            row["excerpt"] or row["action"],
            **({"offset": row["offset"]} if "offset" in row else {}),
        )
    if not completion:
        add("legacy", "book.json", [], "Rebuild to include manuscript checks.")
    for row in (review.get("editorial") or {}).get("findings", []):
        if row["code"] == "empty_heading" and not any(
            v["source"] == row["source"] and v["code"] == "empty_section" for v in result.values()
        ):
            add("empty_heading", row["source"], [row["page"]], row["reason"])
    assets = book["assets"]
    for slot, info in assets["slots"].items():
        placements = [x for x in assets["placements"] if x["key"] == slot]
        ppi = min((x["source_ppi"] for x in placements if x.get("source_ppi")), default=None)
        asset = info["asset"]
        code = "low_resolution" if ppi and ppi < 300 else "artwork"
        add(
            code,
            slot,
            [x["page"] for x in placements],
            asset,
            asset_sha256=assets["images"][asset]["sha256"],
            ppi=ppi,
        )
    return result


def advance(item, decision, art):
    require(item["previous"] == decision.previous, "stale", "Refresh the latest item decision")
    action = decision.action
    require(
        (action == "supply") == bool(art),
        "decision",
        "Supply exactly one replacement with a supply action",
    )
    if action == "supply":
        require(
            item["code"]
            in (
                "artwork",
                "low_resolution",
                "pending_art",
                "empty_section",
                "empty_heading",
                "missing_art",
            ),
            "decision",
            "Choose artwork or an empty section for replacement",
        )
        item.update(status="supplied", replacement=art)
    elif action == "approve-replacement":
        require(item["status"] == "supplied", "decision", "Review a supplied replacement first")
        item["status"] = "approved for placement"
    elif action == "confirm-intent":
        require(
            item["code"] in ("pending_art", "placeholder", "production_note")
            and not item.get("replacement"),
            "decision",
            "Use this only to confirm deliberate manuscript wording",
        )
        item["status"] = "approved"
    elif action == "return":
        item["status"] = "changes requested"
    else:
        require(
            item["code"]
            not in ("missing_art", "pending_art", "unfinished_credit", "placeholder", "legacy")
            and not item.get("replacement"),
            "decision",
            "Resolve the placeholder or place the replacement in a new proof",
        )
        item["status"] = "approved"


def attachment(path):
    require(
        path.is_file() and path.stat().st_size <= 50_000_000,
        "asset",
        "Choose a JPEG or PNG under 50 MB",
    )
    payload = path.read_bytes()
    return validate_image(payload, path.name)


def validate_image(payload, name=None):
    with open_picture(BytesIO(payload), ["PNG", "JPEG"], name) as pic:
        require(pic.width * pic.height <= 36_000_000, "asset", "Use an image under 36 megapixels")
        info = dict(sha256=digest(payload), format=pic.format, width=pic.width, height=pic.height)
    whole(BytesIO(payload), name=name)
    return info, payload


def review(folder, book, revision, decision=None, asset=None, save=False):
    items = checklist(book, revision)
    log = folder.parent / "decisions" / folder.name
    require(log.resolve() == log.absolute(), "path", "Choose a local review history")
    require(decision or not (save or asset), "decision", "Provide a decision before recording")
    events = []

    def accept(d, art, entry):
        require(
            d.revision == revision and d.item in items, "stale", "Use the current revision and item"
        )
        item = items[d.item]
        advance(item, d, art)
        item.update(previous=digest(entry), reviewer=d.reviewer, reason=d.reason)
        events.append(entry)

    for path in sorted(log.glob("*.json")):
        require(
            not path.is_symlink() and path.is_file(), "history", "Choose a local decision record"
        )
        entry = strict_load(path.read_bytes())
        require(
            path.name == f"{len(events) + 1:06d}.json"
            and isinstance(entry, dict)
            and isinstance(entry.get("event"), dict)
            and "decision" in entry["event"]
            and "attachment" in entry["event"]
            and entry.get("sha256") == digest(entry["event"]),
            "history",
            "Decision log changed",
        )
        event = entry["event"]
        art = event["attachment"]
        if art:
            require(
                isinstance(art, dict)
                and isinstance(art.get("sha256"), str)
                and re.fullmatch("[0-9a-f]{64}", art["sha256"])
                and art.get("format") in ("PNG", "JPEG"),
                "history",
                "Invalid replacement record",
            )
            location = log / (art["sha256"] + (".png" if art["format"] == "PNG" else ".jpg"))
            require(
                location.resolve() == location.absolute() and attachment(location)[0] == art,
                "history",
                "Replacement changed",
            )
        accept(Decision.model_validate(event["decision"]), art, event)
    if decision:
        art, payload = attachment(asset) if asset else (None, None)
        entry = dict(
            decision=decision.model_dump(),
            attachment=art,
            recorded=datetime.now(timezone.utc).isoformat(),
        )
        accept(decision, art, entry)
        if save:
            log.mkdir(parents=True, exist_ok=True)
            if art:
                target = log / (art["sha256"] + (".png" if art["format"] == "PNG" else ".jpg"))
                require(not target.is_symlink(), "path", "Use a local replacement")
                if target.exists():
                    require(target.read_bytes() == payload, "history", "Restore the archived asset")
                else:
                    with target.open("xb") as f:
                        f.write(payload)
            with (log / f"{len(events):06d}.json").open("x", encoding="utf-8") as f:
                json.dump(dict(event=entry, sha256=digest(entry)), f, indent=2)
    return dict(
        revision=revision,
        items=list(items.values()),
        open=sum(i["status"] != "approved" for i in items.values()),
        events=len(events),
        recorded=bool(save),
        scope="Editorial records only. A supplied image must be placed and verified in a new proof.",
    )


def inspect(library, key, path=None, asset=None, save=False):
    from .publishing import entries, read, refresh, verify_catalog, verify_folder
    from .qualification import coverage

    with LOCK:
        library = Path(library).resolve()
        require(re.fullmatch(r"[a-z][a-z0-9-]{0,38}", key), "book", "Use a catalog ID")
        verify_catalog(library)
        config = read(library / "catalog.json")
        require(key in config, "book", "Choose a book in the library")
        folder = entries(library, key)[-1]
        coverage(config[key]["root"], folder)
        decision = Decision.model_validate(read(path)) if path else None
        result = review(
            folder, read(folder / "book.json"), verify_folder(folder), decision, asset, save
        )
        if save:
            refresh(library)
        return dict(**result, schema=Decision.model_json_schema())
