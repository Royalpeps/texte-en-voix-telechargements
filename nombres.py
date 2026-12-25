"""Écrit les nombres en toutes lettres : livrés en chiffres, les voix en déforment certains (« 1 250 »)."""
import re

_UNITES = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize "
           "dix-sept dix-huit dix-neuf").split()
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante", 8: "quatre-vingt"}
_MOIS = ("janvier février mars avril mai juin juillet août septembre octobre novembre décembre").split()
_DEVISES = {"€": "euro", "$": "dollar", "£": "livre"}
_MESURES = {"km/h": "kilomètre par heure", "km": "kilomètre", "cm": "centimètre", "mm": "millimètre",
            "kg": "kilo", "°C": "degré", "°": "degré"}

_ESPACE = "[ \u00a0\u202f]"
_ENTIER = rf"(?:\d{{1,3}}(?:{_ESPACE}\d{{3}})+(?!\d)|\d+)"
_DEBUT = r"(?<![\d.,/])"
_NOMBRE = rf"{_DEBUT}({_ENTIER})(?:,(\d+))?"

_TELEPHONE = re.compile(rf"(?<!\d)0\d(?:[ .\u00a0\u202f]?\d\d){{4}}(?!\d)")
_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
_HEURE = re.compile(rf"{_DEBUT}(\d{{1,2}})(?:{_ESPACE}?[hH](?:{_ESPACE}?(\d\d)(?!\d))?(?![^\W_])|:(\d\d)(?![\d:]))")
# « à 12h » est une heure de la journée, donc « midi » ; « 12h de travail » ou « un délai de 12h » est une durée.
_H12 = rf"(12|24|00?)(?:{_ESPACE}?[hH](?:{_ESPACE}?00)?|:00)(?![^\W_]|:)"
_DUREE = rf"(?!{_ESPACE}?/|{_ESPACE}(?:(?:de|par)(?![^\W_])|d['’]))"
_MIDI = re.compile(rf"(?<![^\W_])((?:à|vers|avant|après|dès|jusqu['’]à){_ESPACE})(?:{_H12}){_DUREE}", re.IGNORECASE)
_DE_MIDI = re.compile(rf"(?<![^\W_])((?:de|entre){_ESPACE})(?:{_H12})(?={_ESPACE}(?:à|et){_ESPACE}\d)", re.IGNORECASE)
_ET_MIDI = re.compile(rf"(?<![^\W_])(entre{_ESPACE}[\dhH: \u00a0\u202f]+ et{_ESPACE})(?:{_H12}){_DUREE}", re.IGNORECASE)
_ORDINAL = re.compile(rf"{_DEBUT}(\d+)(er|re|ère|e|ème|nd|nde)(s?)(?![^\W_])")
_DEVISE = re.compile(rf"{_NOMBRE}{_ESPACE}?([€$£])")
_EUROS = re.compile(rf"{_NOMBRE}{_ESPACE}?euros?(?![^\W_])")  # « 12,50 euros » se lit comme « 12,50 € »
_MESURE = re.compile(rf"{_NOMBRE}{_ESPACE}?(km/h|km|cm|mm|kg|°C|°)(?![^\W_])")
_NEGATIF = re.compile(r"(?<!\S)[-−](?=\d)")
_SIMPLE = re.compile(rf"({_ENTIER})(?:,(\d+))?")


def _moins_de_cent(n: int, accord: bool) -> str:
    if n < 20:
        return _UNITES[n]
    dizaine, unite = divmod(n, 10)
    if dizaine in (7, 9):
        dizaine, unite = dizaine - 1, unite + 10
    base = _DIZAINES[dizaine]
    if not unite:
        return base + ("s" if dizaine == 8 and accord else "")
    return base + (" et " if unite in (1, 11) and dizaine != 8 else "-") + _UNITES[unite]


def _moins_de_mille(n: int, accord: bool = True) -> str:
    centaines, reste = divmod(n, 100)
    if not centaines:
        return _moins_de_cent(reste, accord)
    base = "cent" if centaines == 1 else f"{_UNITES[centaines]} cent"
    if reste:
        return f"{base} {_moins_de_cent(reste, accord)}"
    return base + ("s" if centaines > 1 and accord else "")


def cardinal(n: int) -> str:
    if n == 0:
        return "zéro"
    mots = []
    for valeur, nom in ((10**9, "milliard"), (10**6, "million")):
        quantite, n = divmod(n, valeur)
        if quantite:
            mots.append(f"{_moins_de_mille(quantite)} {nom}{'s' if quantite > 1 else ''}")
    milliers, n = divmod(n, 1000)
    if milliers:
        mots.append("mille" if milliers == 1 else f"{_moins_de_mille(milliers, accord=False)} mille")
    if n:
        mots.append(_moins_de_mille(n))
    return " ".join(mots)


