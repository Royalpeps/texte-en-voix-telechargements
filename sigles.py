"""Prépare les sigles : « EDF » est épelé, « NASA » est lu comme un mot.

Règle : un sigle de 2 ou 3 lettres, ou sans voyelle, est épelé ; un sigle plus long est lu comme un
mot. Les listes ci-dessous contiennent les exceptions : complète-les si un sigle est mal lu.
"""
import re

import adresses

# Sigles courts qui se lisent comme un mot.
LUS_COMME_UN_MOT = set("BAC BIC CAF COP DOM GAN GIF LOL ONU PAC PIN RAM RIB ROM SEM SIM TOC TOM ZAC ZEP ZUP".split())

# Sigles longs qui s'épellent malgré leurs voyelles.
EPELES = set("ADSL AESH APHP CIDFF CNIEG CPAM EURL HDMI RATP SARL SASU USSR".split())

# Sigles dont l'écriture trompe les voix.
PRONONCIATIONS = {"INSEE": "Insé", "CROUS": "Crousse", "OK": "O-K"}

# Mots courants, au cas où ils sont écrits en majuscules pour insister.
MOTS_COURANTS = set(
    "AI AS AU AUX BAS BON CAR CE CES CET CI DE DES DIT DU ELLE EN ES EST ET EU EUX FIN ICI IL ILS JE JOUR LA LE "
    "LES LUI MA MAI MAL MES MOI MON NE NI NON NOS NOTE NUL ON ONT OR OU OUI PAR PAS PEU PLUS QUE QUI SA SAC SE SES "
    "SI SON SUR TA TE TES TOI TON TOUS TOUT TU UN UNE VA VIE VOS VU".split()
)

_AVEC_POINTS = re.compile(r"(?<![^\W_])(?:[A-Z]\.){2,}(\s*$)?", re.MULTILINE)
_MAJUSCULES = re.compile(r"(?<![^\W_])([A-Z]{2,})(s?)(?=\d|[\W_]|$)")
_CHIFFRES_ROMAINS = re.compile(r"[IVX]{2,}|[IVXLCDM]{4,}")
_VOYELLE = re.compile(r"[AEIOUY]")


def est_epele(sigle: str, texte_en_majuscules: bool) -> bool:
    if sigle in EPELES or not _VOYELLE.search(sigle):
        return True
    if texte_en_majuscules or sigle in LUS_COMME_UN_MOT or sigle in MOTS_COURANTS:
        return False
    return len(sigle) <= 3


def _preparer_ligne(ligne: str) -> str:
    # Dans un titre tout en majuscules, « MON » est un mot, pas un sigle.
    crie = len(re.findall(r"[^\W\d_]+", ligne)) > 1 and ligne == ligne.upper()

    def avec_points(m: re.Match) -> str:
        fin = "." + m[1] if m[1] is not None else ""
        return "-".join(re.findall("[A-Z]", m[0])) + fin

    def majuscules(m: re.Match) -> str:
        sigle, pluriel = m[1], m[2]
        chiffre_suit = m.end() < len(m.string) and m.string[m.end()].isdigit()
        espace = " " if chiffre_suit else ""
        if _CHIFFRES_ROMAINS.fullmatch(sigle):
            return m[0]
        if sigle in PRONONCIATIONS:
            return PRONONCIATIONS[sigle] + espace
        if est_epele(sigle, crie):
            return "-".join(sigle) + espace
        return sigle.capitalize() + pluriel + espace

    ligne = _MAJUSCULES.sub(majuscules, ligne)
    return _AVEC_POINTS.sub(avec_points, ligne)


def preparer(texte: str) -> str:
    return "\n".join(_preparer_ligne(adresses.en_mots(ligne)) for ligne in texte.splitlines())
