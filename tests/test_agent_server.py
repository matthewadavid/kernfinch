"""Servers that share a history folder, errors with codes, and the tools a server offers."""

import asyncio
import inspect
import json
import os
import shutil
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from kernfinch import server
from kernfinch.cli import main
from kernfinch.model import Document
from kernfinch.operations import starter

ROOT = Path(__file__).resolve().parents[1]


def batch(revision, h):
    return {"revision": revision, "edits": [{"kind": "item", "id": "body", "set": {"h": h}}]}


@pytest.fixture
def shared(tmp_path, monkeypatch):
    """One server in this process, with a document and a history folder."""
    for name in ("cache", "successors", "forks"):
        if hasattr(server, name):
            monkeypatch.setattr(server, name, OrderedDict())
    monkeypatch.setattr(server, "store", tmp_path)
    monkeypatch.setattr(server, "edition_root", None)
    monkeypatch.setattr(server, "seed", server.remember(Document.model_validate(starter())))
    return server.seed.revision


def change(revision, h, **options):
    result = server.layout_edit(revision, batch(revision, h), **options)
    assert isinstance(result, dict), result
    return result["revision"]


def call(tool, /, **arguments):
    """Call a tool the way a client does, from the request to the reply."""
    handler = server.server._mcp_server.request_handlers[types.CallToolRequest]
    params = types.CallToolRequestParams(name=tool, arguments=arguments)
    return asyncio.run(handler(types.CallToolRequest(params=params))).root


def refused(tool, /, **arguments):
    reply = call(tool, **arguments)
    assert reply.isError
    error = json.loads(reply.content[0].text)
    assert error == reply.structuredContent and error["ok"] is False
    assert error["error"]["code"] and error["error"]["message"]
    return error["error"]


def test_two_servers_share_one_history(tmp_path):
    (tmp_path / "doc.json").write_text(json.dumps(starter()))
    asyncio.run(two_servers(tmp_path))


async def two_servers(tmp):
    params = StdioServerParameters(
        command=str(ROOT / "kernfinch"), args=["mcp", "--source", str(tmp / "doc.json")]
    )
    async with (
        stdio_client(params) as (r1, w1),
        ClientSession(r1, w1) as one,
        stdio_client(params) as (r2, w2),
        ClientSession(r2, w2) as two,
    ):
        await one.initialize()
        await two.initialize()

        async def ask(client, tool, **arguments):
            return (await client.call_tool("layout_" + tool, arguments)).structuredContent

        start = (await ask(one, "inspect"))["revision"]
        assert (await ask(two, "inspect"))["revision"] == start
        a1 = (await ask(one, "edit", document=start, batch=batch(start, 380)))["revision"]
        a2 = (await ask(one, "edit", document=a1, batch=batch(a1, 370)))["revision"]

        # The second server started before those edits, and still knows about them.
        lost = await ask(two, "edit", document=start, batch=batch(start, 300))
        assert lost["error"]["code"] == "superseded" and lost["error"]["current"] == a2
        fork = await ask(two, "edit", document=start, batch=batch(start, 300), branch=True)
        b1 = fork["revision"]

        # Both show both lines, whichever made them.
        for client in (one, two):
            seen = await ask(client, "history", document=a2)
            assert seen["earlier"] == [a1, start] and seen["is_current"]
            assert seen["branches"] == [{"from": start, "current": b1}]
            seen = await ask(client, "history", document=start)
            assert seen["current"] == b1
            assert seen["branches"] == [{"from": start, "current": a2}]


WRITER = """
import sys
from pathlib import Path
from kernfinch import server
from kernfinch.model import Document
from kernfinch.operations import starter

folder, first = Path(sys.argv[1]), int(sys.argv[2])
server.store = folder
server.load_history()
start = server.remember(Document.model_validate(starter())).revision
print("ready", flush=True)
sys.stdin.readline()
rev = start
for h in range(first, first + 12):
    edits = [{"kind": "item", "id": "body", "set": {"h": h}}]
    result = server.layout_edit(rev, {"revision": rev, "edits": edits}, branch=rev == start)
    rev = result["revision"]
    print(rev, flush=True)
"""


