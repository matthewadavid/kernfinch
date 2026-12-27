"""Contents entries and page references as links."""

import io
import json
import shutil
import zipfile
from pathlib import Path

from pypdf import PdfReader

from kernfinch.edition.idml import export_book
from kernfinch.edition.printpdf import compose_edition, page_links, produce
from kernfinch.edition.type import TARGET, Linked, linked, plain, tokens

ROOT = Path(__file__).resolve().parents[1]


def targets(path):
    """(page, page it leads to, label, area) for every link in a PDF."""
    reader = PdfReader(path)
    pages = {page.indirect_reference.idnum: n for n, page in enumerate(reader.pages, 1)}
    return [
        (n, pages[a["/Dest"][0].idnum], a["/Contents"], [float(v) for v in a["/Rect"]])
        for n, page in enumerate(reader.pages, 1)
        for a in (ref.get_object() for ref in page.get("/Annots") or [])
    ]


def test_contents_and_references_lead_to_their_pages(tmp_path):
    produce(ROOT / "examples/edition", tmp_path / "out")
    links = targets(tmp_path / "out/interior.pdf")
    # Two contents entries, then a reference each way between the chapters.
    assert [(n, to) for n, to, *_ in links] == [(1, 3), (1, 4), (3, 4), (4, 3)]
    assert [label for _, _, label, _ in links] == [
        "The last of the tide (Page 3)",
        "Reading the quay (Page 4)",
        "Reading the quay (Page 4)",
        "The last of the tide (Page 3)",
    ]
    report = json.loads((tmp_path / "out/report.json").read_text())
    assert report["verification"]["links"] == 4


def test_a_link_covers_its_number():
    e, _ = compose_edition(ROOT / "examples/edition")
    page = e.pages[2]
    ((key, x, y, w, h),) = page_links(e, page)
    assert key == "marks"
    for op in page.box.ops:
        if op[0] == "line" and y < op[2] < y + h:
            for offset, face, word in op[6]:
                if isinstance(word, Linked):
                    left = op[1] + offset
                    assert x < left and left + page.types.width(((face, "4"),), op[3]) < x + w
                    assert word == "4."
                    return
    raise AssertionError("no linked word under the link")


def test_a_contents_entry_is_a_link_for_its_whole_width():
    e, _ = compose_edition(ROOT / "examples/edition")
    for _, x, _, w, _ in page_links(e, e.pages[0]):
        assert abs(x + w - (e.pages[0].x + e.w)) < 1 or w > 300


def test_target_marks_are_never_text():
    mark = chr(TARGET + 7)
    (((_, word),),) = tokens(f"(22{mark}),", "r")
    assert word == "(22)," and word.links == ((1, 3, 7),)
    assert plain(f"page 22{mark}") == "page 22"
    assert linked("22") == "22" and not isinstance(linked("22"), Linked)


def test_marks_stay_out_of_the_indesign_export(tmp_path):
    data, _ = export_book(shutil.copytree(ROOT / "examples/edition", tmp_path / "book"))
    z = zipfile.ZipFile(io.BytesIO(data))
    for name in z.namelist():
        if name.endswith(".xml"):
            assert not any(ord(c) >= TARGET for c in z.read(name).decode())
