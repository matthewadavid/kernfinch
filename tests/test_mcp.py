"""A separate stdio client, using the same launcher a real agent would run."""

import asyncio
import hashlib
import json
from base64 import b64decode
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
TOOLS = [
    name
    for name in (ROOT / "src/kernfinch/server.py").read_text().split("\ndef ")[1:]
    if name.startswith("layout_")
]


def test_real_mcp_session():
    asyncio.run(session())


async def session():
    params = StdioServerParameters(
        command=str(ROOT / "kernfinch"),
        args=[
            "mcp",
            "--no-history",
            "--source",
            str(ROOT / "examples/soundings.json"),
            "--edition-root",
            str(ROOT / "examples/edition"),
        ],
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        assert len((await client.list_tools()).tools) == len(TOOLS)

        async def call(name, **kwargs):
            response = await client.call_tool("layout_" + name, kwargs)
            assert not response.isError, response.content[0].text
            return response.structuredContent or response.content[0]

        assert "document" in await call("schema")
        identity = await call(
            "edition_identity", hierarchy={"publisher": "winter", "series": {"accent": "#813232"}}
        )
        assert identity["style"]["accent"] == "#813232"
        assert (await call("edition_spread", page=2))["spreads"]["2"]["options"][0]["fingerprint"]
        styles = await call("edition_styles")
        assert (await call("edition_styles", style=styles["copper"]))["display"] == "dm-italic"
        directions = await call("edition_directions")
        assert set(directions) == {"heritage", "ember", "nordic"}
        critic = await call("edition_critique", page=3, design=directions["nordic"]["design"])
        assert critic["pages"][0]["page"] == 3 and critic["direction"] == "nordic"
        edition = await call("edition_inspect", page=4)
        assert not (await call("edition_panels", page=4))["panels"]
        assert edition["rows"] == 3 and edition["page"]["anchors"] == ["marks"]
        direction = await call("edition_direct", page=4)
        assert direction["summary"]["grids"] == 1 and direction["revision"] == edition["revision"]
        assert (
            await client.call_tool(
                "layout_edition_direct", {"design": {"base_revision": "invalid"}}
            )
        ).isError
        proof = await call("edition_review", design={"base_revision": edition["revision"]})
        assert proof["ok"] and not proof["check"]["changed"] and "repairs" in proof
        diagnostics = await call("edition_diagnose", page=3)
        assert diagnostics["revision"] == edition["revision"]
        assert diagnostics["metrics"]["optimized"] > 0 and diagnostics["lines"][0]["initial"]
        quality = await call("edition_diagnose", design={"composer": "quality"})
        assert quality["mode"] == "quality" and quality["revision"] != edition["revision"]
        assert (
            await client.call_tool("layout_edition_diagnose", {"design": {"fonts": {}}})
        ).isError
        assert (await call("edition_preview", page=4)).mimeType == "image/png"
        assert (await call("edition_inspect", design={"gilt": "#662200"}))["revision"] != edition[
            "revision"
        ]
        assert (await call("edition_inspect"))["revision"] == edition["revision"]
        assert (
            await client.call_tool("layout_edition_preview", {"page": 1, "design": {"fonts": {}}})
        ).isError
        assert (await call("new"))["version"] == "0.1"
        assert (await call("restyle", document=await call("new"), style="winter"))["ok"]
        assert (await call("flow", text="A short paragraph.", title="Test"))["ok"]
        from json import loads

        book = await call("book", spec=loads((ROOT / "examples/chapters.json").read_text()))
        assert book["ok"] and book["folios"]["chapter-notes"] == 5
        assert book["page_count"] == 6
        assert (await call("preview", document=book["revision"], page=2)).mimeType == "image/png"
        assert (
            await call("export", document=book["revision"])
        ).resource.mimeType == "application/pdf"
        base = await call("inspect")
        rev = base["revision"]
        assert (await call("read", document=rev, kind="item", id="last"))["value"]["h"] == 188
        batch = {"revision": rev, "edits": [{"kind": "item", "id": "last", "set": {"h": 100}}]}
        broken = await call("edit", document=rev, batch=batch)
        assert not broken["ok"] and broken["stories"]["essay"]["unplaced"] > 0
        key = broken["revision"]
        assert (await client.call_tool("layout_edit", {"document": key, "batch": batch})).isError
        assert (await client.call_tool("layout_export", {"document": key})).isError
        choices = await call("fit", document=key, frame="last", heights=[100, 188, 220])
        repaired = await call("edit", document=key, batch=choices["recommendation"])
        assert repaired["revision"] == rev and repaired["ok"]
        image = await call("preview", document=rev, page=2)
        assert image.mimeType == "image/png" and b64decode(image.data).startswith(b"\x89PNG")
        pdf = (await call("export", document=rev)).resource
        data = b64decode(pdf.blob)
        assert data.startswith(b"%PDF-") and hashlib.sha256(data).hexdigest() in str(pdf.uri)
        response = await client.call_tool("layout_export_idml", {"document": rev})
        assert not response.isError, response.content[0].text
        manifest = json.loads(response.content[0].text)
        package = b64decode(response.content[1].resource.blob)
        assert manifest["checks"]["text_readback"] == "ok"
        assert package.startswith(b"PK") and manifest["sha256"] in str(
            response.content[1].resource.uri
        )


def test_mcp_agent_recovery(tmp_path):
    """Structured errors, superseded edits, draft previews, linked images and edition builds."""
    import shutil

    from PIL import Image as Picture

    from kernfinch.operations import starter

    doc = starter()
    doc["pages"][0]["items"].append(
        {"kind": "image", "id": "pic", "src": "art/dot.png", "alt": "A dot"}
        | {"x": 42, "y": 570, "w": 100, "h": 20}
    )
    (tmp_path / "art").mkdir()
    Picture.new("RGB", (600, 120), "#B64222").save(tmp_path / "art/dot.png")
    (tmp_path / "doc.json").write_text(json.dumps(doc))
    shutil.copytree(ROOT / "examples/edition", tmp_path / "edition")
    asyncio.run(recovery(tmp_path))


async def recovery(tmp):
    params = StdioServerParameters(
        command=str(ROOT / "kernfinch"),
        args=["mcp", "--source", str(tmp / "doc.json"), "--edition-root", str(tmp / "edition")],
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()

        async def call(tool, **kwargs):
            response = await client.call_tool("layout_" + tool, kwargs)
            assert not response.isError, response.content[0].text
            return response.structuredContent or response.content[0]

        async def error(tool, **kwargs):
            response = await client.call_tool("layout_" + tool, kwargs)
            assert response.isError
            text = response.content[0].text
            assert "pydantic.dev" not in text and "Traceback" not in text
            return json.loads(text)["error"]

        # Linked images resolve under the --source folder.
        base = await call("inspect")
        assert base["ok"], base["issues"]
        rev = base["revision"]

        def batch(h, revision=rev):
            return {
                "revision": revision,
                "edits": [{"kind": "item", "id": "body", "set": {"h": h}}],
            }

        # A stale batch says which revision is current.
        stale = await error("edit", document=rev, batch=batch(300, "0" * 64))
        assert stale["code"] == "stale_revision" and stale["actual"] == rev
        schema = await error("edit", document=rev, batch={"revision": rev, "edits": []})
        assert schema["code"] == "schema" and schema["issues"][0]["loc"] == ["edits"]

        # A second edit from the same base no longer silently drops the first.
        first = (await call("edit", document=rev, batch=batch(300)))["revision"]
        assert (await call("edit", document=rev, batch=batch(300)))["revision"] == first
        lost = await error("edit", document=rev, batch=batch(320))
        assert lost["code"] == "superseded" and lost["current"] == first
        assert (await call("edit", document=rev, batch=batch(320), branch=True))["ok"]

        # Pages with errors can be seen, and exported only as a marked draft.
        broken = await call("edit", document=first, batch=batch(12, first))
        assert not broken["ok"]
        image = await call("preview", document=broken["revision"], page=1)
        assert b64decode(image.data).startswith(b"\x89PNG")
        refused = await error("export", document=broken["revision"])
        assert refused["code"] == "preflight" and refused["issues"]
        draft = (await call("export", document=broken["revision"], draft=True)).resource
        assert str(draft.uri).startswith("kernfinch://draft/")

        # The finished book can be built over MCP, into a fresh folder only.
        built = await call("edition_build")
        pdf = Path(built["output"]) / "interior.pdf"
        assert built["ok"] and pdf.read_bytes().startswith(b"%PDF-")
        assert hashlib.sha256(pdf.read_bytes()).hexdigest() == built["pdf_sha256"]
        assert Path(built["output"]).parent == (tmp / "edition/builds").resolve()
        assert (await error("edition_build", name="../escape"))["code"] == "name"
        assert (await call("edition_build"))["output"].endswith("build-002")

        # The manuscript can be read and changed over MCP, guarded by its hash.
        listed = await call("edition_files")
        assert any(f["path"] == "manuscript/02_marks.md" for f in listed["files"])
        marks = await call("edition_files", path="manuscript/02_marks.md")
        change = {
            "path": "manuscript/02_marks.md",
            "sha256": marks["sha256"],
            "text": marks["text"] + "\nThe last boat came in at dusk.\n",
        }
        written = await call("edition_write", changes=[change])
        assert written["ok"] and written["files"]["manuscript/02_marks.md"] != marks["sha256"]
        assert (await error("edition_write", changes=[change]))["code"] == "stale_file"
        assert "dusk" in (tmp / "edition/manuscript/02_marks.md").read_text()

        # Structural edits work over MCP too.
        doc = await call("read", document=rev)
        assert doc["revision"] == rev and doc["value"]["pages"][0]["id"] == "opening"
        tip = (await call("history", document=first))["current"]
        assert tip == broken["revision"]
        grown = await call(
            "edit",
            document=tip,
            batch={
                "revision": tip,
                "edits": [
                    {"op": "add", "kind": "page", "id": "two", "value": {"parent": "chapter"}}
                ],
            },
        )
        assert grown["page_count"] == 2


def test_history_survives_restart(tmp_path):
    from kernfinch.operations import starter

    (tmp_path / "doc.json").write_text(json.dumps(starter()))
    asyncio.run(history(tmp_path))
    assert (tmp_path / ".kernfinch/revisions/successors.json").is_file()


async def history(tmp):
    params = StdioServerParameters(
        command=str(ROOT / "kernfinch"), args=["mcp", "--source", str(tmp / "doc.json")]
    )

    async def session(steps):
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()

            async def call(tool, **kwargs):
                response = await client.call_tool("layout_" + tool, kwargs)
                return response.isError, response.structuredContent

            return await steps(call)

    async def first(call):
        _, base = await call("inspect")
        rev = base["revision"]
        batch = {"revision": rev, "edits": [{"kind": "item", "id": "body", "set": {"h": 380}}]}
        failed, edited = await call("edit", document=rev, batch=batch)
        assert not failed
        return rev, edited["revision"]

    rev, newer = await session(first)

    async def second(call):
        # A fresh process still knows both revisions and which one is current.
        failed, read = await call("read", document=newer)
        assert not failed and read["revision"] == newer and read["value"]["title"]
        batch = {"revision": rev, "edits": [{"kind": "item", "id": "body", "set": {"h": 300}}]}
        failed, lost = await call("edit", document=rev, batch=batch)
        assert failed and lost["error"]["code"] == "superseded"
        assert lost["error"]["current"] == newer
        failed, chain = await call("history", document=rev)
        assert chain == {
            "revision": rev,
            "current": newer,
            "is_current": False,
            "earlier": [],
            "later": [newer],
            "persistent": True,
        }
        # References in the forms smaller models send: quoted, or wrapped in an object.
        for form in (f'"{newer}"', {"revision": newer}, '"source"'):
            failed, read = await call("read", document=form)
            assert not failed, read
        # A batch that names a newer revision than the document reference edits that one.
        batch = {"revision": newer, "edits": [{"kind": "item", "id": "body", "value": {"h": 360}}]}
        failed, edited = await call("edit", document="source", batch=batch)
        assert not failed, edited
        failed, chain = await call("history", document=newer)
        assert chain["current"] == edited["revision"]

    await session(second)

    async def tools(call):
        # Without --edition-root the edition tools are not offered.
        failed, _ = await call("edition_files")
        return failed

    assert await session(tools)
