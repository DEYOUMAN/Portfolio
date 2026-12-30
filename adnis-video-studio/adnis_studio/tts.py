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
        "voicelab": settings.voicelab_python_path.exists(),
    }


def engine_fingerprint(engine: str, settings) -> str:
    """Extra cache-key material: a Voice Lab profile's embedding hash (empty for other engines)."""
    if engine.startswith("voicelab:"):
        from .voicelab.library import VoiceLibrary
        try:
            return VoiceLibrary(settings.voicelab_dir / "profiles").fingerprint(engine.split(":", 1)[1])
        except Exception:  # noqa: BLE001 - missing profile surfaces at synthesis time
            return "missing"
    return ""


def engine_choices(settings) -> list[dict]:
    """Narration voices offered in the UI: built-in engines + ready Voice Lab profiles."""
    eng = available_engines(settings)
    out = [{"id": "espeak", "label": "espeak-ng (robotique, tests uniquement)", "ok": eng["espeak"]},
           {"id": "piper", "label": "Piper", "ok": eng["piper"]}]
    if eng["voicelab"]:
        from .voicelab.library import VoiceLibrary
        for p in VoiceLibrary(settings.voicelab_dir / "profiles").list():
            if p["ready"]:
                out.append({"id": f"voicelab:{p['slug']}", "label": f"Voice Lab · {p['name']}", "ok": True})
    return out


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
    elif engine.startswith("voicelab:"):
        from .voicelab.errors import VoiceLabError
        from .voicelab.service import VoiceLab
        try:
            VoiceLab(settings).synth_raw(engine.split(":", 1)[1], text, language, out_wav)
        except VoiceLabError as exc:
            raise TTSError(f"Voice Lab: {exc}") from exc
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
