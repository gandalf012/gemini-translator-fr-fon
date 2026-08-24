"""Dates Fon : table des 12 mois (grégorien ↔ fon traditionnel, validée par un
locuteur) + gabarit de date validé + reconnaissance tolérante aux tons."""
from __future__ import annotations

import unicodedata

from .numbers import strip_tones

# (num, fr, fon, sens agricole)
MONTHS = [
    (1,  "janvier",   "alunsùn",       "mois de la sécheresse"),
    (2,  "février",   "zofinkplɔ́sùn",  "mois du brûlis (défrichage)"),
    (3,  "mars",      "xwèjísùn",      "mois de la première pluie"),
    (4,  "avril",     "lìdósùn",       "mois où l'on sème le mil"),
    (5,  "mai",       "nuxwasùn",      "mois du sarclage"),
    (6,  "juin",      "ayidósùn",      "mois où l'on sème le haricot (ayi)"),
    (7,  "juillet",   "lìyasùn",       "mois où l'on récolte le mil"),
    (8,  "août",      "avuvɔsùn",      "mois du froid / du vent"),
    (9,  "septembre", "zosùn",         "mois de la crue (zŏ)"),
    (10, "octobre",   "kɔ́nyàsùn",      "mois où l'on pétrit la terre de barre"),
    (11, "novembre",  "abɔ̀xwisùn",     "mois où mûrit le sorgho (abɔ)"),
    (12, "décembre",  "woosùn",        "mois de l'harmattan"),
]
MONTH_BY_NUM = {m[0]: m for m in MONTHS}
DAYS_IN_MONTH = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
                 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}

# variantes graphiques/tonales acceptées (canonique = MONTHS) ; parasites exclus
MONTH_VARIANTS = {
    1: ["aluùnsùn", "janvyé"], 2: ["zofínkplɔ́sùn", "zofínkplɔsún"], 3: [],
    4: ["lǐdósùn"], 5: ["nǔxwasùn", "nukúnxwasùn"], 6: ["ayidosun", "ayǐɖósùn"],
    7: ["liyasùn"], 8: ["avivɔsùn", "avivɔsun", "awutusùn"], 9: ["zǒsùn"],
    10: ["kɔnyasun"], 11: ["abɔ̌xwisùn"], 12: ["woosun"],
}
MONTH_NOISE = {"afatɔ́n", "azan", "azanzan", "suntɔn", "azan ɔ", "wǒsun", "suntɔ́n"}

ACCEPTED = {n: {MONTH_BY_NUM[n][2]} | set(MONTH_VARIANTS.get(n, [])) for n in MONTH_BY_NUM}
_TONELESS_TO_NUM = {}
for _n, _forms in ACCEPTED.items():
    for _f in _forms:
        _TONELESS_TO_NUM.setdefault(strip_tones(_f.lower()), _n)


def canonical_month(token: str):
    """(num, forme canonique fon) pour un mois écrit dans toute variante acceptée
    (tolérant aux tons). None si non reconnu / parasite."""
    t = unicodedata.normalize("NFC", token.strip().lower())
    if t in MONTH_NOISE:
        return None
    for num, forms in ACCEPTED.items():
        if t in {f.lower() for f in forms}:
            return num, MONTH_BY_NUM[num][2]
    num = _TONELESS_TO_NUM.get(strip_tones(t))
    return (num, MONTH_BY_NUM[num][2]) if num else None


# Gabarit de date VALIDÉ par un locuteur (ordre jour → mois → année) :
#   « azǎn <jour> gbe ɖò <mois> xwè <année> tɔn mɛ »  (locatif ɖò … mɛ)
#   sans année : « azǎn <jour> gbe ɖò <mois> mɛ »
def fon_date_phrase(day_fon: str, month_fon: str, year_fon: str | None = None) -> str:
    if year_fon:
        return f"azǎn {day_fon} gbe ɖò {month_fon} xwè {year_fon} tɔn mɛ"
    return f"azǎn {day_fon} gbe ɖò {month_fon} mɛ"
