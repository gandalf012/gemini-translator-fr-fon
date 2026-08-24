#!/usr/bin/env python3
"""
Règles déterministes pour la traduction FR→Fon des NOMBRES et des DATES.

- fr_to_int(texte)        : « mille deux cents » / « 1 200 » → 1200
- detect_and_mask(texte)  : remplace nombres & dates par des placeholders ⟦…⟧ et
                            renvoie la forme FON exacte (via convert + gabarit de date).

La détection est CONDITIONNELLE : une phrase sans nombre ni date ressort inchangée
(mapping vide). Le LLM ne voit jamais les nombres ; ils sont réinjectés ensuite.
"""
import importlib.util, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent

_nr = importlib.util.spec_from_file_location("nr", BACKEND / "NumbersReading.py")
nr = importlib.util.module_from_spec(_nr); _nr.loader.exec_module(nr)
convert = nr.convert

_fd = importlib.util.spec_from_file_location("fd", HERE / "fon_dates.py")
fd = importlib.util.module_from_spec(_fd); _fd.loader.exec_module(fd)
normalize_fon, fon_date_phrase = fd.normalize_fon, fd.fon_date_phrase
MONTHS_FR = {fr: (num, fon) for num, fr, fon, _m in fd.MONTHS}


# ─── Français → entier ───────────────────────────────────────────────────────

_UNITS = {'zéro': 0, 'zero': 0, 'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4,
          'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9, 'dix': 10, 'onze': 11,
          'douze': 12, 'treize': 13, 'quatorze': 14, 'quinze': 15, 'seize': 16,
          'vingt': 20, 'vingts': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50,
          'soixante': 60, 'quatrevingt': 80}
_SCALES = {'cent': 100, 'cents': 100, 'mille': 1000,
           'million': 10**6, 'millions': 10**6, 'milliard': 10**9, 'milliards': 10**9}
NUMWORDS = set(_UNITS) | set(_SCALES) | {'et'}


def fr_to_int(text: str):
    text = text.strip().lower()
    if re.fullmatch(r'\d[\d . ]*', text):          # chiffres (séparateurs tolérés)
        return int(re.sub(r'[ . ]', '', text))
    toks = [t for t in text.replace('-', ' ').split() if t and t != 'et']
    if not toks:
        return None
    merged, i = [], 0                                    # fusion « quatre vingt(s) » → 80
    while i < len(toks):
        if toks[i] == 'quatre' and i + 1 < len(toks) and toks[i + 1] in ('vingt', 'vingts'):
            merged.append('quatrevingt'); i += 2
        else:
            merged.append(toks[i]); i += 1
    result = current = 0
    for t in merged:
        if t in _UNITS:
            current += _UNITS[t]
        elif t in _SCALES:
            m = _SCALES[t]
            if m == 100:
                current = (current or 1) * 100
            else:
                result += (current or 1) * m; current = 0
        else:
            return None
    return result + current


# ─── Détection / masquage ────────────────────────────────────────────────────

EDGE = ".,;:!?\"'()[]{}…–—«»"
_MONTH_ALT = '|'.join(sorted(MONTHS_FR, key=len, reverse=True))
# 'et' exclu de l'alternation : il ne sert que de connecteur INTERNE, jamais en tête/fin
_WORD_ALT = '|'.join(sorted(NUMWORDS - {'et'}, key=len, reverse=True))

# date à mois nommé : (le|du)? <jour=chiffres|premier> <mois> [<année=chiffres>]
DATE_RE = re.compile(
    r'\b(?:le\s+|du\s+|ce\s+)?'
    r'(?P<day>\d{1,2}|premier)\s+'
    r'(?P<month>' + _MONTH_ALT + r')\b'
    r'(?:\s+(?P<year>\d{3,4}))?', re.IGNORECASE)

NUMDATE_RE = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b')                # j/m/a
DIGIT_RE = re.compile(r'\b\d{1,3}(?:[ . ]\d{3})+\b|\b\d+\b')            # entiers
SPAN_RE = re.compile(r'\b(?:' + _WORD_ALT + r')(?:[ -]+(?:et[ -]+)?(?:' + _WORD_ALT + r'))*\b',
                     re.IGNORECASE)


def _labels(prefix):
    i = 0
    while True:
        s, n = "", i
        while True:
            s = chr(65 + n % 26) + s; n = n // 26 - 1
            if n < 0:
                break
        yield f"⟦{prefix}{s}⟧"; i += 1


def detect_and_mask(text: str):
    """→ (texte_masqué, {placeholder: forme_fon}). Mapping vide si rien à masquer."""
    mapping = {}
    dlab, nlab = _labels("D"), _labels("N")

    def num_fon(v):
        return normalize_fon(convert(v))

    def repl_date(m):
        day = 1 if m.group('day').lower() == 'premier' else int(m.group('day'))
        mnum, mfon = MONTHS_FR[m.group('month').lower()]
        if not (1 <= day <= 31):
            return m.group(0)
        year = int(m.group('year')) if m.group('year') else None
        lab = next(dlab)
        mapping[lab] = fon_date_phrase(num_fon(day), mfon, num_fon(year) if year else None)
        return lab

    def repl_numdate(m):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)
        y = y + 2000 if y < 100 else y
        lab = next(dlab)
        mapping[lab] = fon_date_phrase(num_fon(d), MONTHS_FR_BY_NUM[mo], num_fon(y))
        return lab

    def repl_digit(m):
        v = int(re.sub(r'[ . ]', '', m.group(0)))
        lab = next(nlab); mapping[lab] = num_fon(v); return lab

    def repl_words(m):
        span = m.group(0)
        if span.strip().lower() in ('un', 'une'):       # article ambigu → on laisse
            return span
        v = fr_to_int(span)
        if v is None:
            return span
        lab = next(nlab); mapping[lab] = num_fon(v); return lab

    text = DATE_RE.sub(repl_date, text)
    text = NUMDATE_RE.sub(repl_numdate, text)
    text = DIGIT_RE.sub(repl_digit, text)
    text = SPAN_RE.sub(repl_words, text)
    return text, mapping


MONTHS_FR_BY_NUM = {num: fon for num, _fr, fon, _m in fd.MONTHS}


if __name__ == "__main__":
    tests = [
        "J'ai acheté quarante-cinq sacs de maïs.",
        "Le sac coûte 1 200 francs au marché.",
        "Je suis né le 5 mars 2026 à Cotonou.",
        "Rendez-vous le premier janvier.",
        "La réunion est le 14/07/2024.",
        "Mille neuf cent quatre-vingt-dix-neuf personnes étaient là.",
        "Il a un chien et une moto.",                    # un/une = articles → non masqués
        "Bonjour, comment vas-tu aujourd'hui ?",         # aucune valeur
    ]
    for t in tests:
        masked, mp = detect_and_mask(t)
        print(f"FR     : {t}")
        print(f"masqué : {masked}")
        for k, v in mp.items():
            print(f"   {k} = {v}")
        print()
