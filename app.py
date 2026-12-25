"""Serveur local : la page web et la route de synthèse.

Lancée par lancer.py, l'application s'ouvre dans le navigateur. En version empaquetée (dossier
paquet/), elle a sa propre fenêtre sur Mac et Windows, et utilise le navigateur sous Linux.
"""
import multiprocessing
import os
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

import annonces
import maj
import moteur
import musique
import prononciations

LIMITE = 20_000
DOCUMENT_MAX = 30_000_000  # octets
MUSIQUE_MAX = 100_000_000
PAGE = Path(__file__).resolve().parent / "static" / "index.html"
TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav"}

EMPAQUETEE = getattr(sys, "frozen", False)

app = FastAPI(title="Texte en voix")
app.state.dernier_audio = b""  # pour l'enregistrement depuis la fenêtre
app.state.suivis = {}  # générations en cours : identifiant -> moteur.Suivi
app.state.lot = {}  # annonces générées : nom -> {nom de fichier: audio WAV}
app.state.serveur = None
app.state.fenetre = False


def _musique_connue(id: str) -> str:
    if id and id not in musique.toutes():
        raise ValueError("Cette musique n'existe pas.")
    return id


Musique = Annotated[str, AfterValidator(_musique_connue)]
Volume = Literal[tuple(musique.VOLUMES)]


class Demande(BaseModel):
    texte: str = Field(max_length=LIMITE)
    voix: str = next(iter(moteur.VOIX))
    vitesse: float = Field(1.0, ge=0.5, le=2.0)
    format: Literal["mp3", "wav"] = "mp3"
    id: str = Field("", max_length=64)  # choisi par la page, pour suivre ou annuler la génération
    musique: Musique = ""
    volume: Volume = "discret"
    essai: bool = False  # écoute d'une prononciation : texte lu tel quel, sans devenir l'audio à enregistrer


class DemandeAnnonce(BaseModel):
    nom: str = Field(pattern=r"^[\w-]{1,80}$")
    texte: str = Field(max_length=LIMITE)
    champs: list[Annotated[str, Field(max_length=500)]] = Field([], max_length=50)
    voix: str
    musique: Musique = ""
    volume: Volume = "discret"
    vitesse: float = Field(1.0, ge=0.5, le=2.0)
    id: str = Field("", max_length=64)


Mot = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


@app.get("/")
def page():
    return FileResponse(PAGE)


@app.get("/api/config")
def config():
    return {"limite": LIMITE, "version": maj.VERSION, "quitter": bool(app.state.serveur) and not app.state.fenetre, "voix": [{"id": i, "nom": v.nom, "groupe": v.groupe} for i, v in moteur.VOIX.items()],
            "musiques": liste_musiques()}


def liste_musiques() -> list[dict]:
    return [{"id": i, "nom": a.nom, "groupe": a.groupe, "perso": i not in musique.AMBIANCES}
            for i, a in musique.toutes().items()]


def verifier(demande: Demande | DemandeAnnonce) -> None:
    if demande.voix not in moteur.VOIX:
        raise HTTPException(422, "Cette voix n'existe pas.")
    if not demande.texte.strip():
        raise HTTPException(422, "Écris d'abord un texte.")


@contextmanager
def suivre(id: str):
    """Rend la génération consultable et annulable par la page."""
    suivi = moteur.Suivi()
    if id:
        app.state.suivis[id] = suivi
    try:
        yield suivi
    except moteur.Annulee:
        raise HTTPException(409, "Génération annulée.")
    except moteur.TexteIllisible as erreur:
        raise HTTPException(422, str(erreur))
    finally:
        app.state.suivis.pop(id, None)


@app.post("/api/synthese")
def synthese(demande: Demande):
    verifier(demande)
    texte = demande.texte if demande.essai else prononciations.appliquer(demande.texte, prononciations.lire())
    with suivre(demande.id) as suivi:
        audio = moteur.synthetiser(texte, demande.voix, demande.vitesse, "wav" if demande.musique else demande.format, suivi)
    if demande.musique:
        audio, _ = musique.habiller(audio, demande.musique, demande.volume, demande.format)
    if not demande.essai:
        app.state.dernier_audio = audio
    return Response(audio, media_type=TYPES[demande.format])


