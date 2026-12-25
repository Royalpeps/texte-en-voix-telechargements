"""Lance l'application empaquetée et fait parler chaque moteur : python paquet/verifier.py <exécutable>"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORT = 8765
ADRESSE = f"http://127.0.0.1:{PORT}"


def appeler(chemin, corps=None, entetes=None):
    donnees = None if corps is None else json.dumps(corps).encode()
    requete = urllib.request.Request(ADRESSE + chemin, donnees, {"Content-Type": "application/json", **(entetes or {})})
    with urllib.request.urlopen(requete, timeout=180) as reponse:
        return reponse.read()


# Loin du projet et hors ligne pour les modèles : le paquet doit se suffire à lui-même.
env = {**os.environ, "TEXTE_EN_VOIX_PORT": str(PORT), "HF_HUB_OFFLINE": "1"}
processus = subprocess.Popen([str(Path(sys.argv[1]).resolve())], env=env, cwd=tempfile.gettempdir())
try:
    for _ in range(240):
        try:
            config = json.loads(appeler("/api/config"))
            break
        except OSError:
            if processus.poll() is not None:
                sys.exit(f"L'application s'est arrêtée (code {processus.returncode}).")
            time.sleep(0.5)
    else:
        sys.exit("L'application ne répond pas.")
    print(len(config["voix"]), "voix")
    for voix in ("siwis", "pierre", "supertonic-f1", "estelle", "jean"):
        for format, debut in (("wav", b"RIFF"), ("mp3", b"")):
            audio = appeler("/api/synthese", {"texte": "Bonjour, il est 9 h 30.", "voix": voix, "format": format})
            assert len(audio) > 5000 and audio.startswith(debut), (voix, format, len(audio))
        print("ok", voix, flush=True)
    for musique in config["musiques"]:
        assert appeler(f"/api/musiques/{musique['id']}").startswith(b"RIFF"), musique
    print(len(config["musiques"]), "musiques")
    appeler("/api/quitter", {}, {"X-Application": "texte-en-voix"})
    assert processus.wait(30) == 0
    print("Paquet vérifié.")
finally:
    if processus.poll() is None:
        processus.kill()
    journal = Path(tempfile.gettempdir()) / "texte-en-voix.log"
    if journal.exists():
        print("--- journal\n" + journal.read_text(encoding="utf-8", errors="replace"))
