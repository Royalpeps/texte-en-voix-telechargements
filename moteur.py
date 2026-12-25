"""Téléchargement des voix et synthèse vocale."""
import hashlib
import io
import os
import re
import shutil
import tarfile
import tempfile
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import requests
import sherpa_onnx
import soundfile as sf
from piper_tts import PiperVoice, SynthesisConfig

import nombres
import sigles

DOSSIER_VOIX = Path(__file__).resolve().parent / "voices"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{}.tar.bz2"


@dataclass(frozen=True)
class Modele:
    archive: str
    sha256: str  # un fichier altéré ou incomplet est refusé
    fichiers: tuple[str, ...]


def _piper(nom: str, sha256: str) -> Modele:
    return Modele(f"vits-piper-{nom}", sha256, (f"{nom}.onnx", f"{nom}.onnx.json", "MODEL_CARD"))


@dataclass(frozen=True)
class Fichiers:
    """Modèle téléchargé fichier par fichier : nom -> (adresse, SHA-256)."""
    fichiers: dict[str, tuple[str, str]]


SUPERTONIC = "supertonic-3"
POCKET = "pocket-french"
_URL_POCKET = "https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/{}/languages/french/{}"
_VOIX_POCKET = "a7056f505a4a8ca72d8b5fb1440071d6f1a35739"
MODELES = {
    SUPERTONIC: Modele(
        "sherpa-onnx-supertonic-3-tts-int8-2026-05-11",
        "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427",
        ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx",
         "vocoder.int8.onnx", "tts.json", "unicode_indexer.bin", "voice.bin", "LICENSE"),
    ),
    POCKET: Fichiers({
        "model.safetensors": (
            _URL_POCKET.format("1e08e6a23401048648a9fdcfde2f89348215c2a7", "model.safetensors"),
            "56366cfed6c25bfcd3bf4c61e66e06efaf52e78a5d06e1dcade1c588495bc699"),
        "tokenizer.json": (
            _URL_POCKET.format("8843db76457a91db32077edf8dfcd1c0e3e755fd", "tokenizer.json"),
            "6211acffe9cb95172f71f0051f18e26ea305b2b32ea00b331ee976551c70887f"),
        "estelle.safetensors": (
            _URL_POCKET.format(_VOIX_POCKET, "embeddings/estelle.safetensors"),
            "d9efd55657f74ba9483caec23f9fd1d155e121b058feef86af3760d54ea8aa15"),
        "jean.safetensors": (
            _URL_POCKET.format(_VOIX_POCKET, "embeddings/jean.safetensors"),
            "698dd19a1a4e0ab59f7a82d245caa3130390d1d1d09d49d134c036069b2aceef"),
    }),
    "fr_FR-siwis-medium": _piper(
        "fr_FR-siwis-medium", "375909aa30842b3a4efa10b1beb1d761af792960ae6873b4d53889f96c66195b"),
    "fr_FR-upmc-medium": _piper(
        "fr_FR-upmc-medium", "e9830a331a16f6cc5ef3116a287065e015d3495c3f56b974889a266da7f89a7f"),
}

PAUSE_PHRASE = 0.25  # secondes
PAUSE_PARAGRAPHE = 0.6
ETAPES_SUPERTONIC = 8  # plus d'étapes : plus lent, sans gain mesuré sur la prononciation
PHRASE_MAX = 220  # caractères
VITESSE_MAX_SUPERTONIC = 1.2  # au-delà, certaines phrases sortent muettes


@dataclass(frozen=True)
class Voix:
    nom: str
    groupe: str
    modele: str
    locuteur: str | int | None = None


_NATURELLES = "Supertonic (plus lentes)"
_POCKET = "Pocket (assez rapides)"
_RAPIDES = "Piper (rapides)"
VOIX = {
    **{f"supertonic-f{n}": Voix(f"Femme {n}", _NATURELLES, SUPERTONIC, n - 1) for n in range(1, 6)},
    **{f"supertonic-h{n}": Voix(f"Homme {n}", _NATURELLES, SUPERTONIC, n + 4) for n in range(1, 6)},
    "estelle": Voix("Estelle (femme)", _POCKET, POCKET, "estelle"),
    "jean": Voix("Jean (homme)", _POCKET, POCKET, "jean"),
    "siwis": Voix("Siwis (femme)", _RAPIDES, "fr_FR-siwis-medium"),
    "jessica": Voix("Jessica (femme)", _RAPIDES, "fr_FR-upmc-medium", "jessica"),
    "pierre": Voix("Pierre (homme)", _RAPIDES, "fr_FR-upmc-medium", "pierre"),
}

