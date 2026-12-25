"""Musiques de fond pour serveur vocal, et mixage avec la voix.

Les extraits du dossier musiques/ sont de vrais enregistrements libres de droits : sources et licences dans
musiques/SOURCES.md. Ils sont déjà en 8 kHz mono, le format du téléphone, et finissent en fondu pour reprendre
au début. Pour en ajouter un, déposer le fichier FLAC, le déclarer dans AMBIANCES et noter sa source.

Les musiques importées par l'utilisateur sont mises au même format et rangées avec son dictionnaire, hors du projet.
"""
import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

import prononciations

DOSSIER = Path(__file__).resolve().parent / "musiques"
TAUX = 8000
INTRO = 2.0  # secondes de musique seule avant la voix
FIN = 3.0  # secondes pour remonter puis s'éteindre après la voix
TRANSITION = 0.6  # secondes pour baisser ou remonter
NIVEAU_SEUL = 0.07  # niveau moyen de la musique quand elle est seule (la voix est à 0,1)
VOLUMES = {"discret": 0.08, "moyen": 0.13, "present": 0.2}  # sous la voix, par rapport à la voix
DUREE_MAX = 110  # secondes gardées d'une musique importée
GROUPE_PERSO = "Mes musiques"
FICHIER_ATTENTE = "MUSIQUE_ATTENTE.wav"


@dataclass(frozen=True)
class Ambiance:
    nom: str
    groupe: str


AMBIANCES = {
    "lounge-feel-good": Ambiance("Feel Good Feel", "Jazz lounge"),
    "lounge-summer-sidewalk": Ambiance("Summer Sidewalk", "Jazz lounge"),
    "lounge-flutey-jazz": Ambiance("Flutey Jazz", "Jazz lounge"),
    "lounge-groovin": Ambiance("Groovin", "Jazz lounge"),
    "lounge-lucky-break": Ambiance("Lucky Break", "Jazz lounge"),
    "lounge-kleine-bar": Ambiance("Kleine Bar", "Jazz lounge"),
    "bossa-loop": Ambiance("Sloppy Bossa Loop", "Bossa"),
    "bossa-latinish": Ambiance("Latinish", "Bossa"),
    "entreprise-inspiration": Ambiance("Inspiration", "Entreprise"),
    "entreprise-inventing-flight": Ambiance("Inventing Flight", "Entreprise"),
    "bach-prelude-en-do": Ambiance("Bach, Prélude en do majeur", "Classique, piano"),
    "bach-aria-goldberg": Ambiance("Bach, Aria des Variations Goldberg", "Classique, piano"),
    "chopin-nocturne": Ambiance("Chopin, Nocturne op. 9 n° 2", "Classique, piano"),
    "chopin-valse": Ambiance("Chopin, Valse en la mineur", "Classique, piano"),
    "schubert-andante": Ambiance("Schubert, Andante", "Classique, piano"),
    "haydn-alouette": Ambiance("Haydn, L'Alouette", "Classique, quatuor à cordes"),
    "mozart-andante": Ambiance("Mozart, Andante", "Classique, quatuor à cordes"),
    "borodine-nocturne": Ambiance("Borodine, Nocturne", "Classique, quatuor à cordes"),
    "grieg-au-matin": Ambiance("Grieg, Au matin", "Classique, orchestre"),
    "mozart-figaro": Ambiance("Mozart, Les Noces de Figaro", "Classique, orchestre"),
}


class MusiqueIllisible(ValueError):
    pass


def dossier_perso() -> Path:
    return prononciations.fichier().parent / "musiques"


def perso() -> dict[str, Ambiance]:
    """Les musiques importées, par ordre alphabétique. Leur nom est le titre inscrit dans le fichier."""
    trouvees = {}
    for chemin in dossier_perso().glob("perso-*.flac"):
        try:
            with sf.SoundFile(chemin) as f:
                trouvees[chemin.stem] = Ambiance(f.title or chemin.stem, GROUPE_PERSO)
        except sf.LibsndfileError:
            continue  # un fichier abîmé ne bloque pas les autres
    return dict(sorted(trouvees.items(), key=lambda e: e[1].nom.lower()))


def toutes() -> dict[str, Ambiance]:
    return perso() | AMBIANCES


