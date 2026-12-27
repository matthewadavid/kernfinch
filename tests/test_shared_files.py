"""An author and an agent can save the same chapter, and pictures keep their clear areas."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw

import kernfinch.locking as locking_module
from kernfinch.edition import manuscript as ms
from kernfinch.edition import printpdf
from kernfinch.model import LayoutError

DEMO = Path(__file__).resolve().parents[1] / "examples/edition"
CHAPTER, OTHER = "manuscript/01_tide.md", "manuscript/02_marks.md"


@pytest.fixture
def book(tmp_path):
    return shutil.copytree(DEMO, tmp_path / "book")


def add(book, path, line):
    now = ms.read(book, path)
    return dict(path=path, sha256=now["sha256"], text=now["text"] + f"\n\n{line}\n")


def test_a_save_during_a_write_keeps_the_authors_file(book, monkeypatch):
    first, second = ms.read(book, CHAPTER)["text"], ms.read(book, OTHER)["text"]
    produce = printpdf.produce

    def compose_while_the_author_saves(root, *args, **kwargs):
        result = produce(root, *args, **kwargs)
        (book / CHAPTER).write_text(first + "\n\nThe author's line.\n")
        return result

    edits = [add(book, CHAPTER, "The agent's line."), add(book, OTHER, "Another agent line.")]
    with monkeypatch.context() as patch:
        patch.setattr(printpdf, "produce", compose_while_the_author_saves)
        with pytest.raises(LayoutError) as fail:
            ms.write(book, edits)
    detail = fail.value.detail
    assert detail["code"] == "stale_file" and detail["kept"] == [CHAPTER]
    # The author's file stays, the rest of the edit is undone, and the old text is saved.
    now = ms.read(book, CHAPTER)
    assert now["text"] == first + "\n\nThe author's line.\n"
    assert ms.read(book, OTHER)["text"] == second
    assert (book / detail["before"] / CHAPTER.replace("/", "__")).read_text() == first
    # The book is not locked: the edit can be repeated on the new text.
    assert ms.history(book)["revision"]
    assert ms.write(book, [add(book, CHAPTER, "The agent's line.")])["ok"]
    text = ms.read(book, CHAPTER)["text"]
    assert "The author's line." in text and "The agent's line." in text


def test_a_save_after_a_stopped_write_does_not_lock_the_book(book):
    second = ms.read(book, OTHER)["text"]
    child = """
import os,sys
from pathlib import Path
from kernfinch.edition import manuscript, printpdf
printpdf.produce=lambda root:os._exit(93)
book=Path(sys.argv[1])
def edit(path):
    now=manuscript.read(book,path)
    return dict(path=path,sha256=now["sha256"],text=now["text"]+"\\n\\nAgent.\\n")
