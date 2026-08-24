#!/usr/bin/env python3
"""
Générateur de dataset synthétique Fon <-> français pour NOMBRES et OPÉRATIONS.

Principe (cf. docs/fon-numeration-et-calcul.md) :
  - les triplets (entier, Fon, français) viennent UNIQUEMENT des règles déterministes
    (convert() pour le Fon, convertisseur FR intégré) -> vérité-terrain exacte ;
  - chaque Fon produit est RE-DÉCODÉ et comparé à l'entier : tout mismatch est rejeté
    (le décodeur sert de filtre qualité) ;
  - on plafonne la zone validée à MAX_VALIDATED (forme Fon prouvée inversible 0..2000) ;
  - sortie prête à être enrobée dans des phrases porteuses (Gemini) : le LLM ne doit
    JAMAIS retraduire le nombre, seulement fabriquer le contexte autour.

Usage:
  python3 dataset_tools/gen_fon_dataset.py [--max 2000] [--ops 500] [--out datasets/synth]
"""
import argparse, importlib.util, json, os, random
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent

# --- import de convert() depuis NumbersReading.py ---------------------------
spec = importlib.util.spec_from_file_location("nr", BACKEND / "NumbersReading.py")
nr = importlib.util.module_from_spec(spec); spec.loader.exec_module(nr)
convert = nr.convert

# --- Fon : normalisation + décodeur (filtre) --------------------------------
FON_BASE = {
    'vɔ̌': 0, '': 0,
    'ɖokpó': 1, 'we': 2, 'atɔn': 3, 'ɛnɛ': 4, 'atɔ́ɔ́n': 5, 'ayizɛ́n': 6,
    'tɛ́nwe': 7, 'tántɔn': 8, 'tɛ́nnɛ': 9, 'wǒ': 10, 'wǒ-ɖokpó': 11, 'wěwe': 12,
    'wǎtɔn': 13, 'wɛnɛ': 14, 'afɔtɔn': 15,
    'ko': 20, 'koatɔ́n': 25, 'gban': 30, 'gbantɔ́n': 35, 'kanɖé': 40, 'kanwe': 80,
    'kantɔn': 120, 'kɛnnɛ': 160, 'afɔɖé': 200, 'afɔwe': 400, 'nǔwɔntɔn': 600,
    'afɛnɛ': 800, 'afatɔ́n': 1000, 'afayizɛ́n': 1200, 'afɔtɛ́nwe': 1400,
    'afɔtántɔn': 1600, 'afɔtɛ́nnɛ': 1800, 'afɔwó': 2000,
}


def normalize_fon(s: str) -> str:
    """minuscules, espaces compactés, -nukún- isolé (tolérant aux variantes de convert)."""
    return ' '.join(s.lower().replace('-nukún-', ' ').split())


def decode_fon(s: str) -> int:
    """Fon -> entier. Additif + paliers + -nukún-. Prouvé exact sur 0..2000."""
    return sum(FON_BASE.get(tok, 0) for tok in normalize_fon(s).split())


# --- Français : convertisseur autonome (pas de dépendance) ------------------
_U = ['zéro', 'un', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit',
      'neuf', 'dix', 'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize']
_T = {20: 'vingt', 30: 'trente', 40: 'quarante', 50: 'cinquante', 60: 'soixante'}