def test_servers_writing_at_once_lose_nothing(tmp_path, shared):
    env = os.environ | {"PYTHONPATH": str(Path(server.__file__).parents[1])}
    writers = [
        subprocess.Popen(
            [sys.executable, "-c", WRITER, str(tmp_path), str(100 + 20 * n)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=env,
        )
        for n in range(4)
    ]
    for w in writers:
        assert w.stdout.readline() == "ready\n"
    for w in writers:
        w.stdin.write("go\n")
        w.stdin.flush()
    lines = [w.communicate(timeout=60)[0].split() for w in writers]
    assert [w.returncode for w in writers] == [0] * 4
    for line in lines:
        assert len(line) == 12
        seen = server.layout_history(line[-1])
        assert seen["earlier"] == [*reversed(line[:-1]), shared] and seen["is_current"]
        assert len(seen["branches"]) == 3
    assert not list(tmp_path.glob(".*.tmp"))


def test_repeating_an_edit_keeps_the_work_after_it(shared):
    first = change(shared, 380)
    later = change(first, 370)
    assert change(shared, 380) == first
    assert server.layout_history(first)["current"] == later
    # A fork on purpose starts again from there, and still names the other line.
    assert change(shared, 380, branch=True) == first
    seen = server.layout_history(first)
    assert seen["is_current"] and seen["branches"] == [{"from": first, "current": later}]


def test_undo_past_a_fork_keeps_the_other_branch(shared):
    a = change(shared, 380)
    b = change(shared, 300, branch=True)
    height = next(i.h for i in server.seed.pages[0].items if i.id == "body")
    assert change(a, height) == shared
    seen = server.layout_history(shared)
    assert seen["is_current"] and seen["branches"] == [{"from": shared, "current": b}]
    assert server.layout_history(b)["earlier"][0] == shared
    # An ordinary undo and redo makes no branches.
    c = change(shared, 350)
    assert change(c, height) == shared and change(shared, 350) == c
    assert server.layout_history(c)["is_current"]


def test_a_damaged_history_is_refused_and_left_alone(tmp_path, shared):
    change(shared, 380)
    path = tmp_path / "successors.json"
    path.write_text('{"half')
    for result in (server.layout_edit(shared, batch(shared, 300)), server.layout_history(shared)):
        error = result.structuredContent["error"]
        assert error["code"] == "store" and error["path"] == str(path)
    assert path.read_text() == '{"half'


def test_every_failure_has_a_code(tmp_path, shared, monkeypatch):
    # Arguments that are missing or of the wrong kind never reach the tool.
    missing = refused("layout_edit", document="source")
    assert missing["code"] == "schema" and missing["issues"][0]["loc"] == ["batch"]
    assert "layout_edit" in missing["message"]
    assert refused("layout_inspect", page="two")["issues"][0]["loc"] == ["page"]
    assert refused("layout_nothing")["code"] == "unknown_tool"

    # Files that cannot be read, and faults in Kernfinch.
    def denied(*args, **kwargs):
        raise PermissionError(13, "Permission denied", "art.png")

    def broken(*args, **kwargs):
        return {}["missing"]

    monkeypatch.setattr(server, "compose", denied)
    error = refused("layout_inspect")
    assert error["code"] == "input" and "Permission denied" in error["message"]
    monkeypatch.setattr(server, "compose", broken)
    error = refused("layout_inspect")
    assert error["code"] == "internal" and error["type"] == "KeyError"
    assert error["where"].startswith("test_agent_server.py:")

    # With a book open, a wrong argument is not blamed on the book.
    monkeypatch.setattr(server, "edition_root", tmp_path)
    assert refused("layout_edition_preview", page="two")["code"] == "schema"
    # A proof folder with nothing in it.
    (tmp_path / "builds/empty").mkdir(parents=True)
    assert refused("layout_edition_proof_status", name="empty")["code"] == "proof"


def test_the_command_line_explains_the_same_way(tmp_path, capsys):
    (tmp_path / "doc.json").write_text("{}")
    assert main(["inspect", str(tmp_path / "doc.json")]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["code"] == "schema" and error["issues"] and error["message"]
    assert main(["inspect", str(tmp_path / "none.json")]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "input"


def test_tools_that_need_a_book_are_offered_only_with_one(tmp_path):
    (tmp_path / "doc.json").write_text(json.dumps(starter()))

    async def offered(*extra):
        params = StdioServerParameters(
            command=str(ROOT / "kernfinch"),
            args=["mcp", "--no-history", "--source", str(tmp_path / "doc.json"), *extra],
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            names = {t.name for t in (await client.list_tools()).tools}
            reply = await client.call_tool("layout_recompose", {})
            return names, reply.structuredContent

    async def both():
        return await asyncio.gather(
            offered(), offered("--edition-root", str(ROOT / "examples/edition"))
        )

    (without, hidden), (every, shown) = asyncio.run(both())
    # A tool that reads the open book is in the second list only. One works without a book too:
    # brands can come from a brief, and need a book only for a reference PDF.
    reads = {
        name for name in every if "edition_root" in inspect.getsource(getattr(server, name))
    } - {"layout_brands"}
    assert len(reads) > 30 and not reads & without
    assert {n for n in every - without if not n.startswith("layout_edition_")} <= reads
    assert "layout_brands" in without and "layout_edit" in without
    assert shown["pages"] and hidden["error"]["code"] == "edition"


def test_a_brand_reference_needs_a_book(shared):
    assert refused("layout_brands", reference="brand.pdf")["code"] == "edition"
    assert not call("layout_brands").isError


def test_the_server_gives_its_own_version():
    from kernfinch import __version__

    options = server.server._mcp_server.create_initialization_options()
    assert options.server_version == __version__


@pytest.fixture
def open_book(tmp_path, monkeypatch):
    book = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    monkeypatch.setattr(server, "edition_root", book)
    return book


def test_a_misspelled_argument_is_refused(open_book):
    """Or a guard with its name misspelled would be left out, and an author's text lost."""
    path = "manuscript/01_tide.md"
    seen = call("layout_edition_history").structuredContent["revision"]
    (open_book / path).write_text("# The tide\n\nThe author's text.\n", encoding="utf-8")
    error = refused("layout_edition_restore", revision=seen, expected=seen)
    assert error["code"] == "schema" and "expected" in error["message"]
    assert error["accepts"] == ["expect", "revision"]
    assert "The author's text." in (open_book / path).read_text(encoding="utf-8")
    assert refused("layout_edition_build", desing={"body": 9})["code"] == "schema"
    assert not (open_book / "builds").exists()
    for offered in asyncio.run(server.server.list_tools()):
        assert offered.inputSchema["additionalProperties"] is False


def test_two_servers_that_build_at_once_take_two_folders(open_book, monkeypatch):
    from kernfinch.edition import printpdf

    draw = printpdf.draw

    def slowly(e, pdf, *args, **options):
        """Another server finishes its build while this one draws."""
        (open_book / "builds/build-001").mkdir(exist_ok=True)
        (open_book / "builds/build-001/interior.pdf").write_bytes(b"theirs")
        return draw(e, pdf, *args, **options)

    monkeypatch.setattr(printpdf, "draw", slowly)
    reply = call("layout_edition_build")
    assert not reply.isError, reply
    assert Path(reply.structuredContent["output"]).name == "build-002"
    assert (open_book / "builds/build-001/interior.pdf").read_bytes() == b"theirs"
    assert refused("layout_edition_build", name="build-002")["code"] == "exists"


def test_a_reference_that_is_not_text(shared):
    for wrong in ({"revision": ["a"]}, {"revision": None}, {"revision": 5}):
        assert refused("layout_inspect", document=wrong)["code"] == "unknown_revision"


def test_a_folder_of_the_wrong_kind_is_named(open_book):
    (open_book / "builds/plain").mkdir(parents=True)
    assert "proof" in refused("layout_edition_proof_status", name="plain")["message"]
    assert "manifest.json" in refused("layout_edition_check_idml", name="plain")["message"]
    assert not call("layout_edition_press_sheet", name="scale", paper="a4").isError
    assert not call("layout_edition_press_sheet", name="scale").isError
    assert refused("layout_edition_press_sheet", name="scale", paper="letter")["paper"] == "a4"


def test_the_language_of_a_document_can_be_edited(shared):
    edits = [{"kind": "document", "set": {"language": "en_GB"}}]
    result = server.layout_edit(shared, {"edits": edits})
    assert server.resolve(result["revision"]).language == "en_GB"


def test_a_server_needs_folders_that_exist(tmp_path, capsys):
    for options in (["--edition-root", tmp_path / "none"], ["--edition-root", tmp_path]):
        assert main(["mcp", *map(str, options)]) == 2
        assert "system.json" in json.loads(capsys.readouterr().out)["error"]["message"]
    assert main(["mcp", "--root", str(tmp_path / "none")]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "input"
    assert not list(tmp_path.iterdir())