_charges: dict = {}
_verrou = threading.Lock()


class TexteIllisible(ValueError):
    """Le texte ne contient rien de prononçable."""


class Annulee(Exception):
    """La génération a été arrêtée à la demande de l'utilisateur."""


class Suivi:
    """Avancement d'une génération (de 0 à 1), consultable et annulable depuis un autre fil."""

    def __init__(self) -> None:
        self.fraction = 0.0
        self._annulee = threading.Event()

    def etape(self, debut: float, part: float) -> "Suivi":
        """Suivi d'une partie du travail, reporté sur celui-ci et annulé avec lui."""
        return _Etape(self, debut, part)

    def annuler(self) -> None:
        self._annulee.set()

    def verifier(self) -> None:
        if self._annulee.is_set():
            raise Annulee


class _Etape(Suivi):
    def __init__(self, parent: Suivi, debut: float, part: float) -> None:
        self._parent, self._debut, self._part = parent, debut, part
        self._annulee = parent._annulee

    @property
    def fraction(self) -> float:
        return (self._parent.fraction - self._debut) / self._part

    @fraction.setter
    def fraction(self, valeur: float) -> None:
        self._parent.fraction = self._debut + valeur * self._part


def _telecharger(url: str, sha256: str, cible: Path) -> None:
    empreinte = hashlib.sha256()
    with requests.get(url, stream=True, timeout=60) as reponse:
        reponse.raise_for_status()
        with cible.open("wb") as f:
            for bloc in reponse.iter_content(1 << 20):
                f.write(bloc)
                empreinte.update(bloc)
    if empreinte.hexdigest() != sha256:
        raise RuntimeError(f"Le téléchargement {url} est corrompu, relance l'application.")


def installer_modele(modele: str) -> None:
    infos = MODELES[modele]
    cible = DOSSIER_VOIX / modele
    if cible.exists():
        return
    DOSSIER_VOIX.mkdir(exist_ok=True)
    print(f"Téléchargement de la voix {modele}…", flush=True)
    # Tout se passe dans un dossier temporaire : une coupure ne laisse pas de voix à moitié installée.
    with tempfile.TemporaryDirectory(dir=DOSSIER_VOIX) as tmp:
        pret = Path(tmp) / "pret"
        pret.mkdir()
        if isinstance(infos, Fichiers):
            for nom, (url, sha256) in infos.fichiers.items():
                _telecharger(url, sha256, pret / nom)
        else:
            archive = Path(tmp) / "voix.tar.bz2"
            _telecharger(URL.format(infos.archive), infos.sha256, archive)
            with tarfile.open(archive) as tar:
                for membre in tar:
                    nom = Path(membre.name).name
                    if membre.isfile() and nom in infos.fichiers:
                        with tar.extractfile(membre) as src, (pret / nom).open("wb") as dst:
                            shutil.copyfileobj(src, dst)
        pret.rename(cible)


def _charger(modele: str):
    if modele not in _charges:
        installer_modele(modele)
        dossier = DOSSIER_VOIX / modele
        if modele == SUPERTONIC:
            _charges[modele] = _charger_supertonic(dossier)
        elif modele == POCKET:
            _charges[modele] = Pocket(dossier)
        else:
            _charges[modele] = PiperVoice.load(dossier / f"{modele}.onnx")
    return _charges[modele]


def _charger_supertonic(dossier: Path) -> sherpa_onnx.OfflineTts:
    reseaux = sherpa_onnx.OfflineTtsSupertonicModelConfig(
        duration_predictor=str(dossier / "duration_predictor.int8.onnx"),
        text_encoder=str(dossier / "text_encoder.int8.onnx"),
        vector_estimator=str(dossier / "vector_estimator.int8.onnx"),
        vocoder=str(dossier / "vocoder.int8.onnx"),
        tts_json=str(dossier / "tts.json"),
        unicode_indexer=str(dossier / "unicode_indexer.bin"),
        voice_style=str(dossier / "voice.bin"),
    )
    coeurs = min(4, os.cpu_count() or 1)
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(supertonic=reseaux, num_threads=coeurs)))


