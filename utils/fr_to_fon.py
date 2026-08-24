"""Traducteur Français → Fon (fɔ̀ngbè) — miroir inversé de translate.py.

Sert à fabriquer les PHRASES PORTEUSES Fon du dataset synthétique :
on traduit un carrier français (contenant le placeholder ⟦N⟧ / ⟦R⟧) vers le Fon,
SANS jamais toucher au placeholder — le nombre est réinjecté ensuite par les règles.

Réutilise la logique d'ancres dictionnaire de translate.py, mais avec un index
INVERSÉ (français → mots Fon) et une tolérance aux variantes (sans tons).

Usage :
    python fr_to_fon.py "J'ai acheté ⟦N⟧ sacs de maïs"
    python fr_to_fon.py --dry-run "J'ai acheté ⟦N⟧ sacs de maïs"   # ancres seules, SANS API
    python fr_to_fon.py --file carriers.txt --output out.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
DICT_PATH = BACKEND / "dict" / "fon" / "dictionnaire_fon_french.json"
DEFAULT_MODEL = "gemini-3-flash-preview"
MAX_RETRIES = 3
PLACEHOLDER_RE = re.compile(r"⟦[A-Z]+⟧")   # ⟦N⟧, ⟦NA⟧, ⟦DA⟧ … doivent rester intacts

from fr_rules import detect_and_mask        # règles nombres/dates (offline)  # noqa: E402


# ─── helpers (repris de translate.py) ────────────────────────────────────────

def load_env(env_path: Path = BACKEND / ".env") -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def strip_tones(word: str) -> str:
    nfd = unicodedata.normalize("NFD", word)
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


# ─── mots-outils français — jamais pris comme ancres ─────────────────────────

FR_STOPWORDS = frozenset({
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "au", "aux", "à",
    "et", "ou", "où", "que", "qui", "quoi", "dont", "ce", "cet", "cette", "ces",
    "mon", "ma", "mes", "ton", "ta", "tes", "son", "sa", "ses", "notre", "votre",
    "leur", "leurs", "je", "j", "tu", "il", "elle", "on", "nous", "vous", "ils",
    "elles", "me", "te", "se", "lui", "y", "en", "ne", "pas", "plus", "ni",
    "est", "sont", "était", "été", "être", "a", "ont", "ai", "as", "avait",
    "avoir", "avec", "sans", "pour", "par", "sur", "sous", "dans", "chez",
    "vers", "entre", "depuis", "pendant", "comme", "mais", "donc", "car", "si",
    "puis", "alors", "très", "trop", "bien", "tout", "tous", "toute", "toutes",
    "cela", "ça", "ce", "celui", "celle", "leurs", "quand", "lorsque",
})


# ─── index dictionnaire INVERSÉ : français → [mots Fon] ──────────────────────

def _clean_fr(s: str) -> str:
    s = re.sub(r"\([^)]*\)", " ", s)          # retire les parenthèses explicatives
    s = nfc(s).lower().replace("’", "'")
    s = re.sub(r"[^a-zàâäéèêëïîôöùûüç' -]", " ", s)
    return " ".join(s.split())


def _singularize(w: str) -> str:
    if len(w) > 4 and w.endswith("s"):
        return w[:-1]
    if len(w) > 4 and w.endswith("x"):
        return w[:-1]
    return w


def build_inverted_index(dict_path: Path = DICT_PATH):
    """fr_word -> [mots Fon], rangés par saillance (sens précoce d'abord).
    Indexe aussi les `tonal_variants` (chacun avec ses propres traductions)."""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    entries = data.get("entries", {})
    word_index: dict[str, list[str]] = defaultdict(list)

    def index(fon_word, translations):
        if " " in fon_word:
            return
        fon = nfc(fon_word)
        for fr in translations or []:
            phrase = _clean_fr(fr)
            if not phrase:
                continue
            for tok in phrase.split():
                if tok in FR_STOPWORDS or len(tok) <= 2:
                    continue
                if fon not in word_index[tok]:
                    word_index[tok].append(fon)

    for fon_word, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        index(fon_word, entry.get("translations_fr"))
        for tv in entry.get("tonal_variants", []) or []:        # variantes tonales
            if isinstance(tv, dict):
                index(tv.get("word", ""), tv.get("translations_fr"))
    return dict(word_index)


# ─── ancres FR→Fon ───────────────────────────────────────────────────────────

EDGE_PUNCT = ".,;:!?\"'()[]{}…–—«»"


def build_fr_anchors(sentence: str, word_index: dict,
                     max_per_word: int = 3, max_anchors: int = 12) -> list[str]:
    anchors, seen = [], set()
    for raw in PLACEHOLDER_RE.sub(" ", sentence).split():
        tok = nfc(raw.strip(EDGE_PUNCT).lower()).replace("’", "'")
        if not tok or tok in FR_STOPWORDS or len(tok) <= 2 or tok in seen:
            continue
        cands = word_index.get(tok) or word_index.get(_singularize(tok))
        if cands:
            anchors.append(f"{tok}→[{', '.join(cands[:max_per_word])}]")
            seen.add(tok)
        if len(anchors) >= max_anchors:
            break
    return anchors


# ─── prompt système FR→Fon (calqué sur translate.py v3) ──────────────────────

SYSTEM_PROMPT = """\
Tu es un traducteur professionnel expert en français et en fon (fɔ̀ngbè), \
langue gbe du Bénin.

TÂCHE : Traduis chaque phrase française en fon naturel et fidèle.

═══ RÈGLE ABSOLUE — PLACEHOLDERS ═══

Les jetons entre ⟦ ⟧ (ex. ⟦NA⟧, ⟦DA⟧, ⟦N⟧, ⟦R⟧) sont des EMPLACEMENTS \
(nombres ou dates). Tu DOIS les recopier TELS QUELS, au bon endroit dans la phrase fon, \
SANS les traduire, sans les modifier, sans ajouter de chiffre. \
Leur place dans la phrase fon doit être naturelle (là où irait le nombre en fon).

═══ QUALITÉS ATTENDUES ═══

1. FIDÉLITÉ SÉMANTIQUE — rends le sens global, pas mot à mot.
2. REGISTRE ALIGNÉ — garde le niveau de langue de la source (quotidien reste quotidien).
3. NATUREL — produis une phrase qu'un locuteur fon dirait réellement.
4. COMPLÉTUDE — couvre toute la phrase source, sans omission.
5. CONCISION — minimum de mots ; ne restructure pas inutilement, ne développe pas.
6. FIDÉLITÉ STRICTE — n'ajoute ni ne supprime aucune information.

═══ ANCRES LEXICALES ═══

Des « ancres » FR→Fon accompagnent les phrases : pour un mot français, \
une liste de mots fon candidats issus d'un dictionnaire.
- Ce sont des INDICES, pas des impositions ; pour un mot polysémique l'ancre peut être fausse.
- Choisis le candidat qui convient au contexte ; ignore une ancre absurde.
- N'introduis pas de négation fon (ma…ǎ) sauf si la source française est négative.

═══ FORMAT DE SORTIE ═══

Réponds UNIQUEMENT en JSON valide — un tableau d'objets :
[
  {"sentence_id": <int>, "translation_fon": "la traduction fon (placeholders intacts)"}
]"""


def build_prompt(sentences: list[dict], word_index: dict) -> str:
    parts = []
    for s in sentences:
        parts.append(f"[{s['id']}] {s['sentence']}")
        anchors = build_fr_anchors(s["sentence"], word_index)
        if anchors:
            parts.append(f"  Ancres : {', '.join(anchors)}")
    return "\n".join(parts)


# ─── traducteur (genai en import paresseux : --dry-run marche sans clé) ───────

class FrToFonTranslator:
    def __init__(self, model: str = DEFAULT_MODEL, dict_path: Path = DICT_PATH,
                 api_key: str | None = None):
        load_env()
        try:
            from google import genai          # import paresseux
        except ImportError:
            print("ERREUR: pip install google-genai", file=sys.stderr)
            raise
        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY manquant (.env ou variable d'env).")
        self._genai = genai
        self.client = genai.Client(api_key=key)
        self.model = model
        self.word_index = build_inverted_index(dict_path)

    def _call_json(self, user_prompt: str):
        from google.genai import types
        for attempt in range(MAX_RETRIES):
            try:
                resp = self.client.models.generate_content(
                    model=self.model, contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.3,
                        response_mime_type="application/json",
                    ),
                )
                text = resp.text.strip()
                if text.startswith("```"):
                    text = re.sub(r"^```(?:json)?\s*", "", text)
                    text = re.sub(r"\s*```$", "", text)
                return json.loads(text)
            except Exception as e:
                print(f"  [WARN] tentative {attempt+1}: {e}", file=sys.stderr)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
        return None

    def translate_many(self, sentences: list[str], batch_size: int = 30) -> list[str | None]:
        # Étape RÈGLES : masquer nombres & dates (no-op si la phrase n'en a pas)
        masked, maps = [], []
        for s in sentences:
            mk, mp = detect_and_mask(s)
            masked.append(mk); maps.append(mp)

        out: list[str | None] = [None] * len(sentences)
        for start in range(0, len(masked), batch_size):
            batch = [{"id": start + i, "sentence": s}
                     for i, s in enumerate(masked[start:start + batch_size])]
            result = self._call_json(build_prompt(batch, self.word_index))
            if not isinstance(result, list):
                continue
            for item in result:
                if not isinstance(item, dict):
                    continue
                sid, tr = item.get("sentence_id"), item.get("translation_fon", "")
                if not (isinstance(sid, int) and 0 <= sid < len(out) and tr):
                    continue
                # garde-fou : tous les placeholders doivent survivre à la traduction
                if not set(PLACEHOLDER_RE.findall(masked[sid])) <= set(PLACEHOLDER_RE.findall(tr)):
                    continue
                for ph, val in maps[sid].items():            # réinjection des formes fon (règles)
                    tr = tr.replace(ph, val)
                out[sid] = tr
        return out


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Traducteur Français → Fon (carriers).")
    ap.add_argument("sentence", nargs="?", help="Phrase française à traduire.")
    ap.add_argument("--file", type=Path, help="Fichier (1 phrase/ligne).")
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--output", type=Path, help="Sortie JSON.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Affiche les ancres FR→Fon SANS appeler l'API.")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--batch-size", type=int, default=30)
    args = ap.parse_args()

    sentences: list[str] = []
    if args.sentence:
        sentences.append(args.sentence)
    if args.file:
        sentences += [ln.strip() for ln in args.file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if args.stdin:
        sentences += [ln.strip() for ln in sys.stdin if ln.strip()]
    if not sentences:
        ap.print_help(); return 2

    if args.dry_run:
        word_index = build_inverted_index()
        print(f"(index inversé : {len(word_index)} mots FR)\n")
        for s in sentences:
            masked, mp = detect_and_mask(s)               # règles nombres/dates
            print(f"FR     : {s}")
            print(f"masqué : {masked}")
            for k, v in mp.items():
                print(f"   {k} = {v}")
            print(f"ANCR   : {build_fr_anchors(masked, word_index)}\n")
        return 0

    translator = FrToFonTranslator(model=args.model)
    translations = translator.translate_many(sentences, batch_size=args.batch_size)
    pairs = [{"fr": s, "fon": t} for s, t in zip(sentences, translations)]

    if args.output:
        args.output.write_text(json.dumps(pairs, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"→ {args.output} ({sum(1 for p in pairs if p['fon'])}/{len(pairs)} ok)")
    else:
        for p in pairs:
            print(f"FR  : {p['fr']}")
            print(f"FON : {p['fon'] if p['fon'] else '(échec)'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
