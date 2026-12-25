import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prononciations
from prononciations import appliquer


@pytest.mark.parametrize("texte, entrees, attendu", [
    ("Chez Peugeot, peugeot.", {"Peugeot": "peujo"}, "Chez peujo, peujo."),
    ("Un SAC et un sac", {"SAC": "S-A-C"}, "Un S-A-C et un sac"),
    ("Annette et Anne", {"Anne": "âne"}, "Annette et âne"),
    ("Saint-Ouen", {"Saint": "x", "Saint-Ouen": "sain-touin"}, "sain-touin"),
    ("a b", {"a": "b", "b": "a"}, "b a"),
    ("du C++ ici", {"C++": r"cé \1 plus"}, r"du cé \1 plus ici"),
    ("rien", {}, "rien"),
])
def test_appliquer(texte, entrees, attendu):
    assert appliquer(texte, entrees) == attendu


@pytest.mark.parametrize("contenu", ["", "{abîmé", "[1]", '{"a": 1}'])
def test_un_fichier_abime_est_ignore(contenu, tmp_path, monkeypatch):
    chemin = tmp_path / "p.json"
    chemin.write_text(contenu, encoding="utf-8")
    monkeypatch.setattr(prononciations, "fichier", lambda: chemin)
    assert prononciations.lire() == {}
