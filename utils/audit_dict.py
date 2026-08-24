#!/usr/bin/env python3
"""
Audit des entrées-NOMBRES du dictionnaire (lecture seule).

Pour chaque entrée dont une traduction est un nombre français, on DÉCODE le mot/
phrase fon (système vigésimal) et on compare à la valeur attendue (fr_number).
→ pointe les traductions fausses (ex. 'kanɖé kanɖé' = 80, pas 'soixante').

Décodage tolérant aux tons (NFC + retrait diacritiques). Les entrées dont le fon
n'est pas entièrement composé de mots-nombres connus sont marquées « non décodable »
(souvent des variantes dialectales OU du bruit) — listées à part, pas comme erreurs.

    python3 dataset_tools/audit_dict.py
"""
import importlib.util, json, re, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
DICT = BACKEND / "dict" / "fon" / "dictionnaire_fon_french.json"
EDGE = ".,;:!?\"'()[]{}…–—«»"

_s = importlib.util.spec_from_file_location("ed", HERE / "enrich_dict.py")
ed = importlib.util.module_from_spec(_s); _s.loader.exec_module(ed)
fr_number = ed.fd.fr_number


def tl(s): return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                          if unicodedata.category(c) != "Mn")

BASE_TL = {tl(k): v for k, v in ed.VALUE.items() if k not in ("děgba", "adɔ̌kpo", "lǐvi", "lǐva")}
MULT_TL = {tl(k): v for k, v in {"děgba": 4000, "adɔ̌kpo": 20000, "lǐvi": 10**6, "lǐva": 10**9}.items()}

NUMTOK = {'zéro', 'un', 'une', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit', 'neuf',
          'dix', 'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize', 'vingt', 'vingts',
          'trente', 'quarante', 'cinquante', 'soixante', 'cent', 'cents', 'mille', 'million',
          'millions', 'milliard', 'milliards', 'et'}


def is_number_fr(s):
    toks = [t for t in re.split(r'[ -]', s.lower().strip()) if t]
    return bool(toks) and all(t in NUMTOK for t in toks)


def decode(fon):
    toks = [tl(t.strip(EDGE)) for t in fon.split() if t.strip(EDGE)]
    if not toks:
        return None
    total, i = 0, 0
    while i < len(toks):
        t = toks[i]
        if t in MULT_TL:
            j, fac = i + 1, 0
            while j < len(toks) and toks[j] not in MULT_TL:
                if toks[j] not in BASE_TL:
                    return None
                fac += BASE_TL[toks[j]]; j += 1
            total += MULT_TL[t] * (fac or 1); i = j
        elif t in BASE_TL:
            total += BASE_TL[t]; i += 1
        else:
            return None
    return total


def main():
    e = json.loads(DICT.read_text(encoding="utf-8"))["entries"]
    ok, mismatch, undecod = [], [], []
    for w, v in e.items():
        nums = [t for t in v.get("translations_fr", []) if is_number_fr(t)]
        if not nums:
            continue
        val = decode(w)
        if val is None:
            undecod.append((w, nums)); continue
        expected = fr_number(val)
        bad = [n for n in nums if n.replace("-", " ").strip() != expected.replace("-", " ").strip()]
        if bad:
            mismatch.append((w, val, expected, bad, nums))
        else:
            ok.append((w, val))

    print(f"Entrées-nombres : OK={len(ok)}  MISMATCH={len(mismatch)}  non-décodables={len(undecod)}\n")
    print("=== MISMATCH (traduction fausse vs fon décodé) ===")
    for w, val, exp, bad, nums in sorted(mismatch, key=lambda x: x[1]):
        print(f"  {w:24} décode={val} (={exp!r})  | listé={nums}  → faux: {bad}")
    print("\n=== NON DÉCODABLES portant un nombre (variantes dialectales OU bruit, à revoir) ===")
    for w, nums in undecod[:40]:
        print(f"  {w:24} {nums}")
    if len(undecod) > 40:
        print(f"   … +{len(undecod) - 40}")


if __name__ == "__main__":
    main()
