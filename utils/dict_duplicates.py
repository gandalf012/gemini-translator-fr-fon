#!/usr/bin/env python3
"""
Rapport des DOUBLONS de graphie du dictionnaire fon (lecture seule).

Beaucoup de mots existent sous plusieurs graphies tonales. On regroupe par squelette
(forme sans tons) et on classe :
  - MÊME MOT  : les variantes partagent un sens → proposer UNE graphie canonique
                (la plus diacritée) ; les autres sont des doublons à fusionner.
  - MIXTE     : recouvrement partiel (ex. nyɔnu = « femme » ×4 + « satisfaction ») → à arbitrer.
  - HOMOGRAPHE: sens disjoints (ex. kpo = et / bâton / colline) → NE PAS fusionner.

Sert à curer le dico (UNE forme canonique par mot) pour fiabiliser tons & ancres.

Usage :
    python utils/dict_duplicates.py                       # rapport complet -> fichier
    python utils/dict_duplicates.py --srt sortie_fon.srt  # priorise les mots de ce SRT
"""
import argparse
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DICT = ROOT / "data" / "dictionnaire_fon_french.json"


def strip_tones(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def n_marks(s):
    return sum(1 for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) == "Mn")


def classify(forms: dict):
    """forms: {graphie: set(sens)} → ('même'|'mixte'|'homographe', canonique|None)."""
    sets = [m for m in forms.values() if m]
    diac = [f for f in forms]
    canonical = max(diac, key=lambda f: (n_marks(f), f))
    if len(sets) <= 1:
        return "même", canonical                      # variantes sans gloss → même mot
    inter = set.intersection(*sets)
    if inter:
        return ("même" if len(sets) == len(forms) else "mixte"), canonical
    shares = any(not a.isdisjoint(b) for i, a in enumerate(sets) for b in sets[i + 1:])
    return ("mixte", canonical) if shares else ("homographe", None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--srt", type=Path, help="priorise les squelettes présents dans ce .srt fon")
    ap.add_argument("--out", type=Path, default=ROOT / "dict_duplicates_report.txt")
    args = ap.parse_args()

    data = json.loads(DICT.read_text(encoding="utf-8"))["entries"]
    groups: dict[str, dict] = defaultdict(dict)

    def add(w, trans):
        w = unicodedata.normalize("NFC", w).lower()
        if w and " " not in w:
            groups[strip_tones(w)].setdefault(w, set()).update(t.lower() for t in (trans or []))

    for fw, e in data.items():
        if isinstance(e, dict):
            add(fw, e.get("translations_fr"))
            for tv in e.get("tonal_variants", []) or []:
                if isinstance(tv, dict):
                    add(tv.get("word", ""), tv.get("translations_fr"))

    priority = set()
    if args.srt and args.srt.exists():
        for w in __import__("re").findall(r"[^\W\d_]+", args.srt.read_text(encoding="utf-8").lower()):
            priority.add(strip_tones(w))

    buckets = {"même": [], "mixte": [], "homographe": []}
    for tl, forms in groups.items():
        if len(forms) < 2:
            continue
        kind, canon = classify(forms)
        buckets[kind].append((tl, forms, canon))

    def fmt(tl, forms, canon):
        parts = [f"{f}={sorted(m)[:4]}" if m else f"{f}=(—)" for f, m in forms.items()]
        head = f"[{tl}]" + (f"  canonique→ {canon}" if canon else "  (homographe : NE PAS fusionner)")
        return head + "\n    " + "  |  ".join(parts)

    lines = ["# DOUBLONS DE GRAPHIE — proposition de curation (forme canonique = la plus diacritée)",
             f"# total squelettes à doublons: même={len(buckets['même'])} "
             f"mixte={len(buckets['mixte'])} homographe={len(buckets['homographe'])}", ""]

    if priority:
        prio = [b for k in buckets for b in buckets[k] if b[0] in priority]
        lines.append(f"═══ MOTS DU SRT À TRAITER EN PRIORITÉ ({len(prio)}) ═══")
        lines += [fmt(*b) for b in sorted(prio)] + [""]

    for kind, title in (("même", "MÊME MOT — fusionner vers la canonique"),
                        ("mixte", "MIXTE — à arbitrer (sens partiellement différents)"),
                        ("homographe", "HOMOGRAPHES — garder distincts")):
        lines.append(f"═══ {title} ({len(buckets[kind])}) ═══")
        lines += [fmt(*b) for b in sorted(buckets[kind])]
        lines.append("")

    args.out.write_text("\n".join(lines), encoding="utf-8")
    print(f"→ {args.out}")
    print(f"squelettes à doublons : même={len(buckets['même'])}  "
          f"mixte={len(buckets['mixte'])}  homographe={len(buckets['homographe'])}")
    if priority:
        print(f"dont {len([b for k in buckets for b in buckets[k] if b[0] in priority])} présents dans le SRT")


if __name__ == "__main__":
    main()
