"""Nombres : entier ↔ mots (fon & français) + utilitaires Unicode.

- convert(n)       : entier → mots Fon (système vigésimal, exact)
- fr_number(n)     : entier → mots français
- normalize_fon(s) : minuscules, espaces compactés, -nukún- isolé
- strip_tones / nfc : normalisation Unicode tonale
"""
import unicodedata


def strip_tones(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word)
                   if unicodedata.category(c) != "Mn")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def normalize_fon(s: str) -> str:
    return " ".join(s.lower().replace("-nukún-", " ").split())


# ─── entier → mots Fon (vigésimal) ───────────────────────────────────────────

_FON_UNITS = ("vɔ̌", "ɖokpó", "we", "atɔn", "ɛnɛ", "atɔ́ɔ́n", "ayizɛ́n", "tɛ́nwe",
              "tántɔn", "tɛ́nnɛ", "wǒ", "wǒ-ɖokpó", "wěwe", "wǎtɔn", "wɛnɛ", "afɔtɔn",
              "afɔtɔn-nukún-ɖokpó", "afɔtɔn-nukún-we", "afɔtɔn-nukún-atɔn",
              "afɔtɔn-nukún-ɛnɛ")

_FON_TENS = ("", "ko", "koatɔ́n", "gban", "gbantɔ́n", "kanɖé", "kanwe", "kantɔn",
             "kɛnnɛ", "afɔɖé", "afɔwe", "nǔwɔntɔn", "afɛnɛ", "afatɔ́n", "afayizɛ́n",
             "afɔtɛ́nwe", "afɔtántɔn", "afɔtɛ́nnɛ", "afɔwó", "děgba", "adɔ̌kpo")


def convert(num: int) -> str:
    if num < 0:
        return "minus " + convert(-num)
    if num < 20:
        return _FON_UNITS[num]
    if num < 25:
        u = num % 20
        return _FON_TENS[1] if u == 0 else _FON_TENS[1] + "-nukún-" + _FON_UNITS[u]
    if num < 30:
        u = num % 25
        return _FON_TENS[2] if u == 0 else _FON_TENS[2] + "-nukún-" + _FON_UNITS[u]
    if num < 35:
        u = num % 30
        return _FON_TENS[3] if u == 0 else _FON_TENS[3] + "-nukún-" + _FON_UNITS[u]
    if num < 40:
        u = num % 35
        return _FON_TENS[4] if u == 0 else _FON_TENS[4] + "-nukún-" + _FON_UNITS[u]

    for hi, base, idx in ((80, 40, 4), (120, 80, 5), (160, 120, 6), (200, 160, 7),
                          (400, 200, 8), (600, 400, 9), (800, 600, 10), (1000, 800, 11),
                          (1200, 1000, 12), (1400, 1200, 13), (1600, 1400, 14),
                          (1800, 1600, 15), (2000, 1800, 16), (4000, 2000, 17)):
        if num < hi:
            ten, u = _FON_TENS[num // base + idx], num % base
            return ten if u == 0 else ten + " " + convert(u)

    for hi, base, idx in ((20000, 4000, 19), (1000000, 20000, 20)):
        if num < hi:
            ten, u = _FON_TENS[idx], num % base
            head = ten + " " + convert(num // base)
            return head if u == 0 else head + " " + convert(u)

    if num < 1000000000:
        q, r = divmod(num, 1000000)
        head = "lǐvi " + convert(q)
        return head if r == 0 else head + " " + convert(r)

    q, r = divmod(num, 1000000000)
    head = "lǐva " + convert(q)
    return head if r == 0 else head + " " + convert(r)


# ─── entier → mots français ──────────────────────────────────────────────────

_U = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
      "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize"]
_T = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}


def _fr_below_100(n: int) -> str:
    if n <= 16:
        return _U[n]
    if n <= 19:
        return "dix-" + _U[n - 10]
    if n < 70:
        t, r = (n // 10) * 10, n % 10
        if r == 0:
            return _T[t]
        if r == 1:
            return _T[t] + " et un"
        return _T[t] + "-" + _U[r]
    if n < 80:
        r = n - 60
        if r == 11:
            return "soixante et onze"
        if r <= 16:
            return "soixante-" + _U[r]
        return "soixante-dix-" + _U[r - 10]
    r = n - 80
    if r == 0:
        return "quatre-vingts"
    if r == 1:
        return "quatre-vingt-un"
    if r <= 16:
        return "quatre-vingt-" + _U[r]
    return "quatre-vingt-dix-" + _U[r - 10]


def _fr_below_1000(n: int) -> str:
    if n < 100:
        return _fr_below_100(n)
    h, r = n // 100, n % 100
    head = "cent" if h == 1 else _U[h] + " cent"
    if r == 0:
        return head + ("s" if h > 1 else "")
    return head + " " + _fr_below_100(r)


def fr_number(n: int) -> str:
    if n == 0:
        return "zéro"
    parts = []
    for base, sing, plur in ((10**9, "milliard", "milliards"), (10**6, "million", "millions")):
        q, n = divmod(n, base)
        if q:
            parts.append(_fr_below_1000(q) + " " + (plur if q > 1 else sing))
    q, n = divmod(n, 1000)
    if q:
        parts.append("mille" if q == 1 else _fr_below_1000(q) + " mille")
    if n:
        parts.append(_fr_below_1000(n))
    return " ".join(parts)
