#!/usr/bin/env python3
"""
Fusionne les datasets (nombres + dates), déduplique, et produit des splits
train/dev/test STRATIFIÉS (par direction × bande). 100% hors-ligne.

Augmentation diacritique optionnelle (--aug-diacritics p) : sur le TRAIN seulement,
ajoute pour les exemples fon2fr une variante où le Fon d'ENTRÉE est sans tons
(robustesse aux graphies réelles). On n'altère jamais une SORTIE fon.

    python3 dataset_tools/assemble_splits.py --dev 0.1 --test 0.1 --aug-diacritics 0.2
"""
import argparse, json, random, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(HERE))
from fr_to_fon import strip_tones   # noqa: E402

SYNTH = BACKEND / "datasets/synth"
SOURCES = {"number": SYNTH / "dataset_number.jsonl", "date": SYNTH / "dataset_date.jsonl"}


def load(p, slot):
    return [{**json.loads(l), "slot": slot}
            for l in p.read_text().splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", type=float, default=0.1)
    ap.add_argument("--test", type=float, default=0.1)
    ap.add_argument("--aug-diacritics", type=float, default=0.0,
                    help="proportion de fon2fr (train) dupliqués en entrée sans tons")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    # 1. charger + fusionner
    rows = []
    for slot, p in SOURCES.items():
        if p.exists():
            rows += load(p, slot)
        else:
            print(f"⚠ absent: {p.name} (slot {slot} ignoré)")

    # 2. dédup (src, tgt, direction)
    seen, uniq = set(), []
    for r in rows:
        k = (r["src"], r["tgt"], r["direction"])
        if k not in seen:
            seen.add(k); uniq.append(r)
    print(f"Fusion : {len(rows)} → {len(uniq)} après dédup")

    # 3. split stratifié par (direction, band)
    groups = defaultdict(list)
    for r in uniq:
        groups[(r["direction"], r["band"])].append(r)
    train, dev, test = [], [], []
    for g in groups.values():
        rng.shuffle(g)
        n = len(g)
        n_test = int(n * args.test)
        n_dev = int(n * args.dev)
        test += g[:n_test]
        dev += g[n_test:n_test + n_dev]
        train += g[n_test + n_dev:]

    # 4. augmentation diacritique (train, fon2fr only)
    aug = 0
    if args.aug_diacritics > 0:
        extra = []
        for r in train:
            if r["direction"] == "fon2fr" and rng.random() < args.aug_diacritics:
                toneless = strip_tones(r["src"])
                if toneless != r["src"]:
                    extra.append({**r, "src": toneless, "aug": "toneless"})
        train += extra; aug = len(extra)
    rng.shuffle(train)

    # 5. écrire
    for name, part in (("train", train), ("dev", dev), ("test", test)):
        (SYNTH / f"{name}.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in part))

    # 6. rapport
    def stats(part):
        return (f"{len(part):>5}  "
                f"dir={dict(Counter(r['direction'] for r in part))}  "
                f"slot={dict(Counter(r['slot'] for r in part))}")
    print(f"train : {stats(train)}" + (f"  (+{aug} aug toneless)" if aug else ""))
    print(f"dev   : {stats(dev)}")
    print(f"test  : {stats(test)}")
    print(f"\n→ {SYNTH}/train.jsonl, dev.jsonl, test.jsonl")
    print("Note : split aléatoire (carriers possiblement partagés entre splits). "
          "Pour un test « carriers inédits », il faudra tagger l'id de carrier à l'assemblage.")


if __name__ == "__main__":
    main()
