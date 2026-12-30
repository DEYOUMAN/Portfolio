"""Web interface: create jobs, edit storyboard, swap media, preview, approve, push WP draft."""
from __future__ import annotations

import shutil
import tempfile
import threading
import traceback
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..config import Settings
from ..doctor import run_checks
from ..media import Library
from ..pipeline import RIGHTS_BASES, JobError, JobStore
from ..presets import SECTIONS, list_presets
from ..scriptgen import QuotaUnavailable, StoryboardError
from ..tts import engine_choices
from . import voicelab_routes

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

STATUS_FR = {
    "ingested": "Article importé", "storyboarding": "Écriture du script…", "storyboard_ready": "Script prêt",
    "waiting_quota": "En attente du quota Gemini", "fetching_media": "Recherche des visuels…",
    "media_ready": "Visuels prêts", "narrating": "Voix off…", "narrated": "Voix prête",
    "rendering_long": "Rendu vidéo longue…", "rendering_short": "Rendu du short…", "rendered": "Vidéo rendue",
    "awaiting_approval": "En attente de validation", "approved": "Validée", "wordpress_draft": "Brouillon WordPress créé",
    "error": "Erreur",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    store = JobStore(settings)
    app = FastAPI(title="ADNIS Video Studio")
    running: dict[str, threading.Thread] = {}

    def background(job_id: str, fn, *args, **kwargs) -> None:
        if job_id in running and running[job_id].is_alive():
            raise HTTPException(409, "Une tâche est déjà en cours pour ce projet")

        def target():
            job = store.get(job_id)
            try:
                fn(job, *args, **kwargs)
            except QuotaUnavailable:
                pass  # status already set to waiting_quota
            except Exception as exc:  # noqa: BLE001
                if job.state.get("status") != "error":
                    job.update(status="error", error=f"{type(exc).__name__}: {exc}")
                    job.log(traceback.format_exc(limit=3), "error")

        t = threading.Thread(target=target, daemon=True)
        running[job_id] = t
        t.start()

    def is_running(job_id: str) -> bool:
        return job_id in running and running[job_id].is_alive()

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        ctx.update(request=request, status_fr=STATUS_FR, settings=settings)
        return TEMPLATES.TemplateResponse(request, name, ctx)

    def back(job_id: str, anchor: str = "") -> RedirectResponse:
        return RedirectResponse(f"/jobs/{job_id}{anchor}", status_code=303)

    def get_job(job_id: str):
        try:
            return store.get(job_id)
        except JobError as exc:
            raise HTTPException(404, str(exc)) from exc

    # ------------------------------------------------------------------ pages
    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return render(request, "index.html", jobs=store.list(), presets=list_presets(), rights=RIGHTS_BASES,
                      gemini=bool(settings.gemini_api_key),
                      providers=[n for n, k in (("Pixabay", settings.pixabay_api_key),
                                                ("Pexels", settings.pexels_api_key)) if k])

    @app.post("/jobs")
    async def create_job(preset: str = Form(...), rights_basis: str = Form(...), confirmed_by: str = Form(...),
                         rights_confirm: str = Form(""), rights_note: str = Form(""), title: str = Form(""),
                         text: str = Form(""), url: str = Form(""), low_res: str = Form(""),
                         autorun: str = Form(""), file: UploadFile | None = File(None)):
        if not rights_confirm:
            raise HTTPException(400, "Confirmez que l'article vous appartient ou est sous licence.")
        tmpdir = None
        try:
            path = None
            if file is not None and file.filename:
                tmpdir = tempfile.mkdtemp()
                path = Path(tmpdir) / Path(file.filename).name
                with path.open("wb") as fh:
                    shutil.copyfileobj(file.file, fh)
            job = store.create_from_input(preset=preset, rights_basis=rights_basis, confirmed_by=confirmed_by,
                                          rights_note=rights_note, title=title, text=text, url=url.strip(),
                                          file=path, low_res=bool(low_res))
        except (JobError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
        if autorun:
            background(job.id, lambda j: j.run_all())
        else:
            background(job.id, lambda j: j.generate_storyboard("auto"))
        return back(job.id)

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job_page(request: Request, job_id: str):
        job = get_job(job_id)
        lib = Library(settings.library_dir)
        return render(request, "job.html", job=job, st=job.state, sb=job.storyboard, preset=job.preset,
                      outputs=job.outputs(), sections=SECTIONS, running=is_running(job_id),
                      library=lib.items(), wp_configured=bool(settings.wp_url and settings.wp_app_password),
                      gemini=bool(settings.gemini_api_key), voice_choices=engine_choices(settings),
                      vl_voices=[c for c in engine_choices(settings) if c["id"].startswith("voicelab:")],
                      robotic=job.robotic_scenes())

    @app.post("/jobs/{job_id}/voice")
    def set_voice(job_id: str, engine: str = Form("")):
        job = get_job(job_id)
        if is_running(job_id):
            raise HTTPException(409, "Une tâche est en cours")
        try:
            job.set_voice(engine)
        except JobError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(job_id, "#storyboard")

    @app.get("/jobs/{job_id}/status")
    def job_status(job_id: str):
        st = get_job(job_id).state
        return JSONResponse({"status": st["status"], "progress": st.get("progress"), "error": st.get("error"),
                             "running": is_running(job_id), "updated": st.get("updated")})

    # ------------------------------------------------------------------ storyboard
    @app.post("/jobs/{job_id}/storyboard/generate")
    def regenerate(job_id: str, mode: str = Form("auto"), script_text: str = Form("")):
        get_job(job_id)
        background(job_id, lambda j: j.generate_storyboard(mode, script_text))
        return back(job_id)

    @app.post("/jobs/{job_id}/storyboard/save")
    async def save_storyboard(request: Request, job_id: str):
        job = get_job(job_id)
        form = await request.form()
        sb = job.storyboard
        if not sb:
            raise HTTPException(400, "Pas de script")
        for key in ("title", "youtube_title", "summary", "youtube_description", "thumbnail_text"):
            if key in form:
                sb[key] = str(form[key]).strip()
        if "tags" in form:
            sb["tags"] = [t.strip() for t in str(form["tags"]).split(",") if t.strip()]
        if "sources" in form:
            sb["sources"] = [s.strip() for s in str(form["sources"]).splitlines() if s.strip()]

        def collect(scenes):
            out = []
            for sc in scenes:
                sid = sc["id"]
                if form.get(f"delete_{sid}"):
                    continue
                out.append({
                    "id": sid, "section": form.get(f"section_{sid}", sc["section"]),
                    "narration": str(form.get(f"narration_{sid}", sc["narration"])),
                    "on_screen_text": str(form.get(f"text_{sid}", sc["on_screen_text"])),
                    "search_terms": [t.strip() for t in str(form.get(f"terms_{sid}", ", ".join(sc["search_terms"])))
                                     .split(",") if t.strip()],
                    "visual_type": form.get(f"visual_{sid}", sc["visual_type"]),
                    "chapter": str(form.get(f"chapter_{sid}", sc.get("chapter", ""))),
                    "voice": str(form.get(f"voice_{sid}", sc.get("voice", ""))).removeprefix("voicelab:"),
                })
            return out

        sb["scenes"] = collect(sb["scenes"])
        new_narr = str(form.get("new_narration", "")).strip()
        if new_narr:
            sb["scenes"].insert(max(0, len(sb["scenes"]) - 1), {
                "section": form.get("new_section", "lesson"), "narration": new_narr,
                "on_screen_text": str(form.get("new_text", "")),
                "search_terms": [t.strip() for t in str(form.get("new_terms", "")).split(",") if t.strip()]})
        sb["short"]["scenes"] = collect(sb["short"]["scenes"])
        try:
            job.save_storyboard(sb)
        except StoryboardError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(job_id, "#storyboard")

    # ------------------------------------------------------------------ stages
    STAGES = {
        "all": lambda j: j.run_all(),
        "media": lambda j: j.fetch_media(),
        "narrate": lambda j: j.narrate(),
        "render_long": lambda j: (j.narrate(), j.render("long"), j.package()),
        "render_short": lambda j: (j.narrate(), j.render("short")),
        "package": lambda j: j.package(),
        "rebuild": lambda j: (j.fetch_media(), j.narrate(), j.render("long"),
                              j.render("short") if j.storyboard["short"]["scenes"] else None, j.package()),
    }

    @app.post("/jobs/{job_id}/run")
    def run_stage(job_id: str, stage: str = Form("all"), low_res: str = Form(None)):
        job = get_job(job_id)
        if stage not in STAGES:
            raise HTTPException(400, "Étape inconnue")
        if low_res is not None:
            job.update(low_resource=bool(low_res))
        background(job_id, STAGES[stage])
        return back(job_id)

    @app.post("/jobs/{job_id}/scenes/{scene_id}/replace")
    async def replace_scene(job_id: str, scene_id: str, library_id: str = Form(""), terms: str = Form(""),
                            license: str = Form("Owned by ADNIS"), file: UploadFile | None = File(None)):
        job = get_job(job_id)
        tmpdir = None
        try:
            if file is not None and file.filename:
                tmpdir = tempfile.mkdtemp()
                p = Path(tmpdir) / Path(file.filename).name
                with p.open("wb") as fh:
                    shutil.copyfileobj(file.file, fh)
                job.replace_asset(scene_id, upload=p, original_name=file.filename, license=license)
            elif library_id:
                job.replace_asset(scene_id, library_id=library_id)
            else:
                job.replace_asset(scene_id, search_terms=[t.strip() for t in terms.split(",") if t.strip()] or None)
        except (JobError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
        return back(job_id, f"#media-{scene_id}")

    @app.post("/jobs/{job_id}/approve")
    def approve(job_id: str, by: str = Form(...), note: str = Form(""), checklist: list[str] = Form([])):
        job = get_job(job_id)
        if len(checklist) < 5:
            raise HTTPException(400, "Cochez tous les points de la liste de contrôle avant de valider.")
        try:
            job.approve(by, note)
        except JobError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(job_id, "#publish")

    @app.post("/jobs/{job_id}/revoke")
    def revoke(job_id: str):
        get_job(job_id).revoke_approval()
        return back(job_id, "#publish")

    @app.post("/jobs/{job_id}/youtube-url")
    def youtube_url(job_id: str, url: str = Form("")):
        try:
            get_job(job_id).set_youtube_url(url)
        except JobError as exc:
            raise HTTPException(400, str(exc)) from exc
        return back(job_id, "#publish")

    @app.post("/jobs/{job_id}/wordpress")
    def wordpress(job_id: str):
        job = get_job(job_id)
        try:
            job.push_wordpress()
        except Exception as exc:  # noqa: BLE001
            job.log(f"WordPress: {exc}", "error")
            raise HTTPException(400, str(exc)) from exc
        return back(job_id, "#publish")

    @app.post("/jobs/{job_id}/delete")
    def delete(job_id: str):
        if is_running(job_id):
            raise HTTPException(409, "Tâche en cours")
        store.delete(job_id)
        return RedirectResponse("/", status_code=303)

    # ------------------------------------------------------------------ files
    @app.get("/files/{job_id}/{rel:path}")
    def job_file(job_id: str, rel: str):
        job = get_job(job_id)
        p = (job.dir / rel).resolve()
        if not str(p).startswith(str(job.dir.resolve())) or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p)

    @app.get("/asset/{job_id}/{scene_id}")
    def asset_file(job_id: str, scene_id: str):
        job = get_job(job_id)
        a = job.state.get("assets", {}).get(scene_id)
        if not a:
            raise HTTPException(404)
        p = Path(a["local_path"]).resolve()
        allowed = [settings.data_dir.resolve()]
        if not any(str(p).startswith(str(r)) for r in allowed) or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p)

    # ------------------------------------------------------------------ library / usage / doctor
    @app.get("/library", response_class=HTMLResponse)
    def library_page(request: Request):
        return render(request, "library.html", items=Library(settings.library_dir).items())

    @app.post("/library")
    async def library_upload(tags: str = Form(""), license: str = Form("Owned by ADNIS"),
                             file: UploadFile = File(...)):
        tmpdir = tempfile.mkdtemp()
        try:
            p = Path(tmpdir) / Path(file.filename or "upload").name
            with p.open("wb") as fh:
                shutil.copyfileobj(file.file, fh)
            Library(settings.library_dir).add(p, tags.split(","), license, original_name=file.filename or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return RedirectResponse("/library", status_code=303)

    @app.get("/library/file/{name}")
    def library_file(name: str):
        p = (settings.library_dir / name).resolve()
        if p.parent != settings.library_dir.resolve() or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p)

    @app.get("/system", response_class=HTMLResponse)
    def system(request: Request):
        entries = store.ledger.entries()[-200:]
        return render(request, "system.html", checks=run_checks(settings), entries=list(reversed(entries)))

    voicelab_routes.register(app, settings, render)
    return app
