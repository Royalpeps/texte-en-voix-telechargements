"""Mise à jour de l'application empaquetée, à la demande de l'utilisateur.

La nouvelle version est téléchargée, vérifiée et préparée à côté de l'application, puis un petit script prend le
relais : il attend la fermeture, échange les deux versions et relance. Si la nouvelle ne démarre pas, il remet
l'ancienne. Seul le numéro de la dernière version est demandé à Internet, au lancement.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests

VERSION = "1.2.1"
DEPOT = "Royalpeps/texte-en-voix-telechargements"
PAGE = f"https://github.com/{DEPOT}/releases/latest"
FICHIERS = {
    "darwin": "texte-en-voix-macos-apple-silicon.tar.gz",  # le .dmg ne sert qu'à la première installation
    "win32": "texte-en-voix-windows.zip",
    "linux": "texte-en-voix-linux-x86_64.tar.gz",
}
ZONE = ".texte-en-voix-maj"  # dossier de travail, à côté de l'application pour que l'échange soit immédiat
TEMOIN = "en-attente"  # effacé par la nouvelle version quand elle a démarré
ECHEC = "echec"  # laissé par le script quand il a remis l'ancienne version
DELAI = 300  # secondes laissées à la nouvelle version pour démarrer


class Impossible(Exception):
    """La mise à jour ne peut pas se faire ; le message est montré à l'utilisateur."""


@dataclass
class Etat:
    etape: str = "rien"  # rien, disponible, telechargement, installation, prete, redemarrage
    version: str = ""
    fraction: float = 0.0
    erreur: str = ""


etat = Etat()
_verrou = threading.Lock()
_offre: dict = {}
_prete: list[Path] = []  # la nouvelle version, une fois préparée


def _source() -> str:
    # Adresse de remplacement pour les tests, limitée à cet ordinateur.
    essai = os.environ.get("TEXTE_EN_VOIX_MAJ", "")
    return essai if re.fullmatch(r"http://127\.0\.0\.1:\d+", essai) else f"https://github.com/{DEPOT}/releases"


def numero(version: str) -> tuple[int, ...]:
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+){1,3}", version):
        raise ValueError("Numéro de version illisible.")
    return tuple(map(int, version.split(".")))


def installee() -> Path:
    """L'application elle-même : « Texte en voix.app » sur Mac, le dossier de l'exécutable ailleurs."""
    executable = Path(sys.executable).resolve()
    return executable.parents[2] if sys.platform == "darwin" else executable.parent


def chercher() -> None:
    """Note dans `etat` la version proposée. Sans connexion, rien ne change."""
    if etat.etape != "rien":
        return
    try:
        r = requests.get(f"{_source()}/latest/download/version.json", timeout=8)
        r.raise_for_status()
        annonce = r.json()
        fichier = annonce["fichiers"][FICHIERS[sys.platform]]
        if numero(annonce["version"]) <= numero(VERSION):
            return
        offre = {"version": annonce["version"], "taille": int(fichier["taille"]), "sha256": str(fichier["sha256"])}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return
    with _verrou:
        if etat.etape == "rien":
            _offre.update(offre)
            etat.version, etat.etape = offre["version"], "disponible"


def lancer() -> None:
    """Télécharge et prépare la mise à jour en arrière-plan. Elle attend ensuite `redemarrer`."""
    with _verrou:
        if etat.etape != "disponible":
            raise Impossible("Aucune mise à jour à installer.")
        etat.etape, etat.fraction, etat.erreur = "telechargement", 0.0, ""
    threading.Thread(target=_mettre_a_jour, args=(installee(),), daemon=True).start()


def _mettre_a_jour(app: Path) -> None:
    zone = app.parent / ZONE
    try:
        _verifier_emplacement(app)
        shutil.rmtree(zone, ignore_errors=True)
        zone.mkdir()
        archive = telecharger(zone)
        etat.etape = "installation"
        _prete[:] = [extraire(archive, zone)]
        archive.unlink()
    except Exception as erreur:
        print(f"Mise à jour impossible : {erreur!r}", flush=True)
        shutil.rmtree(zone, ignore_errors=True)
        etat.erreur = str(erreur) if isinstance(erreur, Impossible) else "La mise à jour n'a pas pu être installée."
        etat.etape = "disponible"
        return
    etat.etape = "prete"


def redemarrer(quitter) -> None:
    """Confie l'échange au script, puis appelle `quitter`."""
    with _verrou:
        if etat.etape != "prete":
            raise Impossible("La mise à jour n'est pas prête.")
        app = installee()
        zone = app.parent / ZONE
        try:
            (zone / TEMOIN).touch()
            relayer(app, _prete[0], zone)
        except OSError:
            raise Impossible("L'application n'a pas pu redémarrer.")
        etat.etape = "redemarrage"
    threading.Timer(1.5, quitter).start()  # la page a le temps de l'afficher


