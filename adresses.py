"""Écrit les adresses web et e-mail comme on les dit : « www.cnieg.fr » devient
« trois double vé point C-N-I-E-G point F-R »."""
import re

import sigles

_CONNUES = "fr|com|org|net|eu|info|io|be|ch|gp|mq|nc|pf|paris|bzh"
_FIN = r"(?![\w@-])"
_NOM = r"(?:[^\W_](?:[\w-]*[^\W_])?\.)+"
# Sans « www » ni « https », seules les extensions connues comptent : « app.py » n'est pas une adresse.
_SITE = re.compile(
    rf"(?<![\w@./-])(?:(?:https?://(?=[^\W_])|(?=www\.)){_NOM}[a-z]{{2,}}|{_NOM}(?:{_CONNUES})){_FIN}"
    r"(?::\d+)?(?:[/?#][\w\-./~%?=&#+:@]*)?", re.IGNORECASE)
_EMAIL = re.compile(rf"(?<![\w.+-])(?:mailto:)?([\w.+-]*\w)@({_NOM}[a-z]{{2,}}){_FIN}", re.IGNORECASE)
_EXTENSIONS = {"com": "comme", "org": "orgue", "net": "nette", "io": "I-O"}
_SIGNES = {".": "point", "/": "slash", "-": "tiret", "_": "tiret bas", "?": "point d'interrogation", "=": "égal",
           "&": "et", "#": "dièse", "+": "plus", "%": "pour cent", ":": "deux points", "~": "tilde", "@": "arobase"}


def _mot(mot: str, court: bool = False) -> str:
    """Épelle les sigles, même en minuscules. Les mots de 2 ou 3 lettres le sont seulement si « court »."""
    sigle = mot.upper()
    if mot.isalpha() and mot.isascii() and (court or len(mot) > 3 or not re.search("[AEIOUY]", sigle)) \
            and sigles.est_epele(sigle, False):
        return "-".join(sigle)
    return mot.lower()


def _suite(texte: str) -> str:
    morceaux = re.findall(r"[^\W_]+|[\W_]", texte)
    return " ".join(_SIGNES.get(m, "") if not m.isalnum() else _mot(m) for m in morceaux)


def _domaine(domaine: str) -> str:
    *parties, extension = domaine.split(".")
    mots = []
    for partie in parties:
        if partie.lower() == "www":
            mots.append("trois double vé")
        else:  # « edf » seul est un sigle ; dans « mon-ami », « ami » n'en est pas un
            mots.append(_mot(partie, court=True) if partie.isalpha() else _suite(partie))
    extension = extension.lower()
    mots.append(_EXTENSIONS.get(extension) or ("-".join(extension.upper()) if len(extension) == 2 else extension))
    return " point ".join(mots)


def _site(m: re.Match) -> str:
    adresse = m[0]
    corps = adresse.rstrip(".?:&#")  # la ponctuation finale appartient à la phrase
    ponctuation = adresse[len(corps):]
    corps = re.sub(r"^https?://", "", corps, flags=re.IGNORECASE).rstrip("/")
    domaine = re.match(r"[\w.-]+", corps)[0]
    return f"{_domaine(domaine)} {_suite(corps[len(domaine):])}".strip() + ponctuation


def en_mots(texte: str) -> str:
    texte = _EMAIL.sub(lambda m: f"{_suite(m[1])} arobase {_domaine(m[2])}", texte)
    return re.sub("  +", " ", _SITE.sub(_site, texte)) if _SITE.search(texte) else texte
