#!/usr/bin/env python3
"""
Synthèse + assemblage d'un .srt fon en piste audio alignée (voix-off pour doublage).

Regroupe les cues en PHRASES (prosodie continue), puis pour chaque phrase :
  - texte fon normalisé en NFD (préserve les voyelles ; cf. tts_probe.py) ;
  - synthèse mms-tts-fon (16 kHz, seed fixe) ;
  - ISOCHRONIE NATIVE : si trop long, re-synthèse à une VITESSE de parole supérieure
    (speaking_rate ≤ --max-rate) — pas de time-stretch, donc zéro artefact ;
  - loudness constant + anti-écrêtage + micro-fondus ;
  - placement au timecode de départ de la phrase sur une piste muette.

Sortie : <srt>_fon.wav. Option --mux <video> : voix-off mixée sous l'original baissé → .mp4

Dépendances : transformers torch soundfile numpy  (+ ffmpeg pour --mux)
Usage :
    python utils/srt_to_audio.py "demo doublage/...fra_fon.srt"
    python utils/srt_to_audio.py "...fra_fon.srt" --mux "demo doublage/...mp4"
"""
import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

MODEL = "facebook/mms-tts-fon"
SEED = 555


def parse_timecode(line: str):
    a, b = line.split("-->")

    def sec(t):
        t = t.strip().replace(",", ".")
        h, m, s = t.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    return sec(a), sec(b)


# ─── adaptation des mots français pour le TTS fon ────────────────────────────
# Le fon n'a ni 'r' (allophone de 'l') ni 'q' (→ 'k'). On rend les ENTITÉS françaises
# prononçables pour mms-tts-fon. Le .srt affiché garde le français ; SEUL l'audio change.
# Lexique = graphies APPROXIMATIVES À VALIDER PAR UN LOCUTEUR (sinon heuristique).
ENTITY_TTS = {
    "république": "lepibliki",
    "corps": "kɔ",
    "diplomatique": "diplomatiki",
    "institutions": "ɛstitisyɔn",
    "organisations": "ɔganizasyɔn",
    "internationales": "ɛtɛnasyonali",
    "gouvernements": "guvɛnman",
    "étrangers": "etlanje",
}


