"""Job orchestration: one owned/licensed article -> publishing package.

Stages: ingest -> storyboard -> media -> narration -> render (long [+ short]) -> package
        -> human approval -> WordPress draft.
State lives in <data>/jobs/<id>/state.json so every stage can be resumed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import ingest as ingest_mod
from . import metadata as meta
from .config import Settings
from .graphics import thumbnail
from .ledger import Ledger
from .media import Library, MediaSelector, media_kind
from .presets import get_preset, low_resource
from .render import concat, finalize, render_segment
from .scriptgen import (QuotaUnavailable, StoryboardError, gemini_storyboard, manual_storyboard,
                        offline_storyboard, validate_storyboard)
from .subtitles import build_srt
from .tts import engine_fingerprint, synthesize

try:  # Unix only; on Windows CPU/RAM figures are simply not recorded
    import resource
except ImportError:  # pragma: no cover
    resource = None


def _child_usage() -> tuple[float, float]:
    if resource is None:
        return 0.0, 0.0
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    import sys
    rss_mb = ru.ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024)  # bytes on macOS, KB on Linux
    return ru.ru_utime + ru.ru_stime, rss_mb

RIGHTS_BASES = {
    "owned": "Written by ADNIS / the channel owner",
    "licensed": "Licensed for video adaptation (licence on file)",
    "public-domain": "Public domain or CC0",
}


class JobError(RuntimeError):
    pass


class ApprovalRequired(JobError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_job_locks: dict[str, threading.Lock] = {}
_job_locks_guard = threading.Lock()


def _lock_for(job_id: str) -> threading.Lock:
    with _job_locks_guard:
        return _job_locks.setdefault(job_id, threading.Lock())


class Job:
    def __init__(self, store: "JobStore", job_id: str):
        self.store = store
        self.settings: Settings = store.settings
        self.id = job_id
        self.dir = self.settings.jobs_dir / job_id
        if not (self.dir / "state.json").is_file():
            raise JobError(f"Job '{job_id}' not found")
        self.ledger = store.ledger

    # ------------------------------------------------------------------ persistence
    def _read(self, name: str, default=None):
        p = self.dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default

    def _write(self, name: str, data) -> None:
        p = self.dir / name
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)

    @property
    def state(self) -> dict:
        return self._read("state.json")

    def update(self, **changes) -> dict:
        st = self.state
        st.update(changes)
        st["updated"] = _now()
        self._write("state.json", st)
        return st

    def log(self, message: str, level: str = "info") -> None:
        st = self.state
        st.setdefault("history", []).append({"ts": _now(), "level": level, "msg": message})
        st["history"] = st["history"][-200:]
        self._write("state.json", st)

    def progress(self, stage: str, done: int, total: int) -> None:
        self.update(progress={"stage": stage, "done": done, "total": total})

    @property
    def article(self) -> dict:
        return self._read("article.json")

    @property
    def storyboard(self) -> dict | None:
        return self._read("storyboard.json")

    @property
    def preset(self) -> dict:
        st = self.state
        p = get_preset(st["preset"])
        if st.get("low_resource"):
            p = low_resource(p)
        return p

    def path(self, *parts: str) -> Path:
        p = self.dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def outputs(self) -> dict:
        out = {}
        for key, rel in (("video", "output/video.mp4"), ("short", "output/short.mp4"),
                         ("srt", "output/subtitles.srt"), ("short_srt", "output/short.srt"),
                         ("thumbnail", "output/thumbnail.jpg"), ("metadata", "output/youtube.json"),
                         ("description", "output/youtube-description.txt"),
                         ("wordpress", "output/wordpress.html"), ("cost", "output/cost-report.json")):
            if (self.dir / rel).is_file():
                out[key] = rel
        return out

    # ------------------------------------------------------------------ stages
    def _invalidate_after_storyboard(self) -> None:
        st = self.state
        st["approval"] = {"approved": False}
        st["status"] = "storyboard_ready"
        self._write("state.json", st)
        for rel in ("output/video.mp4", "output/short.mp4"):
            (self.dir / rel).unlink(missing_ok=True)

    def generate_storyboard(self, mode: str = "auto", script_text: str = "") -> dict:
        """mode: auto (Gemini if configured, else offline), gemini, offline, manual."""
        art, preset = self.article, self.preset
        self.update(status="storyboarding", error="")
        warnings: list[str] = []
        if mode == "manual":
            sb = manual_storyboard(script_text, art, preset)
        elif mode == "offline" or (mode == "auto" and not self.settings.gemini_api_key):
            sb = offline_storyboard(art, preset)
        else:
            try:
                sb = gemini_storyboard(art, preset, api_key=self.settings.gemini_api_key,
                                       model=self.settings.gemini_model, ledger=self.ledger,
                                       daily_limit=self.settings.gemini_daily_limit, job_id=self.id)
            except QuotaUnavailable as exc:
                if mode == "gemini":
                    self.update(status="waiting_quota", error=str(exc))
                    self.log(f"Gemini unavailable, job waiting for quota: {exc}", "warning")
                    raise
                sb = offline_storyboard(art, preset)
                warnings.append(f"Gemini unavailable ({exc}); the free offline builder was used. "
                                "Re-run 'Regenerate with Gemini' later for a better script.")
        sb["warnings"] = warnings + sb.get("warnings", [])
        self._write("storyboard.json", sb)
        self._prune_assets(sb)
        self._invalidate_after_storyboard()
        self.log(f"Storyboard generated ({sb['generator']}, {len(sb['scenes'])} scenes, "
                 f"~{sb['est_total_seconds'] / 60:.1f} min)")
        return sb

    def save_storyboard(self, sb: dict) -> dict:
        sb = validate_storyboard(sb, self.article, self.preset)
        sb.setdefault("generator", "edited")
        if not sb["generator"].endswith("+edited"):
            sb["generator"] += "+edited"
        self._write("storyboard.json", sb)
        self._prune_assets(sb)
        self._invalidate_after_storyboard()
        self.log("Storyboard edited and saved")
        return sb

    def _all_scenes(self, sb: dict | None = None) -> list[dict]:
        sb = sb or self.storyboard or {}
        return list(sb.get("scenes", [])) + list(sb.get("short", {}).get("scenes", []))

    def _prune_assets(self, sb: dict) -> None:
        """Keep an asset only if its scene still exists with the same search terms (or was pinned)."""
        assets = self.state.get("assets", {})
        keep = {}
        by_id = {s["id"]: s for s in self._all_scenes(sb)}
        for sid, a in assets.items():
            sc = by_id.get(sid)
            if sc and (a.get("pinned") or a.get("terms") == sc["search_terms"]):
                if a.get("provider") == "generated":
                    continue  # regenerate cards: on-screen text may have changed
                keep[sid] = a
        self.update(assets=keep)

    def fetch_media(self, only: list[str] | None = None) -> dict:
        sb = self.storyboard
        if not sb:
            raise JobError("Generate the storyboard first")
        preset = self.preset
        self.update(status="fetching_media", error="")
        assets = dict(self.state.get("assets", {}))
        selector = MediaSelector(self.settings, self.ledger, self.id)
        try:
            for group, size in (("scenes", preset["resolution"]),
                                ("short", list(reversed(preset["resolution"])))):
                scenes = sb["scenes"] if group == "scenes" else sb["short"]["scenes"]
                used = {assets[s["id"]]["id"] for s in scenes if s["id"] in assets}
                for i, sc in enumerate(scenes, 1):
                    if only is not None and sc["id"] not in only:
                        continue
                    if sc["id"] in assets and only is None:
                        continue
                    self.progress(f"media:{group}", i - 1, len(scenes))
                    if only is not None and sc["id"] in assets:
                        used.add(assets[sc["id"]]["id"])  # force a different asset
                    a = selector.choose(sc, used, preset["brand"], tuple(size), self.dir / "media")
                    a["terms"] = sc["search_terms"]
                    assets[sc["id"]] = a
                self.progress(f"media:{group}", len(scenes), len(scenes))
        finally:
            selector.close()
        for err in selector.errors[:10]:
            self.log(f"Media provider issue: {err}", "warning")
        n_cards = sum(1 for a in assets.values() if a["provider"] == "generated")
        self.update(assets=assets, status="media_ready")
        self.log(f"Media selected for {len(assets)} scenes ({n_cards} branded cards)")
        return assets

    def replace_asset(self, scene_id: str, *, upload: Path | None = None, original_name: str = "",
                      library_id: str = "", search_terms: list[str] | None = None,
                      license: str = "Owned by ADNIS", tags: list[str] | None = None) -> dict:
        sb = self.storyboard
        scene = next((s for s in self._all_scenes(sb) if s["id"] == scene_id), None)
        if not scene:
            raise JobError(f"Unknown scene {scene_id}")
        lib = Library(self.settings.library_dir)
        assets = dict(self.state.get("assets", {}))
        if upload is not None:
            item = lib.add(upload, tags or scene["search_terms"], license, original_name=original_name)
            a = {"provider": "library", "id": item["id"], "kind": item["kind"], "page_url": "",
                 "author": "ADNIS", "license": item["license"], "query": "",
                 "local_path": str(lib.root / item["file"]), "pinned": True}
        elif library_id:
            item = next((i for i in lib.items() if i["id"] == library_id), None)
            if not item:
                raise JobError(f"Library item {library_id} not found")
            a = {"provider": "library", "id": item["id"], "kind": item["kind"], "page_url": "",
                 "author": "ADNIS", "license": item["license"], "query": "",
                 "local_path": str(lib.root / item["file"]), "pinned": True}
        else:
            if search_terms:
                for s in self._all_scenes(sb):
                    if s["id"] == scene_id:
                        s["search_terms"] = search_terms
                self._write("storyboard.json", sb)
            self.fetch_media(only=[scene_id])
            self.log(f"Scene {scene_id}: new media searched")
            return self.state["assets"][scene_id]
        a["terms"] = scene["search_terms"]
        assets[scene_id] = a
        self.update(assets=assets, approval={"approved": False})
        self.log(f"Scene {scene_id}: media replaced with {a['id']}")
        return a

    def narrate(self) -> dict:
        sb = self.storyboard
        if not sb:
            raise JobError("Generate the storyboard first")
        preset = self.preset
        engine = self.state.get("tts_engine") or self.settings.tts_engine
        self.update(status="narrating", error="")
        audio = {}
        scenes = self._all_scenes(sb)
        for i, sc in enumerate(scenes, 1):
            self.progress("narration", i - 1, len(scenes))
            scene_engine = f"voicelab:{sc['voice']}" if sc.get("voice") else engine
            material = f"{scene_engine}|{preset.get('tts_voice')}|{sc['narration']}"
            fp = engine_fingerprint(scene_engine, self.settings)
            if fp:
                material += f"|{fp}"
            key = hashlib.sha1(material.encode()).hexdigest()[:10]
            wav = self.path("audio", f"{sc['id']}-{key}.wav")
            if wav.is_file():
                from .ffmpeg import probe_duration
                dur = probe_duration(wav)
            else:
                dur = synthesize(sc["narration"], wav, language=preset["language"], preset=preset,
                                 settings=self.settings, engine=scene_engine)
                self.ledger.record(f"tts-{scene_engine.split(':')[0]}", "synthesize", job_id=self.id,
                                   units=len(sc["narration"]))
            audio[sc["id"]] = {"path": str(wav), "seconds": dur, "engine": scene_engine}
        self.progress("narration", len(scenes), len(scenes))
        self.update(audio=audio, status="narrated")
        total = sum(audio[s["id"]]["seconds"] for s in sb["scenes"])
        self.log(f"Narration ready: {total / 60:.1f} min for the long video")
        return audio

    def render(self, kind: str = "long", music: Path | None = None) -> dict:
        sb = self.storyboard
        st = self.state
        assets, audio = st.get("assets", {}), st.get("audio", {})
        preset = self.preset
        if kind == "short":
            preset = dict(preset, resolution=list(reversed(preset["resolution"])))
            scenes = sb["short"]["scenes"]
        else:
            scenes = sb["scenes"]
        if not scenes:
            raise JobError(f"No scenes for the {kind} video")
        missing = [s["id"] for s in scenes if s["id"] not in assets or s["id"] not in audio
                   or not Path(audio[s["id"]]["path"]).is_file()]
        if missing:
            raise JobError(f"Media or narration missing for scenes: {', '.join(missing)}")

        self.update(status=f"rendering_{kind}", error="")
        t0 = time.time()
        cpu0, _ = _child_usage()
        work = self.dir / "render" / kind
        work.mkdir(parents=True, exist_ok=True)
        segs, durations = [], []
        for i, sc in enumerate(scenes, 1):
            self.progress(f"render:{kind}", i - 1, len(scenes))
            seg = work / f"seg-{sc['id']}.mp4"
            durations.append(render_segment(sc, assets[sc["id"]], Path(audio[sc["id"]]["path"]), seg, preset, work))
            segs.append(seg)
        self.progress(f"render:{kind}", len(scenes), len(scenes))

        starts, t = [], 0.0
        for d in durations:
            starts.append(t)
            t += d
        srt_rel = "output/subtitles.srt" if kind == "long" else "output/short.srt"
        srt = self.path(*srt_rel.split("/"))
        srt.write_text(build_srt([{"narration": sc["narration"], "start": st_,
                                   "audio_seconds": audio[sc["id"]]["seconds"]}
                                  for sc, st_ in zip(scenes, starts)]), encoding="utf-8")
        body = work / "body.mp4"
        concat(segs, body, work)
        out = self.path("output", "video.mp4" if kind == "long" else "short.mp4")
        tmp_out = out.with_name(out.stem + ".tmp.mp4")
        music = music or self._music_file()
        finalize(body, tmp_out, preset, srt=srt, music=music)
        tmp_out.replace(out)

        cpu1, rss = _child_usage()
        from .ffmpeg import probe_duration
        stats = {
            "kind": kind, "duration_seconds": probe_duration(out), "scenes": len(scenes),
            "resolution": preset["resolution"], "wall_seconds": round(time.time() - t0, 1),
            "cpu_seconds": round(cpu1 - cpu0, 1) if resource else None,
            "peak_rss_mb": round(rss, 1) if resource else None, "starts": starts,
            "low_resource": preset.get("low_resource", False), "rendered_at": _now(),
        }
        renders = dict(st.get("renders", {}))
        renders[kind] = stats
        self.update(renders=renders, status="rendered", approval={"approved": False})
        self.log(f"{kind.title()} video rendered: {stats['duration_seconds'] / 60:.2f} min in "
                 f"{stats['wall_seconds']} s (CPU {stats['cpu_seconds']} s)")
        return stats

    def _music_file(self) -> Path | None:
        m = self.state.get("music") or self.settings.music_file
        return Path(m) if m and Path(m).is_file() else None

    def package(self) -> dict:
        sb, st, preset = self.storyboard, self.state, self.preset
        starts = st.get("renders", {}).get("long", {}).get("starts") or []
        if not starts:
            raise JobError("Render the long video first")
        assets = st.get("assets", {})
        # Thumbnail background: first real photo/video frame
        bg = None
        for sc in sb["scenes"]:
            a = assets.get(sc["id"], {})
            if a.get("provider") != "generated" and a.get("local_path"):
                p = Path(a["local_path"])
                if media_kind(p) == "image":
                    bg = p
                else:
                    frame = self.path("render", "thumb-frame.jpg")
                    from .ffmpeg import run
                    try:
                        run(["-ss", "1", "-i", str(p), "-frames:v", "1", str(frame)])
                        bg = frame
                    except Exception:  # noqa: BLE001 - background frame is optional
                        bg = None
                break
        thumbnail(self.path("output", "thumbnail.jpg"), sb.get("thumbnail_text") or sb["title"],
                  preset["brand"], bg)
        yt = meta.youtube_metadata(sb, preset, starts, assets)
        self._write("output/youtube.json", yt)
        (self.dir / "output" / "youtube-description.txt").write_text(yt["description"], encoding="utf-8")
        html = meta.wordpress_html(self.article, sb, preset, st.get("youtube_url", ""))
        (self.dir / "output" / "wordpress.html").write_text(html, encoding="utf-8")
        provenance = {sid: {k: a.get(k) for k in ("provider", "id", "page_url", "author", "license")}
                      for sid, a in assets.items()}
        self._write("output/provenance.json", provenance)
        report = self.ledger.job_report(self.id)
        report["renders"] = st.get("renders", {})
        self._write("output/cost-report.json", report)
        self.update(status="awaiting_approval")
        if self.robotic_scenes():
            self.log("Narration uses the robotic espeak-ng voice: test only, approval is blocked", "warning")
        if "[ADD" in yt["description"] or "[AJOUTER" in yt["description"]:
            self.log("YouTube description still contains a placeholder (product link) to fill in", "warning")
        self.log("Publishing package ready (thumbnail, YouTube metadata, WordPress body, provenance, cost report)")
        return yt

    ROBOTIC_ENGINES = ("espeak",)

    def robotic_scenes(self) -> list[str]:
        """Scenes narrated by espeak-ng: robotic voice, for tests only, never for publication."""
        default = self.state.get("tts_engine") or self.settings.tts_engine
        return [sid for sid, a in (self.state.get("audio") or {}).items()
                if (a.get("engine") or default).split(":")[0] in self.ROBOTIC_ENGINES]

    def approve(self, by: str, note: str = "") -> dict:
        if "video" not in self.outputs():
            raise JobError("Nothing to approve: render the video first")
        if self.robotic_scenes():
            raise JobError("La voix espeak-ng (robotique) est réservée aux tests et ne peut pas être publiée. "
                           "Choisissez une voix Voice Lab (ou Piper) puis « Reconstruire ».")
        if not by.strip():
            raise JobError("Approver name is required")
        approval = {"approved": True, "by": by.strip(), "at": _now(), "note": note,
                    "video_sha1": hashlib.sha1((self.dir / "output/video.mp4").read_bytes()).hexdigest()}
        self.update(approval=approval, status="approved")
        self.log(f"Approved by {by}")
        return approval

    def revoke_approval(self) -> None:
        self.update(approval={"approved": False}, status="awaiting_approval")
        self.log("Approval revoked")

    def set_voice(self, engine: str) -> None:
        """Narration voice for the whole job: espeak, piper, none or voicelab:<profile>."""
        engine = (engine or "").strip()
        if engine.startswith("voicelab:"):
            from .voicelab.library import VoiceLibrary
            lib = VoiceLibrary(self.settings.voicelab_dir / "profiles")
            slug = engine.split(":", 1)[1]
            if not lib.exists(slug) or not lib.get(slug)["ready"]:
                raise JobError(f"Voice Lab profile '{slug}' is missing or has no voice embedding")
        elif engine not in ("", "espeak", "piper", "none"):
            raise JobError(f"Unknown narration engine '{engine}'")
        self.update(tts_engine=engine, approval={"approved": False})
        self.log(f"Narration voice set to {engine or 'default (' + self.settings.tts_engine + ')'}")

    def set_youtube_url(self, url: str) -> None:
        url = url.strip()
        if url and not (url.startswith("https://www.youtube.com/") or url.startswith("https://youtu.be/")):
            raise JobError("YouTube URL must start with https://www.youtube.com/ or https://youtu.be/")
        self.update(youtube_url=url)
        if "wordpress" in self.outputs():
            html = meta.wordpress_html(self.article, self.storyboard, self.preset, url)
            (self.dir / "output" / "wordpress.html").write_text(html, encoding="utf-8")
        self.log(f"YouTube URL set: {url or '(cleared)'}")

    def push_wordpress(self, client=None) -> dict:
        from .wordpress import WordPressClient
        st = self.state
        if not st.get("approval", {}).get("approved"):
            raise ApprovalRequired("Approve the video before creating the WordPress draft")
        if "wordpress" not in self.outputs():
            self.package()
        sb, preset = self.storyboard, self.preset
        wp = client or WordPressClient(self.settings.wp_url, self.settings.wp_user, self.settings.wp_app_password,
                                       self.ledger, self.settings.wp_seo_plugin, job_id=self.id)
        try:
            wp_state = dict(st.get("wordpress", {}))
            if not wp_state.get("featured_media"):
                wp_state["featured_media"] = wp.upload_media(self.dir / "output" / "thumbnail.jpg", sb["title"])
            res = wp.save_draft(
                title=sb["title"], content=(self.dir / "output" / "wordpress.html").read_text(encoding="utf-8"),
                excerpt=sb["summary"], slug=meta.slugify(sb["title"]), tags=sb.get("tags", [])[:8],
                categories=preset.get("wp_category_ids", []), featured_media=wp_state["featured_media"],
                post_id=wp_state.get("post_id"), focus_keyword=(sb.get("tags") or [""])[0])
        finally:
            if client is None:
                wp.close()
        wp_state.update(res, saved_at=_now())
        self.update(wordpress=wp_state, status="wordpress_draft")
        self.log(f"WordPress draft saved (post {res['post_id']}); publish it manually after review")
        return wp_state

    def run_all(self, include_short: bool = True, storyboard_mode: str = "auto") -> dict:
        """Fully automatic: everything up to 'awaiting approval'. Never publishes."""
        lock = _lock_for(self.id)
        if not lock.acquire(blocking=False):
            raise JobError("This job is already running")
        try:
            if not self.storyboard:
                self.generate_storyboard(storyboard_mode)
            self.fetch_media()
            self.narrate()
            self.render("long")
            if include_short and self.storyboard["short"]["scenes"]:
                self.render("short")
            self.package()
            return self.state
        except Exception as exc:
            if self.state.get("status") != "waiting_quota":
                self.update(status="error", error=f"{type(exc).__name__}: {exc}")
            self.log(f"Failed: {exc}", "error")
            raise
        finally:
            lock.release()


class JobStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.ensure_dirs()
        self.ledger = Ledger(settings.ledger_path, allow_paid=settings.allow_paid_apis)

    def create(self, article: dict, preset: str, *, rights_basis: str, rights_note: str = "",
               confirmed_by: str = "", low_res: bool = False, tts_engine: str = "") -> Job:
        get_preset(preset)
        if rights_basis not in RIGHTS_BASES:
            raise JobError(f"Rights basis must be one of: {', '.join(RIGHTS_BASES)}")
        if not confirmed_by.strip():
            raise JobError("Someone must confirm the rights to the article (confirmed_by)")
        job_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        d = self.settings.jobs_dir / job_id
        d.mkdir(parents=True)
        (d / "article.json").write_text(json.dumps(article, indent=2, ensure_ascii=False), encoding="utf-8")
        state = {
            "id": job_id, "title": article["title"], "preset": preset, "low_resource": low_res,
            "tts_engine": tts_engine, "created": _now(), "updated": _now(), "status": "ingested", "error": "",
            "rights": {"basis": rights_basis, "label": RIGHTS_BASES[rights_basis], "note": rights_note,
                       "confirmed_by": confirmed_by, "at": _now()},
            "approval": {"approved": False}, "assets": {}, "audio": {}, "renders": {}, "history": [],
        }
        (d / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        job = Job(self, job_id)
        job.log(f"Article ingested: '{article['title']}' ({len(article['text'].split())} words, "
                f"source: {article['source'].get('type')})")
        return job

    def create_from_input(self, *, preset: str, rights_basis: str, confirmed_by: str, text: str = "",
                          url: str = "", file: Path | None = None, title: str = "", rights_note: str = "",
                          low_res: bool = False, tts_engine: str = "") -> Job:
        if file is not None:
            art = ingest_mod.from_file(file)
            if title:
                art["title"] = title
        elif url:
            art = ingest_mod.from_url(url)
            if title:
                art["title"] = title
        elif text.strip():
            art = ingest_mod.from_text(text, title=title)
        else:
            raise JobError("Provide article text, a URL or a file")
        return self.create(art, preset, rights_basis=rights_basis, rights_note=rights_note,
                           confirmed_by=confirmed_by, low_res=low_res, tts_engine=tts_engine)

    def get(self, job_id: str) -> Job:
        if "/" in job_id or ".." in job_id:
            raise JobError("Invalid job id")
        return Job(self, job_id)

    def list(self) -> list[dict]:
        out = []
        for d in sorted(self.settings.jobs_dir.iterdir(), reverse=True):
            f = d / "state.json"
            if f.is_file():
                st = json.loads(f.read_text(encoding="utf-8"))
                out.append({k: st.get(k) for k in ("id", "title", "preset", "status", "updated", "error")})
        return out

    def delete(self, job_id: str) -> None:
        job = self.get(job_id)
        shutil.rmtree(job.dir)
