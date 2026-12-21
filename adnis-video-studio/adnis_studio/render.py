"""MP4 assembly with FFmpeg (Sprint 3).

Each scene becomes a normalized segment (same codec/size/fps/audio), so segments are
concatenated without re-encoding. Segments are cached by a hash of their inputs:
an interrupted render restarts where it stopped, and replacing one scene only
re-encodes that scene.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Callable

from .ffmpeg import probe_duration, run
from .graphics import FONT_DIRS
from .media import media_kind

SCENE_PAD = 0.35  # seconds of breathing room after each narration


def _filter_path(p: Path | str) -> str:
    """Escape a path for use inside an FFmpeg filter argument."""
    s = str(p).replace("\\", "/")
    return s.replace(":", "\\:").replace("'", "\\'")


def _font_file() -> str:
    for d in FONT_DIRS:
        for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
            if (d / name).is_file():
                return str(d / name)
    return ""


def _hex_ff(h: str) -> str:
    return "0x" + h.lstrip("#")


def _seg_hash(scene: dict, asset: dict, audio: Path, duration: float, preset: dict) -> str:
    payload = json.dumps({
        "narration": scene["narration"], "text": scene.get("on_screen_text", ""),
        "asset": asset.get("local_path"), "audio_size": audio.stat().st_size, "dur": round(duration, 2),
        "res": preset["resolution"], "fps": preset["fps"], "low": preset.get("low_resource", False),
        "brand": preset["brand"], "provider": asset.get("provider"), "v": 3,
    }, sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()


def render_segment(scene: dict, asset: dict, audio: Path, out: Path, preset: dict, work: Path) -> float:
    """Render one scene segment; returns its duration."""
    w, h = preset["resolution"]
    fps = preset["fps"]
    low = preset.get("low_resource", False)
    audio_dur = probe_duration(audio)
    duration = round(audio_dur + SCENE_PAD, 3)

    marker = out.with_suffix(".json")
    digest = _seg_hash(scene, asset, audio, duration, preset)
    if out.is_file() and marker.is_file() and json.loads(marker.read_text()).get("hash") == digest:
        return json.loads(marker.read_text())["duration"]

    src = Path(asset["local_path"])
    kind = asset.get("kind") or media_kind(src)
    filters: list[str] = []
    if kind == "video":
        inputs = ["-stream_loop", "-1", "-i", str(src)]
        filters.append(f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps}")
    elif low or asset.get("provider") == "generated":
        # static: branded cards must not be cropped by a zoom
        inputs = ["-loop", "1", "-framerate", str(fps), "-i", str(src)]
        filters.append(f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}")
    else:
        frames = int(math.ceil(duration * fps)) + 1
        inputs = ["-i", str(src)]
        filters.append(
            f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
            f"zoompan=z='min(zoom+0.0007,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={w}x{h}:fps={fps}")

    text = (scene.get("on_screen_text") or "").strip()
    font = _font_file()
    if text and asset.get("provider") != "generated" and font:
        tf = work / f"{scene['id']}-title.txt"
        tf.write_text(text, encoding="utf-8")
        fs = max(12, h // 22)
        border = max(4, h // 70)
        filters.append(
            f"drawtext=fontfile='{_filter_path(font)}':textfile='{_filter_path(tf)}':"
            f"x=w*0.05:y=h*0.07:fontsize={fs}:fontcolor=white:box=1:"
            f"boxcolor={_hex_ff(preset['brand']['primary'])}@0.85:boxborderw={border}")
    filters.append("setsar=1,format=yuv420p")

    preset_speed = "ultrafast" if low else "veryfast"
    run([*inputs, "-i", str(audio), "-t", f"{duration}", "-map", "0:v:0", "-map", "1:a:0",
         "-vf", ",".join(filters), "-af", "apad",
         "-c:v", "libx264", "-preset", preset_speed, "-crf", "23", "-r", str(fps), "-g", str(fps * 2),
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
         "-movflags", "+faststart", str(out)])
    real = probe_duration(out)
    marker.write_text(json.dumps({"hash": digest, "duration": real}))
    return real


def concat(segments: list[Path], out: Path, work: Path) -> None:
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{s.resolve().as_posix()}'\n" for s in segments), encoding="utf-8")
    run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)])


def finalize(body: Path, out: Path, preset: dict, srt: Path | None = None, music: Path | None = None) -> None:
    """Burn subtitles and mix background music if requested; otherwise copy."""
    vf, inputs, maps, af = None, ["-i", str(body)], ["-map", "0:v:0"], None
    if srt is not None and srt.is_file() and preset.get("burn_subtitles", True):
        style = ("FontName=DejaVu Sans,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H66000000,"
                 "BackColour=&H66000000,BorderStyle=3,Outline=2,Shadow=0,MarginV=22")
        vf = f"subtitles=filename='{_filter_path(srt.resolve())}':force_style='{style}'"
    if music is not None and music.is_file():
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        vol = preset.get("music_volume", 0.08)
        af = f"[1:a]volume={vol}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[aout]"
        maps += ["-map", "[aout]"]
    else:
        maps += ["-map", "0:a:0"]
    args = [*inputs, *maps]
    if vf:
        speed = "ultrafast" if preset.get("low_resource") else "veryfast"
        args += ["-vf", vf, "-c:v", "libx264", "-preset", speed, "-crf", "21"]
    else:
        args += ["-c:v", "copy"]
    if af:
        args += ["-filter_complex", af, "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-c:a", "copy"]
    run([*args, "-movflags", "+faststart", str(out)])


def render_video(items: list[dict], out: Path, preset: dict, work: Path,
                 srt: Path | None = None, music: Path | None = None,
                 progress: Callable[[str, int, int], None] | None = None) -> dict:
    """items: [{"scene", "asset", "audio": Path}] in order. Returns render stats."""
    work.mkdir(parents=True, exist_ok=True)
    segs, durations = [], []
    total = len(items)
    for i, it in enumerate(items, 1):
        if progress:
            progress("render", i - 1, total)
        seg = work / f"seg-{it['scene']['id']}.mp4"
        durations.append(render_segment(it["scene"], it["asset"], Path(it["audio"]), seg, preset, work))
        segs.append(seg)
    if progress:
        progress("render", total, total)
    body = work / "body.mp4"
    concat(segs, body, work)
    finalize(body, out, preset, srt=srt, music=music)
    return {"segments": total, "scene_durations": durations, "duration": probe_duration(out)}
