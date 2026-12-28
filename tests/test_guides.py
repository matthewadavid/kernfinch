"""The commands in the guides name only styles that come with Kernfinch."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = re.compile(r"\s*(?:\./)?kernfinch ")
NAMED = re.compile(r"(?:--brand|brand-fonts)\s+([a-z][\w-]*)")


def test_guides_name_only_included_styles():
    data = json.loads((ROOT / "src/kernfinch/edition/imprints.json").read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("imprints", data)
    known = {row["id"] if isinstance(row, dict) else row for row in rows}
    pages = [ROOT / "README.md", ROOT / "Kernfinch.html", *(ROOT / "docs").rglob("*.md")]
    pages += (ROOT / "plugin").rglob("*.md")
    wrong, seen = [], 0
    for page in pages:
        text = re.sub(r"<[^>]+>", "", page.read_text(encoding="utf-8")).replace("\\\n", " ")
        commands = [line for line in text.splitlines() if COMMAND.match(line)]
        for name in NAMED.findall("\n".join(commands)):
            seen += 1
            if name not in known and not name.startswith("my-"):
                wrong.append((page.name, name))
    assert seen > 10
    assert not wrong
