"""Thin FFmpeg/FFprobe helpers."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


class FFmpegError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    b = shutil.which("ffmpeg")
    if not b:
        raise FFmpegError("ffmpeg not found on PATH. Install it (https://ffmpeg.org/download.html)")
    return b


def run(args: list[str], cwd: Path | None = None) -> None:
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, capture_output=True, cwd=cwd)
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg failed: {' '.join(cmd)}\n{proc.stderr.decode(errors='replace')[-1500:]}")


def probe(path: Path) -> dict:
    b = shutil.which("ffprobe")
    if not b:
        raise FFmpegError("ffprobe not found on PATH")
    proc = subprocess.run([b, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                          capture_output=True)
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe failed on {path}: {proc.stderr.decode(errors='replace')[-500:]}")
    return json.loads(proc.stdout)


def probe_duration(path: Path) -> float:
    return round(float(probe(path)["format"].get("duration", 0.0)), 3)
