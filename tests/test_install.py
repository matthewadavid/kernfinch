"""The installer lets new terminals find the command."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name == "nt", reason="install.sh is for Mac and Linux")
def test_installer_shows_uv_the_path_from_before(tmp_path):
    folder = tmp_path / ".local/bin"
    folder.mkdir(parents=True)
    log = tmp_path / "log"
    for name, body in {"uv": f'echo "$2 $PATH" >> "{log}"', "kernfinch": "true"}.items():
        (folder / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    subprocess.run(["/bin/sh", str(ROOT / "install.sh")], env=env, check=True, capture_output=True)
    install, update = log.read_text(encoding="utf-8").splitlines()
    assert install == f"install {folder}:/usr/bin:/bin"
    assert update == "update-shell /usr/bin:/bin"
