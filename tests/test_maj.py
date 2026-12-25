import hashlib
import http.server
import json
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as application
import maj
from test_app import client

WINDOWS = sys.platform == "win32"
NOM = maj.FICHIERS["linux"]


@pytest.fixture(autouse=True)
def etat_neuf(monkeypatch):
    monkeypatch.setattr(maj, "etat", maj.Etat())
    monkeypatch.setattr(maj, "_offre", {})


@pytest.fixture
def site(tmp_path, monkeypatch):
    """Un faux GitHub sur cet ordinateur."""
    racine = tmp_path / "site"
    (racine / "latest/download").mkdir(parents=True)

    class Muet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a):
            super().__init__(*a, directory=racine)

        def log_message(self, *a):
            pass
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Muet)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    monkeypatch.setenv("TEXTE_EN_VOIX_MAJ", f"http://127.0.0.1:{serveur.server_port}")
    monkeypatch.setitem(maj.FICHIERS, sys.platform, NOM)
    yield racine
    serveur.shutdown()


def publier(site, contenu=b"archive", version="99.0.0", **champs):
    (site / f"download/v{version}").mkdir(parents=True, exist_ok=True)
    (site / f"download/v{version}" / NOM).write_bytes(contenu)
    fichier = {"taille": len(contenu), "sha256": hashlib.sha256(contenu).hexdigest(), **champs}
    (site / "latest/download/version.json").write_text(json.dumps({"version": version, "fichiers": {NOM: fichier}}))


@pytest.mark.parametrize("version, proposee", [("99.0.0", True), (maj.VERSION, False), ("0.9.9", False), ("1.10.0", True), ("../x", False), (3, False)])
def test_chercher(site, version, proposee):
    (site / "latest/download/version.json").write_text(json.dumps(
        {"version": version, "fichiers": {NOM: {"taille": 1, "sha256": "a"}}}))
    maj.chercher()
    assert (maj.etat.etape == "disponible") == proposee


def test_sans_connexion(monkeypatch):
    monkeypatch.setenv("TEXTE_EN_VOIX_MAJ", "http://127.0.0.1:9")
    maj.chercher()
    assert maj.etat == maj.Etat()


def test_adresse_de_test_limitee_a_cet_ordinateur(monkeypatch):
    for adresse in ("https://exemple.fr", "http://127.0.0.1.exemple.fr:80", "http://127.0.0.1:80/x"):
        monkeypatch.setenv("TEXTE_EN_VOIX_MAJ", adresse)
        assert maj._source() == f"https://github.com/{maj.DEPOT}/releases"


def test_routes(monkeypatch):
    assert client.get("/api/maj").json()["etape"] == "rien"
    entete = {"X-Application": "texte-en-voix"}
    assert client.post("/api/maj", headers=entete).status_code == 403  # pas une application empaquetée
    monkeypatch.setattr(application, "EMPAQUETEE", True)
    assert client.post("/api/maj").status_code == 403
    assert client.post("/api/maj", headers=entete).status_code == 409  # rien à installer


@pytest.mark.parametrize("champs, message", [({"sha256": "0" * 64}, "abîmé"), ({"taille": 3}, "abîmé"), ({"taille": 10 ** 15}, "libres")])
def test_un_mauvais_fichier_ne_touche_a_rien(site, tmp_path, champs, message):
    publier(site, **champs)
    maj.chercher()
    app = tmp_path / "Texte en voix.app"
    app.mkdir()
    maj._mettre_a_jour(app)
    assert maj.etat.etape == "disponible" and message in maj.etat.erreur
    assert app.is_dir() and not (tmp_path / maj.ZONE).exists()


def test_preparer_puis_redemarrer(site, tmp_path, monkeypatch):
    monkeypatch.setattr(maj, "_executable", lambda app: app / "lancer.cmd")
    monkeypatch.setattr(maj, "_signature", lambda app: None)
    fausse_application(tmp_path / "neuve" / "Texte en voix", "nouvelle", True)
    with tarfile.open(tmp_path / "a.tar.gz", "w:gz") as t:
        t.add(tmp_path / "neuve" / "Texte en voix", "Texte en voix")
    publier(site, (tmp_path / "a.tar.gz").read_bytes())
    maj.chercher()
    app = tmp_path / "Texte en voix.app"
    app.mkdir()
    with pytest.raises(maj.Impossible):
        maj.redemarrer(None)
    maj._mettre_a_jour(app)
    assert maj.etat == maj.Etat("prete", "99.0.0", 1.0)
    monkeypatch.setattr(maj, "installee", lambda: app)
    echanges, ferme = [], threading.Event()
    monkeypatch.setattr(maj, "relayer", lambda *a: echanges.append(a))
    maj.redemarrer(ferme.set)
    zone = tmp_path / maj.ZONE
    assert echanges == [(app, zone / "n" / "Texte en voix", zone)] and (zone / maj.TEMOIN).exists()
    assert ferme.wait(5) and maj.etat.etape == "redemarrage"


