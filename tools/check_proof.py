"""Verify the delivered proof and its source using Poppler and qpdf."""

import json
import subprocess
from pathlib import Path

from kernfinch.compose import compose
from kernfinch.model import Document, digest
from kernfinch.output import proof

root = Path(__file__).resolve().parents[1]
folder = root / "output/pdf/soundings"
file = folder / "proof.pdf"
data = file.read_bytes()
report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
source = Document.model_validate_json((root / "examples/soundings.json").read_bytes())
layout = compose(source)
assert layout.ok and not layout.issues
assert report["revision"] == source.revision
# Preserve the historical engine name while requiring identical assets,
# dependency versions, source revision, and freshly rendered bytes.
deps = dict(layout.report()["dependencies"], engine=report["dependencies"]["engine"])
assert deps == report["dependencies"]
assert report["build"] == digest([source.revision, deps])
assert report["pdf_sha256"] == digest(data)
assert proof(layout)[0] == data, "Fresh render differs from proof"
for img, expected in report["previews"].items():
    assert digest((folder / img).read_bytes()) == expected
subprocess.run(["qpdf", "--check", file], check=True)
fonts = subprocess.check_output(["pdffonts", file], text=True, encoding="utf-8")
assert len(fonts.splitlines()) == 7 and all(
    row.split()[-5:-2] == ["yes"] * 3 for row in fonts.splitlines()[2:]
)
for page in report["pages"]:
    n = str(page["page"])
    text = subprocess.check_output(
        ["pdftotext", "-f", n, "-l", n, "-raw", file, "-"], text=True, encoding="utf-8"
    )
    written = "".join(line["text"] for item in page["items"] for line in item.get("content", []))
    assert "".join(text.split()) == "".join(written.split()), (
        "Extracted nonspace characters differ on page " + n
    )
    print(f"Page {n} passed Poppler text extraction")
print(f"All five embedded fonts have Unicode maps. PDF SHA-256 {digest(data)}")
