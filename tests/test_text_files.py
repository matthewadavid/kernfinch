"""Text files are UTF-8 with plain line ends on every system, whatever its own setting is."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kernfinch import cli

ROOT = Path(__file__).resolve().parents[1]
MODES = set("rwaxbt+")


def unstated(tree):
    """Calls that read or write text and leave the encoding, or the line ends of a new file,
    to the system. Windows would use its own code page, and add a carriage return."""
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "attr", getattr(call.func, "id", ""))
        given = {k.arg for k in call.keywords}
        modes = [
            a.value
            for a in [*call.args, *(k.value for k in call.keywords if k.arg == "mode")]
            if isinstance(a, ast.Constant) and isinstance(a.value, str) and set(a.value) <= MODES
        ]
        needs = set()
        if name == "read_text" and not call.args or name in ("run", "Popen") and "text" in given:
            needs = {"encoding"}
        elif name == "write_text" and len(call.args) < 2:
            needs = {"encoding", "newline"}
        elif name == "open" and (isinstance(call.func, ast.Name) or modes or "newline" in given):
            needs = set() if any("b" in m for m in modes) else {"encoding"}
        if needs - given:
            yield call.lineno


def test_every_text_file_states_its_encoding_and_line_ends():
    missed = [
        f"{path.relative_to(ROOT)}:{line}"
        for path in sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "tools").rglob("*.py")])
        for line in unstated(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not missed


def test_a_book_is_imported_and_built_where_the_system_encoding_is_not_utf8(tmp_path):
    env = dict(os.environ, PYTHONUTF8="0", PYTHONCOERCECLOCALE="0", LC_ALL="en_US.ISO8859-1")
    script = "import locale; print(locale.getencoding())"
    found = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, encoding="utf-8"
    )
    if found.stdout.strip().lower().replace("-", "") in ("utf8", ""):
        pytest.skip("This system has no other encoding to try")

    def run(*args):
        done = subprocess.run(
            [sys.executable, "-m", "kernfinch.cli", *map(str, args)], env=env, capture_output=True
        )
        assert done.returncode == 0, done.stdout.decode()[-400:] + done.stderr.decode()[-400:]
        return json.loads(done.stdout)

    text = "# Härbour\n\nThe bell “rang” twice – then the tide came in…\n\n- one\n- two\n"
    (tmp_path / "book.md").write_text(text, encoding="utf-8")
    run("ingest", tmp_path / "book.md", "--title", "Night – day", "--out", tmp_path / "book")
    chapter = (tmp_path / "book/manuscript/chapter1.md").read_bytes()
    assert "“rang” twice – then".encode() in chapter and b"\r" not in chapter
    run("edition", tmp_path / "book", "--out", tmp_path / "out")
    assert (tmp_path / "out/interior.pdf").is_file()


@pytest.mark.parametrize(
    "encoding, given, restarted",
    [
        ("ascii", None, True),
        ("iso8859-1", None, True),
        ("utf-8", None, False),
        ("ascii", [], False),
    ],
)
def test_a_command_restarts_in_utf8_where_python_cannot_read_typed_names(
    monkeypatch, encoding, given, restarted
):
    """Linux without a UTF-8 setting: a dash in a title or folder name arrives damaged."""

    class Restarted(Exception):
        pass

    calls = []

    def execve(program, args, env):
        calls.append((program, args, env))
        raise Restarted

    typed = ["python", "-m", "kernfinch.cli", "--version"]
    monkeypatch.setattr(sys, "getfilesystemencoding", lambda: encoding)
    monkeypatch.setattr(sys, "orig_argv", typed)
    monkeypatch.setattr(sys, "argv", ["kernfinch", "--version"])
    monkeypatch.setattr(os, "execve", execve)
    with pytest.raises(Restarted if restarted else SystemExit):
        cli.main(given)
    assert len(calls) == restarted
    for program, args, env in calls:
        assert program == sys.executable
        assert args == [sys.executable, "-X", "utf8", "-m", "kernfinch.cli", "--version"]
        assert env["PYTHONUTF8"] == "1"  # For the programs it starts itself.
