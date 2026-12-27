"""Join verified proof, variants and editorial evidence in one portable editor."""

import csv
import json
import re
import shutil

from ..model import require
from .editor import publish_editor
from .source import Design
from .styles import library, project_style


def changes(directory, expected):
    summary = json.loads((directory / "summary.json").read_bytes())
    require(summary["candidate"] == expected, "proof", "Word proof belongs to a different PDF")
    with (directory / "words.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            old, new = (list(map(float, row[t + "_box"].split())) for t in ("old", "new"))
            status = row["status"]
            if status == "same":
                if max(abs(old[j] - new[j]) for j in (0, 1)) <= 2:
                    continue
                status = "shifted"
            yield dict(
                status=status,
                page=int(row["new_page"] or row["old_page"]),
                box=new,
                before=old,
                original=int(row["old_page"] or 0),
                word=row["new_word"] or row["old_word"],
                source=row["new_source"],
            )


def copy_preview(src, dest, name):
    require(
        not src.is_symlink() and src.is_file() and not (dest / name).exists(),
        "preview",
        "Invalid or duplicate preview",
    )
    shutil.copyfile(src, dest / name)


def build(root, edition, out, page=1, spreads=None, words=None, studio=None):
    def workspace(data, report, proof, dest):
        data.update(
            design=report["design"],
            panels=report["lettering"],
            art=report["art"],
            styles={k: v.model_dump() for k, v in library().items()},
            # Unstyled projects start from their own values, not a library preset.
            project_style=project_style(Design.model_validate(report["design"])).model_dump(),
            variants={},
            pairs={},
            changes=[],
            earlier=[],
        )
        if words:
            data["changes"] = list(changes(words, proof["pdf_sha256"]))
            for path in words.glob("proof-1-*.webp"):
                if match := re.fullmatch(r"proof-1-(\d+)\.webp", path.name):
                    n = int(match[1])
                    copy_preview(path, dest, f"source-old-{n}.webp")
                    data["earlier"].append(n)
        if spreads:
            choices = json.loads((spreads / "choices.json").read_bytes())
            require(choices["revision"] == report["revision"], "revision", "Rebuild spread choices")
            for n, pair in choices["spreads"].items():
                data["pairs"][n] = pair["options"]
                for option in pair["options"]:
                    for name in option["images"]:
                        require(
                            re.fullmatch(r"source-\d+-\d+-\d+\.webp", name),
                            "preview",
                            "Invalid filename",
                        )
                        copy_preview(spreads / name, dest, name)
        if studio:
            require(
                (studio / "revision.txt").read_text(encoding="utf-8").strip() == report["revision"],
                "revision",
                "Rebuild style proofs",
            )
            for path in sorted(studio.glob("source-*.webp")):
                if match := re.fullmatch(r"source-([\w-]+)-(\d+)\.webp", path.name):
                    name, n = match.groups()
                    if name in data["styles"]:
                        copy_preview(path, dest, path.name)
                        data["variants"].setdefault(n, {})[name] = path.name

    return publish_editor(root, edition, out, page, workspace=workspace)
