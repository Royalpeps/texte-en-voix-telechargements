"""Annonces de serveur vocal : lecture d'un fichier Word, champs entre crochets et format téléphonique.

Dans le document, chaque annonce est une ligne « ROB_001.wav  Titre  STATUT », suivie de son texte entre
guillemets « ». Le reste (titres, consignes) est ignoré.
"""
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass

import numpy as np
import soundfile as sf

import moteur

TAUX = 8000  # WAV mono 16 bits : le format téléphonique attendu par XiVO et Asterisk
PAUSE = 0.5  # secondes entre deux phrases : laisse le temps de choisir une touche
VOLUME = 0.1  # niveau moyen de la parole, identique pour toutes les annonces (-20 dB)
XML_MAX = 50_000_000  # octets

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_EN_TETE = re.compile(r"\s*([\w-]{1,80})\.wav\b(.*)", re.IGNORECASE | re.DOTALL)
_CITATION = re.compile(r"[«“](.*?)[»”]", re.DOTALL)
_CHAMP = re.compile(r"\[([^\[\]]+)\]")


class DocumentIllisible(ValueError):
    """Le fichier n'est pas un document Word utilisable."""


@dataclass
class Annonce:
    nom: str
    titre: str = ""
    statut: str = ""
    texte: str = ""
    doublon: bool = False


def _paragraphes(document: bytes) -> list[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(document)) as archive:
            if archive.getinfo("word/document.xml").file_size > XML_MAX:
                raise DocumentIllisible("Ce document est trop volumineux.")
            racine = ET.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError, RuntimeError, NotImplementedError):
        raise DocumentIllisible("Ce fichier n'est pas un document Word (.docx). "
                                "S'il est en .doc, enregistre-le d'abord en .docx.")
    signes = {_W + "tab": "\t", _W + "br": "\n", _W + "noBreakHyphen": "-"}
    return ["".join(e.text or "" if e.tag == _W + "t" else signes.get(e.tag, "") for r in p.iter(_W + "r") for e in r)
            for p in racine.iter(_W + "p")]


def lire_word(document: bytes) -> list[Annonce]:
    annonces: list[Annonce] = []
    suite = ""  # texte accumulé depuis le dernier nom de fichier
    attend = False
    for paragraphe in _paragraphes(document):
        if m := _EN_TETE.match(paragraphe):
            avant, *_ = re.split("[«“]", m[2])
            titre, *reste = [p.strip() for p in avant.split("\t") if p.strip()] or [""]
            doublon = m[1].lower() in {a.nom.lower() for a in annonces}
            annonces.append(Annonce(m[1], titre, reste[-1] if reste else "", doublon=doublon))
            suite, attend = m[2], True
        elif attend:
            suite += "\n" + paragraphe
        # Seule la première citation compte : une consigne peut en contenir d'autres.
        if attend and (citation := _CITATION.search(suite)):
            annonces[-1].texte = " ".join(citation[1].split())
            attend = False
    if not annonces:
        raise DocumentIllisible("Aucune annonce trouvée : il faut un nom de fichier comme ROB_001.wav, "
                                "puis le texte entre guillemets « ».")
    return annonces


def en_dictionnaire(annonce: Annonce) -> dict:
    return {**asdict(annonce), "champs": len(_CHAMP.findall(annonce.texte))}


def morceaux(nom: str, texte: str, valeurs: list[str]) -> list[tuple[str, str]]:
    """Fichiers à créer : (nom sans extension, texte).

    Les champs remplis sont insérés dans le texte. Autour des champs vides, l'annonce est découpée en
    morceaux fixes (ROB_005_1, ROB_005_2…), que le serveur vocal complète pendant l'appel.
    """
    restantes = iter(valeurs)
    texte = _CHAMP.sub(lambda m: next(restantes, "").strip() or "\0", texte)
    if "\0" not in texte:
        return [(nom, texte)]
    fixes = [re.sub(r"^[\s,;:.!?]+", "", f).strip() for f in texte.split("\0")]
    fixes = [f for f in fixes if re.search(r"\w", f)]
    return [(f"{nom}_{i}", f) for i, f in enumerate(fixes, 1)]


def en_telephonique(wav: bytes) -> tuple[bytes, float]:
    """Convertit en WAV 8 kHz mono 16 bits, à volume constant. Renvoie aussi la durée en secondes."""
    son, taux = sf.read(io.BytesIO(wav), dtype="float32")
    longueur = round(len(son) * TAUX / taux)
    # Rééchantillonne en coupant les fréquences au-delà de 4 kHz, sans quoi elles créeraient des parasites.
    # Le silence ajouté évite que la fin du son déborde sur le début.
    marge = taux // 10
    spectre = np.fft.rfft(np.concatenate([son, np.zeros(marge, dtype=np.float32)]))
    total = round((len(son) + marge) * TAUX / taux)
    spectre = spectre[:total // 2 + 1]
    pente = np.linspace(0, 4000, len(spectre))
    spectre = spectre * np.clip((3950 - pente) / 250, 0, 1)
    son = np.fft.irfft(spectre, total)[:longueur] * TAUX / taux
    parole = son[np.abs(son) > 0.01]
    if len(parole):
        gain = min(VOLUME / np.sqrt(np.mean(parole ** 2)), 0.95 / np.abs(son).max())
        son = son * gain
    sortie = io.BytesIO()
    sf.write(sortie, son, TAUX, format="WAV", subtype="PCM_16")
    return sortie.getvalue(), longueur / TAUX


def synthetiser(textes: list[str], voix: str, vitesse: float, suivi: moteur.Suivi) -> list[tuple[bytes, float]]:
    total = sum(map(len, textes))
    sons = []
    faits = 0
    for texte in textes:
        etape = suivi.etape(faits / total, len(texte) / total)
        sons.append(en_telephonique(moteur.synthetiser(texte, voix, vitesse, "wav", etape, pause=PAUSE)))
        faits += len(texte)
    return sons


def en_zip(fichiers: dict[str, bytes]) -> bytes:
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as archive:
        for nom, contenu in fichiers.items():
            archive.writestr(nom, contenu)
    return sortie.getvalue()