def _verifier_emplacement(app: Path) -> None:
    if sys.platform == "darwin" and (app.suffix != ".app" or "/AppTranslocation/" in str(app) or app.is_relative_to("/Volumes")):
        raise Impossible("Glisse d'abord Texte en voix dans le dossier Applications, puis relance-la.")
    try:
        with tempfile.TemporaryFile(dir=app.parent):
            pass
    except OSError:
        raise Impossible("L'application n'a pas le droit de se remplacer dans ce dossier.")
    # L'archive et la version décompressée, environ trois fois plus grosse.
    if shutil.disk_usage(app.parent).free < 4.5 * _offre["taille"]:
        raise Impossible(f"Il faut {4.5 * _offre['taille'] / 1e9:.0f} Go libres pour la mise à jour.")


def telecharger(zone: Path) -> Path:
    nom = FICHIERS[sys.platform]
    archive, empreinte, recu = zone / nom, hashlib.sha256(), 0
    try:
        with requests.get(f"{_source()}/download/v{_offre['version']}/{nom}", stream=True, timeout=30) as r:
            r.raise_for_status()
            with open(archive, "wb") as f:
                for bloc in r.iter_content(1 << 20):
                    recu += len(bloc)
                    if recu > _offre["taille"]:
                        break
                    empreinte.update(bloc)
                    f.write(bloc)
                    etat.fraction = recu / _offre["taille"]
    except requests.RequestException:
        raise Impossible("Le téléchargement a été interrompu. Vérifie ta connexion, puis réessaie.")
    if recu != _offre["taille"] or empreinte.hexdigest() != _offre["sha256"]:
        raise Impossible("Le fichier reçu est abîmé. Réessaie.")
    return archive


def extraire(archive: Path, zone: Path) -> Path:
    """Décompresse la nouvelle version et renvoie son dossier."""
    dossier = zone / "n"  # nom court : Windows limite la longueur des chemins
    dossier.mkdir()
    if sys.platform == "darwin":
        _commande("/usr/bin/tar", "-xzf", archive, "-C", dossier)  # garde les signatures rangées dans les attributs
    elif archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(f"\\\\?\\{dossier.resolve()}" if sys.platform == "win32" else dossier)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dossier, filter="data")
    contenu = [d for d in dossier.iterdir() if d.is_dir()]
    if len(contenu) != 1 or not _executable(contenu[0]).is_file():
        raise Impossible("Le fichier reçu ne contient pas l'application.")
    _signature(contenu[0])
    return contenu[0]


def _signature(app: Path) -> None:
    if sys.platform == "darwin":
        _commande("/usr/bin/codesign", "--verify", "--deep", app)


def _commande(*arguments) -> None:
    r = subprocess.run(arguments, capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise RuntimeError(f"{arguments[0]} : code {r.returncode}, {r.stderr.strip()[-500:]}")


def _executable(app: Path) -> Path:
    if sys.platform == "darwin":
        return app / "Contents" / "MacOS" / "Texte en voix"
    return app / ("Texte en voix.exe" if sys.platform == "win32" else "texte-en-voix")


def _environnement() -> dict[str, str]:
    """Celui de l'utilisateur, sans les réglages que le paquet ajoute pour lui-même."""
    env = {n: v for n, v in os.environ.items() if not n.startswith(("_PYI", "_MEI"))}
    for nom in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        env.pop(nom, None)
        if origine := env.pop(f"{nom}_ORIG", None):
            env[nom] = origine
    return env | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}


# $1 processus à attendre, $2 application, $3 nouvelle version, $4 zone, $5 exécutable, $6 délai
SCRIPT_SH = r"""#!/bin/sh
lancer() {
  case "$app" in
    *.app)
      if [ -n "$TEXTE_EN_VOIX_PORT" ]; then
        open -n --env TEXTE_EN_VOIX_PORT="$TEXTE_EN_VOIX_PORT" --env HOME="$HOME" "$app"
      else open -n "$app"; fi ;;
    *) nohup "$executable" >/dev/null 2>&1 & ;;
  esac
}
pid=$1 app=$2 nouvelle=$3 zone=$4 executable=$5 delai=$6
while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
if mv "$app" "$zone/ancienne"; then
  if mv "$nouvelle" "$app"; then
    lancer
    i=0
    while [ -e "$zone/en-attente" ] && [ "$i" -lt "$delai" ]; do sleep 1; i=$((i + 1)); done
    if [ ! -e "$zone/en-attente" ]; then rm -rf "$zone" "$0"; exit 0; fi
    # Seulement les programmes lances depuis l'application : ce script la cite aussi dans ses arguments.
    ps -axwwo pid=,command= | while read -r p commande; do
      case "$commande" in "$app/"*) kill -9 "$p" ;; esac
    done
    sleep 1
    mv "$app" "$zone/refusee"
  fi
  mv "$zone/ancienne" "$app"
fi
mv "$zone/en-attente" "$zone/echec"
lancer
rm -f "$0"
"""

