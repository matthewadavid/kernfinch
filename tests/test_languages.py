"""Books in French, German, Spanish and Portuguese: hyphenation, wording and Word import."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from kernfinch import docx
from kernfinch.edition.manuscript import import_docx
from kernfinch.edition.printpdf import compose_edition, produce
from kernfinch.edition.proofing import checker, known
from kernfinch.hyphenation import hyphenator
from kernfinch.model import LayoutError
from kernfinch.wording import BACK, COPYRIGHT, WORDING, chapter_number, wording

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/agent_eval"))

import wordfile  # noqa: E402

P = wordfile.paragraph
LONG = "La porte du village reste fermée pendant toute la nuit et personne ne répond. " * 5


def book(tmp_path, language, *paragraphs, **meta):
    root = shutil.copytree(ROOT / "examples/edition", tmp_path / "book")
    for path in (root / "manuscript").glob("*.md"):
        path.unlink()
    design = json.loads((root / "system.json").read_text())
    design["hyphen_language"] = language
    (root / "system.json").write_text(json.dumps(design))
    data = {"title": "Le Village", "author": "A. Auteur", "parts": [], "chapters": {}, **meta}
    (root / "manuscript/book.json").write_text(json.dumps(data))
    (root / "incoming").mkdir()
    wordfile.write(root / "incoming/book.docx", *paragraphs)
    return root


def words(e):
    return [w for p in e.pages for op in p.box.ops if op[0] == "line" for *_, w in op[6]]


def test_a_regional_code_uses_the_general_dictionary():
    assert hyphenator("fr_FR").pieces("extraordinaire") == hyphenator("fr").pieces("extraordinaire")
    assert len(hyphenator("es_MX").pieces("extraordinario")) > 1
    with pytest.raises(LayoutError) as failed:
        hyphenator("xx_XX")
    assert failed.value.detail["language"] == "xx_XX"


FOES = {
    "fr": ("CA", "PV", "Vitesse", "Artificiel de taille P, non aligné", "Réactions"),
    "de": ("RK", "TP", "Bewegungsrate", "Kleines Konstrukt, gesinnungslos", "Aktionen"),
    "es": ("CA", "PG", "Velocidad", "Autómata Pequeño, sin alineamiento", "Acciones"),
    "pt": ("CA", "PV", "Deslocamento", "Constructo Pequeno, sem alinhamento", "Ações"),
}


def foe(language):
    armor, health, speed, kind, section = FOES[language]
    names = WORDING[language].abilities
    rows = "\n".join(f"| {n.title()} | 14 | +2 | +4 |" for n in names)
    return (
        f"## Paille\n\n{kind}\n\n**{armor}** 12 **Initiative** +2 (12)\n\n"
        f"**{health}** 10 (3d6) **{speed}** 9 m\n\n"
        f"| A | B | C | D |\n| --- | --- | --- | --- |\n{rows}\n\n"
        f"### {section}\n\n**Un.** Deux.\n\n## Après\n"
    ).replace("**Initiative**", "**Iniciativa**" if language in ("es", "pt") else "**Initiative**")


@pytest.mark.parametrize("language", FOES)
def test_a_translated_stat_block_is_found(language):
    markdown = docx.statblocks(foe(language))
    assert markdown.startswith(':::statblock {page="flow"}\nname: Paille\ntype: ')
    assert "abilities: 14 (+2) 14 (+2)" in markdown
    assert "saves: +4 +4 +4 +4 +4 +4" in markdown
    assert markdown.rstrip().endswith("**Un.** Deux.\n:::\n\n## Après")


def test_the_book_writes_its_own_words_in_its_language(tmp_path):
    root = book(tmp_path, "de_DE")
    (root / "manuscript/one.md").write_text(
        "# Das Dorf {#dorf}\n\nEin Satz mit Anmerkung.[^a]\n\n[^a]: Die Anmerkung.\n\n"
        + docx.statblocks(foe("de"))
    )
    (root / "manuscript/front.md").write_text('# Inhalt {#inhalt family="toc"}\n\n:::toc\n:::\n')
    meta = json.loads((root / "manuscript/book.json").read_text())
    meta["chapters"] = {"front": {"running": "x"}, "one": {"running": "Das Dorf"}}
    (root / "manuscript/book.json").write_text(json.dumps(meta))
    design = json.loads((root / "system.json").read_text())
    (root / "system.json").write_text(json.dumps({**design, "notes": "end"}))
    found = words(compose_edition(root)[0])
    for word in ("Inhalt", "ANMERKUNGEN", "STÄ", "GES", "RW"):
        assert word in found, word
    for word in ("Contents", "NOTES", "STR", "save"):
        assert word not in found, word


def test_the_pdf_names_its_language(tmp_path):
    from pypdf import PdfReader

    root = book(tmp_path, "pt_BR", P("A Vila", style="Heading1"), P("Uma casa."))
    import_docx(root, "incoming/book.docx", "ch", split=True)
    produce(root, tmp_path / "out")
    reader = PdfReader(tmp_path / "out/interior.pdf")
    assert reader.trailer["/Root"]["/Lang"] == "pt-BR"


@pytest.mark.parametrize(
    "text, number, title",
    [
        ("CHAPTER ONE: The Road", "Chapter One", "The Road"),
        ("Chapitre premier", "Chapitre premier", None),
        ("CHAPITRE IV – La route", "Chapitre IV", "La route"),
        ("Première partie", "Première partie", None),
        ("Kapitel 12. Der Weg", "Kapitel 12", "Der Weg"),
        ("Erstes Kapitel", "Erstes kapitel", None),
        ("Capítulo veinte: El camino", "Capítulo veinte", "El camino"),
        ("Capítulo três", "Capítulo três", None),
    ],
)
def test_chapter_numbers_are_read_in_each_language(text, number, title):
    found = chapter_number(text)
    assert (found[0].lower(), found[1]) == (number.lower(), title)


def test_text_that_only_starts_like_a_chapter_number_is_a_title():
    for text in ("Partie de chasse", "Teil des Ganzen", "Libro de sombras", "Chapter and Verse"):
        assert chapter_number(text) is None, text


def test_front_and_back_matter_is_read_in_each_language():
    for text in ("Remerciements", "Danksagung", "Über die Autorin", "Sobre el autor", "Posfácio"):
        assert BACK.fullmatch(text), text
    assert COPYRIGHT.search("Tous droits réservés")


def test_a_french_novel_is_set_as_fiction(tmp_path):
    root = book(
        tmp_path,
        "fr_FR",
        P("Chapitre premier", style="Heading1"),
        P("La route", style="Heading2"),
        P(LONG),
        P("Remerciements"),
        P("Merci à tous."),
    )
    result = import_docx(root, "incoming/book.docx", "ch", literary=True)
    assert [c["running"] for c in result["imported"]["chapters"]] == ["La route", "Remerciements"]
    head = (root / "manuscript/ch-01.md").read_text().splitlines()[0]
    assert 'kicker="Chapitre premier"' in head
    assert "# Sommaire {" in (root / "manuscript/front.md").read_text()


def test_labels_and_page_numbers_of_another_edition(tmp_path):
    headings = [P(f"Partie {c}    PDF 0{n}", style="Heading1") for n, c in enumerate("ABC", 2)]
    root = book(
        tmp_path,
        "fr_FR",
        P("Le Village", style="Heading1"),
        P("Une aventure"),
        P("Cinquième édition"),
        *[p for h in headings for p in (h, P("Voir page 16 pour la suite."))],
    )
    result = import_docx(root, "incoming/book.docx", "ch", split=True)["imported"]
    assert [c["running"] for c in result["chapters"]] == ["Partie A", "Partie B", "Partie C"]
    meta = json.loads((root / "manuscript/book.json").read_text())
    assert (meta["subtitle"], meta["descriptor"]) == ("Une aventure", "Cinquième édition")
    left = {entry["what"]: entry["count"] for entry in result["left_out"]}
    assert left["page labels of another edition left out of headings"] == 3
    assert next(n for what, n in left.items() if what.startswith("page numbers typed")) == 3


def test_a_blank_line_made_with_line_breaks_starts_a_paragraph():
    pieces = [("One.\n", False, False), ("\nTwo ", False, False), ("three", True, False)]
    first, second = docx.split_blank(pieces)
    assert docx.spans(first)[0] == "One."
    assert docx.spans(second) == ("Two three", [[4, 9]], [])
    assert docx.split_blank([("One.\nTwo", False, False)]) == [[("One.\nTwo", False, False)]]


def test_french_elisions_are_spelled_from_the_word_after_them():
    spell = checker("fr")
    assert known(spell, "d'échec", False) and known(spell, "jusqu'au", False)
    assert known(spell, "cœur", False)
    assert not known(spell, "d'xqzzt", False)


def test_an_unknown_language_falls_back_to_english():
    assert wording("sv_SE").contents == "Contents"
    assert all(len(w.abilities) == 6 for w in WORDING.values())