def ordinal(n: int, feminin: bool = False) -> str:
    if n == 1:
        return "première" if feminin else "premier"
    mots = cardinal(n)
    if mots.endswith(("cents", "vingts", "millions", "milliards")):
        mots = mots[:-1]
    if mots.endswith("cinq"):
        return mots + "uième"
    if mots.endswith("neuf"):
        return mots[:-1] + "vième"
    return mots.removesuffix("e") + "ième"


def _chiffres(texte: str) -> str:
    """Lit une suite de chiffres ; un code (zéro en tête, ou trop long) est lu chiffre par chiffre."""
    texte = re.sub(_ESPACE, "", texte)
    if len(texte) > 12 or (len(texte) > 1 and texte[0] == "0"):
        return " ".join(_UNITES[int(c)] for c in texte)
    return cardinal(int(texte))


def _decimales(texte: str) -> str:
    zeros = len(texte) - len(texte.lstrip("0"))
    if len(texte) - zeros > 3:
        return " ".join(_UNITES[int(c)] for c in texte)
    return " ".join(["zéro"] * zeros + ([cardinal(int(texte))] if texte.strip("0") else []))


def _nombre(entier: str, decimales: str | None) -> str:
    return _chiffres(entier) + (f" virgule {_decimales(decimales)}" if decimales else "")


def _avec_unite(entier: str, decimales: str | None, unite: str) -> str:
    valeur = int(re.sub(_ESPACE, "", entier))
    if valeur >= 2:
        premier, *suite = unite.split(" ", 1)
        unite = " ".join([premier + "s", *suite])
    nombre = _nombre(entier, decimales)
    if unite.startswith("livre"):
        nombre = re.sub(r"\bun$", "une", nombre)
    if re.search(r"(million|milliard)s?$", nombre):
        nombre += " d'" if unite[0] in "e" else " de "
        return nombre + unite
    return f"{nombre} {unite}"


def _telephone(m: re.Match) -> str:
    chiffres = re.sub(r"\D", "", m[0])
    return ", ".join(_chiffres(chiffres[i:i + 2]) for i in range(0, 10, 2))


def _date(m: re.Match) -> str:
    jour, mois, annee = map(int, m.groups())
    if not (1 <= jour <= 31 and 1 <= mois <= 12):
        return m[0]
    return f"{'premier' if jour == 1 else cardinal(jour)} {_MOIS[mois - 1]} {cardinal(annee)}"


def _midi(m: re.Match) -> str:
    return m[1] + ("midi" if m[2] == "12" else "minuit")


def _heure(m: re.Match) -> str:
    heures, minutes = int(m[1]), int(m[2] or m[3] or 0)
    if heures > 24 or minutes > 59:
        return m[0]
    mots = re.sub(r"\bun$", "une", cardinal(heures)) + (" heures" if heures > 1 else " heure")
    return mots + (f" {re.sub(r'un$', 'une', cardinal(minutes))}" if minutes else "")


def _ordinal(m: re.Match) -> str:
    n, suffixe = int(m[1]), m[2]
    if n == 0 or n >= 10**12 or (suffixe in ("er", "re", "ère") and n != 1):
        return m[0]
    if suffixe in ("nd", "nde"):
        return ("second" + suffixe[2:] if n == 2 else m[0]) + (m[3] if n == 2 else "")
    return ordinal(n, suffixe in ("re", "ère")) + m[3]


def _devise(m: re.Match) -> str:
    unite, centimes = _DEVISES[m[3]], m[2]
    if centimes and len(centimes) == 2:
        montant = _avec_unite(m[1], None, unite)
        return montant + (f" {cardinal(int(centimes))}" if int(centimes) else "")
    return _avec_unite(m[1], centimes, unite)


def _simple(m: re.Match) -> str:
    avant, apres = m.string[:m.start()][-1:], m.string[m.end():][:1]
    return (" " if avant.isalpha() else "") + _nombre(m[1], m[2]) + (" " if apres.isalpha() else "")


def en_lettres(texte: str) -> str:
    texte = _TELEPHONE.sub(_telephone, texte)
    texte = _DATE.sub(_date, texte)
    for motif in (_DE_MIDI, _ET_MIDI, _MIDI):
        texte = motif.sub(_midi, texte)
    texte = _HEURE.sub(_heure, texte)
    texte = _ORDINAL.sub(_ordinal, texte)
    texte = _NEGATIF.sub("moins ", texte)
    texte = _EUROS.sub(lambda m: m[0] if not m[2] else f"{m[1]},{m[2]} €", texte)
    texte = _DEVISE.sub(_devise, texte)
    texte = _MESURE.sub(lambda m: _avec_unite(m[1], m[2], _MESURES[m[3]]), texte)
    texte = re.sub(rf"(?<=\d){_ESPACE}?%", " pour cent", texte)
    texte = re.sub(r"(?<=\d)\.(?=\d)", " point ", texte)
    return _SIMPLE.sub(_simple, texte)
