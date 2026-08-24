#!/usr/bin/env python3
"""
Enrichit dict/fon/dictionnaire_fon_french.json avec le savoir validé du projet :
  - lexique numérique complet (unités, paliers, multiplicateurs)
  - 12 mois canoniques  + dé-bruitage des faux mois
  - vocabulaire dates / opérations

RÈGLE ANTI-DOUBLON (demandée) : avant d'ajouter un mot, on cherche sa forme
SANS DIACRITIQUES (NFC + retrait des tons). Si une entrée existe déjà sous cette
forme (variante diacritique), on FUSIONNE (dans translations_fr si même graphie,
sinon en tonal_variant) plutôt que de créer un doublon.

Dry-run par défaut ; --apply écrit (avec backup .bak).
    python3 dataset_tools/enrich_dict.py            # montre le plan
    python3 dataset_tools/enrich_dict.py --apply     # applique + backup
"""
import argparse, importlib.util, json, shutil, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
DICT = BACKEND / "dict" / "fon" / "dictionnaire_fon_french.json"
SYNTH = BACKEND / "datasets" / "synth"
EDGE = ".,;:!?\"'()[]{}…–—«»"

_spec = importlib.util.spec_from_file_location("fd", HERE / "fon_dates.py")
fd = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(fd)


def nfc(s): return unicodedata.normalize("NFC", s)
def toneless(s): return "".join(c for c in unicodedata.normalize("NFD", nfc(s).lower())
                                 if unicodedata.category(c) != "Mn")


# ─── Contenu à injecter ──────────────────────────────────────────────────────

NUMBERS = {
    "vɔ̌": "zéro", "ɖokpó": "un", "we": "deux", "atɔn": "trois", "ɛnɛ": "quatre",
    "atɔ́ɔ́n": "cinq", "ayizɛ́n": "six", "tɛ́nwe": "sept", "tántɔn": "huit", "tɛ́nnɛ": "neuf",
    "wǒ": "dix", "wǒ-ɖokpó": "onze", "wěwe": "douze", "wǎtɔn": "treize", "wɛnɛ": "quatorze",
    "afɔtɔn": "quinze", "afɔtɔn-nukún-ɖokpó": "seize", "afɔtɔn-nukún-we": "dix-sept",
    "afɔtɔn-nukún-atɔn": "dix-huit", "afɔtɔn-nukún-ɛnɛ": "dix-neuf",
    "ko": "vingt", "koatɔ́n": "vingt-cinq", "gban": "trente", "gbantɔ́n": "trente-cinq",
    "kanɖé": "quarante", "kanwe": "quatre-vingts", "kantɔn": "cent vingt", "kɛnnɛ": "cent soixante",
    "afɔɖé": "deux cents", "afɔwe": "quatre cents", "nǔwɔntɔn": "six cents", "afɛnɛ": "huit cents",
    "afatɔ́n": "mille", "afayizɛ́n": "mille deux cents", "afɔtɛ́nwe": "mille quatre cents",
    "afɔtántɔn": "mille six cents", "afɔtɛ́nnɛ": "mille huit cents", "afɔwó": "deux mille",
    "děgba": "quatre mille", "adɔ̌kpo": "vingt mille", "lǐvi": "million", "lǐva": "milliard",
}

# mois canoniques depuis fon_dates (validés)
MONTHS = {fon: fr for _num, fr, fon, _m in fd.MONTHS}

# vocabulaire dates / opérations (fusion dans entrées existantes)
VOCAB = {
    "azǎn": ["date"],            # déjà "jour", "journée"
    "gbe": ["jour", "occasion (date)"],
    "xwè": ["année"],
    "donu": ["multiplier (×)", "fois"],
    "gɔ́": ["plus (+)"],
    "vlɔ́": ["diviser (÷)"],
}

# entrées à FORCER en tête (sens distinct malgré collision toneless) — exploitables en ancre
FORCE_TOPLEVEL = {"vɔ̌": ["zéro"]}

