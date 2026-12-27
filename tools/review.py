"""Build the local project reader. Pandoc is used only to publish these notes."""

import csv
import json
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
docs = root / "docs"
sections = {
    "research": "01-research.md",
    "draft": "02-initial-plan.md",
    "audit": "03-audit.md",
    "plan": "04-plan.md",
    "build": "05-build.md",
    "release37": "54-release-3.7.md",
    "release361": "53-release-3.6.1.md",
    "release36": "52-release-3.6.md",
    "release35": "51-release-3.5.md",
    "release345": "50-release-3.4.5.md",
    "release344": "49-release-3.4.4.md",
    "release343": "48-release-3.4.3.md",
    "release342": "47-release-3.4.2.md",
    "release341": "46-release-3.4.1.md",
    "release34": "45-table-kits.md",
    "release33": "44-revising-proofs.md",
    "release32": "43-production-review.md",
    "release31": "42-digital-proofs.md",
    "release30": "41-composition-studio.md",
    "release29": "40-production-controls.md",
    "release28": "39-binding-and-references.md",
    "release27": "38-production-review.md",
    "release26": "37-production.md",
    "release25": "36-page-proof.md",
    "release24": "35-full-books.md",
    "release23": "34-validation.md",
    "release22": "33-proofing.md",
    "release21": "32-production.md",
    "release20": "31-publishing.md",
    "release19": "30-template-builder.md",
    "release18": "29-template-library.md",
    "release17": "28-brand-studio.md",
    "release161": "27-native.md",
    "release16": "26-release-1.6.md",
    "release15": "25-release-1.5.md",
    "release141": "24-release-1.4.1.md",
    "release14": "23-release-1.4.md",
    "release13": "22-release-1.3.md",
    "release12": "21-release-1.2.md",
    "interchange": "20-interchange.md",
    "typesetting": "19-typesetting.md",
    "kernfinch": "15-kernfinch.md",
    "release": "14-release.md",
    "identity": "13-identity.md",
    "styles": "12-styles.md",
    "design": "11-design.md",
    "refinement": "10-refinement.md",
    "direction": "09-direction.md",
    "quality": "08-composition.md",
    "native": "07-native.md",
    "production": "06-production.md",
}
links = {name: "#" + key for key, name in sections.items()}
links["feature-map.csv"] = "#map"


def chapter(key, filename):
    raw = subprocess.check_output(
        ["pandoc", "-f", "gfm", "-t", "html5", "--wrap=none", str(docs / filename)],
        text=True,
        encoding="utf-8",
    )
    raw = re.sub(r"<colgroup>.*?</colgroup>", "", raw, flags=re.S)
    raw = re.sub(r' id="[^"]+"', "", raw)

    def fix(match):
        url = match.group(1)
        if url.startswith("https:"):
            return f'href="{url}" target="_blank" rel="noopener"'
        return f'href="{links.get(url, "docs/" + url)}"'

    raw = re.sub(r'href="([^"]+)"', fix, raw)
    raw = raw.replace("<table", '<div class="scroll"><table').replace("</table>", "</table></div>")
    return f'<article id="{key}" hidden>{raw}</article>'


guide = list(csv.DictReader((docs / "feature-map.csv").open()))
report = json.loads((root / "output/pdf/soundings/report.json").read_text(encoding="utf-8"))
boxes = [
    [[it["id"], *it["box"]] for it in p["items"] if it["kind"] in ("label", "frame")]
    for p in report["pages"]
]
html = (root / "tools/reader.html").read_text(encoding="utf-8")
html = html.replace("<!--CHAPTERS-->", "\n".join(chapter(k, v) for k, v in sections.items()))
html = html.replace("/*GUIDE*/", json.dumps(guide)).replace("/*BOXES*/", json.dumps(boxes))
(root / "Kernfinch.html").write_text(html, encoding="utf-8", newline="\n")
