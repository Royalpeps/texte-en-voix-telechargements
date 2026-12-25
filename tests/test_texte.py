import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from moteur import PHRASE_MAX, accelerer, clarifier_fr, decouper, detacher_lettres
from sigles import preparer


@pytest.mark.parametrize("texte, attendu", [
    ("Mon contrat EDF.", "Mon contrat E-D-F."),
    ("l'EDF et la SNCF", "l'E-D-F et la S-N-C-F"),
    ("E.D.F. est là", "E-D-F est là"),
    ("chez E.D.F.", "chez E-D-F."),
    ("La CNIEG, la CNIL", "La C-N-I-E-G, la Cnil"),
    ("deux DVDs", "deux D-V-D"),
    ("TF1 et CO2", "T-F 1 et C-O 2"),
    ("La RATP et une SARL", "La R-A-T-P et une S-A-R-L"),
    ("La NASA, l'UNESCO et l'ONU", "La Nasa, l'Unesco et l'Onu"),
    ("Louis XIV", "Louis XIV"),
    ("Il ne faut PAS y aller", "Il ne faut Pas y aller"),
    ("MON GRAND TITRE", "Mon Grand Titre"),
    ("TRÈS bien", "TRÈS bien"),
    ("Un texte normal, à 9 h 30.", "Un texte normal, à 9 h 30."),
])
def test_sigles(texte, attendu):
    assert preparer(texte) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("Sur www.cnieg.fr. Ou cnieg.fr, merci", "Sur trois double vé point C-N-I-E-G point F-R. Ou C-N-I-E-G point F-R, merci"),
    ("https://service-public.gouv.fr/", "service tiret public point gouv point F-R"),
    ("(https://www.ameli.fr/assure/droits-demarches)", "(trois double vé point ameli point F-R slash assure slash droits tiret demarches)"),
    ("Voir www.edf.com ?", "Voir trois double vé point E-D-F point comme ?"),
    ("Tu connais cnieg.fr?", "Tu connais C-N-I-E-G point F-R?"),
    ("mon-ami.fr/a?id=b", "mon tiret ami point F-R slash a point d'interrogation id égal B"),
    ("Écris à jean.dupont@cnieg.fr.", "Écris à jean point dupont arobase C-N-I-E-G point F-R."),
    ("WWW.CNIEG.FR", "trois double vé point C-N-I-E-G point F-R"),
    ("http://exemple.museum", "exemple point museum"),
    ("Le fichier app.py et fin.Fred, etc.", "Le fichier app.py et fin.Fred, etc."),
    ("Bonjour.Il est là", "Bonjour.Il est là"),
])
def test_adresses(texte, attendu):
    assert preparer(texte) == attendu


@pytest.mark.parametrize("texte", ["www.", "https://", "@", "a@b", "www.a.", "x" * 20000, "a." * 10000, "a-" * 10000, "a@" * 10000, "www." + "a-" * 9000])
def test_adresses_etranges_sans_plantage_ni_lenteur(texte):
    debut = time.monotonic()
    preparer(texte)
    assert time.monotonic() - debut < 2


def test_detacher_lettres():
    assert detacher_lettres("La C-N-I-E-G, I-J-Y-A") == "La C-N-I E-G, I J Y A"
    assert detacher_lettres("cent euros, cent heures, deux cents euros, cent anses") == "cent teuros, cent teures, deux cents euros, cent anses"
    assert detacher_lettres("Y-a-t-il, Jean-Yves, E-D-F") == "Y-a-t-il, Jean-Yves, E-D-F"


def test_clarifier_fr():
    assert clarifier_fr("La C-N-I-E-G, point F-R.") == "La C-N-I-E-G, point effe erre."


def test_decoupage_en_phrases():
    assert decouper("Bonjour M. Dupont. Ça va ? Oui… Non !") == ["Bonjour M. Dupont.", "Ça va ?", "Oui…", "Non !"]
    assert decouper("« Viens ! » Il part.") == ["« Viens ! »", "Il part."]


def test_les_longues_phrases_sont_coupees_sans_perte():
    texte = "un deux trois quatre, " * 60
    morceaux = decouper(texte)
    assert max(map(len, morceaux)) <= PHRASE_MAX
    assert " ".join(morceaux).split() == texte.split()


@pytest.mark.parametrize("facteur", [0.5, 0.8, 1.6, 2])
def test_accelerer_garde_la_hauteur(facteur):
    taux = 44100
    son = np.sin(2 * np.pi * 200 * np.arange(taux) / taux).astype("float32")
    rapide = accelerer(son, facteur, taux)
    assert len(rapide) / len(son) == pytest.approx(1 / facteur, abs=0.05)
    spectre = np.abs(np.fft.rfft(rapide))
    assert spectre.argmax() * taux / len(rapide) == pytest.approx(200, abs=3)
