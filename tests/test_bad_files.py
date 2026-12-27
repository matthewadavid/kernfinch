"""Damaged pictures and Word files, project files of the wrong shape, and linked folders."""

import io
import json
import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import pytest
from PIL import Image

from kernfinch import docx, server
from kernfinch.cli import main
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.source import Source
from kernfinch.model import LayoutError, strict_load
from kernfinch.pictures import whole

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/agent_eval"))

import wordfile  # noqa: E402


@pytest.fixture
def book(tmp_path):
    root = tmp_path / "book"
    shutil.copytree(ROOT / "examples/edition", root)
    return root


def refusal(*args, capsys):
    """The error the command prints for bad input."""
    capsys.readouterr()
    assert main([str(a) for a in args]) == 2
    return json.loads(capsys.readouterr().out)["error"]


def encoded(kind, size=(240, 180), **options):
    data = io.BytesIO()
    noise = b"".join(zlib.crc32(struct.pack(">I", n)).to_bytes(4, "big") for n in range(32400))
    Image.frombytes("RGB", (240, 180), noise[: 240 * 180 * 3]).resize(size).save(
        data, kind, **options
    )
    return data.getvalue()


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(width, height, pixels):
    """A PNG whose parts are all in order, whatever its picture data is."""
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    parts = chunk(b"IHDR", head) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + parts


