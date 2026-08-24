"""Traducteur Français → Fon (fɔ̀ngbè).

Hybride : les NOMBRES et les DATES sont traduits par RÈGLES (exactes), le reste
de la phrase (le « carrier ») par Gemini guidé par des ANCRES tirées d'un
dictionnaire fon↔français (index inversé FR→Fon, tolérant aux tons).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from .numbers import nfc, strip_tones          # noqa: F401  (strip_tones réservé usage futur)
from .rules import detect_and_mask

PKG_DIR = Path(__file__).resolve().parent
ROOT = PKG_DIR.parent
DICT_PATH = ROOT / "data" / "dictionnaire_fon_french.json"
ENV_PATH = ROOT / ".env"
DEFAULT_MODEL = "gemini-3-flash-preview"
MAX_RETRIES = 3
PLACEHOLDER_RE = re.compile(r"⟦[A-Z]+⟧")
EDGE_PUNCT = ".,;:!?\"'()[]{}…–—«»"


def load_env(env_path: Path = ENV_PATH) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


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
    "cela", "ça", "celui", "celle", "quand", "lorsque",
})


def _clean_fr(s: str) -> str:
    s = re.sub(r"\([^)]*\)", " ", s)
    s = nfc(s).lower().replace("’", "'")
    s = re.sub(r"[^a-zàâäéèêëïîôöùûüç' -]", " ", s)
    return " ".join(s.split())


def _singularize(w: str) -> str:
    if len(w) > 4 and w.endswith(("s", "x")):
        return w[:-1]
    return w


def build_inverted_index(dict_path: Path = DICT_PATH) -> dict:
    """fr_word → [mots Fon] ; les variantes de graphie d'un même mot sont fusionnées
    sur la forme canonique tonée (ancres bien diacritées). Indexe aussi les tonal_variants."""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    entries = data.get("entries", {})
    word_index: dict[str, list[str]] = defaultdict(list)

    def index(fon_word, translations):
        if " " in fon_word:
            return
        fon = nfc(fon_word)
        for fr in translations or []:
            for tok in _clean_fr(fr).split():
                if tok in FR_STOPWORDS or len(tok) <= 2:
                    continue
                if fon not in word_index[tok]:
                    word_index[tok].append(fon)

    for fon_word, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        index(fon_word, entry.get("translations_fr"))
        for tv in entry.get("tonal_variants", []) or []:
            if isinstance(tv, dict):
                index(tv.get("word", ""), tv.get("translations_fr"))

    collapsed: dict[str, list[str]] = {}
    for fr, fons in word_index.items():
        groups: dict[str, list[str]] = defaultdict(list)
        order = []
        for f in fons:
            k = strip_tones(f.lower())
            if k not in groups:
                order.append(k)
            groups[k].append(f)
        collapsed[fr] = [max(groups[k], key=lambda f: (_n_marks(f), f)) for k in order]
    return collapsed


def _n_marks(s: str) -> int:
    return sum(1 for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) == "Mn")


def build_diacritic_index(dict_path: Path = DICT_PATH) -> dict:
    """toneless(mot) → graphie diacritée canonique du dico, pour RESTAURER les
    diacritiques que le LLM aplatit. On restaure quand c'est SÛR :
      - squelette à une seule forme, OU
      - variantes de graphie du MÊME mot (sens partagé) → forme la plus diacritée.
    On SAUTE les vrais homographes tonals (sens disjoints), non décidables sans contexte."""
    data = json.loads(Path(dict_path).read_text(encoding="utf-8"))
    groups: dict[str, dict] = defaultdict(dict)        # tl -> {forme: set(sens_fr)}

    def add(w, trans):
        w = nfc(w).lower()
        if w and " " not in w:
            s = groups[strip_tones(w)].setdefault(w, set())
            s.update(t.lower() for t in (trans or []))

    for fw, e in data.get("entries", {}).items():
        if isinstance(e, dict):
            add(fw, e.get("translations_fr"))
            for tv in e.get("tonal_variants", []) or []:
                if isinstance(tv, dict):
                    add(tv.get("word", ""), tv.get("translations_fr"))

    idx = {}
    for tl, forms in groups.items():
        diac = [f for f in forms if f != tl]           # formes portant des diacritiques
        if not diac:
            continue
        if len(forms) == 1:
            idx[tl] = diac[0]
            continue
        sens = [m for m in forms.values() if m]
        shared = set.intersection(*sens) if sens and len(sens) == len(forms) else set()
        if shared:                                     # même mot → forme la plus diacritée
            idx[tl] = max(diac, key=lambda f: (_n_marks(f), f))
    return idx


_WORD_CHARS = re.compile(r"[^\W\d_]+(?:[̀-ͯ][^\W\d_]*)*", re.UNICODE)


def restore_diacritics(text: str, diac_index: dict, local: dict | None = None) -> str:
    """Restaure les diacritiques aplatis par le LLM, en préservant la casse et les
    placeholders ⟦…⟧. PRIORITÉ à `local` (graphies tonées des ANCRES de la phrase
    courante = bon sens, bon ton), puis au dico global non ambigu (`diac_index`)."""
    local = local or {}

    def repl(m):
        w = m.group(0)
        tl = strip_tones(w.lower())
        toned = local.get(tl) or diac_index.get(tl)
        if not toned or tl != strip_tones(toned):
            return w
        return toned[:1].upper() + toned[1:] if w[:1].isupper() else toned

    parts = re.split(r"(⟦[A-Z]+⟧)", text)          # ne pas toucher aux placeholders
    return "".join(p if PLACEHOLDER_RE.fullmatch(p) else _WORD_CHARS.sub(repl, p)
                   for p in parts)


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


def anchor_forms(sentence: str, word_index: dict, max_per_word: int = 3) -> dict:
    """toneless → graphie tonée des candidats d'ancre de CETTE phrase (la 1ère, mieux
    classée, gagne). Sert à restaurer les accents que le LLM a oubliés, dans le bon sens."""
    forms = {}
    for raw in PLACEHOLDER_RE.sub(" ", sentence).split():
        tok = nfc(raw.strip(EDGE_PUNCT).lower()).replace("’", "'")
        if not tok or tok in FR_STOPWORDS or len(tok) <= 2:
            continue
        for f in (word_index.get(tok) or word_index.get(_singularize(tok)) or [])[:max_per_word]:
            forms.setdefault(strip_tones(f.lower()), f)
    return forms


SYSTEM_PROMPT = """\
Tu es un traducteur professionnel expert en français et en fon (fɔ̀ngbè), \
langue gbe du Bénin.