class Pocket:
    def __init__(self, dossier: Path):
        # Importé ici : PyTorch est long à charger et ne sert qu'à ces voix.
        import pocket_tts
        import yaml

        # Mêmes réglages que le modèle français d'origine, mais avec les fichiers déjà téléchargés.
        origine = Path(pocket_tts.__file__).parent / "config" / "french.yaml"
        config = yaml.safe_load(origine.read_text(encoding="utf-8"))
        config["weights_path"] = str(dossier / "model.safetensors")
        config["flow_lm"]["lookup_table"]["tokenizer_path"] = str(dossier / "tokenizer.json")
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "french.yaml"
            chemin.write_text(yaml.safe_dump(config), encoding="utf-8")
            self._modele = pocket_tts.TTSModel.load_model(config=chemin)
        self.sample_rate = self._modele.sample_rate
        self._voix = {f.stem: self._modele.get_state_for_audio_prompt(f)
                      for f in dossier.glob("*.safetensors") if f.stem != "model"}

    def generer(self, phrase: str, voix: str) -> np.ndarray:
        return self._modele.generate_audio(self._voix[voix], phrase).numpy()


# Fin de phrase, sauf après une abréviation comme « M. » ou une initiale.
_FIN_DE_PHRASE = re.compile(r"(?<=[.!?…])(?<!\bM\.)(?<!\bMM\.)(?<!\bDr\.)(?<!\s[A-Z]\.)(?:\s*[»\"”)])*\s+(?=[^a-zà-ÿ\s])")


def decouper(paragraphe: str) -> list[str]:
    """Découpe en phrases : lues d'un bloc, Supertonic et Pocket en sautent ou en répètent des morceaux."""
    phrases = []
    debut = 0
    for fin in _FIN_DE_PHRASE.finditer(paragraphe):
        phrases.append(paragraphe[debut:fin.end()].strip())
        debut = fin.end()
    phrases.append(paragraphe[debut:].strip())
    morceaux = []
    for phrase in phrases:
        while len(phrase) > PHRASE_MAX:
            # De préférence après une ponctuation, sinon entre deux mots, sinon n'importe où.
            coupes = [m.end() for m in re.finditer(r"[,;:]\s", phrase[:PHRASE_MAX])]
            coupe = coupes[-1] if coupes else phrase.rfind(" ", 0, PHRASE_MAX) + 1
            coupe = coupe or PHRASE_MAX
            morceaux.append(phrase[:coupe].strip())
            phrase = phrase[coupe:]
        morceaux.append(phrase.strip())
    return [m for m in morceaux if re.search(r"\w", m)]