manuscript.write(book,[edit(p) for p in sys.argv[2:]])
"""
    run = subprocess.run([sys.executable, "-c", child, str(book), CHAPTER, OTHER])
    assert run.returncode == 93 and "Agent." in (book / CHAPTER).read_text()
    (book / CHAPTER).write_text((book / CHAPTER).read_text() + "\n\nAuthor.\n")
    # Whoever looks next is told once, as the author's file still holds the agent's text.
    with pytest.raises(LayoutError) as told:
        ms.read(book, OTHER)
    assert told.value.detail["code"] == "recovered" and told.value.detail["kept"] == [CHAPTER]
    [before] = (book / told.value.detail["before"]).iterdir()
    assert "Agent." not in before.read_text() and "Author." not in before.read_text()
    text = ms.read(book, CHAPTER)["text"]
    assert "Agent." in text and "Author." in text
    assert ms.read(book, OTHER)["text"] == second
    assert ms.write(book, [add(book, OTHER, "Again.")])["ok"]


def test_a_damaged_backup_is_not_restored(book, monkeypatch):
    def damage(root, *args, **kwargs):
        pending = book / ".kernfinch/edition/.pending"
        (pending / "old-0").write_text("damaged")
        raise OSError("stop")

    monkeypatch.setattr(printpdf, "produce", damage)
    with pytest.raises(LayoutError) as fail:
        ms.write(book, [add(book, CHAPTER, "New.")])
    assert fail.value.detail["code"] == "journal"
    assert "New." in (book / CHAPTER).read_text()


def cleared(kind):
    """A red disc whose clear corners are stored in one of the ways a PNG has."""
    im = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((60, 10, 240, 190), fill="#cc0000")
    if kind == "channel":
        return im, {}
    solid = Image.new("RGB", im.size, "black")
    solid.paste(im, mask=im.getchannel("A"))
    if kind == "colour":
        return solid, dict(transparency=(0, 0, 0))
    palette = solid.quantize(4, dither=Image.Dither.NONE)
    return palette, dict(transparency=palette.getpixel((0, 0)))


@pytest.mark.parametrize("kind", ["channel", "colour", "palette"])
def test_clear_areas_print_as_paper(tmp_path, kind):
    root = tmp_path / "book"
    for folder in ("manuscript", "art"):
        (root / folder).mkdir(parents=True)
    im, options = cleared(kind)
    im.save(root / "art/disc.png", **options)
    (root / "manuscript/c.md").write_text(
        '# A {#a}\n\nText.\n\n:::art {slot="disc" layout="inset"}\n:::\n'
    )
    meta = dict(title="T", author="A", chapters={"c": {}}, parts=[])
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    (root / "system.json").write_text(json.dumps(dict(version="1.1")))
    printpdf.produce(root, tmp_path / "out")
    e, report = printpdf.compose_edition(root)
    [art] = report["art"]
    x, y, w, h = art["frame"]
    with pdfium.PdfDocument(tmp_path / "out/interior.pdf") as pdf:
        page = pdf[art["page"] - 1]
        scale = 2
        image = page.render(scale=scale).to_pil().convert("RGB")
        bleed = (page.get_width() - e.W) / 2
    corner, middle = [
        image.getpixel((round((bleed + x + w * u) * scale), round((bleed + y + h * v) * scale)))
        for u, v in ((0.03, 0.05), (0.5, 0.5))
    ]
    assert min(corner) > 240 and middle[0] > 180 and max(middle[1:]) < 40


def test_on_white_leaves_opaque_pictures_alone():
    from kernfinch.edition.color import on_white

    im = Image.new("RGB", (4, 4), "#336699")
    assert on_white(im).getpixel((0, 0)) == (0x33, 0x66, 0x99)
    assert on_white(im.quantize(2)).getpixel((0, 0)) == (0x33, 0x66, 0x99)


@pytest.mark.parametrize("name", ["é-chapter", "第一章", "_draft", "-dash", "long" * 30])
def test_every_chapter_a_book_can_name_can_be_edited(book, name):
    listing = json.loads((book / "manuscript/book.json").read_text(encoding="utf-8"))
    listing["chapters"][name] = {"running": "More"}
    path = f"manuscript/{name}.md"
    (book / path).write_text("# One more {#more}\n\nIts text.\n", encoding="utf-8")
    (book / "manuscript/book.json").write_text(json.dumps(listing), encoding="utf-8")
    assert path in [f["path"] for f in ms.files(book)]
    before = ms.history(book)["revision"]
    assert ms.write(book, [add(book, path, "Another line.")])["ok"]
    assert ms.history(book)["revision"] != before
    assert ms.restore(book, before)["ok"]
    assert ms.read(book, path)["text"] == "# One more {#more}\n\nIts text.\n"


def test_a_stray_file_in_another_encoding_is_named(book):
    (book / "manuscript/old-notes.md").write_bytes("Café".encode("latin-1"))
    for attempt in (
        lambda: ms.write(book, [add(book, CHAPTER, "New.")]),
        lambda: ms.history(book),
        lambda: ms.read(book, "manuscript/old-notes.md"),
    ):
        with pytest.raises(LayoutError) as fail:
            attempt()
        assert fail.value.detail["code"] == "encoding"
        assert fail.value.detail["path"] == "manuscript/old-notes.md"


def test_a_windows_lock_waits_as_long_as_it_must(tmp_path, monkeypatch):
    """The Windows branch, with a stand-in that reports the file as busy a few times."""
    calls = []

    def locking(handle, mode, size):
        calls.append(mode)
        if mode == "try" and calls.count("try") < 30:
            raise PermissionError(13, "Permission denied")

    stand_in = SimpleNamespace(locking=locking, LK_NBLCK="try", LK_LOCK="wait", LK_UNLCK="free")
    monkeypatch.setitem(sys.modules, "msvcrt", stand_in)
    monkeypatch.setattr(locking_module, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(locking_module.time, "sleep", lambda seconds: None)
    with locking_module.locked(tmp_path / "write.lock"):
        assert calls == ["try"] * 30
    assert calls[-1] == "free"


@pytest.mark.skipif(sys.platform == "win32", reason="Folder permissions work differently")
def test_history_in_a_folder_nobody_can_write_to(book):
    book.chmod(0o555)
    try:
        if os.access(book, os.W_OK):
            pytest.skip("This user can write anywhere")
        state = ms.history(book)
    finally:
        book.chmod(0o755)
    assert state["revision"] and state["recorded"] is False
    assert not (book / ".kernfinch").exists()
    assert ms.history(book)["revision"] == state["revision"]
