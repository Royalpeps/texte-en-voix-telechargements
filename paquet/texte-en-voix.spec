# Construit l'application autonome : pyinstaller paquet/texte-en-voix.spec
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

RACINE = Path(SPECPATH).parent
VERSION = re.search(r'^VERSION = "(.+)"', (RACINE / "maj.py").read_text(encoding="utf-8"), re.M)[1]
NOM = "Texte en voix" if sys.platform != "linux" else "texte-en-voix"
ICONE = str(RACINE / "paquet" / "icone.png")

datas = [(str(RACINE / "static"), "static"), (str(RACINE / "voices"), "voices"),
         (str(RACINE / "musiques"), "musiques"), (str(RACINE / "README.md"), "."), (str(RACINE / "LICENSE"), ".")]
binaries, hiddenimports = [], []
for module in ("piper_tts", "pocket_tts", "sherpa_onnx", "soundfile"):
    d, b, h = collect_all(module)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis([str(RACINE / "app.py")], pathex=[str(RACINE)], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports, excludes=["tkinter", "pytest", "matplotlib", "IPython"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=NOM, console=sys.platform == "linux", icon=ICONE)
dossier = COLLECT(exe, a.binaries, a.datas, name=NOM)
if sys.platform == "darwin":
    BUNDLE(dossier, name=f"{NOM}.app", icon=ICONE, bundle_identifier="local.texte-en-voix", version=VERSION,
           info_plist={"NSHighResolutionCapable": True, "CFBundleDevelopmentRegion": "fr",
                       "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})
