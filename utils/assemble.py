#!/usr/bin/env python3
"""
Assemble le dataset de TRADUCTION (nombres ET dates en contexte).

Flux (par slot) :
  1. (API, une fois) traduit chaque carrier FR -> Fon via fr_to_fon, placeholders
     préservés. Pour les dates, le MOIS rendu par Gemini est normalisé vers la forme
     canonique (canonical_month). Résultat mis en CACHE.
  2. (hors-ligne) réinjecte des NOMBRES / des JOURS+ANNÉES (formes règles) dans
     chaque carrier bilingue -> paires de phrases Fon/FR.

Garde-fous : valeur présente des 2 côtés, pas de placeholder résiduel, sens Fon→FR
réservé aux valeurs réversibles (nombres) ; les dates sont toujours réversibles.

Cible ~1500 au total, ratio 70/30 (nombres/dates). Exemples :
    python3 dataset_tools/assemble.py --slot number --per-carrier 3
    python3 dataset_tools/assemble.py --slot date   --per-carrier 3
    python3 dataset_tools/assemble.py --slot number --expand        # phase 2 seule (hors-ligne)
"""
import argparse, importlib.util, json, random, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(HERE))
SYNTH = BACKEND / "datasets/synth"

# fon_dates (mois, convert, fr_number, canonical_month…)
_spec = importlib.util.spec_from_file_location("fd", HERE / "fon_dates.py")
fd = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(fd)
convert, fr_number, normalize_fon = fd.convert, fd.fr_number, fd.normalize_fon
MONTH_BY_NUM, DAYS_IN_MONTH, canonical_month = fd.MONTH_BY_NUM, fd.DAYS_IN_MONTH, fd.canonical_month
FR_MONTH_TO_NUM = {fr: num for num, fr, _fon, _m in fd.MONTHS}

ANY_PLACEHOLDER = re.compile(r"⟦[A-Z]+⟧")
EDGE = ".,;:!?\"'()[]{}…–—«»"
NUMBERS = SYNTH / "numbers.jsonl"


def paths(slot):
    return (SYNTH / f"carriers_{slot}.jsonl",
            SYNTH / f"carriers_{slot}.fon.jsonl",
            SYNTH / f"dataset_{slot}.jsonl")


def load_jsonl(p): return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def other_placeholders(s, allowed): return [p for p in ANY_PLACEHOLDER.findall(s) if p not in allowed]


# ─── mois : détection FR + normalisation Fon → canonique ─────────────────────

def detect_month_num(carrier_fr: str):
    for w in re.findall(r"[a-zà-ÿ]+", carrier_fr.lower()):
        if w in FR_MONTH_TO_NUM:
            return FR_MONTH_TO_NUM[w]
    return None


def normalize_fon_month(fon: str, month_num: int):
    """Remplace le token de mois rendu par Gemini par la forme canonique. (carrier, ok)."""
    toks = fon.split()
    for i, t in enumerate(toks):
        core = t.strip(EDGE)
        cm = canonical_month(core)
        if cm and cm[0] == month_num:
            toks[i] = t.replace(core, MONTH_BY_NUM[month_num][2])
            return " ".join(toks), True
    return fon, False


# ─── Phase 1 : traduction des carriers (API) ─────────────────────────────────

def translate(slot, model, retranslate):
    CARRIERS, CACHE, _ = paths(slot)
    if CACHE.exists() and not retranslate:
        print(f"Cache présent ({CACHE.name}) — phase 1 sautée (--retranslate pour forcer).")
        return
    from fr_to_fon import FrToFonTranslator
    carriers = load_jsonl(CARRIERS)
    print(f"Phase 1 [{slot}] : traduction de {len(carriers)} carriers FR→Fon (API)…")
    fon_list = FrToFonTranslator(model=model).translate_many([c["carrier"] for c in carriers])

    rows, drop = [], 0
    for c, fon in zip(carriers, fon_list):
        if not fon:
            drop += 1; continue
        base = {"carrier": c["carrier"], "domain": c.get("domain", ""),
                "length": c.get("length", "")}
        if slot == "number":
            if "⟦N⟧" in fon and not other_placeholders(fon, {"⟦N⟧"}):
                rows.append({**base, "fon_carrier": fon}); continue
            drop += 1
        else:  # date
            mnum = detect_month_num(c["carrier"])
            has_year = "⟦Y⟧" in c["carrier"]
            need = {"⟦D⟧"} | ({"⟦Y⟧"} if has_year else set())
            if mnum is None or not need <= set(ANY_PLACEHOLDER.findall(fon)) \
               or other_placeholders(fon, need):
                drop += 1; continue
            fon_norm, ok = normalize_fon_month(fon, mnum)
            if not ok:
                drop += 1; continue
            rows.append({**base, "fon_carrier": fon_norm, "month_num": mnum, "has_year": has_year})

    CACHE.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    print(f"  → {len(rows)}/{len(carriers)} carriers bilingues valides (rejetés {drop}) -> {CACHE.name}")


# ─── Phase 2 : expansion ─────────────────────────────────────────────────────

BAND_WEIGHTS = {"0-20": 6, "21-99": 6, "100-999": 5, "1k-9k": 3,
                "10k-99k": 1, "100k-999k": 1, "millions": 1, "milliards": 1}


