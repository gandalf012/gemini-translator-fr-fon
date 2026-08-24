"""Sous-titres .srt → traduction FR→Fon CONTEXTUELLE (pour doublage / synthèse).

- index & timecodes recopiés à l'identique ; seul le TEXTE est traduit ;
- traduction par FENÊTRE : les sous-titres d'un même bloc sont envoyés ensemble à
  Gemini (qui les voit comme des répliques consécutives) → cohérence des phrases
  coupées sur plusieurs cues, sans casser l'alignement 1 cue = 1 segment ;
- nombres/dates fiabilisés par règles (héritées de translate_many) ;
- non-dialogue (balises, didascalies, étiquette locuteur) retiré du texte lu.
"""
from __future__ import annotations

import re

_TAG = re.compile(r"<[^>]+>")                 # <i> … </i>
_BRACKET = re.compile(r"\[[^\]]*\]")          # [musique], [applaudissements]
_SPEAKER = re.compile(r"^\s*[A-ZÀ-Ÿ0-9][A-ZÀ-Ÿ0-9 .'’-]{1,30}:\s*")  # « JEAN: »


def _clean_text(lines: list[str]) -> str:
    """Texte parlé d'une réplique : balises/didascalies/étiquette locuteur retirées."""
    text = " ".join(l.strip() for l in lines if l.strip())
    text = _TAG.sub("", text)
    text = _BRACKET.sub("", text)
    text = _SPEAKER.sub("", text)
    return " ".join(text.split())


def parse_srt(text: str) -> list[dict]:
    """→ liste de blocs {header: [index, timecode], text: str}."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.split("\n")
        tc = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if tc is None:                        # bloc sans timecode → ignoré
            continue
        cues.append({"header": lines[:tc + 1], "text": _clean_text(lines[tc + 1:])})
    return cues


def _timecode(cue):
    return next((l for l in cue["header"] if "-->" in l), "")


def build_review(cues, trans, register: str = "") -> str:
    """Fichier de relecture côte à côte FR/Fon, avec une ligne COR: à annoter."""
    lines = ["# Relecture FR → Fon  (annoter COR: ; laisser vide si OK)",
             f"# Registre : {register or '(non détecté)'}", ""]
    for i, c in enumerate(cues):
        if not c["text"]:
            continue
        lines += [f"[{i + 1}] {_timecode(c)}",
                  f"FR : {c['text']}",
                  f"FON: {trans.get(i) or c['text']}",
                  "COR: ", ""]
    return "\n".join(lines)


def translate_srt(translator, srt_text: str, window: int = 40,
                  context: str | None = None, title: str | None = None,
                  review_path=None) -> str:
    """Traduit un .srt FR→Fon (contextuel). Index/timecodes préservés ;
    réplique non traduite → texte original conservé (repli).

    Registre : `context` si fourni, sinon AUTO-DÉTECTÉ depuis le titre + un extrait,
    et injecté dans le prompt pour que le ton soit fidèle (solennel reste solennel).
    Si `review_path` est donné, écrit aussi un fichier de relecture côte à côte."""
    from pathlib import Path
    from .translator import SYSTEM_PROMPT_SRT

    cues = parse_srt(srt_text)
    idx = [i for i, c in enumerate(cues) if c["text"]]
    texts = [cues[i]["text"] for i in idx]

    register = context or translator.detect_register(title or "", " ".join(texts[:8])[:600])
    if register:
        print(f"Registre : {register}")
    intro = (f"CONTEXTE / REGISTRE (à respecter) : {register}\n" if register else "") + \
        "Sous-titres consécutifs (traduis CHACUN sur sa propre ligne, garde l'ordre) :"

    res = translator.translate_many(
        texts, batch_size=window, system_prompt=SYSTEM_PROMPT_SRT, intro=intro)
    trans = dict(zip(idx, res))

    if review_path:
        Path(review_path).write_text(build_review(cues, trans, register), encoding="utf-8")

    blocks = []
    for i, c in enumerate(cues):
        out_text = trans.get(i) or c["text"]
        block = list(c["header"])
        if out_text:
            block.append(out_text)
        blocks.append("\n".join(block))
    return "\n\n".join(blocks) + "\n"
