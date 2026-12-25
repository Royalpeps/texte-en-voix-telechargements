"""Installe ce qu'il faut (la première fois), puis ouvre l'application.

Certaines dépendances n'existent pas pour les versions de Python les plus récentes. L'application
utilise donc son propre Python, téléchargé par uv dans ce dossier, et pas celui de l'ordinateur.
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

VERSION_PYTHON = "3.13"
UV = "uv==0.14.0"

ICI = Path(__file__).resolve().parent
OUTILS = ICI / ".outils"
VENV = ICI / ".venv"
TEMOIN = VENV / "installation-complete.txt"


def python_de(environnement: Path) -> str:
    return str(environnement / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


def installer() -> None:
    venv.create(OUTILS, with_pip=True, clear=True)
    subprocess.check_call(
        [python_de(OUTILS), "-m", "pip", "install", "-q", "--disable-pip-version-check", UV]
    )
    uv = [python_de(OUTILS), "-m", "uv", "--no-config", "--quiet"]
    env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(ICI / ".python")}
    subprocess.check_call(
        uv + ["venv", "--clear", "--managed-python", "--python", VERSION_PYTHON, str(VENV)], env=env
    )
    subprocess.check_call(
        uv + ["pip", "install", "--only-binary", ":all:", "--python", python_de(VENV),
              "-r", str(ICI / "requirements.txt")],
        env=env,
    )


def main() -> int:
    if sys.version_info < (3, 9):
        print("Python 3.9 ou plus récent est nécessaire : https://www.python.org/downloads/")
        return 1
    # Le chemin en fait partie : si le dossier est déplacé, il faut réinstaller.
    voulu = "\n".join([VERSION_PYTHON, str(ICI), (ICI / "requirements.txt").read_text(encoding="utf-8")])
    try:
        if not TEMOIN.exists() or TEMOIN.read_text(encoding="utf-8") != voulu:
            print("Première installation, quelques minutes au maximum…", flush=True)
            installer()
            TEMOIN.write_text(voulu, encoding="utf-8")
        return subprocess.call([python_de(VENV), str(ICI / "app.py")], cwd=ICI)
    except subprocess.CalledProcessError:
        print("\nL'installation a échoué. Vérifie ta connexion Internet, puis réessaie.")
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
