#!/usr/bin/env python3
"""Voice Lab worker. Runs INSIDE the isolated Voice Lab environment, never in the main app.

Protocol: one JSON object per line on stdin; one JSON reply per line on stdout.
    request : {"id": 1, "op": "synth", ...params}
    reply   : {"id": 1, "ok": true, ...result} | {"id": 1, "ok": false, "error": "...", "kind": "..."}
Everything else the libraries print goes to stderr, so stdout stays clean.

Ops: ping, info, extract, synth, shutdown.

Backends:
- openvoice: OpenVoice V2 tone-colour converter + MeloTTS base speakers (FR, EN).
- fake: stdlib only, deterministic tones; used by tests and to check the protocol.

This file must only depend on the standard library at import time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import struct
import sys
import tempfile
import time
import traceback
import wave
from pathlib import Path

PROTOCOL_VERSION = 1
LANGS = ("en", "fr")


class WorkerError(Exception):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind


# --------------------------------------------------------------------------- fake backend

class FakeBackend:
    """Deterministic, dependency-free stand-in: 'embeddings' are hashes, speech is a tone."""

    name = "fake"
    sample_rate = 22050

    def __init__(self, device: str, models_dir: Path):
        self.device = "cpu"
        self.models_dir = models_dir

    def info(self) -> dict:
        return {"backend": self.name, "device": self.device, "languages": list(LANGS),
                "models_ready": True, "versions": {"python": sys.version.split()[0]}}

    def extract(self, references: list[str], out: str) -> dict:
        h = hashlib.sha256()
        total = 0.0
        for ref in references:
            with wave.open(ref, "rb") as w:
                frames = w.readframes(w.getnframes())
                total += w.getnframes() / w.getframerate()
            h.update(frames)
        if total < 1.0:
            raise WorkerError("Reference audio too short", "reference_too_short")
        Path(out).write_text(json.dumps({"fake_embedding": h.hexdigest()}), encoding="utf-8")
        return {"voiced_seconds": round(total, 2), "segments": len(references)}

    def synth(self, text: str, language: str, embedding: str, out: str, speed: float, **_) -> dict:
        emb = json.loads(Path(embedding).read_text(encoding="utf-8"))["fake_embedding"]
        freq = 120 + int(emb[:4], 16) % 180 + (20 if language == "fr" else 0)
        seconds = max(0.4, len(text.split()) * 0.33 / max(0.5, speed))
        n = int(seconds * self.sample_rate)
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sample_rate)
            w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / self.sample_rate)))
                                   for i in range(n)))
        return {"seconds": round(seconds, 3), "sample_rate": self.sample_rate}


# --------------------------------------------------------------------------- OpenVoice V2 + MeloTTS

MELO = {
    # language: (MeloTTS language key, local model folder, speaker name, base speaker embedding file)
    "en": ("EN_NEWEST", "MeloTTS-English-v3", "EN-Newest", "en-newest.pth"),
    "fr": ("FR", "MeloTTS-French", "FR", "fr.pth"),
}


class OpenVoiceBackend:
    name = "openvoice"

    def __init__(self, device: str, models_dir: Path):
        # Libraries print to stdout; keep stdout for the protocol only.
        import torch  # noqa: F401  (import errors surface as 'unavailable')

        self.torch = torch
        if device == "auto":
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
        elif device == "cuda" and not torch.cuda.is_available():
            raise WorkerError("CUDA requested but no compatible GPU/driver is available", "device")
        self.device = "cuda:0" if device == "cuda" else device
        self.models_dir = Path(models_dir)
        conv_dir = self.models_dir / "OpenVoiceV2" / "converter"
        if not (conv_dir / "checkpoint.pth").is_file():
            raise WorkerError(f"OpenVoice V2 converter not found in {conv_dir}. Run the installer.", "models_missing")
        from openvoice.api import OpenVoiceBaseClass, ToneColorConverter

        class _Converter(ToneColorConverter):
            # Upstream forwards enable_watermark to a base class that rejects it, and the default
            # (True) needs the extra 'wavmark' model. Build the converter without the watermarker.
            def __init__(self, config_path, device):
                OpenVoiceBaseClass.__init__(self, config_path, device=device)
                self.watermark_model = None
                self.version = getattr(self.hps, "_version_", "v1")

        self.converter = _Converter(str(conv_dir / "config.json"), device=self.device)
        self.converter.load_ckpt(str(conv_dir / "checkpoint.pth"))
        self.sample_rate = self.converter.hps.data.sampling_rate
        self._tts: dict = {}
        self._base_se: dict = {}
        self._target_se: dict = {}

    def info(self) -> dict:
        import melo  # noqa: F401
        import openvoice  # noqa: F401

        missing = [lang for lang, (_, folder, _, se) in MELO.items()
                   if not (self.models_dir / folder / "checkpoint.pth").is_file()
                   or not (self.models_dir / "OpenVoiceV2" / "base_speakers" / "ses" / se).is_file()]
        gpu = self.torch.cuda.get_device_name(0) if self.device.startswith("cuda") else None
        return {"backend": self.name, "device": self.device, "gpu": gpu, "languages": list(LANGS),
                "models_ready": not missing, "missing_languages": missing,
                "versions": {"python": sys.version.split()[0], "torch": self.torch.__version__}}

    # -- models
    def _melo(self, language: str):
        if language not in MELO:
            raise WorkerError(f"Unsupported language '{language}' (use en or fr)", "language")
        if language not in self._tts:
            from melo.api import TTS

            key, folder, _, _ = MELO[language]
            mdir = self.models_dir / folder
            if not (mdir / "checkpoint.pth").is_file():
                raise WorkerError(f"MeloTTS model for '{language}' missing in {mdir}. Run the installer.",
                                  "models_missing")
            self._tts[language] = TTS(language=key, device=self.device, use_hf=False,
                                      config_path=str(mdir / "config.json"), ckpt_path=str(mdir / "checkpoint.pth"))
        return self._tts[language]

    def _base(self, language: str):
        if language not in self._base_se:
            se = self.models_dir / "OpenVoiceV2" / "base_speakers" / "ses" / MELO[language][3]
            self._base_se[language] = self.torch.load(str(se), map_location=self.device)
        return self._base_se[language]

    def _target(self, embedding: str):
        st = os.stat(embedding)
        key = (embedding, st.st_mtime_ns)
        if key not in self._target_se:
            self._target_se[key] = self.torch.load(embedding, map_location=self.device)
        return self._target_se[key]

    # -- ops
    def extract(self, references: list[str], out: str) -> dict:
        import librosa
        import numpy as np
        import soundfile as sf

        sr = self.sample_rate
        voiced = []
        for ref in references:
            y, _ = librosa.load(ref, sr=sr, mono=True)
            for a, b in librosa.effects.split(y, top_db=30):
                if b - a > int(0.3 * sr):  # ignore clicks / breaths shorter than 0.3 s
                    voiced.append(y[a:b])
        if not voiced:
            raise WorkerError("No speech detected in the reference audio", "reference_too_short")
        audio = np.concatenate(voiced)
        total = len(audio) / sr
        if total < 3.0:
            raise WorkerError(f"Only {total:.1f} s of speech detected; at least 3 s needed (20-60 s recommended)",
                              "reference_too_short")
        seg_len = 10 * sr
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i in range(0, len(audio), seg_len):
                chunk = audio[i:i + seg_len]
                if len(chunk) < 2 * sr and paths:
                    continue  # drop a tiny tail
                p = os.path.join(tmp, f"seg{i // seg_len:03d}.wav")
                sf.write(p, chunk, sr)
                paths.append(p)
            self.converter.extract_se(paths, se_save_path=out)
        return {"voiced_seconds": round(total, 2), "segments": len(paths)}

    def synth(self, text: str, language: str, embedding: str, out: str, speed: float = 1.0,
              tau: float = 0.3, **_) -> dict:
        import soundfile as sf

        tts = self._melo(language)
        speaker_id = tts.hps.data.spk2id[MELO[language][2]]
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "base.wav")
            tts.tts_to_file(text, speaker_id, src, speed=speed, quiet=True)
            self.converter.convert(audio_src_path=src, src_se=self._base(language),
                                   tgt_se=self._target(embedding), output_path=out, tau=tau)
        info = sf.info(out)
        return {"seconds": round(info.frames / info.samplerate, 3), "sample_rate": info.samplerate}


# --------------------------------------------------------------------------- loop

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="openvoice", choices=["openvoice", "fake"])
    ap.add_argument("--device", default="auto")
    ap.add_argument("--models", default=".")
    args = ap.parse_args()

    proto = sys.stdout
    sys.stdout = sys.stderr  # anything printed by libraries goes to the log, not the protocol

    def reply(obj: dict) -> None:
        proto.write(json.dumps(obj) + "\n")
        proto.flush()

    backend = None
    load_error: WorkerError | None = None
    try:
        backend = (FakeBackend if args.backend == "fake" else OpenVoiceBackend)(args.device, Path(args.models))
    except WorkerError as exc:
        load_error = exc
    except ImportError as exc:
        load_error = WorkerError(f"Voice Lab environment incomplete: {exc}", "unavailable")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        load_error = WorkerError(f"{type(exc).__name__}: {exc}", "unavailable")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            reply({"id": None, "ok": False, "error": "invalid JSON", "kind": "protocol"})
            continue
        rid, op = req.get("id"), req.get("op")
        t0 = time.time()
        try:
            if op == "ping":
                reply({"id": rid, "ok": True, "protocol": PROTOCOL_VERSION,
                       "loaded": backend is not None, "load_error": str(load_error) if load_error else None,
                       "load_error_kind": load_error.kind if load_error else None})
                continue
            if op == "shutdown":
                reply({"id": rid, "ok": True})
                return 0
            if backend is None:
                raise load_error or WorkerError("backend not loaded", "unavailable")
            if op == "info":
                res = backend.info()
            elif op == "extract":
                res = backend.extract(req["references"], req["out"])
            elif op == "synth":
                text = (req.get("text") or "").strip()
                if not text:
                    raise WorkerError("Empty text", "input")
                if req.get("language") not in LANGS:
                    raise WorkerError(f"Unsupported language '{req.get('language')}'", "language")
                speed = float(req.get("speed", 1.0))
                if not 0.5 <= speed <= 2.0:
                    raise WorkerError("Speed must be between 0.5 and 2.0", "input")
                res = backend.synth(text, req["language"], req["embedding"], req["out"], speed=speed,
                                    tau=float(req.get("tau", 0.3)))
            else:
                raise WorkerError(f"Unknown op '{op}'", "protocol")
            res.update(id=rid, ok=True, elapsed=round(time.time() - t0, 3))
            reply(res)
        except WorkerError as exc:
            reply({"id": rid, "ok": False, "error": str(exc), "kind": exc.kind})
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            reply({"id": rid, "ok": False, "error": f"{type(exc).__name__}: {exc}", "kind": "internal"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
