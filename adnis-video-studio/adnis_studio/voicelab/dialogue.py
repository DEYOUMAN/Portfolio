"""Dialogue scripts: parse, cast to voice profiles, render one assembled audio track.

Script format (one line per utterance):

    # comments are ignored
    AWA [fr]: Tu as reçu la lettre ?
    KOFI [fr] (speed 0.9): Oui. Je ne l'ai pas encore ouverte.
    (pause 1.2)
    NARRATOR [en] (speed 1.1, pause 0.8): Two weeks earlier...

- [fr] / [en] sets the language of the line (default: the dialogue's language).
- (speed X) between 0.5 and 2.0; (pause X) adds X seconds of silence after the line.
- A line made only of (pause X) inserts silence.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Callable

from ..ffmpeg import probe_duration
from ..subtitles import _ts
from . import LANGUAGES
from .audio import concat_wavs, export_mp3, export_wav, silence
from .errors import VoiceLabError

LINE_RE = re.compile(r"^(?P<char>[^\[\(:#][^\[\(:]*?)\s*(?:\[(?P<lang>[a-zA-Z]{2})\])?\s*"
                     r"(?:\((?P<opts>[^)]*)\))?\s*:\s*(?P<text>.+)$")
PAUSE_RE = re.compile(r"^\(\s*(?:pause|silence)\s+(?P<sec>\d+(?:[.,]\d+)?)\s*s?\s*\)$", re.I)
OPT_RE = re.compile(r"(?P<key>speed|vitesse|pause)\s*[=:]?\s*(?P<val>\d+(?:[.,]\d+)?)", re.I)
DEFAULT_GAP = 0.35


def parse(script: str, default_language: str = "fr") -> list[dict]:
    if default_language not in LANGUAGES:
        raise VoiceLabError(f"Langue par défaut invalide : {default_language}")
    items, errors = [], []
    for n, raw in enumerate(script.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = PAUSE_RE.match(line)
        if m:
            sec = float(m["sec"].replace(",", "."))
            if sec > 10:
                errors.append(f"ligne {n} : pause de {sec} s trop longue (10 s max)")
            items.append({"kind": "pause", "seconds": min(sec, 10.0), "line_no": n})
            continue
        m = LINE_RE.match(line)
        if not m:
            errors.append(f"ligne {n} : format attendu « NOM [fr]: texte »")
            continue
        lang = (m["lang"] or default_language).lower()
        if lang not in LANGUAGES:
            errors.append(f"ligne {n} : langue « {lang} » non prise en charge (fr ou en)")
            continue
        speed, pause = None, DEFAULT_GAP
        for o in OPT_RE.finditer(m["opts"] or ""):
            val = float(o["val"].replace(",", "."))
            if o["key"].lower() in ("speed", "vitesse"):
                if not 0.5 <= val <= 2.0:
                    errors.append(f"ligne {n} : vitesse {val} hors limites (0,5 à 2,0)")
                speed = val
            else:
                pause = min(val, 10.0)
        items.append({"kind": "line", "character": m["char"].strip(), "language": lang,
                      "text": m["text"].strip(), "speed": speed, "pause_after": pause, "line_no": n})
    if errors:
        raise VoiceLabError("Script invalide :\n" + "\n".join(errors))
    if not any(i["kind"] == "line" for i in items):
        raise VoiceLabError("Le dialogue ne contient aucune réplique")
    return items


def characters(items: list[dict]) -> list[str]:
    seen: list[str] = []
    for i in items:
        if i["kind"] == "line" and i["character"] not in seen:
            seen.append(i["character"])
    return seen


def resolve_cast(items: list[dict], library, cast: dict[str, str] | None = None) -> dict[str, str]:
    """character -> profile slug. Explicit cast wins, then name/alias match."""
    cast = {k: v for k, v in (cast or {}).items() if v}
    out, missing = {}, []
    for ch in characters(items):
        slug = cast.get(ch)
        if slug and library.exists(slug):
            out[ch] = slug
            continue
        prof = library.find(ch)
        if prof:
            out[ch] = prof["slug"]
        else:
            missing.append(ch)
    if missing:
        raise VoiceLabError("Aucune voix attribuée à : " + ", ".join(missing) +
                            ". Créez la voix ou choisissez-la dans la distribution.")
    for ch, slug in out.items():
        if not library.get(slug)["ready"]:
            raise VoiceLabError(f"La voix « {slug} » (pour {ch}) n'a pas d'empreinte vocale")
    return out


def render(lab, items: list[dict], cast: dict[str, str], out_dir: Path, *, name: str = "dialogue",
           formats: tuple[str, ...] = ("wav", "mp3"), speed_factor: float = 1.0,
           progress: Callable[[int, int], None] | None = None) -> dict:
    """Render every line, assemble with pauses, export, and write timings + SRT."""
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / f".{name}-parts"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    parts, timings, t = [], [], 0.0
    lines = [i for i in items if i["kind"] == "line"]
    done = 0
    try:
        for idx, it in enumerate(items):
            if it["kind"] == "pause":
                p = silence(work / f"{idx:04d}-pause.wav", it["seconds"])
                parts.append(p)
                t += it["seconds"]
                continue
            slug = cast[it["character"]]
            base_speed = it["speed"] if it["speed"] is not None else lab.library.get(slug).get("default_speed", 1.0)
            spd = round(min(2.0, max(0.5, base_speed * speed_factor)), 3)
            wav = work / f"{idx:04d}-{slug}.wav"
            if progress:
                progress(done, len(lines))
            lab.synth_raw(slug, it["text"], it["language"], wav, spd)
            dur = probe_duration(wav)
            timings.append({"index": done, "character": it["character"], "voice": slug, "language": it["language"],
                            "text": it["text"], "speed": spd, "start": round(t, 3), "end": round(t + dur, 3),
                            "line_no": it["line_no"]})
            parts.append(wav)
            t += dur
            if it["pause_after"] > 0:
                parts.append(silence(work / f"{idx:04d}-gap.wav", it["pause_after"]))
                t += it["pause_after"]
            done += 1
        if progress:
            progress(done, len(lines))
        assembled = concat_wavs(parts, work / "assembled.wav")
        outputs = {}
        if "wav" in formats:
            outputs["wav"] = str(export_wav(assembled, out_dir / f"{name}.wav"))
        if "mp3" in formats:
            outputs["mp3"] = str(export_mp3(assembled, out_dir / f"{name}.mp3"))
        srt = "\n".join(f"{i + 1}\n{_ts(x['start'])} --> {_ts(x['end'])}\n{x['character']}: {x['text']}\n"
                        for i, x in enumerate(timings))
        (out_dir / f"{name}.srt").write_text(srt, encoding="utf-8")
        outputs["srt"] = str(out_dir / f"{name}.srt")
        meta = {"name": name, "duration": round(t, 3), "cast": cast, "lines": timings}
        (out_dir / f"{name}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        outputs["timings"] = str(out_dir / f"{name}.json")
        return {"duration": round(t, 3), "lines": len(timings), "outputs": outputs, "timings": timings}
    finally:
        shutil.rmtree(work, ignore_errors=True)
