"""A finished PDF to read on screen: the cover, then the book, trimmed, with its links."""

import json
from base64 import a85decode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import ArrayObject, NameObject

from ..compose import compose
from ..model import Document, digest, require, strict_load
from ..output import proof
from .printpdf import produce
from .tagged import tag_cover, verify_structure

# JPEG quality for a cover picture that the cover document holds without loss.
QUALITY = 88


def cover_pdf(path):
    """The cover as a one-page PDF, from a page document (.json) or a finished PDF. Returns
    (bytes, what its pictures show), which only a page document says."""
    path = Path(path)
    require(path.is_file(), "input", "No such cover file", path=str(path))
    kind = path.suffix.lower()
    require(
        kind in (".json", ".pdf"),
        "cover",
        "Give the cover as a page document (.json) or a PDF",
        path=str(path),
    )
    data, shows = path.read_bytes(), []
    if kind == ".json":
        doc = Document.model_validate(strict_load(data, path.name))
        shows = [i.alt for page in doc.pages for i in page.items if getattr(i, "alt", None)]
        data, _ = proof(compose(doc, path.resolve().parent))
    try:
        reader = PdfReader(BytesIO(data))
        pages = len(reader.pages)
    except PyPdfError as error:
        require(False, "cover", "Cannot read the cover PDF", path=str(path), detail=str(error))
    require(pages == 1, "cover", "The cover must be a single page", pages=pages)
    return data, shows


def shrink(page):
    """Store the page's lossless colour pictures as JPEG where that is smaller."""
    for picture in page.images:
        if picture.indirect_reference is None:
            # Inline image data lives in the content stream. Leave it intact.
            continue
        held = picture.indirect_reference.get_object()
        image = picture.image
        if "/DCTDecode" in str(held.get("/Filter")) or image is None:
            continue
        if image.mode not in ("RGB", "RGBA") or "/Mask" in held:
            continue
        mask = held.raw_get("/SMask") if "/SMask" in held else None
        if image.mode == "RGBA":
            # Every picture is written with a mask, and most masks hide nothing.
            if image.getchannel("A").getextrema() == (255, 255):
                mask = None
            image = image.convert("RGB")
        packed = BytesIO()
        image.save(packed, "JPEG", quality=QUALITY, subsampling=0)
        if len(packed.getvalue()) < len(held._data):
            picture.replace(image, quality=QUALITY, subsampling=0)
            if mask is not None:
                picture.indirect_reference.get_object()[NameObject("/SMask")] = mask


def unwrap(page):
    """Store the page's pictures as bytes, not as text that takes a quarter more room."""
    for ref in (page["/Resources"].get("/XObject") or {}).values():
        held = ref.get_object()
        rest = held.get("/Filter")
        if isinstance(rest, list) and len(rest) == 2 and rest[0] == "/ASCII85Decode":
            held._data = a85decode(held._data.strip().removeprefix(b"<~").removesuffix(b"~>"))
            held[NameObject("/Filter")] = rest[1]
            held.pop("/DecodeParms", None)


def web_links_only(page):
    """Keep the cover's links to web and mail addresses. A link to a page of its own file has
    nowhere to go in the book."""
    notes = page.get("/Annots")
    if notes is None:
        return
    kept = ArrayObject()
    for ref in notes.get_object():
        note = ref.get_object()
        action = note.get("/A")
        if note.get("/Subtype") != "/Link" or (action and action.get_object().get("/S") == "/URI"):
            kept.append(ref)
    page[NameObject("/Annots")] = kept


def size(page):
    return float(page.trimbox.width), float(page.trimbox.height)


def uris(page):
    for note in (a.get_object() for a in page.get("/Annots") or []):
        if note.get("/Subtype") == "/Link":
            yield note["/A"]["/URI"]


def marks(reader):
    """Where every bookmark and link leads: [(title or page, label, page it leads to)]."""
    numbers = {page.indirect_reference.idnum: n for n, page in enumerate(reader.pages)}

    def walk(items):
        for item in items:
            if isinstance(item, list):
                yield from walk(item)
            else:
                yield item.title, reader.get_destination_page_number(item)

    links = []
    for n, page in enumerate(reader.pages):
        for note in (a.get_object() for a in page.get("/Annots") or []):
            if note.get("/Subtype") == "/Link" and "/Dest" in note:
                links.append((n, numbers.get(note["/Dest"][0].idnum)))
            elif (
                note.get("/Subtype") == "/Link" and "/A" in note and note["/A"].get("/S") == "/URI"
            ):
                links.append((n, str(note["/A"]["/URI"])))
    return list(walk(reader.outline)), links


