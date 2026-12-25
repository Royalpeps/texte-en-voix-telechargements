"""Joue une vraie mise à jour avec l'archive construite : python paquet/verifier_maj.py

L'application de l'archive est installée dans un dossier temporaire, puis se met à jour depuis un faux GitHub.
"""
import http.server
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import maj

PORT = 8766
ENTETE = {"X-Application": "texte-en-voix"}
archive = Path(maj.FICHIERS[sys.platform]).resolve()


def echouer(message):
    if processus.poll() is None:
        processus.kill()
    journal = Path(tempfile.gettempdir()) / "texte-en-voix.log"
    if journal.exists():
        print("--- journal\n" + journal.read_text(encoding="utf-8", errors="replace"))
    sys.exit(message)


def appeler(chemin, donnees=None):
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{chemin}", donnees, ENTETE), timeout=20) as r:
        return json.load(r)


def attendre(quoi, condition, secondes=300):
    fin = time.monotonic() + secondes
    while time.monotonic() < fin:
        try:
            if resultat := condition():
                print("ok", quoi, flush=True)
                return resultat
        except OSError:
            pass
        time.sleep(0.5)
    echouer(f"Trop long : {quoi}")


class FauxGitHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        if self.path.endswith("version.json"):
            self.wfile.write(annonce)
        else:
            with open(archive, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 20)

    def log_message(self, *a):
        pass


with open(archive, "rb") as f:
    fichier = {"taille": archive.stat().st_size, "sha256": hashlib.file_digest(f, "sha256").hexdigest()}
annonce = json.dumps({"version": "99.0.0", "fichiers": {maj.FICHIERS[sys.platform]: fichier}}).encode()
serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxGitHub)
threading.Thread(target=serveur.serve_forever, daemon=True).start()

base = Path(tempfile.mkdtemp(prefix="maj ")).resolve()
extraite = maj.extraire(archive, base)
app = base / extraite.name
extraite.rename(app)
marque = app / "ancienne.txt"  # disparaît avec l'ancienne version
marque.touch()

processus = subprocess.Popen([str(maj._executable(app))], cwd=tempfile.gettempdir(), env={
    **os.environ, "TEXTE_EN_VOIX_PORT": str(PORT), "TEXTE_EN_VOIX_MAJ": f"http://127.0.0.1:{serveur.server_port}"})
attendre("ancienne version démarrée", lambda: appeler("/api/config"))
assert appeler("/api/maj")["etape"] == "disponible"
appeler("/api/maj", b"")


def prete():
    etat = appeler("/api/maj")
    if etat["erreur"]:
        echouer(etat["erreur"])
    return etat["etape"] == "prete"


attendre("nouvelle version téléchargée et préparée", prete)
appeler("/api/maj", b"")
attendre("ancienne version fermée", lambda: processus.poll() is not None)
attendre("nouvelle version démarrée", lambda: not marque.exists() and appeler("/api/config"))
attendre("dossier de travail effacé", lambda: not (base / maj.ZONE).exists())
appeler("/api/quitter", b"")
time.sleep(3)
shutil.rmtree(base, ignore_errors=True)
print("Mise à jour vérifiée.")
