#!/usr/bin/env python3
"""
Composants de DATES Fon ↔ français pour le dataset synthétique.

Une date = 3 composants traités différemment :
  - jour  (1-31)  -> NOMBRE, via convert() (toujours réversible)
  - mois          -> LEXICAL, table fixe ci-dessous (registre traditionnel fon,
                     correspondance grégorienne 1:1 validée par un locuteur)
  - année (>=1000) -> NOMBRE, via convert() (1000-3999 réversibles -> toutes
                     les années réalistes passent dans les deux sens)

Les mois fon traditionnels portent un sens agricole/saisonnier (cf. `meaning`),
ce qui permet aussi des phrases porteuses culturellement ancrées.

NB : la SYNTAXE complète d'une date en fon (ordre jour/mois/année, particules)
n'est pas figée ici — elle est laissée au carrier (Gemini/fr_to_fon), qui arrange
la phrase ; on n'épingle que les 3 composants (jour=règle, mois=table, année=règle).
"""
import argparse, importlib.util, json, random, unicodedata
from pathlib import Path


def strip_tones(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", w)
                   if unicodedata.category(c) != "Mn")

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent

spec = importlib.util.spec_from_file_location("nr", BACKEND / "NumbersReading.py")
nr = importlib.util.module_from_spec(spec); spec.loader.exec_module(nr)
convert = nr.convert

# convertisseur FR (réutilise celui du générateur de nombres)
spec2 = importlib.util.spec_from_file_location("gfd", HERE / "gen_fon_dataset.py")
gfd = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(gfd)
fr_number = gfd.fr_number
normalize_fon = gfd.normalize_fon

