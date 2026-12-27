"""Exercise the public CLI. Supply the checkout's launcher and never alter the specimen."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]


def cli(*args, code=0):
    run = subprocess.run([root / "kernfinch", *args], capture_output=True, text=True)
    if run.returncode != code:
        raise RuntimeError(run.stderr or run.stdout)
    return json.loads(run.stdout)


def put(path, content):
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def demo():
    source = root / "examples/soundings.json"
    with TemporaryDirectory() as tmp:
        here = Path(tmp)
        base = cli("inspect", source)
        crop = {
            "revision": base["revision"],
            "edits": [{"kind": "item", "id": "last", "set": {"h": 100}}],
        }
        bad = put(here / "short.json", cli("edit", source, put(here / "crop.json", crop)))
        broken = cli("inspect", bad, code=2)
        blocked = cli("export", bad, "--out", here / "blocked", code=2)
        assert not (here / "blocked").exists()
        options = cli("fit", bad, "last", "125", "160", "188", "220", "275")
        restored = put(
            here / "restored.json",
            cli("edit", bad, put(here / "fix.json", options["recommendation"])),
        )
        clean = cli("export", restored, "--out", here / "fixed")
        assert base["revision"] == clean["revision"] and clean["ok"]
        return {
            "before": broken["stories"],
            "blocked": blocked["error"]["code"],
            "choices": [
                {"height": c["height"], "errors": [i["code"] for i in c["issues"]]}
                for c in options["candidates"]
            ],
            "repair": options["recommendation"],
            "after": cli("inspect", restored)["stories"],
            "original_revision_restored": True,
            "pdf_sha256": clean["pdf_sha256"],
        }


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
