"""High-level Voice Lab operations used by the web UI, CLI and video pipeline."""
from __future__ import annotations

import shutil
import time
import uuid
from pathlib import Path

from . import LANGUAGES
from .audio import export_mp3, export_wav
from .client import WorkerClient, get_client
from .errors import VoiceLabError
from .library import VoiceLibrary

FORMATS = ("wav", "mp3")


class VoiceLab:
    def __init__(self, settings, client: WorkerClient | None = None):
        self.settings = settings
        self.root = settings.voicelab_dir
        self.library = VoiceLibrary(self.root / "profiles")
        self.out_dir = self.root / "generated"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._client = client

    @property
    def client(self) -> WorkerClient:
        return self._client or get_client(self.settings)

    # ------------------------------------------------------------------ profiles
    def create_profile(self, *, extract: bool = True, **kwargs) -> dict:
        prof = self.library.create(**kwargs)
        if extract:
            try:
                prof = self.library.extract_embedding(prof["slug"], self.client)
            except VoiceLabError as exc:
                prof = self.library.update(prof["slug"])
                prof["extract_error"] = str(exc)
        return prof

    # ------------------------------------------------------------------ synthesis
    def synth_raw(self, slug: str, text: str, language: str, out_wav: Path, speed: float | None = None,
                  ledger=None, job_id: str = "") -> dict:
        """Worker output as-is (mono, model sample rate)."""
        if language not in LANGUAGES:
            raise VoiceLabError(f"Langue non prise en charge : {language} (fr ou en)")
        prof = self.library.get(slug)
        if language not in prof.get("languages", list(LANGUAGES)):
            raise VoiceLabError(f"La voix « {prof['name']} » n'est pas activée pour la langue {language}")
        text = " ".join(text.split())
        if not text:
            raise VoiceLabError("Texte vide")
        if len(text) > 5000:
            raise VoiceLabError("Texte trop long pour une seule génération (5000 caractères max) : découpez-le")
        spd = float(speed if speed is not None else prof.get("default_speed", 1.0))
        if not 0.5 <= spd <= 2.0:
            raise VoiceLabError("La vitesse doit être comprise entre 0,5 et 2,0")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        res = self.client.call("synth", text=text, language=language, embedding=str(self.library.embedding(slug)),
                               out=str(out_wav), speed=spd)
        if ledger is not None:
            ledger.record("voicelab", "synth", job_id=job_id, units=len(text), note=f"{slug}/{language}")
        return res

    def generate(self, slug: str, text: str, language: str, *, speed: float | None = None, fmt: str = "wav",
                 name: str = "") -> Path:
        """Finished file (loudness-normalized WAV 44.1 kHz or MP3) in voicelab/generated/."""
        if fmt not in FORMATS:
            raise VoiceLabError("Format d'export : wav ou mp3")
        stem = name or f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{language}-{uuid.uuid4().hex[:4]}"
        work = self.library.scratch()
        try:
            raw = work / "raw.wav"
            self.synth_raw(slug, text, language, raw, speed)
            dest = self.out_dir / f"{stem}.{fmt}"
            (export_mp3 if fmt == "mp3" else export_wav)(raw, dest)
            return dest
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def generated_files(self, limit: int = 50) -> list[Path]:
        files = sorted((p for p in self.out_dir.glob("*") if p.is_file()), key=lambda p: p.stat().st_mtime,
                       reverse=True)
        return files[:limit]
