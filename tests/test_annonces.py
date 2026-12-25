import io
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import annonces
import app as application
import moteur
from test_app import avec_voix, client, dictionnaire, faux_moteur  # noqa: F401


def word(*paragraphes):
    def ligne(texte):
        morceaux = "<w:tab/>".join(f'<w:t xml:space="preserve">{escape(m)}</w:t>' for m in texte.split("\t"))
        return f"<w:p><w:pPr><w:tabs><w:tab/></w:tabs></w:pPr><w:r>{morceaux}</w:r></w:p>"
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(map(ligne, paragraphes)) + "</w:body></w:document>")
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w") as z:
        z.writestr("word/document.xml", xml)
    return sortie.getvalue()


def test_lire_word():
    trouvees = annonces.lire_word(word(
        "Titre", "Lire le texte entre « guillemets ».",
        "\t ROB_001.wav    Choix\tCONSERVÉ", "«\u00a0Tapez 1.\u00a0»", "Voir « autre chose ».",
        "ROB_002.wav\tSuite\tMODIFIÉ", "« Sur deux", "lignes. »",
        "ROB_003.wav Sans texte", "ROB_004.wav « Même ligne »", "rob_001.wav", "« Encore »"))
    assert [(a.nom, a.titre, a.statut, a.texte, a.doublon) for a in trouvees] == [
        ("ROB_001", "Choix", "CONSERVÉ", "Tapez 1.", False),
        ("ROB_002", "Suite", "MODIFIÉ", "Sur deux lignes.", False),
        ("ROB_003", "Sans texte", "", "", False),
        ("ROB_004", "", "", "Même ligne", False),
        ("rob_001", "", "", "Encore", True)]


@pytest.mark.parametrize("contenu", [b"", b"pas un zip", word("Aucune annonce ici.")])
def test_documents_refuses(contenu):
    r = client.post("/api/document", content=contenu)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("texte, valeurs, attendu", [
    ("Bonjour.", [], [("A", "Bonjour.")]),
    ("Pour [mois], la pension est de [montant] euros.", ["mai", "12"], [("A", "Pour mai, la pension est de 12 euros.")]),
    ("Pour [mois], la pension est de [montant] euros.", ["", " "],
     [("A_1", "Pour"), ("A_2", "la pension est de"), ("A_3", "euros.")]),
    ("Pour [mois], la pension est de [montant] euros.", ["mai"], [("A_1", "Pour mai, la pension est de"), ("A_2", "euros.")]),
    ("Info : [texte].", [], [("A_1", "Info :")]),
    ("[texte]", [], []),
])
def test_morceaux(texte, valeurs, attendu):
    assert annonces.morceaux("A", texte, valeurs) == attendu


@pytest.mark.parametrize("taux", [22050, 24000, 44100])
def test_format_telephonique(taux):
    t = np.arange(taux) / taux
    entree = io.BytesIO()
    # 440 Hz doit rester ; 6 kHz, trop aigu pour le téléphone, doit disparaître sans créer de parasite à 2 kHz.
    sf.write(entree, 0.3 * np.sin(2 * np.pi * 440 * t) + 0.3 * np.sin(2 * np.pi * 6000 * t), taux, format="WAV")
    wav, duree = annonces.en_telephonique(entree.getvalue())
    infos = sf.info(io.BytesIO(wav))
    assert (infos.samplerate, infos.channels, infos.subtype) == (8000, 1, "PCM_16")
    assert duree == pytest.approx(1, abs=0.001)
    spectre = np.abs(np.fft.rfft(sf.read(io.BytesIO(wav))[0]))
    assert spectre.argmax() == pytest.approx(440, abs=1)
    assert spectre[1900:2100].max() < spectre.max() / 200


def test_du_word_au_zip(faux_moteur):  # noqa: F811
    trouvees = client.post("/api/document", content=word("A_1.wav", "« Un. »", "B.wav", "« De [x] à [y]. »")).json()
    assert [(a["nom"], a["champs"]) for a in trouvees] == [("A_1", 0), ("B", 2)]
    for a in trouvees:
        r = client.post("/api/annonces", json={"nom": a["nom"], "texte": a["texte"], "voix": "estelle"})
        assert r.status_code == 200, r.text
    assert [f["fichier"] for f in r.json()] == ["B_1.wav", "B_2.wav"]
    assert client.get("/api/annonces/B/B_2.wav").content[:4] == b"RIFF"
    assert client.get("/api/annonces/B/B_9.wav").status_code == 404
    archive = zipfile.ZipFile(io.BytesIO(client.get("/api/lot.zip?noms=A_1,B").content))
    assert archive.namelist() == ["A_1.wav", "B_1.wav", "B_2.wav"]
    # Refaire B avec ses champs remplis remplace les morceaux.
    client.post("/api/annonces", json={"nom": "B", "texte": "De [x] à [y].", "champs": ["un", "deux"], "voix": "estelle"})
    assert list(application.app.state.lot["B"]) == ["B.wav"]
    assert faux_moteur[-1] == "De un à deux."


@pytest.mark.parametrize("champs", [{"nom": "../x"}, {"texte": " "}, {"voix": "inconnue"}, {"texte": "[vide]"}])
def test_annonces_refusees(champs):
    demande = {"nom": "A", "texte": "Un.", "voix": "estelle", **champs}
    assert client.post("/api/annonces", json=demande).status_code == 422


def test_la_progression_couvre_tous_les_morceaux(faux_moteur):  # noqa: F811
    suivi = moteur.Suivi()
    annonces.synthetiser(["aaaa", "bb"], "estelle", 1, suivi)
    assert suivi.fraction == pytest.approx(1)
    suivi.annuler()
    with pytest.raises(moteur.Annulee):
        annonces.synthetiser(["aaaa"], "estelle", 1, suivi)


@avec_voix
@pytest.mark.parametrize("voix", ["siwis", "supertonic-f1", "estelle"])
def test_une_vraie_annonce(voix):
    r = client.post("/api/annonces", json={"nom": "A", "texte": "Pour le mois de [mois], c'est [x] euros.", "voix": voix})
    assert r.status_code == 200, r.text
    for f in r.json():
        son, taux = sf.read(io.BytesIO(client.get(f"/api/annonces/A/{f['fichier']}").content))
        assert taux == 8000 and abs(son).max() > 0.1 and 0.2 < f["duree"] < 5