# ─── Table des 12 mois (grégorien -> fon traditionnel) ───────────────────────
# Source : description fournie par le locuteur (sens agricole/saisonnier).
MONTHS = [
    # (num, fr,          fon,            meaning_fr)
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

# ─── Variantes acceptées par mois (graphie/tons) ─────────────────────────────
# Forme canonique = la table MONTHS (validée par le locuteur). Les variantes
# proviennent du dictionnaire et des sorties Gemini : elles servent à (a) NE PAS
# rejeter une variante tonale en filtrage/éval, (b) augmenter le côté Fon.
# Les PARASITES du dico (faux candidats) sont volontairement EXCLUS.
MONTH_VARIANTS = {
    1:  ["aluùnsùn", "janvyé"],
    2:  ["zofínkplɔ́sùn", "zofínkplɔsún"],
    3:  [],
    4:  ["lǐdósùn"],
    5:  ["nǔxwasùn", "nukúnxwasùn"],
    6:  ["ayidosun", "ayǐɖósùn"],
    7:  ["liyasùn"],
    8:  ["avivɔsùn", "avivɔsun", "awutusùn"],   # awutusùn = variante « mois de la maladie »
    9:  ["zǒsùn"],
    10: ["kɔnyasun"],
    11: ["abɔ̌xwisùn"],
    12: ["woosun"],
}
# parasites observés dans le dico, à ne jamais traiter comme noms de mois :
MONTH_NOISE = {"afatɔ́n", "azan", "azanzan", "suntɔn", "azan ɔ", "wǒsun", "suntɔ́n"}

# formes acceptées (canonique + variantes) et index sans-tons -> num
ACCEPTED = {num: {MONTH_BY_NUM[num][2]} | set(MONTH_VARIANTS.get(num, []))
            for num in MONTH_BY_NUM}
_TONELESS_TO_NUM = {}
for _num, _forms in ACCEPTED.items():
    for _f in _forms:
        _TONELESS_TO_NUM.setdefault(strip_tones(_f.lower()), _num)


def canonical_month(token: str):
    """Renvoie (num, forme canonique fon) pour un mois écrit dans n'importe quelle
    variante acceptée (tolérant aux tons). None si non reconnu / parasite."""
    t = unicodedata.normalize("NFC", token.strip().lower())
    if t in MONTH_NOISE:
        return None
    for num, forms in ACCEPTED.items():
        if t in {f.lower() for f in forms}:
            return num, MONTH_BY_NUM[num][2]
    num = _TONELESS_TO_NUM.get(strip_tones(t))
    return (num, MONTH_BY_NUM[num][2]) if num else None


def same_month(a: str, b: str) -> bool:
    ca, cb = canonical_month(a), canonical_month(b)
    return ca is not None and ca == cb


# ─── Gabarit de date fon (révélé par Gemini, ordre jour→mois→année) ──────────
# Forme : « azǎn <jour> gbe ɖò <mois> xwè <année> tɔn mɛ »  (locatif ɖò … mɛ)
# Sans année : « azǎn <jour> gbe ɖò <mois> mɛ ».
# Gabarit VALIDÉ par le locuteur (jour, mois et année).
def fon_date_phrase(day_fon: str, month_fon: str, year_fon: str | None = None) -> str:
    if year_fon:
        return f"azǎn {day_fon} gbe ɖò {month_fon} xwè {year_fon} tɔn mɛ"
    return f"azǎn {day_fon} gbe ɖò {month_fon} mɛ"


def date_components(day: int, month_num: int, year: int) -> dict:
    """Renvoie les 3 composants, en chiffres / mots FR / mots Fon (jour & année par règles)."""
    _, fr_m, fon_m, meaning = MONTH_BY_NUM[month_num]
    # jour 1 : 'premier' en français, cardinal ailleurs
    day_fr_words = "premier" if day == 1 else fr_number(day)
    year_fr_words = fr_number(year)
    return {
        "day": day, "month_num": month_num, "year": year,
        "day_fon": normalize_fon(convert(day)),
        "month_fon": fon_m,
        "year_fon": normalize_fon(convert(year)),
        "day_fr_digit": str(day),
        "day_fr_words": day_fr_words,
        "month_fr": fr_m,
        "year_fr_digit": str(year),
        "year_fr_words": fr_number(year),
        "month_meaning": meaning,
        # rendus FR prêts à l'emploi (chiffres et mots)
        "fr_digit": f"{day} {fr_m} {year}",
        "fr_words": f"{day_fr_words} {fr_m} {year_fr_words}".replace("  ", " "),
        # composants Fon (la syntaxe finale est laissée au carrier)
        "fon_parts": [normalize_fon(convert(day)), fon_m, normalize_fon(convert(year))],
        # phrase de date assemblée via le gabarit révélé (déterministe)
        "fon_full": fon_date_phrase(normalize_fon(convert(day)), fon_m,
                                    normalize_fon(convert(year))),
        "variants_fon": MONTH_VARIANTS.get(month_num, []),
    }


def gen_dates(n: int, year_lo: int = 1990, year_hi: int = 2099, seed: int = 11):
    """Échantillon de dates : couvre les 12 mois, jours variés, années réversibles."""
    random.seed(seed)
    rows = []
    # garantir au moins une date par mois (jour 1 et un jour milieu)
    for num in range(1, 13):
        for d in (1, 15, DAYS_IN_MONTH[num]):
            rows.append(date_components(d, num, random.randint(year_lo, year_hi)))
    # remplissage aléatoire
    while len(rows) < n:
        num = random.randint(1, 12)
        d = random.randint(1, DAYS_IN_MONTH[num])
        rows.append(date_components(d, num, random.randint(year_lo, year_hi)))
    return rows[:max(n, 36)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=120)
    ap.add_argument("--out", default=str(BACKEND / "datasets/synth/dates.jsonl"))
    args = ap.parse_args()

    rows = gen_dates(args.n)
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))

    print(f"DATES : {len(rows)} générées -> {out}\n")
    print("— table des mois —")
    for num, fr, fon, meaning in MONTHS:
        print(f"  {num:>2} {fr:<10} {fon:<14} ({meaning})")
    print("\n— échantillon (FR ↔ Fon assemblé) —")
    for r in random.sample(rows, 6):
        print(f"  FR  : {r['fr_words']}   ({r['fr_digit']})")
        print(f"  FON : {r['fon_full']}")
        if r['variants_fon']:
            print(f"        variantes mois acceptées: {r['variants_fon']}")
        print()

    # auto-test : toutes les formes Gemini/dico sont bien reconnues comme le bon mois
    checks = [("woosun", 12), ("aluùnsùn", 1), ("ayǐɖósùn", 6), ("zǒsùn", 9),
              ("XWÈJÍSÙN", 3), ("afatɔ́n", None)]
    print("— reconnaissance des variantes (canonical_month) —")
    for tok, exp in checks:
        got = canonical_month(tok)
        ok = (got[0] if got else None) == exp
        print(f"  {tok:<14} -> {got}  {'✓' if ok else '✗'}")


if __name__ == "__main__":
    main()
