import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nombres import cardinal, en_lettres, ordinal


@pytest.mark.parametrize("n, attendu", [
    (0, "zéro"), (16, "seize"), (21, "vingt et un"), (70, "soixante-dix"), (71, "soixante et onze"),
    (80, "quatre-vingts"), (81, "quatre-vingt-un"), (91, "quatre-vingt-onze"), (99, "quatre-vingt-dix-neuf"),
    (100, "cent"), (200, "deux cents"), (201, "deux cent un"), (1000, "mille"), (1984, "mille neuf cent quatre-vingt-quatre"),
    (80_000, "quatre-vingt mille"), (200_000, "deux cent mille"), (2_000_000, "deux millions"),
    (200_000_000, "deux cents millions"), (1_000_000_001, "un milliard un"),
])
def test_cardinal(n, attendu):
    assert cardinal(n) == attendu


@pytest.mark.parametrize("n, attendu", [
    (1, "premier"), (2, "deuxième"), (5, "cinquième"), (9, "neuvième"), (21, "vingt et unième"),
    (30, "trentième"), (80, "quatre-vingtième"), (200, "deux centième"), (1000, "millième"),
])
def test_ordinal(n, attendu):
    assert ordinal(n) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("1 250 euros", "mille deux cent cinquante euros"),
    ("1\u202f250 €", "mille deux cent cinquante euros"),
    ("1 € ou 12,50 €", "un euro ou douze euros cinquante"),
    ("1 250,50 euros par mois", "mille deux cent cinquante euros cinquante par mois"),
    ("2 000 000 €", "deux millions d'euros"),
    ("une hausse de 8 %.", "une hausse de huit pour cent."),
    ("à 9 h 30, puis 21h", "à neuf heures trente, puis vingt et une heures"),
    ("à 14:05", "à quatorze heures cinq"),
    ("de 8h30 à 12h et de 13h30 à 16h30", "de huit heures trente à midi et de treize heures trente à seize heures trente"),
    ("de 12h à 14h, avant 12 h 00.", "de midi à quatorze heures, avant midi."),
    ("entre 9h et 12h, jusqu'à 24h", "entre neuf heures et midi, jusqu'à minuit"),
    ("à 12h30 ou 12:00", "à douze heures trente ou douze heures"),
    ("un délai de 12h, 12h de travail", "un délai de douze heures, douze heures de travail"),
    ("après 12h d'attente, ouvert 12h/24", "après douze heures d'attente, ouvert douze heures/vingt-quatre"),
    ("1 h de marche", "une heure de marche"),
    ("le 14/03/2027", "le quatorze mars deux mille vingt-sept"),
    ("le 1er mai, la 1re fois, au 20e siècle", "le premier mai, la première fois, au vingtième siècle"),
    ("les 2es", "les deuxièmes"),
    ("3,14 et 0,05", "trois virgule quatorze et zéro virgule zéro cinq"),
    ("version 3.5", "version trois point cinq"),
    ("il fait -5 °C", "il fait moins cinq degrés"),
    ("90 km/h", "quatre-vingt-dix kilomètres par heure"),
    ("01 23 45 67 89", "zéro un, vingt-trois, quarante-cinq, soixante-sept, quatre-vingt-neuf"),
    ("code 0042", "code zéro zéro quatre deux"),
    ("T-F 1 et A4", "T-F un et A quatre"),
    ("En 2027, 300 personnes", "En deux mille vingt-sept, trois cents personnes"),
    ("1, 2, 3.", "un, deux, trois."),
    ("99/99/2027", "quatre-vingt-dix-neuf/quatre-vingt-dix-neuf/deux mille vingt-sept"),
    ("Sans aucun chiffre.", "Sans aucun chiffre."),
])
def test_en_lettres(texte, attendu):
    assert en_lettres(texte) == attendu


@pytest.mark.parametrize("texte", ["²", "٣", "1" * 500, "1 000 " * 50, "0e", "9999999999999e", "25h99", "1,", ",5", "1er2"])
def test_nombres_etranges_sans_plantage(texte):
    en_lettres(texte)