PNG, JPEG = encoded("PNG"), encoded("JPEG")
FLIPPED = bytearray(PNG)
FLIPPED[len(PNG) // 2] ^= 0xFF
DAMAGED = {
    "cut.png": PNG[: len(PNG) // 2],
    "cut.jpg": JPEG[: len(JPEG) // 2],
    # Its parts are whole, but the pixels stop half way.
    "short.png": png(240, 180, zlib.compress(bytes(721 * 180), 0)[: 721 * 90]),
    "flipped.png": bytes(FLIPPED),
    "empty.png": b"",
    "text.jpg": b"not a picture",
    "huge.png": png(20000, 20000, zlib.compress(bytes(1000))),
    "header.png": b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\0\0\0\1"),
}


@pytest.mark.parametrize("name", DAMAGED)
def test_a_damaged_picture_is_found_before_the_build(tmp_path, book, name, capsys):
    kind = Path(name).suffix
    (tmp_path / name).write_bytes(DAMAGED[name])
    (tmp_path / "one.md").write_text(f"# One\n\nWords about the tide.\n\n![A tide]({name})\n")
    error = refusal(
        "ingest", tmp_path / "one.md", "--title", "T", "--out", tmp_path / "out", capsys=capsys
    )
    assert error["code"] == "asset" and error["file"] == name and not (tmp_path / "out").exists()

    (book / "art").mkdir()
    (book / "art" / ("pic" + kind)).write_bytes(DAMAGED[name])
    chapter = book / "manuscript/01_tide.md"
    chapter.write_text(
        chapter.read_text() + '\n:::art {slot="pic" layout="auto" alt="A tide"}\n:::\n'
    )
    for command in (("art-check", book), ("edition", book, "--out", tmp_path / "pdf")):
        error = refusal(*command, capsys=capsys)
        assert error["code"] == "asset" and error["file"] == "pic" + kind, command
        assert "too many pixels" in error["message"] if name == "huge.png" else True


def test_a_good_picture_passes_the_same_checks(tmp_path, capsys):
    for data in (PNG, JPEG, encoded("JPEG", progressive=True)):
        whole(io.BytesIO(data))
    (tmp_path / "a.png").write_bytes(PNG)
    (tmp_path / "one.md").write_text("# One\n\nWords about the tide.\n\n![A tide](a.png)\n")
    out = tmp_path / "out"
    assert main(["ingest", str(tmp_path / "one.md"), "--title", "T", "--out", str(out)]) == 0
    assert main(["art-check", str(out)]) == 0


def test_a_full_disk_is_not_blamed_on_the_picture(tmp_path):
    from kernfinch.pictures import open_picture

    (tmp_path / "a.png").write_bytes(PNG)
    with pytest.raises(OSError, match="No space"), open_picture(tmp_path / "a.png"):
        raise OSError(28, "No space left on device")


# Word files -------------------------------------------------------------------------------


def packed(parts):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return data.getvalue()


def word_files(good):
    with zipfile.ZipFile(io.BytesIO(good)) as z:
        parts = {i.filename: z.read(i) for i in z.infolist()}
        body = z.getinfo("word/document.xml")
    flipped = bytearray(good)
    at = body.header_offset + 30 + len(body.filename) + body.compress_size // 2
    flipped[at] ^= 0xFF
    locked = bytearray(good)
    for sig, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = -1
        while (at := locked.find(sig, at + 1)) >= 0:
            locked[at + offset] |= 1
    styles = parts["word/styles.xml"]
    return {
        "empty": b"",
        "cut": good[: len(good) // 2],
        "flipped": bytes(flipped),
        "locked": bytes(locked),
        "styles": packed({**parts, "word/styles.xml": styles[: len(styles) // 2]}),
        "old": bytes.fromhex("d0cf11e0a1b11ae1") + bytes(5000),  # .doc, or a password
        "blank": packed(
            {"word/document.xml": f"<w:document {wordfile.NS}><w:body><w:p/></w:body></w:document>"}
        ),
    }


@pytest.mark.parametrize("name", ["empty", "cut", "flipped", "locked", "styles", "old", "blank"])
def test_a_damaged_word_file_is_named_and_changes_nothing(tmp_path, book, name, capsys):
    file = book / "story.docx"
    file.write_bytes(word_files(wordfile.sample(tmp_path / "good.docx").read_bytes())[name])
    before = {p: p.read_bytes() for p in book.rglob("*") if p.is_file()}
    for command in (
        ("import-docx", file),
        ("import-docx", file, "--edition-root", book, "--name", "03_new"),
        ("ingest", file, "--title", "T", "--out", tmp_path / "out"),
    ):
        error = refusal(*command, capsys=capsys)
        assert error["code"] == "docx" and error["file"] == "story.docx", command
    message = {"old": "password", "blank": "nothing to import"}.get(name, "damaged")
    assert message in error["message"]
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not (tmp_path / "out").exists()


def test_a_word_import_leaves_out_damaged_pictures_by_name(book):
    ns = (
        wordfile.NS + ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    )
    pictures = {
        "good.png": PNG,
        "cut.jpg": DAMAGED["cut.jpg"],
        "noend.png": PNG[:-12],
        "wide.png": png(6000, 6000, zlib.compress(bytes(1000))),
    }
    body, links = "", ""
    for n, name in enumerate(pictures):
        body += f"<w:p><w:r><w:t>Words {n} about the tide.</w:t></w:r></w:p>"
        body += f'<w:p><w:r><w:drawing><a:blip r:embed="r{n}"/></w:drawing></w:r></w:p>'
        links += f'<Relationship Id="r{n}" Target="media/{name}"/>'
    parts = {
        "word/document.xml": f"<w:document {ns}><w:body>{body}</w:body></w:document>",
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{docx.PR[1:-1]}">{links}'
        "</Relationships>",
        **{f"word/media/{name}": data for name, data in pictures.items()},
    }
    (book / "story.docx").write_bytes(packed(parts))
    result = import_docx(book, "story.docx", "03_new")["imported"]
    left = {row["what"] for row in result["left_out"]}
    assert "damaged picture left out: cut.jpg" in left
    assert "picture of 36 megapixels or more left out: wide.png" in left
    # A PNG with all its pixels is kept, and saved again with the end it lacked.
    assert len(result["pictures"]) == 2
    for name in result["pictures"]:
        whole(book / name)


# Project files ----------------------------------------------------------------------------

WRONG = [
    ("manuscript/book.json", "[]", []),
    ("manuscript/book.json", "{}", ["title"]),
    ("manuscript/book.json", '{"title": 7, "chapters": {}}', ["title"]),
    ("manuscript/book.json", '{"title": "T", "chapters": {"01_tide": 7}}', ["chapters", "01_tide"]),
    (
        "manuscript/book.json",
        '{"title": "T", "chapters": {}, "parts": [{"title": "One"}]}',
        ["parts", 0, "starts"],
    ),
    ("manuscript/book.json", '{"title": "T", "chapters": {}, "author": 7}', ["author"]),
    ("pins.json", "7", []),
    ("pins.json", '{"markers": {"map": [[1, 2, "Quay"]]}}', ["markers", "map", 0]),
    ("system.json", "null", []),
    ("system.json", '{"body": "big"}', ["body"]),
    ("system.json", '{"style": 7}', []),
]


@pytest.mark.parametrize("file, text, place", WRONG)
def test_a_project_file_of_the_wrong_shape_says_where(book, monkeypatch, file, text, place):
    kept = (book / file).read_bytes() if (book / file).exists() else None
    monkeypatch.setattr(server, "edition_root", book)
    sha = {"sha256": server.layout_edition_files(file)["sha256"]} if kept else {}
    result = server.layout_edition_write([dict(path=file, text=text, **sha)])
    error = result.structuredContent["error"]
    assert error["code"] == "schema" and error["file"] == file
    assert (book / file).exists() == (kept is not None)
    assert kept is None or (book / file).read_bytes() == kept

    (book / file).write_text(text)
    with pytest.raises(LayoutError) as caught:
        Source(book)
    detail = caught.value.detail
    assert detail["code"] == "schema" and detail["file"] == file
    if place:
        assert list(detail["issues"][0]["loc"])[: len(place)] == place


def test_null_counts_as_left_out(book):
    path = book / "manuscript/book.json"
    meta = json.loads(path.read_bytes()) | {"subtitle": None, "locators": None, "logo": None}
    meta["chapters"]["01_tide"]["running"] = None
    path.write_text(json.dumps(meta | {"my_own_note": [1, 2]}))
    source = Source(book)
    assert not {"subtitle", "locators", "logo"} & source.meta.keys()
    assert "running" not in source.meta["chapters"]["01_tide"]
    assert source.meta["my_own_note"] == [1, 2]


@pytest.mark.parametrize("file", ["system.json", "manuscript/book.json"])
@pytest.mark.parametrize("broken", ['{"half', "[]"])
def test_an_agent_can_repair_a_broken_project_file(book, monkeypatch, file, broken):
    good = (book / file).read_text()
    (book / file).write_text(broken)
    monkeypatch.setattr(server, "edition_root", book)
    seen = server.layout_edition_files(file)
    result = server.layout_edition_write([dict(path=file, sha256=seen["sha256"], text=good)])
    assert isinstance(result, dict) and result["ok"], result
    # It still cannot choose the fonts, though the owner's choice can no longer be read.
    (book / "system.json").write_text(broken)
    seen = server.layout_edition_files("system.json")
    text = json.dumps({"version": "1.1", "name": "T", "fonts": {"r": "other.ttf"}})
    result = server.layout_edition_write(
        [dict(path="system.json", sha256=seen["sha256"], text=text)]
    )
    assert result.structuredContent["error"]["code"] == "fonts"


def test_unreadable_text_names_its_file(book, tmp_path, capsys):
    (tmp_path / "doc.json").write_text('{\n  "title": "T",\n  oops\n}')
    error = refusal("inspect", tmp_path / "doc.json", capsys=capsys)
    assert error["code"] == "json" and error["file"] == "doc.json" and error["line"] == 3
    with pytest.raises(LayoutError, match="too deeply"):
        strict_load(b"[" * 100_000)
    (book / "manuscript/01_tide.md").write_bytes("# Café {#cafe}\n".encode("latin-1"))
    error = refusal("edition", book, capsys=capsys)
    assert error["code"] == "encoding" and error["file"] == "manuscript/01_tide.md"


def test_other_json_inputs_of_the_wrong_shape(tmp_path, capsys):
    (tmp_path / "bad.json").write_text("7")
    (tmp_path / "one.md").write_text("# One\n\nWords.\n")
    assert refusal("check-style", tmp_path / "bad.json", capsys=capsys)["code"] == "style"
    command = ("ingest", tmp_path / "one.md", "--title", "T", "--external", tmp_path / "bad.json")
    assert refusal(*command, "--out", tmp_path / "o", capsys=capsys)["code"] == "reference"


# Folders ----------------------------------------------------------------------------------


@pytest.mark.parametrize("tool, name", [("build", "x"), ("build", None), ("reading", "x")])
def test_agent_tools_do_not_follow_a_link_out_of_the_book(tmp_path, book, monkeypatch, tool, name):
    outside = tmp_path / "outside"
    outside.mkdir()
    (book / "builds").symlink_to(outside)
    monkeypatch.setattr(server, "edition_root", book)
    write = getattr(server, "layout_edition_" + tool)
    options = {"name": name} if name else {}
    assert write(**options).structuredContent["error"]["code"] == "path"
    assert not list(outside.iterdir())
    # An ordinary builds folder is fine, also when the book itself is reached by a link.
    (book / "builds").unlink()
    (tmp_path / "link").symlink_to(book)
    monkeypatch.setattr(server, "edition_root", tmp_path / "link")
    result = write(**options)
    assert isinstance(result, dict), result.structuredContent
    assert len(list((book / "builds").iterdir())) == 1