def adapt_for_tts(text: str) -> str:
    """FR→fon pour la synthèse : lexique d'entités puis heuristique (r→l, qu/q→k, ç→s)."""
    import re as _re
    low = text.lower()
    low = _re.sub(r"[^\W\d_]+", lambda m: ENTITY_TTS.get(m.group(0), m.group(0)), low)
    for a, b in (("qu", "k"), ("q", "k"), ("r", "l"), ("ç", "s")):
        low = low.replace(a, b)
    return low


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("srt", type=Path)
    ap.add_argument("--out", type=Path, help="wav de sortie (défaut: <srt>_fon.wav)")
    ap.add_argument("--mux", type=Path, help="vidéo : produit un .mp4 voix-off (original baissé)")
    ap.add_argument("--orig-vol", type=float, default=0.12, help="volume de l'audio original (mux)")
    ap.add_argument("--max-rate", type=float, default=1.4, help="vitesse de parole max (isochronie native)")
    ap.add_argument("--noise", type=float, default=0.0, help="noise_scale (0 = net ; ~0.15 = + naturel)")
    ap.add_argument("--pitch", action="store_true",
                    help="unifie la hauteur entre phrases (pyworld = propre ; sinon librosa = écho)")
    ap.add_argument("--per-cue", action="store_true",
                    help="synthèse par RÉPLIQUE (chaque cue calée sur son timecode) au lieu de "
                         "phrases groupées : meilleur alignement temporel, mais plus de coutures")
    args = ap.parse_args()

    import numpy as np
    import torch
    import librosa
    import soundfile as sf
    from transformers import VitsModel, VitsTokenizer, set_seed
    from fr_fon.srt import parse_srt

    tok = VitsTokenizer.from_pretrained(MODEL)
    model = VitsModel.from_pretrained(MODEL)
    model.noise_scale = args.noise       # 0 = net/déterministe ; ~0.15 = + naturel
    model.noise_scale_duration = 0.0     # durées déterministes (alignement stable)
    sr = model.config.sampling_rate

    cues = parse_srt(args.srt.read_text(encoding="utf-8"))
    items = []
    for c in cues:
        tcline = next((l for l in c["header"] if "-->" in l), None)
        if tcline and c["text"]:
            start, end = parse_timecode(tcline)
            items.append((start, end, c["text"]))

    # unité de synthèse : par RÉPLIQUE (--per-cue → meilleur alignement temporel) ou
    # regroupée en PHRASES (défaut → énoncé continu = prosodie liée, moins de coutures)
    if args.per_cue:
        sentences = list(items)
    else:
        sentences = []
        cur = None
        for k, (start, end, text) in enumerate(items):
            if cur is None:
                cur = [start, end, text]
            else:
                cur[1], cur[2] = end, cur[2] + " " + text
            if k == len(items) - 1 or text.rstrip()[-1:] in ".!?…":
                sentences.append(tuple(cur)); cur = None
        if cur:
            sentences.append(tuple(cur))

    unit = "cues (par réplique)" if args.per_cue else "phrases"
    print(f"{len(items)} répliques → {len(sentences)} {unit} | TTS {MODEL} @ {sr} Hz\n")
    TARGET_RMS = 0.06

    def synth(text, rate):
        """Synthèse à une VITESSE native donnée (pas de time-stretch → zéro artefact)."""
        model.speaking_rate = float(rate)
        set_seed(SEED)
        inp = tok(unicodedata.normalize("NFD", adapt_for_tts(text)), return_tensors="pt")
        with torch.no_grad():
            return model(**inp).waveform[0].cpu().numpy().astype("float32")

    # Phase 1 — synthèse (isochronie native)
    raw = []   # [start, wav, nat, avail, rate]
    for i, (start, end, text) in enumerate(sentences):
        nxt = sentences[i + 1][0] if i + 1 < len(sentences) else end + 2.0
        avail = max(0.6, nxt - start - 0.05)             # fenêtre phrase + silence suivant
        wav = synth(text, 1.0)
        nat = len(wav) / sr
        rate = 1.0
        if nat > avail:                                   # ISOCHRONIE NATIVE (re-synth + rapide)
            rate = min(nat / avail, args.max_rate)
            wav = synth(text, rate)
        raw.append([start, wav, nat, avail, rate])

    # Phase 2 — unification du PITCH entre phrases (registre homogène → « une seule voix »)
    def median_f0(w):
        f0 = librosa.yin(w, fmin=70, fmax=300, sr=sr)
        v = f0[np.isfinite(f0) & (f0 > 70) & (f0 < 300)]
        return float(np.median(v)) if v.size else None

    pitches = [None] * len(raw)
    target = None
    if args.pitch:
        try:
            import pyworld as pw
            shifter = "world"                            # vocodeur WORLD → pas d'écho
        except ImportError:
            pw, shifter = None, "librosa"
            print("[info] pyworld absent → pitch via librosa (peut ajouter de l'écho). "
                  "`pip install pyworld` pour un rendu propre.", file=sys.stderr)
        pitches = [median_f0(w) for _, w, *_ in raw]
        valid = [p for p in pitches if p]
        target = float(np.median(valid)) if valid else None
        if target:
            lo, hi = 2 ** (-2 / 12), 2 ** (2 / 12)       # recalage doux ≤ 2 demi-tons
            for seg, med in zip(raw, pitches):
                if not med:
                    continue
                ratio = float(np.clip(target / med, lo, hi))
                if abs(np.log2(ratio)) < 0.01:
                    continue
                if shifter == "world":
                    f0, sp, ap = pw.wav2world(seg[1].astype("float64"), sr)
                    seg[1] = pw.synthesize(f0 * ratio, sp, ap, sr).astype("float32")
                else:
                    seg[1] = librosa.effects.pitch_shift(seg[1], sr=sr, n_steps=12 * np.log2(ratio))

    # Phase 3 — loudness + fondus + report
    segs, report = [], []
    fade = int(0.01 * sr)                                 # micro-fondus 10 ms
    for i, ((start, wav, nat, avail, rate), med) in enumerate(zip(raw, pitches)):
        rms = float(np.sqrt(np.mean(wav ** 2))) or 1.0   # loudness constant
        wav = wav * (TARGET_RMS / rms)
        peak = float(np.max(np.abs(wav))) or 1.0
        if peak > 0.97:                                   # anti-écrêtage
            wav = wav * (0.97 / peak)
        if len(wav) > 2 * fade:
            wav[:fade] *= np.linspace(0, 1, fade); wav[-fade:] *= np.linspace(1, 0, fade)
        segs.append((start, wav))
        fit = "ok" if rate <= 1.001 else f"rate×{rate:.2f}" + (" (cap)" if rate >= args.max_rate else "")
        if med and target:
            fit += f"  {med:.0f}→{target:.0f}Hz"
        report.append((i + 1, nat, avail, len(wav) / sr, fit))

    total = max(s + len(w) / sr for s, w in segs) + 0.5
    track = np.zeros(int(total * sr), dtype="float32")
    for start, w in segs:
        a = int(start * sr); b = a + len(w)
        if b > len(track):
            track = np.pad(track, (0, b - len(track)))
        track[a:b] += w
    track = np.clip(track, -1.0, 1.0)

    # audio écrit À CÔTÉ du .srt d'entrée (le _fon.srt est déjà dans output/)
    outdir = args.out.parent if args.out else args.srt.parent
    outdir.mkdir(parents=True, exist_ok=True)
    out = args.out or (outdir / f"{args.srt.stem}.wav")
    sf.write(out, track, sr)

    print(f"{'#':>3} {'natur.':>7} {'fenêtre':>8} {'final':>7}  fit")
    for n, nat, av, fin, fit in report:
        print(f"{n:>3} {nat:>6.1f}s {av:>7.1f}s {fin:>6.1f}s  {fit}")
    over = sum(1 for *_, fit in report if "cap" in fit)
    print(f"\n→ {out}  ({total:.1f}s)   | répliques trop longues même au max: {over}")

    if args.mux:
        out_mp4 = out.with_name(out.stem + "_dub.mp4")
        cmd = ["ffmpeg", "-y", "-i", str(args.mux), "-i", str(out),
               "-filter_complex",
               f"[0:a]volume={args.orig_vol}[o];[1:a]volume=1.0[f];"
               f"[o][f]amix=inputs=2:duration=first:dropout_transition=0[a]",
               "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-shortest", str(out_mp4)]
        print("\nmux ffmpeg…")
        r = subprocess.run(cmd, capture_output=True, text=True)
        print(f"→ {out_mp4}" if r.returncode == 0 else f"ffmpeg erreur:\n{r.stderr[-500:]}")


if __name__ == "__main__":
    main()