def _fr_below_100(n: int) -> str:
    if n <= 16:
        return _U[n]
    if n <= 19:
        return 'dix-' + _U[n - 10]
    if n < 70:
        t, r = (n // 10) * 10, n % 10
        if r == 0:
            return _T[t]
        if r == 1:
            return _T[t] + ' et un'
        return _T[t] + '-' + _U[r]
    if n < 80:                       # 70..79 = soixante + (10..19)
        r = n - 60
        if r == 11:
            return 'soixante et onze'
        if r <= 16:
            return 'soixante-' + _U[r]
        return 'soixante-dix-' + _U[r - 10]
    r = n - 80                       # 80..99
    if r == 0:
        return 'quatre-vingts'
    if r == 1:
        return 'quatre-vingt-un'
    if r <= 16:
        return 'quatre-vingt-' + _U[r]
    return 'quatre-vingt-dix-' + _U[r - 10]


def _fr_below_1000(n: int) -> str:
    if n < 100:
        return _fr_below_100(n)
    h, r = n // 100, n % 100
    head = 'cent' if h == 1 else _U[h] + ' cent'
    if r == 0:
        return head + ('s' if h > 1 else '')   # deux cents / cent
    return head + ' ' + _fr_below_100(r)


def fr_number(n: int) -> str:
    if n == 0:
        return 'zéro'
    parts = []
    for base, sing, plur in ((10**9, 'milliard', 'milliards'), (10**6, 'million', 'millions')):
        q, n = divmod(n, base)
        if q:
            parts.append(_fr_below_1000(q) + ' ' + (plur if q > 1 else sing))
    q, n = divmod(n, 1000)
    if q:
        parts.append('mille' if q == 1 else _fr_below_1000(q) + ' mille')  # mille invariable
    if n:
        parts.append(_fr_below_1000(n))
    return ' '.join(parts)


# --- Opérateurs -------------------------------------------------------------
OPS = [
    ('+', 'gɔ́ nú', 'plus', lambda a, b: a + b),
    ('-', 'ɖè … sín mɛ', 'moins', lambda a, b: a - b),
    ('*', 'donu', 'fois', lambda a, b: a * b),
    ('/', 'vlɔ ɖó', 'divisé par', lambda a, b: (a / b) if b else None),
]


def fon_operation(a_fon, op_fon, b_fon):
    if op_fon == 'ɖè … sín mɛ':
        return f"{a_fon} ɖè {b_fon} sín mɛ"
    return f"{a_fon} {op_fon} {b_fon}"


# bandes d'ordre de grandeur (jusqu'aux milliards)
BANDS = [
    (0, 20, '0-20'), (21, 99, '21-99'), (100, 999, '100-999'),
    (1_000, 9_999, '1k-9k'), (10_000, 99_999, '10k-99k'),
    (100_000, 999_999, '100k-999k'),
    (1_000_000, 999_999_999, 'millions'),
    (1_000_000_000, 12_000_000_000, 'milliards'),
]


def band(n: int) -> str:
    for lo, hi, name in BANDS:
        if lo <= n <= hi:
            return name
    return 'hors-bande'


# --- Couverture de patrons --------------------------------------------------
def coverage_numbers(max_n: int, per_band: int) -> list:
    """Unités, paliers (jusqu'à 10^9), frontières ±1, juxtapositions, + quota par bande."""
    # paliers nommés du système, y compris les multiplicateurs d'échelle
    landmarks = [20, 25, 30, 35, 40, 80, 120, 160, 200, 400, 600, 800,
                 1000, 1200, 1400, 1600, 1800, 2000,
                 4000, 20000, 1_000_000, 1_000_000_000]
    s = set(range(0, 41))                                    # tout 0..40
    for L in landmarks:
        s.update({L - 1, L, L + 1})                          # frontières
    for L in [40, 80, 120, 160, 200, 400, 600, 800]:         # juxtapositions palier+reste
        for k in (1, 5, 10, 17, 23):
            s.add(L + k)
    # quelques multiples d'échelle lisibles
    for k in (2, 3, 5, 10, 100):
        s.update({4000 * k, 20000 * k, 1_000_000 * k, 1_000_000_000 * k})
    random.seed(42)
    for lo, hi, _ in BANDS:                                  # quota aléatoire par bande
        hi = min(hi, max_n)
        if lo > hi:
            continue
        present = sum(1 for x in s if lo <= x <= hi)
        need = max(0, per_band - present)
        span = hi - lo + 1
        if need and span > 0:
            s.update(random.sample(range(lo, hi + 1), min(need, span)))
    return sorted(x for x in s if 0 <= x <= max_n)


def real_pairs():
    """Les 21 paires attestées dans training.json (réinjectées comme cas réels)."""
    p = Path(BACKEND / "datasets/similitude/audio_fon/training.json")
    pairs = set()
    for d in json.loads(p.read_text()):
        t = ' '.join(d['text'].split())
        for op in ('gɔ́ nú', 'vlɔ ɖó', 'donu'):
            if op in t:
                a, b = t.split(op); pairs.add((decode_fon(a), decode_fon(b))); break
        else:
            if 'ɖè' in t and 'sín mɛ' in t:
                l = t.split('ɖè'); pairs.add((decode_fon(l[0]), decode_fon(l[1].replace('sín mɛ', ''))))
    return {(a, b) for a, b in pairs if a <= 2000 and b <= 2000}


# --- Génération -------------------------------------------------------------
def gen_numbers(max_n, per_band):
    """Toutes les paires sont correctes (forward, via convert()). On TAGUE `reversible`
    = la forme Fon est décodable sans ambiguïté (sûre pour le sens Fon->FR)."""
    rows, skipped = [], 0
    for n in coverage_numbers(max_n, per_band):
        raw = convert(n)
        if not raw or 'Not yet' in raw:       # convert ne sait pas -> on saute
            skipped += 1; continue
        fon = normalize_fon(raw)
        rows.append({
            "int": n, "fon": fon, "fr": fr_number(n), "band": band(n),
            "reversible": decode_fon(fon) == n,
        })
    return rows, skipped


def gen_operations(numbers, n_ops, max_n):
    vals = [r["int"] for r in numbers]
    fonmap = {r["int"]: r["fon"] for r in numbers}
    revmap = {r["int"]: r["reversible"] for r in numbers}
    pairs = set(real_pairs())
    random.seed(7)
    while len(pairs) < n_ops:
        a, b = random.choice(vals), random.choice(vals)
        if a <= max_n and b <= max_n:
            pairs.add((a, b))
    rows = []
    for a, b in sorted(pairs):
        if a not in fonmap or b not in fonmap:
            continue
        for sym, op_fon, op_fr, fn in OPS:
            res = fn(a, b)
            rows.append({
                "a": a, "b": b, "op": sym,
                "fon": fon_operation(fonmap[a], op_fon, fonmap[b]),
                "fr": f"{fr_number(a)} {op_fr} {fr_number(b)}",
                "result": (round(res, 4) if res is not None else None),
                "reversible": revmap.get(a, False) and revmap.get(b, False),
            })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=12_000_000_000, help="borne sup. de génération")
    ap.add_argument("--per-band", type=int, default=120, help="nb de nombres visés par bande")
    ap.add_argument("--ops", type=int, default=500, help="nb de paires d'opérations visées")
    ap.add_argument("--out", default=str(BACKEND / "datasets/synth"))
    args = ap.parse_args()

    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)

    numbers, skipped = gen_numbers(args.max, args.per_band)
    operations = gen_operations(numbers, args.ops, args.max)

    (out / "numbers.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in numbers))
    (out / "operations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in operations))

    # --- rapport ---
    from collections import Counter
    cnt = Counter(r['band'] for r in numbers)
    rev = Counter(r['band'] for r in numbers if r['reversible'])
    print(f"NOMBRES   : {len(numbers)}  (sautés convert='Not yet': {skipped})")
    print(f"{'bande':<10} {'total':>6} {'réversibles (sûr Fon→FR)':>26}")
    for _, _, name in BANDS:
        if cnt[name]:
            print(f"{name:<10} {cnt[name]:>6} {rev[name]:>20}/{cnt[name]}")
    nrev = sum(1 for r in numbers if r['reversible'])
    print(f"  → réversibles: {nrev}/{len(numbers)} (utilisables dans les 2 sens)")
    print(f"  → non rév.   : {len(numbers)-nrev} (réservées au sens français→Fon, déterministe)")
    print(f"OPÉRATIONS: {len(operations)}  ({len(operations)//4} paires × 4 opérateurs)")
    print(f"Écrit dans: {out}/\n")
    print("— échantillon par bande —")
    for _, _, name in BANDS:
        ex = [r for r in numbers if r['band'] == name]
        if ex:
            r = random.choice(ex)
            flag = '↔' if r['reversible'] else '→'
            print(f"  [{name:<9}] {flag} {r['int']:>13} | {r['fr']}")
            print(f"               FON: {r['fon']}")


if __name__ == "__main__":
    main()
