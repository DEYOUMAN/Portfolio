"""Voice Lab pages: voice library, profile test, dialogue editor, batch, backup/restore."""
from __future__ import annotations

import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from ..voicelab import LANGUAGES
from ..voicelab import batch as vl_batch
from ..voicelab import dialogue as vl_dialogue
from ..voicelab.backup import create_backup, restore_backup
from ..voicelab.client import status as vl_status
from ..voicelab.errors import VoiceLabError
from ..voicelab.library import CONSENT_BASES
from ..voicelab.service import VoiceLab

SAMPLE_DIALOGUE = """# Une réplique par ligne : NOM [fr|en] (speed 1.0, pause 0.5): texte
NARRATRICE [fr]: Abidjan, un lundi matin.
AWA [fr]: Tu as reçu la lettre ?
KOFI [fr] (speed 0.9, pause 0.8): Oui. Je ne l'ai pas encore ouverte.
(pause 1)
NARRATRICE [en]: Two weeks earlier, everything had changed.
"""
SAMPLE_BATCH = "id;voice;language;text;speed;format\nintro-en;narratrice;en;Welcome to Brio Career.;1.0;mp3\n" \
               "intro-fr;narratrice;fr;Bienvenue sur Brio Career.;1.0;mp3\n"


def _save_upload(upload: UploadFile, folder: Path) -> Path:
    name = Path(upload.filename or "upload").name
    p = folder / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) or "upload")
    with p.open("wb") as fh:
        shutil.copyfileobj(upload.file, fh)
    return p


