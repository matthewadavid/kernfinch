"""Pictures in a Word manuscript: saved into the book's art folder as art blocks."""

import io
import json
import shutil
import sys
from pathlib import Path

import pytest
from PIL import Image

from kernfinch import docx
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.printpdf import compose_edition
from kernfinch.model import LayoutError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from agent_eval import wordfile  # noqa: E402


def image(fmt, size=(120, 80), color=(40, 90, 140)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, fmt)
    return buffer.getvalue()


MEDIA = {
    "rId7": ("image1.png", image("PNG")),
    "rId8": ("image2.jpeg", image("JPEG")),
    "rId9": ("image3.gif", image("GIF")),
    "rId10": ("image4.emf", b"\x01\x00\x00\x00 not an image"),
}


def manuscript(path):
    p, pic = wordfile.paragraph, wordfile.picture
    return wordfile.write(
        path,
        p("The Harbour", style="Heading1"),
        p("The quay at low water.", extra=pic("rId7", alt='The "east" quay')),
        p("Figure 1. The east quay at dawn.", style="Caption"),
        p("Figure 2. A ", ("gull", {"italic": True}), " on the rail.", style="Caption"),
        p(extra=pic("rId8", vml=True)),
        p("The Shore", style="Heading1"),
        p(extra=pic("rId9")),
        p(extra=pic("rId10")),
        p("A caption with no picture beside it.", style="Caption"),
        p("The shore runs north."),
        media=MEDIA,
    )


def book(tmp_path):
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    (root / "incoming").mkdir()
    manuscript(root / "incoming/harbour.docx")
    return root


def test_word_pictures_are_read_with_their_captions(tmp_path):
    blocks, losses = docx.read(manuscript(tmp_path / "h.docx"), images=True)
    pictures = [b for b in blocks if b["role"] == "image"]
    assert [b["name"] for b in pictures] == [
        "word/media/image1.png",
        "word/media/image2.jpeg",
        "word/media/image3.gif",
        "word/media/image4.emf",
    ]
    assert pictures[0]["alt"] == 'The "east" quay' and pictures[0]["data"] == MEDIA["rId7"][1]
    # The picture comes after the text of its paragraph, next to its caption.
    roles = [b["role"] for b in blocks]
    assert roles[1:4] == ["body", "image", "caption"]
    assert "images and drawings left out" not in {e["what"] for e in losses}
    # Without images, pictures are still reported as left out.
    _, losses = docx.read(tmp_path / "h.docx")
    assert {"what": "images and drawings left out", "count": 4} in losses


def test_captions_join_the_picture_before_or_after_them():
    image = dict(role="image", slot="p")
    caption = lambda text: dict(role="caption", text=text, italic=[], bold=[])  # noqa: E731
    body = dict(role="body", text="x", italic=[], bold=[])
    out = docx.captioned([image, caption("after"), caption("before"), image, body, caption("lone")])
    assert out[0]["caption"]["text"] == "after" and out[1]["caption"]["text"] == "before"
    assert out[2]["role"] == "body" and out[3] == dict(caption("lone"), role="body")


def test_a_word_file_with_pictures_imports_into_the_art_folder(tmp_path):
    root = book(tmp_path)
    (root / "art").mkdir()
    # A slot name the book already uses is skipped.
    (root / "art/harbour-pic-02.png").write_bytes(image("PNG"))
    result = import_docx(root, "incoming/harbour.docx", "harbour", split=True)
    assert result["ok"]
    assert result["imported"]["pictures"] == [
        "art/harbour-pic-01.png",
        "art/harbour-pic-03.jpg",
        "art/harbour-pic-04.png",
    ]
    # The GIF is saved as PNG; the EMF cannot be used and is reported.
    with Image.open(root / "art/harbour-pic-04.png") as im:
        assert im.format == "PNG"
    assert {"what": "images and drawings left out", "count": 1} in result["imported"]["left_out"]
    first = (root / "manuscript/harbour-01.md").read_text()
    assert (
        ':::art {slot="harbour-pic-01" layout="auto" alt="The \'east\' quay"}\n'
        "Figure 1. The east quay at dawn.\n:::"
    ) in first
    assert (
        ':::art {slot="harbour-pic-03" layout="auto"}\nFigure 2. A *gull* on the rail.\n:::'
        in first
    )
    second = (root / "manuscript/harbour-02.md").read_text()
    assert ':::art {slot="harbour-pic-04" layout="auto"}\n:::' in second
    assert "A caption with no picture beside it." in second
    e, _ = compose_edition(root)
    placed = {op[3] for p in e.pages for op in p.box.ops if op[0] == "art"}
    assert {"harbour-pic-01", "harbour-pic-03", "harbour-pic-04"} <= placed


def test_a_failed_import_removes_the_pictures_it_saved(tmp_path):
    root = book(tmp_path)
    meta = json.loads((root / "manuscript/book.json").read_text())
    meta["chapters"]["harbour-02"] = {"running": "Taken"}
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    with pytest.raises(LayoutError):
        import_docx(root, "incoming/harbour.docx", "harbour", split=True)
    assert not list((root / "art").glob("harbour-*")) if (root / "art").exists() else True
    # A failure in the guarded write itself also takes the pictures back out.
    meta["chapters"].pop("harbour-02")
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    (root / "manuscript/01_tide.md").write_text("# Broken\n")
    with pytest.raises(LayoutError):
        import_docx(root, "incoming/harbour.docx", "harbour", split=True)
    assert not list((root / "art").glob("harbour-*"))
