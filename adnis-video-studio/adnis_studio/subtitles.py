"""SRT subtitles timed from each scene's real narration duration."""
from __future__ import annotations

import re
import textwrap

MAX_CHARS = 84  # two lines of ~42 characters


def _ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def chunk_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    sentences = re.split(r"(?<=[.!?;:])\s+", text.strip())
    chunks: list[str] = []
    for s in sentences:
        if not s:
            continue
        if len(s) <= max_chars:
            chunks.append(s)
            continue
        words, cur = s.split(), ""
        for w in words:
            if len(cur) + len(w) + 1 > max_chars and cur:
                chunks.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            chunks.append(cur)
    return chunks


def cues_for_scene(text: str, start: float, duration: float) -> list[tuple[float, float, str]]:
    chunks = chunk_text(text)
    total = sum(len(c) for c in chunks) or 1
    t, cues = start, []
    for c in chunks:
        d = duration * len(c) / total
        cues.append((t, t + d, c))
        t += d
    return cues


def build_srt(timed_scenes: list[dict]) -> str:
    """timed_scenes: [{"narration", "start", "audio_seconds"}]"""
    lines, n = [], 1
    for sc in timed_scenes:
        for a, b, txt in cues_for_scene(sc["narration"], sc["start"], sc["audio_seconds"]):
            wrapped = "\n".join(textwrap.wrap(txt, width=42)[:2])
            lines.append(f"{n}\n{_ts(a)} --> {_ts(b)}\n{wrapped}\n")
            n += 1
    return "\n".join(lines)
