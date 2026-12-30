"""Environment checks (Sprint 0): tools, keys, guardrails. Never makes paid calls."""
from __future__ import annotations

import shutil

from .tts import available_engines


def run_checks(settings) -> list[dict]:
    checks = []

    def add(name: str, ok: bool, detail: str, required: bool = False):
        checks.append({"name": name, "ok": ok, "detail": detail, "required": required})

    add("FFmpeg", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "ffmpeg + ffprobe on PATH" if shutil.which("ffmpeg") else "Install FFmpeg", required=True)
    engines = available_engines(settings)
    add("Voice (espeak-ng)", engines["espeak"], "Robotic test voice only (publication blocked)" if engines["espeak"]
        else "Install espeak-ng (apt/brew/choco)", required=settings.tts_engine == "espeak")
    add("Voice (Piper)", engines["piper"], "Natural offline voice" if engines["piper"]
        else "Optional: install Piper and set PIPER_MODEL_EN / PIPER_MODEL_FR")
    vl = settings.voicelab_python_path.exists()
    add("Voice Lab (clonage)", vl, f"Environnement isolé : {settings.voicelab_python_path.parent.parent}" if vl
        else "Optional: adnis-studio voicelab install (OpenVoice V2 + MeloTTS, free, local)")
    add("Gemini API key", bool(settings.gemini_api_key),
        f"Model {settings.gemini_model}, local cap {settings.gemini_daily_limit} calls/day"
        if settings.gemini_api_key else "Optional: offline storyboard builder is used without it")
    add("Pixabay API key", bool(settings.pixabay_api_key),
        "Stock videos + photos" if settings.pixabay_api_key else "Optional: without it, scenes use your library "
        "and branded cards")
    add("Pexels API key", bool(settings.pexels_api_key),
        "Existing key in use" if settings.pexels_api_key else "Optional (new keys paused)")
    wp_ok = bool(settings.wp_url and settings.wp_user and settings.wp_app_password)
    add("WordPress (LWS)", wp_ok, settings.wp_url if wp_ok else "Set WP_URL, WP_USER, WP_APP_PASSWORD")
    add("Paid APIs blocked", not settings.allow_paid_apis,
        "No paid call can be made" if not settings.allow_paid_apis else "WARNING: ALLOW_PAID_APIS=true")
    return checks
