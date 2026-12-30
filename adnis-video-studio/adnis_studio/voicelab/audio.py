"""FFmpeg helpers for reference audio and exports (main environment, no torch)."""
from __future__ import annotations

from pathlib import Path

from ..ffmpeg import FFmpegError, probe, probe_duration, run
from .errors import VoiceLabError

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".oga", ".opus", ".flac", ".webm", ".aac"}
MIN_REFERENCE_SECONDS = 6.0
RECOMMENDED_REFERENCE_SECONDS = 20.0
MAX_REFERENCE_SECONDS = 600.0


def normalize_reference(src: Path, dest: Path) -> float:
    """Decode any supported audio to mono 22.05 kHz 16-bit WAV; return duration."""
    if Path(src).suffix.lower() not in AUDIO_EXT:
        raise VoiceLabError(f"Format non pris en charge : {Path(src).suffix or '?'} "
                            f"(acceptés : {', '.join(sorted(AUDIO_EXT))})")
    try:
        info = probe(Path(src))
    except FFmpegError as exc:
        raise VoiceLabError(f"Fichier audio illisible : {Path(src).name}") from exc
    if not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        raise VoiceLabError(f"Aucune piste audio dans {Path(src).name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(["-i", str(src), "-vn", "-ac", "1", "-ar", "22050", "-sample_fmt", "s16",
         "-t", str(MAX_REFERENCE_SECONDS), str(dest)])
    return probe_duration(dest)


def export_wav(src: Path, dest: Path, *, loudnorm: bool = True, sample_rate: int = 44100) -> Path:
    args = ["-i", str(src)]
    if loudnorm:
        args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    run([*args, "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(dest)])
    return dest


def export_mp3(src: Path, dest: Path, *, loudnorm: bool = True, bitrate: str = "192k") -> Path:
    args = ["-i", str(src)]
    if loudnorm:
        args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    run([*args, "-ar", "44100", "-c:a", "libmp3lame", "-b:a", bitrate, str(dest)])
    return dest


def silence(dest: Path, seconds: float, sample_rate: int = 44100) -> Path:
    run(["-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=mono", "-t", f"{max(0.01, seconds):.3f}",
         "-c:a", "pcm_s16le", str(dest)])
    return dest


def concat_wavs(parts: list[Path], dest: Path, sample_rate: int = 44100) -> Path:
    """Concatenate WAV files (any format) into one mono WAV at sample_rate."""
    if not parts:
        raise VoiceLabError("Rien à assembler")
    args: list[str] = []
    for p in parts:
        args += ["-i", str(p)]
    chains = "".join(f"[{i}:a]aresample={sample_rate},aformat=channel_layouts=mono[a{i}];"
                     for i in range(len(parts)))
    inputs = "".join(f"[a{i}]" for i in range(len(parts)))
    run([*args, "-filter_complex", f"{chains}{inputs}concat=n={len(parts)}:v=0:a=1[out]",
         "-map", "[out]", "-c:a", "pcm_s16le", str(dest)])
    return dest
