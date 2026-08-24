#!/usr/bin/env python3
"""
Test d'assemblage d'une DATE de bout en bout :
  1. carrier FR avec ⟦D⟧ (jour) et ⟦Y⟧ (année), mois en clair
  2. fr_to_fon (Gemini) -> carrier Fon, placeholders préservés
  3. réinjection du jour/année par les règles (convert)
  4. comparaison du mois rendu par Gemini avec la table validée (fon_dates.MONTHS)

Lancer (consomme l'API Gemini, clé GEMINI_API_KEY dans .env) :
    python3 dataset_tools/test_date_assembly.py
    python3 dataset_tools/test_date_assembly.py --model gemini-2.5-flash
"""
import argparse, importlib.util, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(HERE))

from fr_to_fon import FrToFonTranslator, PLACEHOLDER_RE   # noqa: E402

spec = importlib.util.spec_from_file_location("fd", HERE / "fon_dates.py")
fd = importlib.util.module_from_spec(spec); spec.loader.exec_module(fd)

# Dates de test (jour, mois_num, année) + gabarit FR
CASES = [
    (5,  3,  2026, "Nous sommes le ⟦D⟧ {mois} ⟦Y⟧."),
    (1,  1,  2000, "Je suis né le ⟦D⟧ {mois} ⟦Y⟧."),
    (28, 12, 2025, "Le marché aura lieu le ⟦D⟧ {mois} ⟦Y⟧."),
    (15, 6,  2024, "Les semailles commencent le ⟦D⟧ {mois}."),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini-3-flash-preview")
    args = ap.parse_args()

    comps = [fd.date_components(d, m, y) for d, m, y, _ in CASES]
    carriers = [tpl.format(mois=c["month_fr"]) for (_, _, _, tpl), c in zip(CASES, comps)]

    print("Carriers FR envoyés :")
    for s in carriers:
        print("  ", s)
    print("\nAppel Gemini (FR -> Fon)…\n")

    tr = FrToFonTranslator(model=args.model)
    fon_carriers = tr.translate_many(carriers)

    for (d, m, y, _), c, fr, fon in zip(CASES, comps, carriers, fon_carriers):
        print("─" * 70)
        print(f"FR        : {fr}")
        print(f"  → réel  : {c['fr_words']}   ({c['fr_digit']})")
        if not fon:
            print("FON       : (échec / placeholders perdus)")
            continue
        assembled = fon.replace("⟦D⟧", c["day_fon"]).replace("⟦Y⟧", c["year_fon"])
        print(f"FON carrier: {fon}")
        print(f"FON assemblé: {assembled}")
        print(f"  jour={c['day_fon']}  année={c['year_fon']}")
        print(f"  mois (table validée) = {c['month_fon']}  ← à comparer au mois rendu par Gemini")
        residual = PLACEHOLDER_RE.findall(assembled)
        if residual:
            print(f"  ⚠ placeholders résiduels: {residual}")
    print("─" * 70)
    print("\nÀ vérifier (œil de locuteur) :")
    print("  1. ordre des constituants (jour / mois / année) en fon")
    print("  2. le mois choisi par Gemini == table validée ?")
    print("  3. particules/connecteurs de date corrects et naturels")


if __name__ == "__main__":
    main()