def accelerer(audio: np.ndarray, facteur: float, taux: int) -> np.ndarray:
    """Accélère (ou ralentit, si le facteur est inférieur à 1) sans changer la hauteur de la voix (méthode WSOLA)."""
    pas = int(0.02 * taux)
    marge = int(0.01 * taux)
    fenetre = np.hanning(2 * pas + 1)[:-1].astype(np.float32)
    if facteur == 1 or len(audio) < 4 * pas:
        return audio
    source = np.concatenate([audio, np.zeros(3 * pas + 2 * marge, dtype=np.float32)])
    trames = int(len(audio) / (pas * facteur))
    sortie = np.zeros((trames + 1) * pas, dtype=np.float32)
    position = 0
    for i in range(trames):
        if i:
            # Recolle là où l'onde prolonge le mieux la trame précédente.
            suite = source[position + pas:position + 3 * pas]
            debut = max(0, int(i * pas * facteur) - marge)
            zone = source[debut:debut + 2 * pas + 2 * marge]
            position = debut + int(np.correlate(zone[::2], suite[:len(suite) // 2 * 2:2], "valid").argmax()) * 2
        sortie[i * pas:(i + 2) * pas] += source[position:position + 2 * pas] * fenetre
    return sortie


def _sans_silence(generer: Callable[[], np.ndarray]) -> np.ndarray:
    for _ in range(3):  # le tirage est aléatoire : si la phrase sort muette, on recommence
        audio = np.asarray(generer(), dtype=np.float32)
        if len(audio) and np.abs(audio).max() > 0.02:
            break
    return audio


def detacher_lettres(texte: str) -> str:
    """Pour Piper, qui lit « I-E » d'un seul son (« ye ») : dans un sigle épelé, une espace suit I, J et Y.

    Il oublie aussi la liaison de « cent euros », écrite ici « cent teuros »."""
    texte = re.sub(r"\b([Cc]ent) h?((?:euro|an|eure)s)\b", r"\1 t\2", texte)
    return re.sub(r"\b([IJY])-(?=[A-Z]\b)", r"\1 ", texte)


def clarifier_fr(texte: str) -> str:
    """Pour Pocket : « F-R », la fin de presque toutes nos adresses, sort plus nettement écrit en mots.

    Les autres sigles gardent leurs traits d'union : « C-N-I-E-G » avec des virgules sonne haché."""
    return re.sub(r"\bpoint F-R\b", "point effe erre", texte)


def _lire(moteur, voix: Voix, paragraphe: str, vitesse: float) -> Iterator[tuple[np.ndarray, int]]:
    """Donne l'audio morceau par morceau, avec le nombre approximatif de caractères lus."""
    if voix.modele == SUPERTONIC:
        reglages = sherpa_onnx.GenerationConfig()
        reglages.sid = voix.locuteur
        reglages.speed = min(vitesse, VITESSE_MAX_SUPERTONIC)
        reglages.num_steps = ETAPES_SUPERTONIC
        reglages.extra = {"lang": "fr"}
        for phrase in decouper(paragraphe):
            audio = _sans_silence(lambda: moteur.generate(phrase, reglages).samples)
            yield accelerer(audio, vitesse / reglages.speed, moteur.sample_rate), len(phrase)
    elif voix.modele == POCKET:
        for phrase in decouper(clarifier_fr(paragraphe)):
            audio = _sans_silence(lambda: moteur.generer(phrase, voix.locuteur))
            yield accelerer(audio, vitesse, moteur.sample_rate), len(phrase)
    else:
        locuteur = moteur.config.speaker_id_map[voix.locuteur] if voix.locuteur else None
        reglages = SynthesisConfig(speaker_id=locuteur, length_scale=1 / vitesse)
        for phrase in moteur.synthesize(detacher_lettres(paragraphe), reglages):
            yield phrase.audio_int16_array, len(phrase.phonemes)


def synthetiser(texte: str, voix_id: str, vitesse: float = 1.0, format: str = "mp3",
                suivi: Suivi | None = None, pause: float = PAUSE_PHRASE) -> bytes:
    suivi = suivi or Suivi()
    voix = VOIX[voix_id]
    paragraphes = [p.strip() for p in nombres.en_lettres(sigles.preparer(texte)).splitlines() if p.strip()]
    total = sum(map(len, paragraphes))
    lus = 0  # caractères des paragraphes terminés
    with _verrou:  # une seule synthèse à la fois
        suivi.verifier()  # annulée pendant l'attente
        moteur = _charger(voix.modele)
        taux = moteur.sample_rate if voix.modele in (SUPERTONIC, POCKET) else moteur.config.sample_rate
        sortie = io.BytesIO()
        vide = True
        with sf.SoundFile(sortie, "w", taux, 1, format=format.upper()) as fichier:
            for paragraphe in paragraphes:
                premiere = True
                lus_ici = 0
                suivi.verifier()
                for audio, caracteres in _lire(moteur, voix, paragraphe, vitesse):
                    suivi.verifier()
                    lus_ici = min(lus_ici + caracteres, len(paragraphe))
                    suivi.fraction = (lus + lus_ici) / total
                    if not len(audio):
                        continue
                    if not vide:
                        silence = PAUSE_PARAGRAPHE if premiere else pause
                        fichier.write(np.zeros(int(silence * taux), dtype=np.int16))
                    fichier.write(audio)
                    vide = premiere = False
                lus += len(paragraphe)
                suivi.fraction = lus / total
    if vide:
        raise TexteIllisible("Ce texte ne contient rien à lire.")
    return sortie.getvalue()