@app.get("/api/synthese/{id}")
def progression(id: str):
    suivi = app.state.suivis.get(id)
    return {"fraction": suivi.fraction if suivi else 0}


@app.delete("/api/synthese/{id}")
def annuler(id: str):
    if suivi := app.state.suivis.get(id):
        suivi.annuler()
    return {}


async def recevoir(requete: Request, limite: int, trop_gros: str) -> bytes:
    contenu = bytearray()
    async for bloc in requete.stream():
        contenu += bloc
        if len(contenu) > limite:
            raise HTTPException(413, trop_gros)
    return bytes(contenu)


@app.post("/api/document")
async def ouvrir_document(requete: Request):
    """Reçoit le fichier Word tel quel et renvoie ses annonces."""
    contenu = await recevoir(requete, DOCUMENT_MAX, "Ce document est trop volumineux.")
    try:
        trouvees = annonces.lire_word(contenu)
    except annonces.DocumentIllisible as erreur:
        raise HTTPException(422, str(erreur))
    app.state.lot = {}
    return [annonces.en_dictionnaire(a) for a in trouvees]


@app.post("/api/annonces")
def generer_annonce(demande: DemandeAnnonce):
    verifier(demande)
    lot = app.state.lot
    dictionnaire = prononciations.lire()
    parties = annonces.morceaux(demande.nom, demande.texte, demande.champs)
    if not parties:
        raise HTTPException(422, "Cette annonce ne contient que des champs vides.")
    with suivre(demande.id) as suivi:
        sons = annonces.synthetiser([prononciations.appliquer(t, dictionnaire) for _, t in parties],
                                    demande.voix, demande.vitesse, suivi)
    # Sur une annonce découpée, la musique serait hachée à chaque intervention du serveur vocal.
    if demande.musique and len(sons) == 1:
        sons = [musique.habiller(sons[0][0], demande.musique, demande.volume)]
    lot[demande.nom] = {f"{nom}.wav": audio for (nom, _), (audio, _) in zip(parties, sons)}
    return [{"fichier": f"{nom}.wav", "texte": texte, "duree": duree} for (nom, texte), (_, duree) in zip(parties, sons)]


@app.get("/api/annonces/{nom}/{fichier}")
def ecouter_annonce(nom: str, fichier: str):
    audio = app.state.lot.get(nom, {}).get(fichier)
    if audio is None:
        raise HTTPException(404, "Cette annonce n'est pas générée.")
    return Response(audio, media_type=TYPES["wav"], headers={"Cache-Control": "no-store"})


@app.get("/api/musiques/{id}")
def ecouter_musique(id: str):
    if id not in musique.toutes():
        raise HTTPException(404, "Cette musique n'existe pas.")
    return Response(musique.attente(id), media_type=TYPES["wav"])


@app.post("/api/musiques")
async def importer_musique(requete: Request, nom: Annotated[str, Query(min_length=1, max_length=100)],
                           x_application: str = Header("")):
    """Reçoit un fichier audio tel quel. L'en-tête empêche un autre site d'en déposer."""
    if x_application != "texte-en-voix":
        raise HTTPException(403, "Refusé.")
    contenu = await recevoir(requete, MUSIQUE_MAX, "Ce fichier est trop volumineux.")
    try:
        id = await run_in_threadpool(musique.importer, contenu, nom)
    except musique.MusiqueIllisible as erreur:
        raise HTTPException(422, str(erreur))
    except OSError:
        raise HTTPException(500, "La musique n'a pas pu être enregistrée.")
    return {"id": id, "musiques": liste_musiques()}


@app.delete("/api/musiques/{id}")
def retirer_musique(id: str):
    musique.retirer(id)
    return {"musiques": liste_musiques()}


def zip_du_lot(noms: str, ambiance: str = "") -> bytes:
    """Archive des annonces demandées (noms séparés par des virgules), avec la musique d'attente si elle est choisie."""
    attente = {musique.FICHIER_ATTENTE: musique.attente(ambiance)} if ambiance else {}
    return annonces.en_zip(attente | {f: a for nom in noms.split(",") for f, a in app.state.lot.get(nom, {}).items()})


@app.get("/api/lot.zip")
def telecharger_lot(noms: str, musique: Musique = ""):
    return Response(zip_du_lot(noms, musique), media_type="application/zip", headers={"Cache-Control": "no-store"})


