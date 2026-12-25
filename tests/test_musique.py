import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import musique
from test_app import client, dictionnaire, faux_moteur  # noqa: F401


@pytest.mark.parametrize("id", musique.AMBIANCES)
def test_chaque_musique(id):
    son, taux = sf.read(io.BytesIO(musique.attente(id)))
    assert taux == 8000 and 65 < len(son) / taux < 115
    assert 0.06 < np.sqrt(np.mean(son ** 2)) < 0.08 and np.abs(son).max() < 0.6
    assert np.abs(son[-80:]).max() < 0.005  # finit en fondu, pour reprendre au début sans claquement
    assert f"`{id}.flac`" in (musique.DOSSIER / "SOURCES.md").read_text(encoding="utf-8")


def test_habiller():
    voix = io.BytesIO()
    sf.write(voix, np.zeros(16000), 8000, format="WAV")  # voix muette : on ne mesure que la musique
    niveaux = []
    for volume in musique.VOLUMES:
        wav, duree = musique.habiller(voix.getvalue(), "bach-prelude-en-do", volume)
        son, _ = sf.read(io.BytesIO(wav))
        assert duree == len(son) / 8000 == 7
        assert np.abs(son[-80:]).max() < 0.01  # se termine en silence
        intro, fond = np.std(son[4000:11000]), np.std(son[17000:31000])
        assert fond < intro / 2
        niveaux.append(fond)
    assert niveaux == sorted(niveaux)


def test_musique_dans_le_lot(faux_moteur):  # noqa: F811
    def generer(**champs):
        r = client.post("/api/annonces", json={"nom": "A", "texte": "Un.", "voix": "estelle", **champs})
        assert r.status_code == 200, r.text
        return r.json()
    sans = generer()[0]["duree"]
    assert generer(musique="grieg-au-matin")[0]["duree"] == pytest.approx(sans + 5)
    # Pas de musique sur une annonce découpée.
    assert all(f["duree"] < 1 for f in generer(texte="De [x] à [y].", musique="grieg-au-matin"))

    def contenu(**parametres):
        return zipfile.ZipFile(io.BytesIO(client.get("/api/lot.zip", params={"noms": "A", **parametres}).content)).namelist()
    assert contenu() == ["A_1.wav", "A_2.wav"]
    assert contenu(musique="grieg-au-matin") == ["MUSIQUE_ATTENTE.wav", "A_1.wav", "A_2.wav"]


@pytest.mark.parametrize("format", ["wav", "mp3"])
def test_musique_sur_un_texte_libre(faux_moteur, format):  # noqa: F811
    def lire(**champs):
        r = client.post("/api/synthese", json={"texte": "Un.", "voix": "estelle", "format": format, **champs})
        assert r.status_code == 200, r.text
        return sf.read(io.BytesIO(r.content))
    sans, taux = lire()
    avec, t = lire(musique="bossa-loop")
    assert t == taux == 24000 and len(avec) / t == pytest.approx(len(sans) / t + 5, abs=.1)
    assert .1 < np.std(avec[t // 2:t * 5 // 4]) < .7 and np.abs(avec).max() < 1.05  # l'intro, au niveau de cette voix
    assert np.abs(avec[-80:]).max() < .02
    spectre = np.abs(np.fft.rfft(avec[:t]))
    assert spectre[4100:].max() < spectre.max() / 50  # aucun parasite ajouté en changeant de fréquence
    assert client.post("/api/synthese", json={"texte": "Un.", "voix": "estelle", "musique": "x"}).status_code == 422


def test_musiques_inconnues():
    assert client.get("/api/musiques/rien").status_code == 404
    assert client.get("/api/lot.zip?noms=A&musique=rien").status_code == 422
    assert client.post("/api/annonces", json={"nom": "A", "texte": "Un.", "voix": "estelle", "musique": "x"}).status_code == 422


def fichier_musique(secondes, taux=44100, format="MP3", volume=.3):
    t = np.arange(secondes * taux) / taux
    son = io.BytesIO()
    sf.write(son, np.column_stack([np.sin(2 * np.pi * 440 * t)] * 2) * volume, taux, format=format)
    return son.getvalue()


def importer(contenu, nom="Hold – été", **entetes):
    return client.post("/api/musiques", params={"nom": nom}, content=contenu,
                       headers={"X-Application": "texte-en-voix", **entetes})


@pytest.mark.parametrize("format, taux, secondes, attendu", [("MP3", 44100, 130, (84, 110)), ("WAV", 48000, 20, (19, 21)), ("FLAC", 8000, 8, (7, 9))])
def test_importer_une_musique(faux_moteur, format, taux, secondes, attendu):  # noqa: F811
    r = importer(fichier_musique(secondes, taux, format)).json()
    id = r["id"]
    assert r["musiques"][0] == {"id": id, "nom": "Hold – été", "groupe": "Mes musiques", "perso": True}
    assert client.get("/api/config").json()["musiques"] == r["musiques"]
    son, t = sf.read(io.BytesIO(client.get(f"/api/musiques/{id}").content))
    assert t == 8000 and attendu[0] <= len(son) / t <= attendu[1]
    assert 0.06 < np.sqrt(np.mean(son ** 2)) < 0.08 and np.abs(son[-80:]).max() < 0.005
    assert abs(np.argmax(np.abs(np.fft.rfft(son))) * t / len(son) - 440) < 1  # la hauteur est conservée
    demande = {"nom": "A", "texte": "Un.", "voix": "estelle", "musique": id}
    assert client.post("/api/annonces", json=demande).status_code == 200
    assert client.get(f"/api/lot.zip?noms=A&musique={id}").status_code == 200
    assert len(client.delete(f"/api/musiques/{id}").json()["musiques"]) == len(musique.AMBIANCES)
    assert client.get(f"/api/musiques/{id}").status_code == 404
    assert client.post("/api/annonces", json=demande).status_code == 422


def test_import_refuse(monkeypatch):
    for contenu in (b"", b"pas une musique", fichier_musique(2), fichier_musique(8, volume=0)):
        assert importer(contenu).status_code == 422
    assert importer(fichier_musique(8), **{"X-Application": ""}).status_code == 403
    monkeypatch.setattr("app.MUSIQUE_MAX", 10)
    assert importer(b"x" * 11).status_code == 413
    client.delete("/api/musiques/bach-prelude-en-do")  # celles de l'application ne se retirent pas
    assert client.get("/api/musiques/bach-prelude-en-do").status_code == 200
    assert musique.perso() == {}
