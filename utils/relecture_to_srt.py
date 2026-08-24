#!/usr/bin/env python3
"""
Reconstruit un .srt fon à partir d'un fichier de RELECTURE corrigé à la main.

Boucle humaine : translate.py --srt produit un `_relecture.txt` ; un locuteur corrige
le fon, puis ce script régénère le .srt (que utils/srt_to_audio.py synthétisera).

Format de relecture, par réplique :
    [N] <timecode>
    FR : ...
    FON: <fon>            ← édité à la main, OU
    COR: <correction>     ← si rempli, PRIORITAIRE sur FON

Usage :
    python utils/relecture_to_srt.py "...._relecture_v2.txt"
    python utils/relecture_to_srt.py "...._relecture_v2.txt" -o sortie.srt
"""
import argparse
import re
from pathlib import Path

# "[12] 00:00:43,319 --> 00:00:44,200"
TC_RE = re.compile(
    r"\[(\d+)\]\s*"
    r"(\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3})"
)


def parse_relecture(text: str):
    """→ liste (index_source, timecode, texte_fon_choisi). COR rempli > FON."""
    cues, cur = [], None

    def flush():
        if cur and cur["tc"]:
            cur["text"] = (cur["cor"] or "").strip() or (cur["fon"] or "").strip()
            cues.append((cur["idx"], cur["tc"], cur["text"]))

    for ln in text.splitlines():
        m = TC_RE.match(ln.strip())
        if m:
            flush()
            cur = {"idx": m.group(1), "tc": m.group(2).strip(), "fon": "", "cor": ""}
        elif cur is not None and ln.startswith("FON:"):
            cur["fon"] = ln[4:].strip()
        elif cur is not None and ln.startswith("COR:"):
            cur["cor"] = ln[4:].strip()
    flush()
    return cues


def build_srt(cues) -> str:
    blocks = [f"{n}\n{tc}\n{text}\n" for n, (_idx, tc, text) in enumerate(cues, 1)]
    return "\n".join(blocks) + "\n"


def default_out(relecture: Path) -> Path:
    stem = relecture.stem
    stem = stem.replace("relecture", "fon") if "relecture" in stem else stem + "_fon"
    return relecture.with_name(stem + ".srt")


def main():
    ap = argparse.ArgumentParser(description="Relecture corrigée → .srt fon")
    ap.add_argument("relecture", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="srt de sortie (défaut: …_fon.srt)")
    args = ap.parse_args()

    cues = parse_relecture(args.relecture.read_text(encoding="utf-8"))
    if not cues:
        raise SystemExit("aucune réplique trouvée (format de relecture inattendu)")
    out = args.out or default_out(args.relecture)
    out.write_text(build_srt(cues), encoding="utf-8")

    empty = [idx for idx, _tc, t in cues if not t]
    print(f"→ {out}  ({len(cues)} répliques)")
    if empty:
        print(f"⚠ répliques SANS texte (ni FON ni COR), index source : {empty}")


if __name__ == "__main__":
    main()
