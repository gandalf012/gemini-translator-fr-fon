#!/usr/bin/env python3
"""
Diagnostic du TTS fon `facebook/mms-tts-fon` (architecture VITS).

But n°1 : savoir ce que le tokenizer GARDE de notre fon TONÉ. MMS-TTS normalise
(minuscule, sans ponctuation, caractères hors-vocab retirés) → si les marques de
ton (´ ̀ ̌) ne sont pas dans le vocab, elles sont SUPPRIMÉES avant le modèle.

Dépendances (lourdes, séparées du traducteur) :
    pip install --upgrade transformers torch scipy

Usage :
    python utils/tts_probe.py                 # diagnostic tokenizer (léger, pas de synthèse)
    python utils/tts_probe.py --synth         # + synthétise les échantillons en .wav
    python utils/tts_probe.py --synth --rate 1.2 --seed 555
"""
import argparse
import sys
import unicodedata
from pathlib import Path

MODEL = "facebook/mms-tts-fon"
OUT_DIR = Path(__file__).resolve().parent / "tts_out"

# échantillons représentatifs de NOTRE sortie fon (nombres, date, vraies répliques)
SAMPLES = [
    "kanɖé atɔ́ɔ́n",                              # 45
    "afɔwó koatɔ́n ɖokpó",                        # 2026
    "azǎn wěwe gbe ɖò lìdósùn mɛ",               # date : 12 avril
    "Nyɔnu lɛ kpo sunnu lɛ kpo",                 # cue 1
    "Un mɔ sùsù e é bló nú mì é",                # cue 13
]


def _nfd(s):
    return unicodedata.normalize("NFD", s)


def strip_tones(s):
    return "".join(c for c in _nfd(s) if unicodedata.category(c) != "Mn")


def _has_marks(s):
    return any(unicodedata.category(c) == "Mn" for c in _nfd(s))


def probe_tokenizer():
    try:
        from transformers import VitsTokenizer
    except ImportError:
        print("ERREUR: pip install --upgrade transformers torch scipy", file=sys.stderr)
        sys.exit(1)

    tok = VitsTokenizer.from_pretrained(MODEL)
    vocab = set(tok.get_vocab())
    specials = set(tok.all_special_tokens)

    print(f"=== {MODEL} — tokenizer ===")
    print(f"is_uroman        : {getattr(tok, 'is_uroman', '?')}  (romanisation requise ?)")
    print(f"normalize (def.) : {getattr(tok, 'normalize', '?')}  (retire casse + ponctuation)")
    print(f"vocab_size       : {len(vocab)}")
    printable = sorted(c for c in vocab if c.strip() and c not in specials)
    print(f"vocab            : {' '.join(printable)}")
    # lettres fon spéciales attendues
    for ch in ["ɖ", "ɔ", "ɛ", "ŋ", "ɣ", "ʋ", "ƒ", "à", "á", "ǎ", "è", "é"]:
        flag = "✓" if ch.lower() in vocab else "✗"
        print(f"   {flag} {ch!r}", end="   ")
    print("\n")

    def kept(sample):
        ids = tok(sample)["input_ids"]
        return "".join(t for t in tok.convert_ids_to_tokens(ids) if t and t not in specials)

    def n_vowels(s):
        return sum(1 for c in strip_tones(s).lower() if c in "aeiouɛɔ")

    print("=== ce qui est RÉELLEMENT envoyé au modèle (NFC brut vs NFD) ===")
    nfd_better = False
    for s in SAMPLES:
        knfc = kept(unicodedata.normalize("NFC", s))
        knfd = kept(unicodedata.normalize("NFD", s))
        d_nfc, d_nfd = n_vowels(s) - n_vowels(knfc), n_vowels(s) - n_vowels(knfd)
        if d_nfc > d_nfd:
            nfd_better = True
        print(f"ORIG : {s}")
        print(f"  NFC -> {knfc}    (voyelles perdues: {d_nfc})")
        print(f"  NFD -> {knfd}    (voyelles perdues: {d_nfd})\n")

    print("─" * 60)
    print("CONCLUSION :")
    print("  • ɖ ɔ ɛ + tons HAUT (´) et MONTANT (̌) sont dans le vocab → conservés.")
    print("  • ton BAS (grave ̀) sur a/o/u : ABSENT du vocab.")
    if nfd_better:
        print("  • ⚠ en NFC, à/ò/ù sont SUPPRIMÉS EN ENTIER (mot cassé) ; en NFD la voyelle")
        print("    survit, seul le ton grave saute (le modèle ne le rend pas de toute façon).")
        print("  → RÈGLE : normaliser le texte en NFD avant le tokenizer")
        print("            unicodedata.normalize('NFD', texte_fon)")
    return tok


def synth(tok, rate, seed):
    import torch, scipy.io.wavfile
    from transformers import VitsModel, set_seed
    model = VitsModel.from_pretrained(MODEL)
    if rate:
        model.speaking_rate = rate
    OUT_DIR.mkdir(exist_ok=True)
    print(f"\n=== synthèse ({OUT_DIR}/, {model.config.sampling_rate} Hz, rate={model.speaking_rate}) ===")
    for i, s in enumerate(SAMPLES, 1):
        set_seed(seed)
        with torch.no_grad():
            wav = model(**tok(s, return_tensors="pt")).waveform[0].cpu().numpy()
        path = OUT_DIR / f"sample_{i}.wav"
        scipy.io.wavfile.write(path, rate=model.config.sampling_rate, data=wav)
        print(f"  {path.name}  ({len(wav) / model.config.sampling_rate:.1f}s)  ← {s}")


def main():
    ap = argparse.ArgumentParser(description="Diagnostic TTS fon (mms-tts-fon).")
    ap.add_argument("--synth", action="store_true", help="synthétise aussi les échantillons")
    ap.add_argument("--rate", type=float, default=None, help="speaking_rate (↑ = plus rapide)")
    ap.add_argument("--seed", type=int, default=555)
    args = ap.parse_args()

    tok = probe_tokenizer()
    if args.synth:
        synth(tok, args.rate, args.seed)


if __name__ == "__main__":
    main()
