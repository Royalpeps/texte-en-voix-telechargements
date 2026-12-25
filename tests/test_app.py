import io
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as application
import moteur
import prononciations

client = TestClient(application.app)
avec_voix = pytest.mark.voix  # tests qui font parler les vraies voix


@pytest.fixture(autouse=True)
def dictionnaire(tmp_path, monkeypatch):
    """Ne touche jamais au vrai dictionnaire de l'utilisateur."""
    monkeypatch.setattr(prononciations, "fichier", lambda: tmp_path / "dossier" / "prononciations.json")


def demander(**champs):
    return client.post("/api/synthese", json={"texte": "Bonjour à tous.", **champs})


def duree(reponse):
    assert reponse.status_code == 200, reponse.text
    audio, taux = sf.read(io.BytesIO(reponse.content))
    assert abs(audio).max() > 0.05  # pas un fichier muet
    return len(audio) / taux


@avec_voix
@pytest.mark.parametrize("voix", moteur.VOIX)
@pytest.mark.parametrize("format", ["mp3", "wav"])
def test_chaque_voix_et_format(voix, format):
    r = demander(voix=voix, format=format)
    assert 0.5 < duree(r) < 5
    assert r.headers["content-type"] == application.TYPES[format]


@avec_voix
@pytest.mark.parametrize("voix", ["siwis", "supertonic-f1", "estelle"])
def test_la_vitesse_change_la_duree(voix):
    assert duree(demander(voix=voix, vitesse=0.5)) > 1.5 * duree(demander(voix=voix, vitesse=2))


@avec_voix
def test_les_paragraphes_sont_tous_lus():
    assert duree(demander(texte="Bonjour à tous.\n\nBonjour à tous.")) > 1.7 * duree(demander())


@pytest.mark.parametrize("champs", [
    {"texte": "  \n "}, {"voix": "inconnue"}, {"vitesse": 9}, {"format": "ogg"},
    {"texte": "a" * (application.LIMITE + 1)},
])
def test_demandes_refusees(champs):
    assert demander(**champs).status_code == 422


@avec_voix
@pytest.mark.parametrize("voix", ["siwis", "supertonic-f1", "estelle"])
@pytest.mark.parametrize("texte", ["…", "🎉", "---", "\u200b", "你好", "a" * 500])
def test_textes_etranges_sans_plantage(texte, voix):
    assert demander(texte=texte, voix=voix).status_code in (200, 422)


def test_quitter_refuse_les_autres_sites(monkeypatch):
    class Serveur:
        should_exit = False
    monkeypatch.setitem(application.app.state._state, "serveur", Serveur())
    assert client.post("/api/quitter").status_code == 403
    assert not application.app.state.serveur.should_exit
    assert client.post("/api/quitter", headers={"X-Application": "texte-en-voix"}).status_code == 200
    assert application.app.state.serveur.should_exit


@avec_voix
@pytest.mark.parametrize("voix", ["siwis", "supertonic-f1", "estelle"])
def test_la_progression_avance_jusqu_a_la_fin(voix):
    class Espion(moteur.Suivi):
        etapes = []

        def __setattr__(self, nom, valeur):
            super().__setattr__(nom, valeur)
            if nom == "fraction":
                self.etapes.append(valeur)

    Espion.etapes = []
    moteur.synthetiser("Bonjour à tous. Il fait beau.\nÀ demain.", voix, suivi=Espion())
    assert Espion.etapes == sorted(Espion.etapes)
    assert len(set(Espion.etapes)) >= 4 and Espion.etapes[-1] == 1


@pytest.fixture
def faux_moteur(monkeypatch):
    """Remplace les voix ; renvoie la liste des paragraphes lus."""
    class Faux:
        sample_rate = 24000
    lus = []

    def lire(_, voix, paragraphe, vitesse):
        lus.append(paragraphe)
        yield np.full(2400, 0.5, dtype=np.float32), len(paragraphe)
    monkeypatch.setattr(moteur, "_charger", lambda modele: Faux())
    monkeypatch.setattr(moteur, "_lire", lire)
    return lus


def test_annuler_arrete_la_generation(faux_moteur, monkeypatch):
    fractions = []
    lire = moteur._lire

    def lire_puis_annuler(*args):
        yield from lire(*args)
        fractions.append(client.get("/api/synthese/abc").json()["fraction"])
        client.delete("/api/synthese/abc")
    monkeypatch.setattr(moteur, "_lire", lire_puis_annuler)
    r = demander(texte="aaaa\nbbbb\ncccc\ndddd", voix="estelle", id="abc")
    assert r.status_code == 409
    assert faux_moteur == ["aaaa"] and fractions == [0.25]
    assert not application.app.state.suivis
    assert demander(voix="estelle").status_code == 200  # la suivante n'est pas bloquée


def test_annuler_une_generation_inconnue():
    assert client.delete("/api/synthese/inconnue").status_code == 200


def test_le_dictionnaire_est_enregistre_et_applique(faux_moteur):
    assert client.get("/api/prononciations").json() == {}
    assert client.put("/api/prononciations", json={" Nguyen ": "nouyène"}).status_code == 200
    assert client.get("/api/prononciations").json() == {"Nguyen": "nouyène"}
    demander(texte="Bonjour Nguyen.", voix="estelle")
    assert faux_moteur == ["Bonjour nouyène."]


def test_un_essai_ne_remplace_pas_l_audio_a_enregistrer(faux_moteur):
    demander(voix="estelle")
    avant = application.app.state.dernier_audio
    assert demander(texte="nouyène", voix="estelle", essai=True, format="wav").status_code == 200
    assert application.app.state.dernier_audio is avant


@pytest.mark.parametrize("entrees", [{"": "a"}, {"a": " "}, {"a": "b" * 101}, ["a"], {str(i): "a" for i in range(501)}])
def test_dictionnaires_refuses(entrees):
    assert client.put("/api/prononciations", json=entrees).status_code == 422
