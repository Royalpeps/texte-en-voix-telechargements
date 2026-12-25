"""Dictionnaire personnel : comment lire un nom, une marque ou un sigle que les voix prononcent mal.

Il est enregistré dans le dossier de l'utilisateur, pour survivre aux mises à jour de l'application.
"""
import json
import os
import re
import sys
from pathlib import Path


def fichier() -> Path:
    if sys.platform == "darwin":
        dossier = Path.home() / "Library" / "Application Support" / "Texte en voix"
    elif sys.platform == "win32":
        dossier = Path(os.environ.get("APPDATA") or Path.home()) / "Texte en voix"
    else:
        dossier = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "texte-en-voix"
    return dossier / "prononciations.json"


def lire() -> dict[str, str]:
    """Renvoie {mot: lecture}. Un fichier absent ou illisible n'empêche pas l'application de fonctionner."""
    try:
        contenu = json.loads(fichier().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(contenu, dict):
        return {}
    return {mot: lecture for mot, lecture in contenu.items() if mot.strip() and isinstance(lecture, str)}


def enregistrer(entrees: dict[str, str]) -> None:
    cible = fichier()
    cible.parent.mkdir(parents=True, exist_ok=True)
    # Écrit à côté puis remplace : une coupure ne laisse pas un dictionnaire à moitié écrit.
    provisoire = cible.with_suffix(".tmp")
    provisoire.write_text(json.dumps(entrees, ensure_ascii=False, indent=2), encoding="utf-8")
    provisoire.replace(cible)


def appliquer(texte: str, entrees: dict[str, str]) -> str:
    """Remplace les mots entiers. Un mot tout en majuscules (un sigle) ne remplace que les majuscules."""
    if not entrees:
        return texte
    mots = sorted(entrees, key=len, reverse=True)  # « Saint-Ouen » avant « Saint »
    motifs = [f"({re.escape(m)})" if m.isupper() else f"((?i:{re.escape(m)}))" for m in mots]
    # Un seul passage : une lecture n'est jamais remplacée à son tour.
    return re.sub(rf"(?<!\w)(?:{'|'.join(motifs)})(?!\w)", lambda m: entrees[mots[m.lastindex - 1]], texte)