TÂCHE : Traduis chaque phrase française en fon naturel et fidèle.

═══ RÈGLE ABSOLUE — PLACEHOLDERS ═══

Les jetons entre ⟦ ⟧ (ex. ⟦NA⟧, ⟦DA⟧) sont des EMPLACEMENTS (nombres ou dates). \
Tu DOIS les recopier TELS QUELS, au bon endroit dans la phrase fon, sans les traduire, \
sans les modifier, sans ajouter de chiffre. Leur place doit être naturelle.

═══ QUALITÉS ATTENDUES ═══

1. FIDÉLITÉ STRICTE — rends exactement le sens ; n'ajoute ni n'omets aucune information.
2. REGISTRE = MIROIR DE LA SOURCE — garde EXACTEMENT le niveau de langue : un texte \
solennel/soutenu reste solennel (ne le rends PAS familier), un texte quotidien reste \
quotidien (ne l'élève PAS). Ex. ✗ familier « On me confie le pays » → ✓ soutenu « Le \
peuple me confie la charge ».
3. NATUREL — produis une phrase qu'un locuteur fon dirait réellement.
4. COMPLÉTUDE — couvre toute la phrase source.
5. CONCISION — minimum de mots ; ne restructure pas inutilement.
6. TONS EXACTS — conserve les diacritiques/tons fon corrects (un mauvais ton = un autre \
mot, et une mauvaise prononciation). Quand une ancre donne la graphie d'un mot, garde \
ses diacritiques tels quels.
7. ENTITÉS & MOTS SANS ÉQUIVALENT — garde EN FRANÇAIS les noms propres, lieux, \
institutions, marques, et tout mot sans équivalent fon. Ne jamais inventer ni \
translittérer un mot fon qui n'existe pas.

═══ ANCRES LEXICALES ═══

Des « ancres » FR→Fon accompagnent les phrases : pour un mot français, une liste \
de mots fon candidats issus d'un dictionnaire.
- Ce sont des INDICES, pas des impositions ; pour un mot polysémique l'ancre peut être fausse.
- Choisis le candidat qui convient au contexte ; ignore une ancre absurde.
- Quand tu retiens un mot du dico, RECOPIE sa graphie EXACTE — avec TOUS les diacritiques \
et tons (ne jamais « aplatir » un mot, ex. écrire « sɔ » au lieu de « sɔ́ »).
- À SENS ÉGAL, PRIVILÉGIE le mot le plus DIACRITISÉ/TONÉ (les ancres sont rangées \
ainsi) — c'est essentiel pour la qualité de la synthèse vocale.
- N'introduis pas de négation fon (ma…ǎ) sauf si la source française est négative.

═══ FORMAT DE SORTIE ═══

Réponds UNIQUEMENT en JSON valide — un tableau d'objets :
[
  {"sentence_id": <int>, "translation_fon": "la traduction fon (placeholders intacts)"}
]"""

# Variante SOUS-TITRES : contexte inter-répliques + registre parlé + ponctuation TTS.
SYSTEM_PROMPT_SRT = SYSTEM_PROMPT.replace(
    "TÂCHE : Traduis chaque phrase française en fon naturel et fidèle.",
    "TÂCHE : Traduis des SOUS-TITRES français consécutifs (d'une même vidéo) en fon.\n\n"
    "═══ CONTEXTE SOUS-TITRES (lecture à voix haute / doublage) ═══\n\n"
    "- Les lignes numérotées sont des sous-titres CONSÉCUTIFS ; une phrase peut être "
    "COUPÉE sur plusieurs sous-titres. Sers-toi des lignes voisines pour la cohérence "
    "(sens, pronoms, accords), mais traduis CHAQUE sous-titre sur SA propre ligne (id), "
    "sans fusionner ni déplacer le texte d'une ligne à l'autre.\n"
    "- Diction ORALE (le texte sera lu à voix haute) : phrases fluides et prononçables — "
    "MAIS en conservant le registre de la source (oral ≠ familier ; un discours reste "
    "solennel).\n"
    "- PONCTUATION soignée (elle guide la voix) : garde . ! ? et les virgules ; "
    "termine chaque sous-titre par une ponctuation cohérente.\n"
    "- Garde une terminologie/des noms CONSTANTS d'une ligne à l'autre.")


def build_prompt(sentences: list[dict], word_index: dict, intro: str = "") -> str:
    parts = [intro] if intro else []
    for s in sentences:
        parts.append(f"[{s['id']}] {s['sentence']}")
        anchors = build_fr_anchors(s["sentence"], word_index)
        if anchors:
            parts.append(f"  Ancres : {', '.join(anchors)}")
    return "\n".join(parts)


class FrToFonTranslator:
    def __init__(self, model: str = DEFAULT_MODEL, dict_path: Path = DICT_PATH,
                 api_key: str | None = None):
        load_env()
        try:
            from google import genai
        except ImportError:
            print("ERREUR: pip install -r requirements.txt", file=sys.stderr)
            raise
        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY manquant (fichier .env ou variable d'env).")
        self.client = genai.Client(api_key=key)
        self.model = model
        self.word_index = build_inverted_index(dict_path)
        self.diac_index = build_diacritic_index(dict_path)    # restauration des diacritiques

    def _call_json(self, user_prompt: str, system_prompt: str = SYSTEM_PROMPT):
        from google.genai import types
        for attempt in range(MAX_RETRIES):
            try:
                resp = self.client.models.generate_content(
                    model=self.model, contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt, temperature=0.3,
                        response_mime_type="application/json"),
                )
                text = (resp.text or "").strip()
                if text.startswith("```"):
                    text = re.sub(r"^```(?:json)?\s*", "", text)
                    text = re.sub(r"\s*```$", "", text)
                return json.loads(text)
            except Exception as e:
                print(f"  [WARN] tentative {attempt + 1}: {e}", file=sys.stderr)
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
        return None

    def detect_register(self, title: str, sample: str) -> str:
        """Classe en UNE phrase le genre + registre du texte (via le titre + un extrait),
        pour amorcer la traduction dans le bon ton. Renvoie '' si échec."""
        from google.genai import types
        prompt = (f"Titre : {title or '(inconnu)'}\n\nExtrait :\n{sample}\n\n"
                  "En UNE phrase courte (français), décris le GENRE et le REGISTRE de ce "
                  "texte, pour guider une traduction (ex. « discours présidentiel "
                  "solennel : registre soutenu et formel » ; « conversation quotidienne "
                  "au marché : registre familier »). Réponds uniquement par la phrase.")
        try:
            resp = self.client.models.generate_content(
                model=self.model, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2))
            return (resp.text or "").strip().strip('"')
        except Exception as e:
            print(f"  [WARN] detect_register: {e}", file=sys.stderr)
            return ""

    def translate_many(self, sentences: list[str], batch_size: int = 30,
                       system_prompt: str = SYSTEM_PROMPT, intro: str = "") -> list[str | None]:
        masked, maps = [], []
        for s in sentences:                              # RÈGLES : masquer nombres & dates
            mk, mp = detect_and_mask(s)
            masked.append(mk); maps.append(mp)

        out: list[str | None] = [None] * len(sentences)
        for start in range(0, len(masked), batch_size):
            batch = [{"id": start + i, "sentence": s}
                     for i, s in enumerate(masked[start:start + batch_size])]
            result = self._call_json(build_prompt(batch, self.word_index, intro), system_prompt)
            if not isinstance(result, list):
                continue
            for item in result:
                if not isinstance(item, dict):
                    continue
                sid, tr = item.get("sentence_id"), item.get("translation_fon", "")
                if not (isinstance(sid, int) and 0 <= sid < len(out) and tr):
                    continue
                if not set(PLACEHOLDER_RE.findall(masked[sid])) <= set(PLACEHOLDER_RE.findall(tr)):
                    continue
                local = anchor_forms(masked[sid], self.word_index)   # accents des ancres de la phrase
                tr = restore_diacritics(tr, self.diac_index, local)
                for ph, val in maps[sid].items():        # réinjection des formes fon (règles)
                    tr = tr.replace(ph, val)
                out[sid] = tr
        return out

    def translate(self, sentence: str) -> str | None:
        return self.translate_many([sentence])[0]
