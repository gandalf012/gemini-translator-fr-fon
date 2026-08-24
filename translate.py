#!/usr/bin/env python3
"""CLI — Traduction Français → Fon.

    python translate.py "J'ai vendu quarante-cinq sacs le 5 mars 2026."
    python translate.py --file phrases.txt --output out.json
    python translate.py --srt film.srt                 # → film_fon.srt
    python translate.py --dry-run "..."      # montre masquage + ancres, SANS API
"""
import argparse
import json
import sys
from pathlib import Path

from fr_fon.translator import (FrToFonTranslator, build_inverted_index,
                               build_fr_anchors, DEFAULT_MODEL)
from fr_fon.rules import detect_and_mask
from fr_fon.srt import parse_srt, translate_srt


def main() -> int:
    ap = argparse.ArgumentParser(description="Traducteur Français → Fon (fɔ̀ngbè).")
    ap.add_argument("sentence", nargs="?", help="Phrase française à traduire.")
    ap.add_argument("--file", type=Path, help="Fichier (1 phrase par ligne).")
    ap.add_argument("--srt", type=Path, help="Fichier .srt à traduire (→ <nom>_fon.srt).")
    ap.add_argument("--stdin", action="store_true", help="Lire depuis l'entrée standard.")
    ap.add_argument("--output", type=Path, help="Écrire le résultat (JSON, ou .srt avec --srt).")
    ap.add_argument("--dry-run", action="store_true",
                    help="Affiche masquage règles + ancres, SANS appeler l'API.")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--batch-size", type=int, default=30)
    ap.add_argument("--context", help="indice de registre/genre (sinon auto-détecté via le titre).")
    ap.add_argument("--title", help="titre du contenu (défaut: déduit du nom de fichier --srt).")
    args = ap.parse_args()

    # ─── mode SOUS-TITRES ───
    if args.srt:
        srt_text = args.srt.read_text(encoding="utf-8")
        if args.dry_run:
            cues = parse_srt(srt_text)
            print(f"({len(cues)} répliques)\n")
            for i, c in enumerate(cues, 1):
                masked, mp = detect_and_mask(c["text"])
                print(f"[{i}] {c['text']}")
                if masked != c["text"]:
                    print(f"    masqué : {masked}")
                    for k, v in mp.items():
                        print(f"      {k} = {v}")
            return 0
        translator = FrToFonTranslator(model=args.model)
        title = args.title or args.srt.stem.replace("_", " ").strip()
        outdir = args.output.parent if args.output else (args.srt.parent / "output")
        outdir.mkdir(parents=True, exist_ok=True)
        out_path = args.output or (outdir / f"{args.srt.stem}_fon.srt")
        review_path = outdir / f"{args.srt.stem}_relecture.txt"
        out_srt = translate_srt(translator, srt_text, window=max(args.batch_size, 40),
                                context=args.context, title=title, review_path=review_path)
        out_path.write_text(out_srt, encoding="utf-8")
        print(f"→ {out_path}")
        print(f"→ {review_path}  (relecture FR/Fon à annoter)")
        return 0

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
        idx = build_inverted_index()
        print(f"(index inversé : {len(idx)} mots FR)\n")
        for s in sentences:
            masked, mp = detect_and_mask(s)
            print(f"FR     : {s}")
            print(f"masqué : {masked}")
            for k, v in mp.items():
                print(f"   {k} = {v}")
            print(f"ancres : {build_fr_anchors(masked, idx)}\n")
        return 0

    translator = FrToFonTranslator(model=args.model)
    out = translator.translate_many(sentences, batch_size=args.batch_size)
    pairs = [{"fr": s, "fon": t} for s, t in zip(sentences, out)]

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