@app.get("/api/prononciations")
def lire_prononciations():
    return prononciations.lire()


@app.put("/api/prononciations")
def enregistrer_prononciations(entrees: Annotated[dict[Mot, Mot], Field(max_length=500)]):
    try:
        prononciations.enregistrer(entrees)
    except OSError:
        raise HTTPException(500, "Le dictionnaire n'a pas pu être enregistré.")
    return entrees


@app.post("/api/quitter")
def quitter(x_application: str = Header("")):
    # L'en-tête empêche un autre site ouvert dans le navigateur d'arrêter l'application.
    if x_application != "texte-en-voix" or not app.state.serveur:
        raise HTTPException(403, "Refusé.")
    app.state.serveur.should_exit = True
    return {}


@app.get("/api/maj")
def suivre_mise_a_jour():
    if EMPAQUETEE:
        maj.chercher()
    return {**asdict(maj.etat), "page": maj.PAGE}


@app.post("/api/maj")
def mettre_a_jour(x_application: str = Header("")):
    """Premier appel : télécharge et prépare. Second appel, une fois prête : redémarre."""
    if x_application != "texte-en-voix" or not EMPAQUETEE:
        raise HTTPException(403, "Refusé.")
    try:
        if maj.etat.etape == "prete":
            maj.redemarrer(lambda: os._exit(0))
        else:
            maj.lancer()
    except maj.Impossible as erreur:
        raise HTTPException(409, str(erreur))
    return {}


def port_libre(prefere: int = 8000) -> int:
    for port in (prefere, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Aucun port disponible.")


class Pont:
    """Fonctions que la page peut appeler quand elle est dans la fenêtre de l'application."""

    def enregistrer(self, nom: str, annonces_du_lot: str = "", ambiance: str = "") -> bool:
        import webview

        choix = webview.windows[0].create_file_dialog(webview.FileDialog.SAVE, save_filename=nom)
        if not choix:
            return False
        Path(choix if isinstance(choix, str) else choix[0]).write_bytes(
            zip_du_lot(annonces_du_lot, ambiance) if annonces_du_lot else app.state.dernier_audio)
        return True


def ouvrir_fenetre(adresse: str) -> bool:
    """Affiche la fenêtre jusqu'à sa fermeture. Renvoie False si ce système ne le permet pas."""
    if not EMPAQUETEE or sys.platform not in ("darwin", "win32"):
        return False
    app.state.fenetre = True
    try:
        import webview

        webview.create_window("Texte en voix", adresse, js_api=Pont(), width=1180, height=800, min_size=(420, 520))
        webview.start(gui="edgechromium" if sys.platform == "win32" else None)
        return True
    except Exception as erreur:
        print(f"Fenêtre indisponible, ouverture dans le navigateur : {erreur!r}", flush=True)
        app.state.fenetre = False
        return False


def main() -> None:
    if EMPAQUETEE and (sys.stdout is None or sys.platform != "linux"):
        # Sans terminal, les messages vont dans un journal.
        journal = open(Path(tempfile.gettempdir()) / "texte-en-voix.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = journal
    for modele in moteur.MODELES:
        moteur.installer_modele(modele)

    if EMPAQUETEE:
        maj.nettoyer()  # avant le serveur, qui peut aussitôt recevoir une demande de mise à jour
    port_de_test = os.environ.get("TEXTE_EN_VOIX_PORT")  # sans fenêtre ni navigateur
    port = int(port_de_test) if port_de_test else port_libre()
    adresse = f"http://127.0.0.1:{port}"
    serveur = app.state.serveur = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    while not serveur.started:
        if not fil.is_alive():
            sys.exit("Le serveur n'a pas pu démarrer.")
        time.sleep(0.05)
    if EMPAQUETEE:
        maj.confirmer()
    print(f"\nApplication prête : {adresse}\nCtrl+C pour l'arrêter.\n", flush=True)
    try:
        if port_de_test or not ouvrir_fenetre(adresse):
            if not port_de_test:
                webbrowser.open(adresse)
            while fil.is_alive():
                fil.join(0.5)
    except KeyboardInterrupt:
        pass
    sys.stdout.flush()
    os._exit(0)  # n'attend pas la fin d'une synthèse en cours


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
