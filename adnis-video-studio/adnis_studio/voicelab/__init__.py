"""Voice Lab: local, free voice cloning (OpenVoice V2 + MeloTTS) in an isolated environment.

The main application never imports torch, OpenVoice or MeloTTS. All model work happens in a
worker process (`worker/voicelab_worker.py`) that runs inside its own virtual environment.
"""
from .errors import VoiceLabError, VoiceLabUnavailable, ConsentRequired  # noqa: F401

LANGUAGES = {"en": "English", "fr": "Français"}