# Sans accent : Windows PowerShell lirait mal le fichier.
SCRIPT_PS1 = r"""param([int]$ProcessusId, [string]$App, [string]$Nouvelle, [string]$Zone, [string]$Executable, [int]$Delai)
$ErrorActionPreference = 'Stop'
function Deplacer($de, $vers) {
  # Un antivirus ou un processus qui se termine peut retenir le dossier quelques secondes.
  for ($i = 0; $i -lt 60; $i++) {
    try { [IO.Directory]::Move($de, $vers); return $true } catch { Start-Sleep -Milliseconds 500 }
  }
  return $false
}
function Lancer { Start-Process -FilePath $Executable -WorkingDirectory $env:TEMP }
function Effacer($dossier) { & cmd.exe /d /c rmdir /s /q "\\?\$dossier" 2>$null }
$ErrorActionPreference = 'Continue'
Wait-Process -Id $ProcessusId -ErrorAction SilentlyContinue
$temoin = Join-Path $Zone 'en-attente'
$ancienne = Join-Path $Zone 'ancienne'
if (Deplacer $App $ancienne) {
  if (Deplacer $Nouvelle $App) {
    try { Lancer } catch { }
    for ($i = 0; ($i -lt $Delai) -and (Test-Path -LiteralPath $temoin); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Test-Path -LiteralPath $temoin)) {
      Effacer $Zone
      Remove-Item -LiteralPath $PSCommandPath
      exit 0
    }
    Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$App\") } | Stop-Process -Force
    [void](Deplacer $App (Join-Path $Zone 'refusee'))
  }
  [void](Deplacer $ancienne $App)
}
Rename-Item -LiteralPath $temoin -NewName 'echec'
Lancer
Remove-Item -LiteralPath $PSCommandPath
"""


def relayer(app: Path, nouvelle: Path, zone: Path, delai: int = DELAI, pid: int | None = None) -> subprocess.Popen:
    """Démarre le script qui fera l'échange une fois l'application fermée."""
    windows = sys.platform == "win32"
    descripteur, script = tempfile.mkstemp(".ps1" if windows else ".sh", "texte-en-voix-")
    with os.fdopen(descripteur, "w", encoding="ascii") as f:
        f.write(SCRIPT_PS1 if windows else SCRIPT_SH)
    commande = (["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"] if windows else ["/bin/sh"])
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if windows
               else {"start_new_session": True})
    return subprocess.Popen(
        [*commande, script, str(pid or os.getpid()), str(app), str(nouvelle), str(zone), str(_executable(app)), str(delai)],
        cwd=tempfile.gettempdir(), env=_environnement(),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)


def nettoyer() -> None:
    """Avant l'ouverture : efface les restes d'une mise à jour, et explique si l'ancienne version a été remise."""
    zone = installee().parent / ZONE
    if (zone / ECHEC).exists():
        etat.erreur = "La mise à jour n'a pas fonctionné : ton ancienne version a été remise."
    if not (zone / TEMOIN).exists():
        shutil.rmtree(zone, ignore_errors=True)


def confirmer() -> None:
    """Une fois l'application ouverte : signale au script que cette version fonctionne. Il efface le reste."""
    (installee().parent / ZONE / TEMOIN).unlink(missing_ok=True)


def annoncer(version: str, dossier: Path) -> None:
    """Écrit version.json, que les applications consultent : python maj.py <version> <dossier des archives>"""
    if version != VERSION:
        sys.exit(f"Le tag annonce {version}, mais maj.py contient {VERSION}.")
    fichiers = {}
    for nom in FICHIERS.values():
        with open(dossier / nom, "rb") as f:
            fichiers[nom] = {"taille": (dossier / nom).stat().st_size, "sha256": hashlib.file_digest(f, "sha256").hexdigest()}
    (dossier / "version.json").write_text(json.dumps({"version": version, "fichiers": fichiers}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    annoncer(sys.argv[1].removeprefix("v"), Path(sys.argv[2]))
