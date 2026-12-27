"""Join a pair of local comparisons to an earlier benchmark by PDF fingerprint."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from kernfinch.branding import branded
from kernfinch.model import require


def publish(root, baseline, previous, candidate, start):
    initial, new, pair = [
        json.loads((folder / "comparison.json").read_text(encoding="utf-8"))
        for folder in (baseline, root / "review", root / "previous")
    ]

    def ids(report):
        return [d["sha256"] for d in report["summary"]["files"]]

    ref, old = ids(initial)
    latest = ids(new)[1]
    require(
        ids(new) == [ref, latest] and ids(pair) == [old, latest],
        "pairs",
        "Mismatched comparison inputs",
    )
    sizes = {d["pages"] for t in (initial, new, pair) for d in t["summary"]["files"]}
    require(
        len(sizes) == 1 and 1 <= start <= max(sizes),
        "size",
        "Use equal-length editions and a valid page",
    )
    rows = []
    for i, (a, b, c) in enumerate(
        zip(initial["pages"], new["pages"], pair["pages"], strict=True), 1
    ):
        require(
            a["n"] == b["n"] == c["n"] == i and all(v["delta"] is not None for v in (a, b, c)),
            "page",
            "Incompatible page geometry",
        )
        for directory, row, side in (
            ("review", b, "original"),
            ("review", b, "candidate"),
            ("previous", c, "original"),
        ):
            require(
                row[side] in {f"pages/{side}-{i}.webp", f"pages/original-{i}.webp"}
                and (root / directory / row[side]).is_file(),
                "preview",
                "Missing page",
                page=i,
            )
        rows.append(
            dict(
                page=i,
                reference_match=b["candidate"] == b["original"],
                previous_delta=a["delta"],
                current_delta=b["delta"],
                between=c["delta"],
                difference=round(b["delta"] - a["delta"], 4),
                unchanged=c["identical"],
                previous_text=a["text"],
                current_text=b["text"],
            )
        )
    require(len(rows) == max(sizes), "count", "Missing comparison records")
    guide = new["summary"].get("guide") or {}
    data = dict(
        start=start,
        book=new["summary"]["files"][0]["title"].split(":")[0],
        previous=previous,
        candidate=candidate,
        desk=(
            list(json.loads((root / "spreads/choices.json").read_text(encoding="utf-8"))["spreads"])
            if (root / "spreads/choices.json").is_file()
            else []
        ),
        words=(root / "word-original/visual.html").is_file(),
        editor=(root / "editor/index.html").is_file(),
        designer=(root / "designer/index.html").is_file(),
        jumps=guide.get("jumps", {}),
        details=guide.get("details", {}),
        rows=rows,
        hashes=[ref, old, latest],
        means=[mean(p[key] for p in rows) for key in ("previous_delta", "current_delta")],
    )
    # The optional native report supplies filters without embedding manuscript text.
    native = root / "edition/report.json"
    if native.is_file():
        audit = json.loads(native.read_text(encoding="utf-8"))
        require(
            audit["pdf_sha256"] == latest, "pairs", "The native report belongs to another edition"
        )
        repairs = audit.get("repairs", {}).get("selected", {})
        data["sets"] = {
            "Pagination repairs": sorted(
                {n for source in repairs for n in audit["sources"][source]}
            ),
            "Feathered illustrations": sorted(
                {
                    row["page"]
                    for row in audit.get("direction", [])
                    if row.get("edge", "hard") != "hard"
                }
            ),
            "Remaining type flags": [
                row["n"] for row in new["pages"] if (row.get("inspection") or {}).get("lines")
            ],
            "Below 300 ppi": sorted({row["page"] for row in audit.get("below_300_ppi", [])}),
            "Contour wraps": sorted({w["page"] for w in audit.get("wraps", [])}),
            "Rebalanced openings": [m["page"] for m in audit.get("adjustments", [])],
            "Visual review": audit.get("critique", {}).get("review_pages", []),
            "Marked subjects": sorted(
                {
                    image["page"]
                    for image in audit.get("direction", [])
                    if (image.get("subject") or {}).get("method") == "specified"
                }
            ),
        }
        if "spreads" in audit:
            data["sets"]["Spread changes"] = sorted(
                {
                    n
                    for row in audit["spreads"]["trials"]
                    if row["accepted"]
                    for n in (row["left"], row["right"])
                }
            )
            data["sets"]["Binding or fade risk"] = sorted(
                {
                    d["page"]
                    for d in audit["direction"]
                    if any(
                        v
                        for k, v in ((d.get("subject") or {}).get("risk") or {})
                        .get("after", {})
                        .items()
                        if k != "clipped"
                    )
                }
            )
    data["studio"] = (root / "studio/index.html").is_file()
    data["directions"] = (root / "directions/index.html").is_file()
    out = root / "index.html"
    csv_path = root / "page-comparison.csv"
    require(
        not any(f.exists() or f.is_symlink() for f in (csv_path, out)),
        "exists",
        "Use a fresh output folder",
    )
    template = branded(Path(__file__).with_name("three_way.html"))
    html = template.replace("/*DATA*/", json.dumps(data).replace("<", "\\u003c"))
    with csv_path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    out.write_text(html, encoding="utf-8", newline="\n")
    print(out.resolve())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("--previous", default="Previous edition")
    cli.add_argument("--candidate", default="Current edition")
    cli.add_argument("--start", type=int, default=1)
    publish(**vars(cli.parse_args()))
