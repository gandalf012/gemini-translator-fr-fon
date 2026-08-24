# Traducteur Français → Fon (fɔ̀ngbè)

Traduit du **français vers le fon**. Approche **hybride** :

- **Nombres et dates** → traduits par **RÈGLES déterministes** (exacts, jamais hallucinés).
- **Reste de la phrase** → traduit par **Gemini**, guidé par des **ancres** issues d'un
  dictionnaire fon↔français (≈ 15 800 entrées).

Une phrase sans nombre ni date passe directement par le modèle (aucun surcoût).

Entrées : **phrase**, **fichier texte**, ou **sous-titres `.srt`** (pour doublage / synthèse vocale).

## Installation

```bash
cd fr-fon-translator
python3 -m venv .venv && source .venv/bin/activate      # optionnel
pip install -r requirements.txt
cp .env.example .env          # puis renseigner GEMINI_API_KEY
```

`.env` :
```
GEMINI_API_KEY=...
```

## Utilisation — ligne de commande

```bash
# une phrase
python translate.py "J'ai vendu quarante-cinq sacs le 5 mars 2026."

# un fichier (1 phrase/ligne) → JSON
python translate.py --file phrases.txt --output out.json

# un fichier de sous-titres .srt → <nom>_fon.srt (index/timecodes conservés)
python translate.py --srt film.srt

# inspecter le masquage nombres/dates + les ancres SANS appeler l'API
python translate.py --dry-run "Le sac coûte 1 200 francs."
python translate.py --srt film.srt --dry-run     # aperçu des répliques + masquage

# choisir un autre modèle si besoin
python translate.py --model gemini-2.5-flash "Bonjour, comment vas-tu ?"
```

## Utilisation — en Python

```python
from fr_fon import FrToFonTranslator

t = FrToFonTranslator()                 # lit GEMINI_API_KEY dans .env
print(t.translate("J'ai acheté quarante sacs de maïs."))
print(t.translate_many(["...", "..."]))  # traduction par lots
```

Pour des **sous-titres** :

```python
from fr_fon import FrToFonTranslator, translate_srt
srt_fon = translate_srt(FrToFonTranslator(), open("film.srt").read())
open("film_fon.srt", "w").write(srt_fon)
```

Sans appeler l'API, on peut aussi utiliser les briques déterministes :

```python
from fr_fon import fr_to_int, detect_and_mask, convert
fr_to_int("mille deux cents")           # 1200
convert(2026)                           # 'afɔwó koatɔ́n-nukún-ɖokpó'
detect_and_mask("le 5 mars 2026")       # (texte masqué, {placeholder: forme fon})
```

## Sous-titres .srt (doublage / synthèse vocale)

`--srt` traduit un fichier de sous-titres en **conservant index et timecodes à
l'identique** ; seul le **texte** est traduit. Pensé pour alimenter ensuite un
modèle de **synthèse vocale** (1 réplique = 1 segment audio).

Particularités :
- **Contexte large** : les répliques sont envoyées par fenêtre, donc une **phrase
  coupée sur plusieurs sous-titres** reste cohérente (sans fusionner les répliques).
- **Prêt-TTS** : nombres/dates **épelés** (ex. `le douze avril` → `azǎn wěwe gbe ɖò
  lìdósùn mɛ`), ponctuation préservée pour la prosodie, balises/didascalies/étiquettes
  locuteur (`<i>`, `[musique]`, `JEAN:`) retirées du texte lu.
- **Entités en source** : noms propres, lieux, institutions sans équivalent fon sont
  **gardés en français** (jamais inventés ni translittérés).
- **Fidélité** stricte et **tons** conservés.

Sorties dans un dossier **`output/`** à côté du `.srt` source :
- `<nom>_fon.srt` — les sous-titres traduits (index/timecodes intacts) ;
- `<nom>_relecture.txt` — **relecture côte à côte FR/Fon** (avec ligne `COR:` à annoter).

(La synthèse `utils/srt_to_audio.py` écrit aussi `…_fon.wav` / `…_dub.mp4` dans ce même `output/`.)

Le **registre** (solennel, familier…) est **auto-détecté** depuis le titre + un extrait,
et imposé au modèle (un discours reste solennel). On peut le forcer avec `--context`.

```bash
python translate.py --srt "mon_film.srt"                    # → _fon.srt + _relecture.txt
python translate.py --srt "discours.srt" --context "discours solennel, registre soutenu"
python translate.py --srt "mon_film.srt" --batch-size 40    # taille de la fenêtre de contexte
```

## Comment ça marche

1. **Masquage** : on détecte nombres (`40`, `quarante`, `1 200`…) et dates —
   en chiffres (`le 5 mars 2026`, `5/3/2026`) **ou en lettres** (`le douze avril`,
   `premier janvier`) ; on les remplace par des jetons `⟦…⟧` et on calcule leur
   **forme fon exacte** (système vigésimal + gabarit de date validé par un locuteur).
2. **Traduction du contexte** : Gemini traduit la phrase masquée, en gardant les
   jetons intacts, aidé par des ancres dictionnaire (FR→Fon, tolérant aux tons).
3. **Réinjection** : on remplace les jetons par les formes fon calculées.

## Contenu

```
fr-fon-translator/
├── translate.py            # CLI
├── requirements.txt
├── .env.example
├── data/
│   └── dictionnaire_fon_french.json
└── fr_fon/
    ├── numbers.py          # entier ↔ mots (fon & français)
    ├── dates.py            # 12 mois fon + gabarit de date
    ├── rules.py            # FR→entier + détection/masquage nombres & dates
    ├── srt.py              # sous-titres .srt (parse + traduction contextuelle)
    └── translator.py       # ancres dictionnaire + Gemini + masquage/réinjection
```

## Notes

- Les **mois fon** (janvier=`alunsùn` … décembre=`woosùn`) sont le calendrier
  traditionnel à sens agricole, validé par un locuteur.
- Les **nombres** suivent le système **vigésimal** (base 20) fon.
- Le dictionnaire est inclus ; aucune autre ressource externe n'est requise.
- Seule dépendance : `google-genai` (clé Gemini).