# dé-bruitage : (mot, traductions FR fausses à retirer)
DENOISE = {
    "afatɔ́n": ["février", "dix mille"],   # afatɔ́n = mille
    "azan": ["avril"],                      # azan = jour
    "azanzan": ["août", "novembre"],
    "suntɔn": ["septembre"],
    # erreurs de nombres confirmées par décodage (cf. audit_dict.py)
    "gbàn": ["soixante"],                   # = 30
    "kanɖé gban": ["quatre-vingt-dix"],     # = 70
    "kanɖé kanɖé": ["soixante"],            # = 80
    "kanwe afɔtɔn": ["dix-neuf", "quatorze", "seize", "treize"],  # = 95
    "xwè kanɖé": ["quinze", "trente", "vingt"],  # bruit (xwè = année)
}


# valeur entière de chaque mot-nombre (pour choisir des exemples où le lexème est SAILLANT)
VALUE = {
    "vɔ̌": 0, "ɖokpó": 1, "we": 2, "atɔn": 3, "ɛnɛ": 4, "atɔ́ɔ́n": 5, "ayizɛ́n": 6,
    "tɛ́nwe": 7, "tántɔn": 8, "tɛ́nnɛ": 9, "wǒ": 10, "wǒ-ɖokpó": 11, "wěwe": 12,
    "wǎtɔn": 13, "wɛnɛ": 14, "afɔtɔn": 15, "afɔtɔn-nukún-ɖokpó": 16, "afɔtɔn-nukún-we": 17,
    "afɔtɔn-nukún-atɔn": 18, "afɔtɔn-nukún-ɛnɛ": 19, "ko": 20, "koatɔ́n": 25, "gban": 30,
    "gbantɔ́n": 35, "kanɖé": 40, "kanwe": 80, "kantɔn": 120, "kɛnnɛ": 160, "afɔɖé": 200,
    "afɔwe": 400, "nǔwɔntɔn": 600, "afɛnɛ": 800, "afatɔ́n": 1000, "afayizɛ́n": 1200,
    "afɔtɛ́nwe": 1400, "afɔtántɔn": 1600, "afɔtɛ́nnɛ": 1800, "afɔwó": 2000,
    "děgba": 4000, "adɔ̌kpo": 20000, "lǐvi": 1000000, "lǐva": 1000000000,
}
MONTH_NUM = {fon: num for num, _fr, fon, _m in fd.MONTHS}


def _dataset_rows():
    rows = []
    for f in ("dataset_number.jsonl", "dataset_date.jsonl"):
        p = SYNTH / f
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            fon, fr = (r["src"], r["tgt"]) if r["direction"] == "fon2fr" else (r["tgt"], r["src"])
            rows.append({"fon": fon, "fr": fr, "fr_form": r.get("fr_form"),
                         "n": r.get("n"), "month_num": r.get("month_num"), "band": r.get("band")})
    return rows


