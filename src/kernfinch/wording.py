"""The words a book is set with and recognised by, in each supported language.

Kernfinch writes a few words of its own, such as "Contents" and "Notes", and the Word
import looks for a few more: stat block labels, "Chapter One", "About the Author". A
language without an entry here uses the English words.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Wording:
    contents: str
    notes: str
    continued: str
    page: str
    save: str
    abilities: tuple  # Six labels, in the fifth edition order, Strength to Charisma.
    armor: frozenset
    health: frozenset
    labels: frozenset  # Other stat block labels.
    sections: frozenset  # Headings inside a stat block.
    copyright: str = "Copyright"
    dedication: str = "Dedication"
    epigraph: str = "Epigraph"

    @property
    def keys(self):
        return self.armor | self.health | self.labels


def names(text):
    return frozenset(part.strip() for part in text.split(","))


EN = Wording(
    contents="Contents",
    notes="Notes",
    continued="Continued",
    page="Page",
    save="save",
    abilities=("STR", "DEX", "CON", "INT", "WIS", "CHA"),
    armor=names("Armor Class, Armour Class, AC"),
    health=names("Hit Points, HP"),
    labels=names(
        "Initiative, Speed, Saving Throws, Skills, Damage Vulnerabilities, Damage Resistances, "
        "Damage Immunities, Condition Immunities, Vulnerabilities, Resistances, Immunities, "
        "Gear, Senses, Languages, Challenge, CR, Proficiency Bonus, PB"
    ),
    sections=names(
        "Traits, Actions, Bonus Actions, Reactions, Legendary Actions, Lair Actions, Mythic Actions"
    ),
)

WORDING = {
    "en": EN,
    "fr": Wording(
        contents="Sommaire",
        notes="Notes",
        continued="Suite",
        page="Page",
        save="JS",
        abilities=("FOR", "DEX", "CON", "INT", "SAG", "CHA"),
        armor=names("Classe d’armure, Classe d'armure, CA"),
        health=names("Points de vie, PV, pv"),
        labels=names(
            "Initiative, Vitesse, Jets de sauvegarde, Compétences, Vulnérabilités, Résistances, "
            "Immunités, Vulnérabilités aux dégâts, Résistances aux dégâts, Immunités aux dégâts, "
            "Immunités aux états, Équipement, Matériel, Sens, Langues, Dangerosité, "
            "Facteur de puissance, FP, ID, Bonus de maîtrise, BM"
        ),
        sections=names(
            "Traits, Capacités, Actions, Actions Bonus, Actions bonus, Réactions, "
            "Actions légendaires, Actions Légendaires, Actions d’antre, Actions de repaire, "
            "Actions mythiques"
        ),
        dedication="Dédicace",
        epigraph="Épigraphe",
    ),
    "de": Wording(
        contents="Inhalt",
        notes="Anmerkungen",
        continued="Fortsetzung",
        page="Seite",
        save="RW",
        abilities=("STÄ", "GES", "KON", "INT", "WEI", "CHA"),
        armor=names("Rüstungsklasse, RK"),
        health=names("Trefferpunkte, TP"),
        labels=names(
            "Initiative, Bewegungsrate, Rettungswürfe, Fertigkeiten, Schadensanfälligkeiten, "
            "Schadensresistenzen, Schadensimmunitäten, Zustandsimmunitäten, Anfälligkeiten, "
            "Resistenzen, Immunitäten, Ausrüstung, Sinne, Sprachen, Herausforderungsgrad, HG, "
            "Übungsbonus, ÜB"
        ),
        sections=names(
            "Merkmale, Eigenschaften, Aktionen, Bonusaktionen, Reaktionen, Legendäre Aktionen, "
            "Hortaktionen, Mythische Aktionen"
        ),
        dedication="Widmung",
        epigraph="Motto",
    ),
    "es": Wording(
        contents="Índice",
        notes="Notas",
        continued="Continuación",
        page="Página",
        save="salv.",
        abilities=("FUE", "DES", "CON", "INT", "SAB", "CAR"),
        armor=names("Clase de Armadura, Clase de armadura, CA"),
        health=names("Puntos de Golpe, Puntos de golpe, PG"),
        labels=names(
            "Iniciativa, Velocidad, Tiradas de salvación, Habilidades, Vulnerabilidades, "
            "Resistencias, Inmunidades, Vulnerabilidades al daño, Resistencias al daño, "
            "Inmunidades al daño, Inmunidades a estados, Inmunidades a condiciones, Equipo, "
            "Sentidos, Idiomas, Desafío, Valor de desafío, VD, Bonificador por competencia, "
            "Bonificador de competencia, BC"
        ),
        sections=names(
            "Atributos, Rasgos, Acciones, Acciones adicionales, Acciones Adicionales, Reacciones, "
            "Acciones legendarias, Acciones Legendarias, Acciones de guarida, Acciones míticas"
        ),
        dedication="Dedicatoria",
        epigraph="Epígrafe",
    ),
    "pt": Wording(
        contents="Sumário",
        notes="Notas",
        continued="Continuação",
        page="Página",
        save="salv.",
        abilities=("FOR", "DES", "CON", "INT", "SAB", "CAR"),
        armor=names("Classe de Armadura, Classe de armadura, CA"),
        health=names("Pontos de Vida, Pontos de vida, PV"),
        labels=names(
            "Iniciativa, Deslocamento, Salvaguardas, Testes de Resistência, Perícias, "
            "Vulnerabilidades, Resistências, Imunidades, Vulnerabilidades a Dano, "
            "Resistências a Dano, Imunidades a Dano, Imunidades a Condições, Equipamento, "
            "Sentidos, Idiomas, Desafio, Nível de Desafio, ND, Bônus de Proficiência, BP"
        ),
        sections=names(
            "Traços, Características, Ações, Ações Bônus, Ações bônus, Reações, "
            "Ações Lendárias, Ações lendárias, Ações de Covil, Ações Míticas"
        ),
        dedication="Dedicatória",
        epigraph="Epígrafe",
    ),
}


def wording(language):
    """The wording for a language code such as "fr_FR", or English when there is none."""
    return WORDING.get(re.split("[_-]", language)[0].lower(), EN)


# Chapter numbers -------------------------------------------------------------------------

ENGLISH_NUMBER = (
    r"(?:\d+|[ivxlc]+|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|one|two|three|four|five|six|"
    r"seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen)"
)
# Each language's word for a chapter, part or book, the numbers that may follow it, and the
# ordinals that may come before it ("Erstes Kapitel", "Première partie"). Numbers written
# as words are known up to twenty; digits and Roman numerals have no limit.
COUNTED = [
    (r"chapter|part|book", ENGLISH_NUMBER, None),
    (
        r"chapitre|partie|livre",
        r"premi(?:er|ère)|un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix-sept|dix-huit|"
        r"dix-neuf|dix|onze|douze|treize|quatorze|quinze|seize|vingt",
        r"premi(?:er|ère)|second|seconde|(?:deux|trois|quatr|cinqu|six|sept|huit|neuv|dix)ième",
    ),
    (
        r"kapitel|teil|buch",
        r"eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|dreizehn|vierzehn|"
        r"fünfzehn|sechzehn|siebzehn|achtzehn|neunzehn|zwanzig",
        r"(?:erst|zweit|dritt|viert|fünft|sechst|siebt|acht|neunt|zehnt|elft|zwölft)e[rs]?",
    ),
    (
        r"capítulo|parte|libro",
        r"uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|"
        r"dieciséis|diecisiete|dieciocho|diecinueve|veinte|primero|primera",
        r"(?:primer|segund|tercer|cuart|quint|sext|séptim|octav|noven|décim)[oa]?",
    ),
    (
        r"capítulo|parte|livro",
        r"um|dois|duas|três|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|"
        r"quatorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|primeiro|primeira",
        r"(?:primeir|segund|terceir|quart|quint|sext|sétim|oitav|non|décim)[oa]",
    ),
]


def counted():
    forms = []
    for kind, number, ordinal in COUNTED:
        forms.append(rf"(?:{kind})\s+(?:\d+|[ivxlc]+|{number})")
        if ordinal:
            forms.append(rf"(?:{ordinal})\s+(?:{kind})")
    return "|".join(forms)


NUMBERED = re.compile(rf"({counted()})\s*(?:[:.—–-]\s*(.+))?", re.I)


def chapter_number(text):
    """("Chapter One", "The Road") for "CHAPTER ONE: The Road", with None for a title that
    is not there, or None when the text is not a chapter number. English numbers take a
    capital on each word; in the other languages only the first word does."""
    match = NUMBERED.fullmatch(text.strip())
    if not match:
        return None
    words = match[1].split()
    english = words[0].lower() in ("chapter", "part", "book")
    words = [
        w.upper()
        if n and re.fullmatch("[ivxlc]+", w, re.I) and not english
        else w.title()
        if english or n == 0
        else w.lower()
        for n, w in enumerate(words)
    ]
    return " ".join(words), match[2]


# Front and back matter ------------------------------------------------------------------

BACK = re.compile(
    r"about the authors?|acknowledge?ments|afterword|author['’]s note|also by .{1,60}|"
    r"à propos de l['’]aut(?:eur|rice)|remerciements|postface|note de l['’]aut(?:eur|rice)|"
    r"du même auteur|de la même autrice|"
    r"über (?:den autor|die autorin)|danksagung|nachwort|anmerkung (?:des autors|der autorin)|"
    r"(?:sobre|acerca de) (?:el autor|la autora)|agradecimientos|epílogo del autor|"
    r"nota (?:del autor|de la autora|do autor|da autora)|"
    r"sobre (?:o autor|a autora)|agradecimentos|posfácio",
    re.I,
)
COPYRIGHT = re.compile(
    r"copyright|©|all rights reserved|\bisbn\b|tous droits réservés|alle rechte vorbehalten|"
    r"todos los derechos reservados|todos os direitos reservados",
    re.I,
)
CONTENTS = names(
    "contents, table of contents, sommaire, table des matières, inhalt, inhaltsverzeichnis, "
    "índice, contenido, tabla de contenidos, sumário, conteúdo"
)