def register(app: FastAPI, settings, render) -> None:
    tasks: dict[str, dict] = {}

    def lab() -> VoiceLab:
        return VoiceLab(settings)

    def start_task(kind: str, fn) -> str:
        tid = uuid.uuid4().hex[:10]
        tasks[tid] = {"id": tid, "kind": kind, "status": "running", "done": 0, "total": 0, "error": "",
                      "result": None, "started": time.time()}

        def progress(done, total):
            tasks[tid].update(done=done, total=total)

        def target():
            try:
                tasks[tid]["result"] = fn(progress)
                tasks[tid]["status"] = "done"
            except VoiceLabError as exc:
                tasks[tid].update(status="error", error=str(exc))
            except Exception as exc:  # noqa: BLE001
                tasks[tid].update(status="error", error=f"{type(exc).__name__}: {exc}")

        threading.Thread(target=target, daemon=True).start()
        return tid

    def err(exc: Exception) -> HTTPException:
        return HTTPException(400, str(exc))

    # ------------------------------------------------------------------ library
    @app.get("/voicelab", response_class=HTMLResponse)
    def voicelab_home(request: Request, check: int = 0):
        lb = lab()
        st = vl_status(settings) if check else {"installed": settings.voicelab_python_path.exists(),
                                                 "python": str(settings.voicelab_python_path),
                                                 "backend": settings.voicelab_backend, "checked": False}
        return render(request, "voicelab.html", vl=st, voices=lb.library.list(), consent_bases=CONSENT_BASES,
                      languages=LANGUAGES, files=[p.name for p in lb.generated_files(20)])

    @app.post("/voicelab/voices")
    def create_voice(name: str = Form(...), consent_basis: str = Form(""), speaker_name: str = Form(""),
                     confirmed_by: str = Form(""), consent_note: str = Form(""), attest: str = Form(""),
                     role: str = Form(""), description: str = Form(""), aliases: str = Form(""),
                     color: str = Form("#12355B"), default_speed: float = Form(1.0),
                     languages: list[str] = Form(["fr", "en"]), references: list[UploadFile] = File(...),
                     consent_document: UploadFile | None = File(None)):
        if not attest:
            raise HTTPException(400, "Cochez l'attestation : vous avez le droit de cloner cette voix.")
        tmp = Path(tempfile.mkdtemp())
        try:
            refs = [(_save_upload(u, tmp), u.filename or "") for u in references if u.filename]
            doc = None
            if consent_document is not None and consent_document.filename:
                doc = (_save_upload(consent_document, tmp), consent_document.filename)
            prof = lab().create_profile(name=name, references=refs, consent_basis=consent_basis,
                                        speaker_name=speaker_name, confirmed_by=confirmed_by,
                                        consent_note=consent_note, consent_document=doc, role=role,
                                        description=description, color=color, default_speed=default_speed,
                                        languages=languages, aliases=aliases.split(","))
        except VoiceLabError as exc:
            raise err(exc) from exc
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return RedirectResponse(f"/voicelab/voices/{prof['slug']}", status_code=303)

    @app.get("/voicelab/voices/{slug}", response_class=HTMLResponse)
    def voice_page(request: Request, slug: str, file: str = ""):
        try:
            prof = lab().library.get(slug)
        except VoiceLabError as exc:
            raise HTTPException(404, str(exc)) from exc
        return render(request, "voice.html", p=prof, languages=LANGUAGES, file=Path(file).name if file else "")

    @app.post("/voicelab/voices/{slug}/update")
    def update_voice(slug: str, name: str = Form(...), role: str = Form(""), description: str = Form(""),
                     notes: str = Form(""), aliases: str = Form(""), color: str = Form("#12355B"),
                     default_speed: float = Form(1.0), languages: list[str] = Form(["fr", "en"])):
        try:
            lab().library.update(slug, name=name.strip() or slug, role=role, description=description, notes=notes,
                                 aliases=[a.strip() for a in aliases.split(",") if a.strip()], color=color,
                                 default_speed=default_speed,
                                 languages=[lang for lang in languages if lang in LANGUAGES] or list(LANGUAGES))
        except VoiceLabError as exc:
            raise err(exc) from exc
        return RedirectResponse(f"/voicelab/voices/{slug}", status_code=303)

    @app.post("/voicelab/voices/{slug}/extract")
    def extract_voice(slug: str):
        lb = lab()
        try:
            lb.library.extract_embedding(slug, lb.client)
        except VoiceLabError as exc:
            raise err(exc) from exc
        return RedirectResponse(f"/voicelab/voices/{slug}", status_code=303)

    @app.post("/voicelab/voices/{slug}/generate")
    def generate(slug: str, text: str = Form(...), language: str = Form("fr"), speed: float = Form(1.0),
                 fmt: str = Form("wav")):
        try:
            p = lab().generate(slug, text, language, speed=speed, fmt=fmt)
        except VoiceLabError as exc:
            raise err(exc) from exc
        return RedirectResponse(f"/voicelab/voices/{slug}?file={p.name}#test", status_code=303)

    @app.post("/voicelab/voices/{slug}/delete")
    def delete_voice(slug: str, confirm: str = Form("")):
        if confirm != slug:
            raise HTTPException(400, "Tapez l'identifiant de la voix pour confirmer la suppression")
        lab().library.delete(slug)
        return RedirectResponse("/voicelab", status_code=303)

    @app.get("/voicelab/voices/{slug}/file/{rel:path}")
    def voice_file(slug: str, rel: str):
        d = lab().library.dir(slug).resolve()
        p = (d / rel).resolve()
        if d not in p.parents or not p.is_file() or p.name == "profile.json" or p.suffix == ".pth":
            raise HTTPException(404)
        return FileResponse(p)

    # ------------------------------------------------------------------ outputs
    @app.get("/voicelab/out/{area}/{rel:path}")
    def out_file(area: str, rel: str):
        if area not in ("generated", "dialogues", "batches"):
            raise HTTPException(404)
        base = (settings.voicelab_dir / area).resolve()
        p = (base / rel).resolve()
        if base not in p.parents or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p, filename=p.name)

    @app.get("/voicelab/tasks/{tid}")
    def task_status(tid: str):
        t = tasks.get(tid)
        if not t:
            raise HTTPException(404)
        return JSONResponse(t)

    # ------------------------------------------------------------------ dialogue
    def dialogue_list() -> list[dict]:
        base = settings.voicelab_dir / "dialogues"
        base.mkdir(parents=True, exist_ok=True)
        return [{"name": d.name, "files": sorted(f.name for f in d.iterdir() if f.is_file())}
                for d in sorted(base.iterdir(), reverse=True) if d.is_dir()][:20]

    @app.get("/voicelab/dialogue", response_class=HTMLResponse)
    def dialogue_page(request: Request, task: str = ""):
        return render(request, "dialogue.html", voices=[p for p in lab().library.list() if p["ready"]],
                      sample=SAMPLE_DIALOGUE, dialogues=dialogue_list(), task=task, languages=LANGUAGES)

    @app.post("/voicelab/dialogue/check")
    async def dialogue_check(request: Request):
        form = await request.form()
        try:
            items = vl_dialogue.parse(str(form.get("script", "")), str(form.get("language", "fr")))
            chars = vl_dialogue.characters(items)
            lb = lab().library
            guess = {c: (lb.find(c) or {}).get("slug", "") for c in chars}
            return JSONResponse({"ok": True, "characters": chars, "guess": guess,
                                 "lines": sum(1 for i in items if i["kind"] == "line")})
        except VoiceLabError as exc:
            return JSONResponse({"ok": False, "error": str(exc)})

    @app.post("/voicelab/dialogue/render")
    async def dialogue_render(request: Request):
        form = await request.form()
        script, language = str(form.get("script", "")), str(form.get("language", "fr"))
        name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(form.get("name") or "dialogue")).strip("-")[:40] or "dialogue"
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
        try:
            speed_factor = float(form.get("speed_factor", 1.0))
        except ValueError:
            speed_factor = 1.0
        formats = tuple(f for f in ("wav", "mp3") if form.get(f"fmt_{f}")) or ("wav",)
        cast = {k[5:]: str(v) for k, v in form.items() if k.startswith("cast:") and v}
        lb = lab()
        try:
            items = vl_dialogue.parse(script, language)
            cast = vl_dialogue.resolve_cast(items, lb.library, cast)
        except VoiceLabError as exc:
            raise err(exc) from exc
        out = settings.voicelab_dir / "dialogues" / name
        (settings.voicelab_dir / "dialogues").mkdir(parents=True, exist_ok=True)
        tid = start_task("dialogue", lambda progress: {
            **vl_dialogue.render(lb, items, cast, out, name="dialogue", formats=formats,
                                 speed_factor=speed_factor, progress=progress), "folder": name})
        (out.parent / f"{name}.script.txt").write_text(script, encoding="utf-8")
        return RedirectResponse(f"/voicelab/dialogue?task={tid}", status_code=303)

    # ------------------------------------------------------------------ batch
    @app.get("/voicelab/batch", response_class=HTMLResponse)
    def batch_page(request: Request, task: str = ""):
        base = settings.voicelab_dir / "batches"
        base.mkdir(parents=True, exist_ok=True)
        zips = sorted((p.name for p in base.glob("*.zip")), reverse=True)[:20]
        return render(request, "batch.html", sample=SAMPLE_BATCH, zips=zips, task=task,
                      voices=[p for p in lab().library.list() if p["ready"]])

    @app.post("/voicelab/batch")
    async def batch_run(data: str = Form(""), default_format: str = Form("wav"), file: UploadFile | None = File(None)):
        if file is not None and file.filename:
            data = (await file.read()).decode("utf-8-sig", errors="replace")
        lb = lab()
        try:
            rows = vl_batch.load_rows(data)
            _, problems = vl_batch.validate(rows, lb.library, default_format)
            if problems:
                raise VoiceLabError("Lot invalide :\n" + "\n".join(problems[:30]))
        except VoiceLabError as exc:
            raise err(exc) from exc
        out = settings.voicelab_dir / "batches" / time.strftime("lot-%Y%m%d-%H%M%S")
        tid = start_task("batch", lambda progress: vl_batch.run_batch(lb, rows, out, default_format=default_format,
                                                                      progress=progress))
        return RedirectResponse(f"/voicelab/batch?task={tid}", status_code=303)

    # ------------------------------------------------------------------ backup / restore
    @app.get("/voicelab/backup")
    def backup():
        dest = settings.voicelab_dir / "backups" / time.strftime("voicelab-backup-%Y%m%d-%H%M%S.zip")
        try:
            create_backup(lab().library, dest)
        except VoiceLabError as exc:
            raise err(exc) from exc
        return FileResponse(dest, filename=dest.name, media_type="application/zip")

    @app.post("/voicelab/restore")
    def restore(file: UploadFile = File(...), on_conflict: str = Form("skip")):
        tmp = Path(tempfile.mkdtemp())
        try:
            rep = restore_backup(lab().library, _save_upload(file, tmp), on_conflict)
        except VoiceLabError as exc:
            raise err(exc) from exc
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        msg = f"restaurées:{len(rep['restored'])}, ignorées:{len(rep['skipped'])}"
        return RedirectResponse(f"/voicelab?msg={msg}", status_code=303)
