"""One evidence record for each rendered frame and each unplaced illustration."""

import json
from collections import Counter
from math import ceil

from ..model import digest


def review(source, report):
    path = source.root / "intake.json"
    decisions = []
    if path.is_file() and not path.is_symlink():
        record = json.loads(path.read_bytes())
        decisions = record.get("details", {}).get("narrative_art", [])
    slots = {r["slot"]: r for r in decisions if r.get("slot")}
    blocks = {b.attr["slot"]: b for b in source.art}
    rows = []
    used = set()
    for frame in report["art"]:
        slot = frame["key"]
        if slot not in blocks and slot not in slots:
            continue
        used.add(slot)
        block = blocks.get(slot)
        evidence = slots.get(slot, {})
        alt = block.attr.get("alt", "") if block else ""
        asset = source.asset(slot)
        sha = digest(asset.read_bytes())
        stale = bool(evidence and sha != evidence.get("sha256"))
        ppi = frame["ppi"]
        w, h = frame["frame"][2:]
        flags = []
        if stale:
            flags.append("asset_changed")
        if not alt.strip():
            flags.append("missing_alt")
        if ppi < 300:
            flags.append("low_resolution")
        rows.append(
            dict(
                slot=slot,
                page=frame["page"],
                source=block.src if block else None,
                file=evidence.get("file", asset.name),
                sha256=sha,
                ppi=ppi,
                source_ppi=frame["source_ppi"],
                frame=frame["frame"],
                minimum_pixels=[ceil(w * 300 / 72), ceil(h * 300 / 72)],
                alt=alt,
                matched=evidence.get("matched_heading", "") if not stale else "",
                evidence=evidence.get("evidence", "manuscript") if not stale else "replacement",
                flags=flags,
                status="placed",
            )
        )
    for item in decisions:
        if item.get("slot") in used:
            continue
        rows.append(
            dict(
                file=item["file"],
                status="held",
                reason=item.get("reason", "No corresponding frame in proof"),
                sections=item.get("sections", []),
                **({"options": item["options"]} if item.get("options") else {}),
                flags=["unplaced"],
            )
        )
    return dict(
        items=rows, counts=dict(Counter(f for r in rows for f in r["flags"])), target_ppi=300
    )
