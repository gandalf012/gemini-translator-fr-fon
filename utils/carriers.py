#!/usr/bin/env python3
"""
Génère des PHRASES PORTEUSES françaises naturelles via Gemini, avec un placeholder
au lieu du nombre/de la date. Le nombre n'est JAMAIS écrit par Gemini : il est
réinjecté ensuite par les règles (assemble.py).

Slots :
  - number : un jeton ⟦N⟧ à la place d'un nombre / quantité / prix
  - date   : un jour ⟦D⟧ + une année ⟦Y⟧ + un vrai nom de mois en toutes lettres

Domaines (vie quotidienne au Bénin, cible agriculteurs / commerçants) :
  commerce, marché, agriculture, argent, age, transport, ecole, cuisine.

Lancer :
    python3 dataset_tools/carriers.py --slot number --domain marche --n 20
    python3 dataset_tools/carriers.py --slot date --n 15 --out datasets/synth/carriers_date.jsonl
    python3 dataset_tools/carriers.py --slot number --dry-run     # montre le PROMPT, sans API
"""
import argparse, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(HERE))
from fr_to_fon import load_env   # noqa: E402  (n'importe pas genai)

DEFAULT_MODEL = "gemini-3-flash-preview"
DOMAINS = ["commerce", "marche", "agriculture", "argent", "age",
           "transport", "ecole", "cuisine"]

_DOMAIN_HINT = {
    "commerce":   "achat/vente, boutique, client, marchandise",
    "marche":     "marché, étals, quantités, sacs, mesures",
    "agriculture":"champ, récolte, semences, maïs, igname, élevage",
    "argent":     "prix en francs CFA, monnaie, paiement, dette, épargne",
    "age":        "âge des personnes, années, anniversaire",
    "transport":  "zémidjan, taxi, distance, passagers, trajet",
    "ecole":      "élèves, classe, cahiers, notes, effectifs",
    "cuisine":    "ingrédients, portions, recettes, quantités",
}

# styles de longueur (variété demandée)
LENGTH_STYLES = {
    "court": "TRÈS COURTES (4 à 7 mots).",
    "moyen": "des phrases complètes et naturelles (8 à 15 mots).",
    "long":  "composées de DEUX phrases séparées par un point : le jeton apparaît dans "
             "l'UNE des deux, l'autre apporte un contexte plausible.",
}

PROMPT_NUMBER = """\
Génère {n} phrases françaises NATURELLES de la vie quotidienne au Bénin.
Domaine : {domain} ({hint}).
Longueur : {length_rule}

CONTRAINTES STRICTES :
- Chaque item contient EXACTEMENT UNE fois le jeton ⟦N⟧, à l'endroit d'un nombre \
(quantité, prix, effectif…).
- N'écris AUCUN chiffre ni nombre en toutes lettres — uniquement ⟦N⟧.
- Varie la position du jeton et les tournures ; registre quotidien, pas soutenu.
- Phrases plausibles qu'un commerçant ou agriculteur dirait réellement.

Réponds UNIQUEMENT en JSON : [{{"carrier": "…⟦N⟧…"}}]"""

PROMPT_DATE = """\
Génère {n} phrases françaises NATURELLES de la vie quotidienne au Bénin.
Domaine : {domain} ({hint}).
Longueur : {length_rule}

CONTRAINTES STRICTES :
- Chaque item contient UNE date : le JOUR remplacé par ⟦D⟧, l'ANNÉE par ⟦Y⟧, \
et un VRAI nom de mois en toutes lettres (janvier … décembre).
  Exemple : "Je suis né le ⟦D⟧ mars ⟦Y⟧."
- Parfois sans année (juste ⟦D⟧ + mois) : "Le marché se tient le ⟦D⟧ juin."
- N'écris AUCUN chiffre. Varie mois, tournures, position.

Réponds UNIQUEMENT en JSON : [{{"carrier": "…⟦D⟧… mois …⟦Y⟧…"}}]"""

PROMPTS = {"number": PROMPT_NUMBER, "date": PROMPT_DATE}
SLOT_TOKENS = {"number": {"⟦N⟧"}, "date": {"⟦D⟧"}}     # jetons obligatoires minimum


def build_prompt(slot: str, domain: str, n: int, length: str) -> str:
    return PROMPTS[slot].format(n=n, domain=domain, hint=_DOMAIN_HINT[domain],
                                length_rule=LENGTH_STYLES[length])


def _extract_json_list(text: str) -> list:
    """Tolère : array pur, array noyé dans du texte, NDJSON, objets concaténés."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        v = json.loads(text)
        return v if isinstance(v, list) else [v]
    except json.JSONDecodeError:
        pass
    m = re.search(r"\[.*\]", text, re.S)          # premier bloc [...]
    if m:
        try:
            v = json.loads(m.group(0))
            if isinstance(v, list):
                return v
        except json.JSONDecodeError:
            pass
    out = []                                       # repli : objets {...} un par un
    for chunk in re.findall(r"\{[^{}]*\}", text, re.S):
        try:
            out.append(json.loads(chunk))
        except json.JSONDecodeError:
            pass
    return out


def call_gemini(prompt: str, model: str):
    from google import genai
    from google.genai import types
    load_env()
    import os
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    resp = client.models.generate_content(
        model=model, contents=prompt,
        config=types.GenerateContentConfig(temperature=0.9,
                                            response_mime_type="application/json"),
    )
    return _extract_json_list(resp.text or "")


def valid_carrier(carrier: str, slot: str) -> bool:
    return bool(carrier) and SLOT_TOKENS[slot] <= set(re.findall(r"⟦[A-Z]⟧", carrier))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=PROMPTS, default="number")
    ap.add_argument("--domain", choices=DOMAINS + ["all"], default="all")
    ap.add_argument("--length", choices=list(LENGTH_STYLES) + ["mix"], default="mix")
    ap.add_argument("--n", type=int, default=8, help="phrases par (domaine × longueur)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--dry-run", action="store_true", help="montre le PROMPT, sans API")
    ap.add_argument("--out")
    args = ap.parse_args()

    domains = DOMAINS if args.domain == "all" else [args.domain]
    lengths = list(LENGTH_STYLES) if args.length == "mix" else [args.length]

    if args.dry_run:
        for dom in domains:
            for ln in lengths:
                print("═" * 70)
                print(f"[slot={args.slot} | domaine={dom} | longueur={ln}]\n")
                print(build_prompt(args.slot, dom, args.n, ln))
        print("═" * 70, "\n(--dry-run : aucun appel API effectué)")
        return 0

    rows, dropped = [], 0
    for dom in domains:
        for ln in lengths:
            result = call_gemini(build_prompt(args.slot, dom, args.n, ln), args.model) or []
            for item in result:
                c = (item or {}).get("carrier", "").strip()
                if valid_carrier(c, args.slot):
                    rows.append({"carrier": c, "domain": dom, "slot": args.slot, "length": ln})
                else:
                    dropped += 1

    out = Path(args.out or BACKEND / f"datasets/synth/carriers_{args.slot}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    from collections import Counter
    print(f"CARRIERS : {len(rows)} retenus, {dropped} rejetés (placeholder manquant) -> {out}")
    print(f"  longueurs : {dict(Counter(r['length'] for r in rows))}\n")
    for r in rows[:12]:
        print(f"  [{r['domain']:<11}|{r['length']:<5}] {r['carrier']}")


if __name__ == "__main__":
    main()