def add_examples(entries, words, cap=3):
    """Exemples RÉELS où le lexème est SAILLANT (nombre == valeur, ou bon mois).
    Cible les entrées sans exemples ; dédup par phrase Fon ; forme en lettres préférée."""
    rows = _dataset_rows()
    added, covered, nocov = 0, [], []
    for w in words:
        e = entries.get(w)
        if not e or e.get("examples"):
            continue
        # 1) exemples saillants (valeur du nombre / mois exact), en toutes lettres
        if w in VALUE:
            cands = [r for r in rows if r["n"] == VALUE[w] and r["fr_form"] == "words"]
        else:
            cands = [r for r in rows if r["band"] == "date"
                     and r["month_num"] == MONTH_NUM.get(w) and r["fr_form"] == "words"]
        # 2) repli : le token apparaît (lexème enfoui dans un plus grand nombre)
        if not cands:
            cands = [r for r in rows if r["fr_form"] == "words"
                     and w in [t.strip(EDGE) for t in r["fon"].split()]]
        found, seen = [], set()
        for r in cands:
            if r["fon"] not in seen:
                seen.add(r["fon"]); found.append({"fon": r["fon"], "fr": r["fr"]})
                if len(found) >= cap:
                    break
        if found:
            e["examples"] = found; added += len(found); covered.append(w)
        else:
            nocov.append(w)
    return added, covered, nocov


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--with-examples", action="store_true",
                    help="attache des exemples réels (dataset) aux entrées sans exemples")
    args = ap.parse_args()

    data = json.loads(DICT.read_text(encoding="utf-8"))
    entries = data["entries"]

    # index toneless -> 1ère clé existante
    tl_index = {}
    for k in entries:
        tl_index.setdefault(toneless(k), k)

    log = {"merge_fr": [], "add_variant": [], "create": [], "denoise": [], "delete": []}

    def add_translation(word, fr):
        """Ajoute (word→fr) en respectant la dédup toneless."""
        if word in entries:                                   # graphie exacte
            tr = entries[word].setdefault("translations_fr", [])
            if fr not in tr:
                tr.append(fr); log["merge_fr"].append(f"{word} += {fr!r}")
            return
        cand = tl_index.get(toneless(word))                   # variante diacritique ?
        if cand:
            tvs = entries[cand].setdefault("tonal_variants", [])
            tv = next((t for t in tvs if t.get("word") == word), None)
            if tv is None:
                if fr in entries[cand].get("translations_fr", []):
                    return                                    # déjà couvert par l'entrée
                tvs.append({"word": word, "translations_fr": [fr]})
                log["add_variant"].append(f"{cand} ⊃ variante {word}→{fr!r}")
            else:
                if fr not in tv["translations_fr"]:
                    tv["translations_fr"].append(fr)
                    log["add_variant"].append(f"{cand}/{word} += {fr!r}")
            return
        entries[word] = {"translations_fr": [fr]}             # nouveau
        tl_index[toneless(word)] = word
        log["create"].append(f"{word} → {fr!r}")

    # 1. dé-bruitage d'abord
    for word, bad in DENOISE.items():
        e = entries.get(word)
        if not e:
            continue
        kept = [t for t in e.get("translations_fr", []) if t not in bad]
        removed = [t for t in e.get("translations_fr", []) if t in bad]
        if removed:
            log["denoise"].append(f"{word} −{removed}")
        if kept:
            e["translations_fr"] = kept
        else:
            del entries[word]; log["delete"].append(word)     # entrée vidée → supprimée

    # 2. injections
    for word, fr in NUMBERS.items():
        add_translation(word, fr)
    for word, fr in MONTHS.items():
        add_translation(word, fr)
    for word, frs in VOCAB.items():
        for fr in frs:
            add_translation(word, fr)

    # 2b. entrées forcées en tête (ex. vɔ̌→zéro, sinon caché en variante de vɔ)
    for word, frs in FORCE_TOPLEVEL.items():
        e = entries.setdefault(word, {"translations_fr": []})
        for fr in frs:
            tr = e.setdefault("translations_fr", [])
            if fr not in tr:
                tr.append(fr); log["create"].append(f"{word} (tête forcée) → {fr!r}")

    # 3. exemples réels (optionnel)
    if args.with_examples:
        words = list(NUMBERS) + list(MONTHS)
        n_ex, covered, nocov = add_examples(entries, words)
        print(f"\n=== examples : {n_ex} ajoutés sur {len(covered)} entrées "
              f"({len(nocov)} sans exemple dispo) ===")
        print("  couvertes :", ", ".join(covered[:25]) + (" …" if len(covered) > 25 else ""))
        print("  sans ex.  :", ", ".join(nocov))

    # rapport
    for k in ("create", "merge_fr", "add_variant", "denoise", "delete"):
        print(f"\n=== {k} ({len(log[k])}) ===")
        for line in log[k][:40]:
            print("  ", line)
        if len(log[k]) > 40:
            print(f"   … +{len(log[k]) - 40}")

    if args.apply:
        bak = DICT.with_suffix(".json.bak")
        if not bak.exists():                     # préserve le backup ORIGINAL (pré-enrichissement)
            shutil.copy(DICT, bak)
        data.setdefault("metadata", {}).setdefault("statistics", {})["total_entries"] = len(entries)
        DICT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n✅ appliqué — backup: {DICT.name}.bak  ({len(entries)} entrées)")
    else:
        print("\n(dry-run — relance avec --apply pour écrire ; un backup .bak sera créé)")


if __name__ == "__main__":
    main()
