"""Narration (free, offline engines only).

- espeak-ng: GPL-3 program; generated audio is not restricted. Robotic but free, FR + EN.
- piper: MIT program, much more natural; each voice model has its own licence (check the
  model card before commercial use).
- none: silent narration track (for tests, or when narration is recorded separately).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .ffmpeg import probe_duration, run


class TTSError(RuntimeError):
    pass


def available_engines(settings) -> dict[str, bool]:
    return {
        "espeak": bool(shutil.which("espeak-ng") or shutil.which("espeak")),
        "piper": bool(shutil.which(settings.piper_binary)) and any(settings.piper_models.values()),
        "none": True,
    }


def synthesize(text: str, out_wav: Path, *, language: str, preset: dict, settings,
               engine: str | None = None) -> float:
    """Write a WAV file and return its duration in seconds."""
    engine = (engine or settings.tts_engine or "espeak").lower()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    txt_file = out_wav.with_suffix(".txt")
    txt_file.write_text(text, encoding="utf-8")

    if engine == "piper":
        model = settings.piper_models.get(language, "")
        if not model or not shutil.which(settings.piper_binary):
            raise TTSError(f"Piper requested but binary or model for '{language}' is missing")
        proc = subprocess.run([settings.piper_binary, "--model", model, "--output_file", str(out_wav)],
                              input=text.encode("utf-8"), capture_output=True)
        if proc.returncode != 0:
            raise TTSError(proc.stderr.decode(errors="replace")[-500:])
    elif engine == "espeak":
        binary = shutil.which("espeak-ng") or shutil.which("espeak")
        if not binary:
            raise TTSError("espeak-ng is not installed (apt install espeak-ng / brew install espeak-ng)")
        voice = preset.get("tts_voice", {}).get("espeak", "fr-fr" if language == "fr" else "en-us")
        rate = str(preset.get("tts_voice", {}).get("rate", 160))
        proc = subprocess.run([binary, "-v", voice, "-s", rate, "-w", str(out_wav), "-f", str(txt_file)],
                              capture_output=True)
        if proc.returncode != 0:
            raise TTSError(proc.stderr.decode(errors="replace")[-500:])
    elif engine == "none":
        words = max(1, len(text.split()))
        seconds = words / preset.get("words_per_minute", 150) * 60
        run(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{seconds:.2f}", str(out_wav)])
    else:
        raise TTSError(f"Unknown TTS engine '{engine}'")

    # Normalize to 48 kHz stereo for consistent concatenation
    norm = out_wav.with_name(out_wav.stem + ".norm.wav")
    run(["-i", str(out_wav), "-ar", "48000", "-ac", "2", str(norm)])
    norm.replace(out_wav)
    return probe_duration(out_wav)