def test_les_restes_sont_effaces(tmp_path, monkeypatch):
    monkeypatch.setattr(maj, "installee", lambda: tmp_path / "app")
    (tmp_path / maj.ZONE).mkdir()
    maj.nettoyer()
    assert not (tmp_path / maj.ZONE).exists() and not maj.etat.erreur


def test_archive_sans_application(tmp_path):
    archive = tmp_path / NOM
    with tarfile.open(archive, "w:gz") as t:
        t.add(Path(__file__).parent, "autre", filter=lambda i: i if i.isdir() else None)
    with pytest.raises(maj.Impossible):
        maj.extraire(archive, tmp_path)


def test_nettoyer_garde_une_mise_a_jour_en_attente(tmp_path, monkeypatch):
    monkeypatch.setattr(maj, "installee", lambda: tmp_path / "app")
    (tmp_path / maj.ZONE).mkdir()
    (tmp_path / maj.ZONE / maj.TEMOIN).touch()
    maj.nettoyer()
    assert (tmp_path / maj.ZONE / maj.TEMOIN).exists()
    maj.confirmer()
    assert not (tmp_path / maj.ZONE / maj.TEMOIN).exists() and (tmp_path / maj.ZONE).exists()


def fausse_application(dossier: Path, version: str, demarre: bool) -> None:
    """Un exécutable qui note sa version, et signale son démarrage comme le fait la vraie application."""
    dossier.mkdir(parents=True)
    if WINDOWS:
        (dossier / "lancer.cmd").write_text(
            f'@echo {version}>>"%~dp0..\\journal"\r\n' + ('@del "%~dp0..\\zone\\en-attente"\r\n' if demarre else ""))
    else:
        executable = dossier / "lancer.cmd"
        # Sans démarrer, elle reste bloquée sous son propre nom : le script doit la fermer.
        executable.write_text(f'#!/bin/bash\necho {version} >> "$(dirname "$0")/../journal"\n'
                              + ('rm -f "$(dirname "$0")/../zone/en-attente"\n' if demarre else 'exec -a "$0" sleep 60\n'))
        executable.chmod(0o755)
    (dossier / "version").write_text(version)


@pytest.mark.parametrize("demarre", [True, False])
def test_echange(tmp_path, monkeypatch, demarre):
    monkeypatch.setattr(maj, "_executable", lambda app: app / "lancer.cmd")
    base = tmp_path / "Mes applis é"
    app, zone = base / "Texte en voix", base / "zone"
    fausse_application(app, "ancienne", True)
    fausse_application(zone / "n" / "Texte en voix", "nouvelle", demarre)
    (zone / maj.TEMOIN).touch()
    en_cours = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    script = maj.relayer(app, zone / "n" / "Texte en voix", zone, delai=3, pid=en_cours.pid)
    if not WINDOWS:
        time.sleep(.7)
        assert (app / "version").read_text() == "ancienne"  # attend la fermeture
    en_cours.wait()
    assert script.wait(60) == 0 or not demarre
    attendu = ["nouvelle"] if demarre else ["nouvelle", "ancienne"]
    fin = time.monotonic() + 30  # l'application relancée démarre après la fin du script, parfois lentement
    while (journal := (base / "journal").read_text().split()) != attendu and time.monotonic() < fin:
        time.sleep(.2)
    assert journal == attendu
    if demarre:
        assert (app / "version").read_text() == "nouvelle"
        assert not zone.exists()
    else:
        assert (app / "version").read_text() == "ancienne"
        if not WINDOWS:
            assert f"{app}/" not in subprocess.run(["ps", "-axwwo", "command="], capture_output=True, text=True).stdout
        monkeypatch.setattr(maj, "ZONE", "zone")
        monkeypatch.setattr(maj, "installee", lambda: app)
        maj.nettoyer()
        assert "ancienne version" in maj.etat.erreur and not zone.exists()


def test_annoncer(tmp_path):
    for nom in set(maj.FICHIERS.values()):
        (tmp_path / nom).write_bytes(b"abc")
    maj.annoncer(maj.VERSION, tmp_path)
    annonce = json.loads((tmp_path / "version.json").read_text())
    assert annonce["version"] == maj.VERSION
    assert annonce["fichiers"][NOM] == {"taille": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}
    with pytest.raises(SystemExit):
        maj.annoncer("0.0.1", tmp_path)
