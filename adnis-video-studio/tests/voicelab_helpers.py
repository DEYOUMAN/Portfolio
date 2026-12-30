import sys
from pathlib import Path

from adnis_studio.ffmpeg import run


def speech_like(path: Path, seconds: float = 8.0, freq: int = 180) -> Path:
    """A tone with gaps, standing in for a reference recording."""
    run(["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-af",
         "volume='if(lt(mod(t,2),1.6),1,0)':eval=frame", "-ar", "44100", str(path)])
    return path


def fake_settings(settings):
    settings.voicelab_python = sys.executable   # fake backend is stdlib-only
    settings.voicelab_backend = "fake"
    settings.voicelab_timeout = 60
    return settings


CONSENT = dict(consent_basis="self", speaker_name="Aissata", confirmed_by="Aissata")