def join(interior, cover=None, turned=(), shows=()):
    """One PDF from the bytes of an interior and a cover, cut to the page. The pages whose
    numbers are in turned hold a sideways picture, and show it upright. shows says what is on
    the cover, for a reader who cannot see it. Returns (bytes, checks)."""
    book = PdfReader(BytesIO(interior))
    writer = PdfWriter(clone_from=BytesIO(interior))
    front, front_links = int(cover is not None), []
    if cover is not None:
        page = PdfReader(BytesIO(cover)).pages[0]
        have, want = size(page), size(book.pages[0])
        require(
            all(abs(a - b) <= 1 for a, b in zip(have, want)),
            "cover_size",
            "The cover must be the size of the book's pages",
            cover_mm=[round(v * 25.4 / 72, 1) for v in have],
            page_mm=[round(v * 25.4 / 72, 1) for v in want],
        )
        page = writer.insert_page(page, 0)
        shrink(page)
        web_links_only(page)
        front_links = [(0, str(uri)) for uri in uris(page)]
        if "/StructTreeRoot" in writer.root_object:
            # The title and author, then what the pictures show.
            facts = book.metadata or {}
            words = [str(facts.get(k) or "").strip() for k in ("/Title", "/Author")]
            tag_cover(writer, page, ". ".join(w.rstrip(".") for w in (*words, *shows) if w))
        # The cover is "i", so the number a viewer shows is the one printed on the page.
        writer.set_page_label(0, 0, style="/r")
    writer.set_page_label(front, len(book.pages) - 1 + front, style="/D")
    for page in writer.pages:
        page.cropbox = page.trimbox
        unwrap(page)
    for number in turned:
        writer.pages[number - 1 + front].rotate(90)
    writer.compress_identical_objects()
    out = BytesIO()
    writer.write(out)
    data = out.getvalue()

    made = PdfReader(BytesIO(data))
    require(len(made.pages) == len(book.pages) + front, "verification", "Page count changed")
    for n, page in enumerate(book.pages):
        require(
            made.pages[n + front].extract_text() == page.extract_text(),
            "verification",
            "The text of a page changed",
            page=n + 1,
        )
    (outline, links), (bookmarks, places) = marks(book), marks(made)
    require(
        bookmarks == [(title, n + front) for title, n in outline]
        and places
        == front_links + [(a + front, b if isinstance(b, str) else b + front) for a, b in links],
        "verification",
        "A bookmark or link no longer leads to its page",
    )
    if cover is not None and "/StructTreeRoot" in made.root_object:
        verify_structure(made)
    return data, dict(pages=len(made.pages), bookmarks=len(bookmarks), links=len(places))


def reading_pdf(root, out, cover=None, design=None):
    """Build the book and write it, with its cover in front, as a new PDF for readers."""
    out = Path(out)
    require(out.suffix.lower() == ".pdf", "output", "Name a .pdf file", path=str(out))
    require(not out.exists() and not out.is_symlink(), "exists", "Choose a new output file")
    front, shows = cover_pdf(cover) if cover is not None else (None, [])
    with TemporaryDirectory() as temp:
        built = produce(Path(root), Path(temp) / "book", design=design)
        interior = (Path(temp) / "book/interior.pdf").read_bytes()
        pages = json.loads((Path(temp) / "book/report.json").read_text(encoding="utf-8"))["pages"]
    turned = [page["number"] for page in pages if page["kind"] == "turned"]
    data, checks = join(interior, front, turned, shows)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as f:
        f.write(data)
    return dict(
        output=str(out.resolve()),
        cover=front is not None,
        **checks,
        turned_pages=turned,
        bytes=len(data),
        pdf_sha256=digest(data),
        sparse_pages=built["sparse_pages"],
        below_300_ppi=built["below_300_ppi"],
    )