def _preparer(son: np.ndarray, taux: int) -> np.ndarray:
    """Met une musique au format du téléphone : 8 kHz, aigus et graves inaudibles retirés, volume régulier."""
    n = round(len(son) * TAUX / taux)
    spectre = np.fft.rfft(son)[:n // 2 + 1]
    f = np.fft.rfftfreq(len(son), 1 / taux)[:len(spectre)]
    spectre *= np.clip((f - 150) / 100, 0, 1) * np.clip((3900 - f) / 300, 0, 1)
    son = np.fft.irfft(spectre, n)
    # Resserre les écarts de volume : un passage faible disparaîtrait au téléphone.
    puissance = np.concatenate([[0], np.cumsum(son ** 2)])
    i, demi = np.arange(n), round(.75 * TAUX)
    a, b = np.maximum(i - demi, 0), np.minimum(i + demi, n)
    niveau = np.sqrt(np.maximum(puissance[b] - puissance[a], 0) / (b - a))
    moyen = np.sqrt(np.mean(son ** 2))
    if moyen < 1e-5:
        raise MusiqueIllisible("Cette musique est muette au téléphone.")
    son *= np.clip((moyen / np.maximum(niveau, moyen * .08)) ** .65, .4, 5)
    if n > DUREE_MAX * TAUX:  # coupe à l'endroit le plus calme des dernières secondes gardées
        debut = (DUREE_MAX - 25) * TAUX
        son = son[:debut + int(np.argmin(niveau[debut:DUREE_MAX * TAUX]))]
    fondu = min(3 * TAUX, len(son) // 4)
    son[-fondu:] *= np.cos(np.linspace(0, np.pi / 2, fondu)) ** 2
    son[:80] *= np.linspace(0, 1, 80)
    son /= np.sqrt(np.mean(son ** 2))
    son = 4 * np.tanh(son / 4)
    return son * .18 / np.sqrt(np.mean(son ** 2))


def importer(contenu: bytes, nom: str) -> str:
    """Ajoute un fichier MP3, WAV, FLAC ou OGG aux musiques de l'utilisateur et renvoie son identifiant."""
    try:
        with sf.SoundFile(io.BytesIO(contenu)) as f:
            taux = f.samplerate
            son = f.read((DUREE_MAX + 15) * taux, always_2d=True).mean(1)
    except (sf.LibsndfileError, TypeError):
        raise MusiqueIllisible("Ce fichier n'est pas une musique lisible. Choisis un MP3, un WAV, un FLAC ou un OGG.")
    sonore = np.flatnonzero(np.abs(son) > .02 * np.abs(son).max(initial=0))
    if not len(sonore):
        raise MusiqueIllisible("Cette musique est muette.")
    son = son[sonore[0]:sonore[-1] + 1]
    if len(son) < 5 * taux:
        raise MusiqueIllisible("Cette musique est trop courte : il faut au moins 5 secondes.")
    son = _preparer(son, taux)
    id = f"perso-{hashlib.sha256(contenu).hexdigest()[:12]}"
    dossier = dossier_perso()
    dossier.mkdir(parents=True, exist_ok=True)
    provisoire = dossier / f"{id}.tmp"  # une coupure ne laisse pas une musique à moitié écrite
    with sf.SoundFile(provisoire, "w", TAUX, 1, "PCM_16", format="FLAC") as f:
        f.title = nom
        f.write(son)
    provisoire.replace(dossier / f"{id}.flac")
    return id


def retirer(id: str) -> None:
    if id in perso():
        (dossier_perso() / f"{id}.flac").unlink()


@lru_cache(maxsize=32)
def boucle(id: str) -> np.ndarray:
    """L'extrait, au niveau moyen de 1."""
    son, taux = sf.read((DOSSIER if id in AMBIANCES else dossier_perso()) / f"{id}.flac")
    assert taux == TAUX
    son = son / np.sqrt(np.mean(son ** 2))
    son.flags.writeable = False  # partagé par le cache
    return son


def _en_wav(son: np.ndarray) -> bytes:
    sortie = io.BytesIO()
    sf.write(sortie, son, TAUX, format="WAV", subtype="PCM_16")
    return sortie.getvalue()


def attente(id: str) -> bytes:
    """Musique seule, à diffuser en boucle."""
    return _en_wav(boucle(id) * NIVEAU_SEUL)


def _au_taux(id: str, taux: int) -> np.ndarray:
    son = boucle(id)
    if taux != TAUX:
        n = round(len(son) * taux / TAUX)
        son = np.fft.irfft(np.fft.rfft(son), n) * n / len(son)
    return son.astype(np.float32)


def habiller(voix: bytes, id: str, volume: str, format: str = "wav") -> tuple[bytes, float]:
    """Ajoute la musique à un audio : intro seule, fond discret sous la voix, puis fin en fondu."""
    parole, taux = sf.read(io.BytesIO(voix), dtype="float32")
    audible = parole[np.abs(parole) > .01]
    niveau_voix = np.sqrt(np.mean(audible ** 2)) if len(audible) else .1
    seule, fond = NIVEAU_SEUL * niveau_voix / .1, VOLUMES[volume] * niveau_voix
    son = np.resize(_au_taux(id, taux), round((INTRO + FIN) * taux) + len(parole))
    fin_voix = INTRO + len(parole) / taux
    for i in range(0, len(son), 1 << 20):  # par morceaux : un long texte prendrait trop de mémoire
        t = np.arange(i, min(i + (1 << 20), len(son))) / taux
        son[i:i + len(t)] *= np.interp(t, [0, .3, INTRO - TRANSITION, INTRO, fin_voix, fin_voix + TRANSITION, fin_voix + FIN],
                                       [0, seule, seule, fond, fond, seule * .8, 0])
    debut = round(INTRO * taux)
    son[debut:debut + len(parole)] += parole
    son *= min(1, .97 / max(son.max(), -son.min()))
    sortie = io.BytesIO()
    sf.write(sortie, son, taux, format=format.upper())
    return sortie.getvalue(), len(son) / taux