def _weighted_pick(numbers, k, rng):
    weights = [BAND_WEIGHTS.get(n["band"], 1) for n in numbers]
    picked, seen = [], set()
    for cand in rng.choices(numbers, weights=weights, k=k * 4):
        if cand["int"] not in seen:
            seen.add(cand["int"]); picked.append(cand)
        if len(picked) >= k:
            break
    return picked


def expand_number(per_carrier, min_value, rng):
    _, CACHE, OUT = paths("number")
    carriers = load_jsonl(CACHE)
    numbers = [n for n in load_jsonl(NUMBERS) if n["int"] >= min_value]
    rows, drop = [], 0
    for c in carriers:
        for num in _weighted_pick(numbers, per_carrier, rng):
            fr_w = c["carrier"].replace("⟦N⟧", num["fr"])
            fr_d = c["carrier"].replace("⟦N⟧", str(num["int"]))
            fon_s = c["fon_carrier"].replace("⟦N⟧", num["fon"])
            if ANY_PLACEHOLDER.search(fon_s) or ANY_PLACEHOLDER.search(fr_w):
                drop += 1; continue
            meta = {"band": num["band"], "reversible": num["reversible"],
                    "domain": c["domain"], "length": c["length"], "n": num["int"]}
            rows += [{"src": fr_w, "tgt": fon_s, "direction": "fr2fon", "fr_form": "words", **meta},
                     {"src": fr_d, "tgt": fon_s, "direction": "fr2fon", "fr_form": "digit", **meta}]
            if num["reversible"]:
                rows.append({"src": fon_s, "tgt": fr_w, "direction": "fon2fr", "fr_form": "words", **meta})
    return rows, drop, OUT


def expand_date(per_carrier, rng):
    _, CACHE, OUT = paths("date")
    carriers = load_jsonl(CACHE)
    rows, drop = [], 0
    for c in carriers:
        mnum, has_year, fr_c, fon_c = c["month_num"], c["has_year"], c["carrier"], c["fon_carrier"]
        seen = set()
        for _ in range(per_carrier * 3):
            day = rng.randint(1, DAYS_IN_MONTH[mnum])
            year = rng.randint(1990, 2099) if has_year else None
            if (day, year) in seen:
                continue
            seen.add((day, year))
            day_w = "premier" if day == 1 else fr_number(day)
            fr_w = fr_c.replace("⟦D⟧", day_w)
            fr_d = fr_c.replace("⟦D⟧", str(day))
            fon_s = fon_c.replace("⟦D⟧", normalize_fon(convert(day)))
            if has_year:
                fr_w = fr_w.replace("⟦Y⟧", fr_number(year))
                fr_d = fr_d.replace("⟦Y⟧", str(year))
                fon_s = fon_s.replace("⟦Y⟧", normalize_fon(convert(year)))
            if ANY_PLACEHOLDER.search(fon_s) or ANY_PLACEHOLDER.search(fr_w):
                drop += 1; continue
            meta = {"band": "date", "reversible": True, "domain": c["domain"],
                    "length": c["length"], "day": day, "year": year, "month_num": mnum}
            rows += [{"src": fr_w, "tgt": fon_s, "direction": "fr2fon", "fr_form": "words", **meta},
                     {"src": fr_d, "tgt": fon_s, "direction": "fr2fon", "fr_form": "digit", **meta},
                     {"src": fon_s, "tgt": fr_w, "direction": "fon2fr", "fr_form": "words", **meta}]
            if len([1 for _ in seen]) >= per_carrier:
                break
    return rows, drop, OUT


def report(slot, rows, drop, OUT):
    from collections import Counter
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    print(f"Phase 2 [{slot}] : {len(rows)} paires (rejetées {drop}) -> {OUT.name}")
    print(f"  directions : {dict(Counter(r['direction'] for r in rows))}")
    print(f"  bandes     : {dict(Counter(r['band'] for r in rows))}")
    print(f"  longueurs  : {dict(Counter(r['length'] for r in rows))}")
    for r in random.Random(0).sample(rows, min(4, len(rows))):
        print(f"  [{r['direction']}] SRC: {r['src']}")
        print(f"            TGT: {r['tgt']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=["number", "date"], default="number")
    ap.add_argument("--translate", action="store_true")
    ap.add_argument("--expand", action="store_true")
    ap.add_argument("--retranslate", action="store_true")
    ap.add_argument("--model", default="gemini-3-flash-preview")
    ap.add_argument("--per-carrier", type=int, default=3)
    ap.add_argument("--min-value", type=int, default=2, help="(nombres) accord FR pluriel")
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()

    do_all = not (args.translate or args.expand)
    if args.translate or args.retranslate or do_all:
        translate(args.slot, args.model, args.retranslate)
    if args.expand or do_all:
        rng = random.Random(args.seed)
        if args.slot == "number":
            rows, drop, OUT = expand_number(args.per_carrier, args.min_value, rng)
        else:
            rows, drop, OUT = expand_date(args.per_carrier, rng)
        report(args.slot, rows, drop, OUT)


if __name__ == "__main__":
    main()
