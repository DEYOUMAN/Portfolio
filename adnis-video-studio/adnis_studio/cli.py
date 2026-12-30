"""Command line: adnis-studio {serve,doctor,new,run,status,approve,wordpress,batch,retry,library-add,voicelab}."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .config import Settings
from .pipeline import RIGHTS_BASES, JobStore
from .presets import PRESETS


def _store(args) -> JobStore:
    s = Settings.load(env_file=args.env)
    return JobStore(s)


def cmd_serve(args) -> int:
    import uvicorn

    from .web.app import create_app
    app = create_app(Settings.load(env_file=args.env))
    print(f"ADNIS Video Studio: http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_doctor(args) -> int:
    from .doctor import run_checks
    s = Settings.load(env_file=args.env)
    bad = 0
    for c in run_checks(s):
        mark = "OK " if c["ok"] else ("ERR" if c["required"] else " - ")
        bad += (not c["ok"]) and c["required"]
        print(f"[{mark}] {c['name']:<20} {c['detail']}")
    print(f"Data directory: {s.data_dir}")
    return 1 if bad else 0


def cmd_new(args) -> int:
    store = _store(args)
    job = store.create_from_input(preset=args.preset, rights_basis=args.rights, confirmed_by=args.confirmed_by,
                                  rights_note=args.rights_note, title=args.title, url=args.url or "",
                                  file=Path(args.file) if args.file else None,
                                  text=sys.stdin.read() if args.stdin else "", low_res=args.low_res)
    print(job.id)
    if args.run:
        return _run(job, args)
    return 0


def _run(job, args) -> int:
    st = job.run_all(include_short=not args.no_short, storyboard_mode=args.mode)
    r = st["renders"]["long"]
    print(f"Status: {st['status']} | video {r['duration_seconds'] / 60:.2f} min, rendered in {r['wall_seconds']} s")
    for k, rel in job.outputs().items():
        print(f"  {k:<12} {job.dir / rel}")
    sb = job.storyboard
    for w in sb.get("warnings", []) + sb.get("fact_check", []):
        print(f"  ! {w}")
    print("Next: watch the video, then `adnis-studio approve JOB --by NAME` and `adnis-studio wordpress JOB`.")
    return 0


def cmd_run(args) -> int:
    return _run(_store(args).get(args.job), args)


def cmd_status(args) -> int:
    store = _store(args)
    if args.job:
        st = store.get(args.job).state
        print(json.dumps({k: st.get(k) for k in ("id", "title", "status", "error", "approval", "renders",
                                                  "wordpress", "progress")}, indent=2, ensure_ascii=False))
    else:
        for j in store.list():
            print(f"{j['id']}  {j['status']:<18} {j['preset']:<16} {j['title']}")
    return 0


def cmd_approve(args) -> int:
    print(json.dumps(_store(args).get(args.job).approve(args.by, args.note), indent=2))
    return 0


def cmd_wordpress(args) -> int:
    job = _store(args).get(args.job)
    if args.youtube_url:
        job.set_youtube_url(args.youtube_url)
    print(json.dumps(job.push_wordpress(), indent=2))
    return 0


def cmd_batch(args) -> int:
    from .batch import run_batch
    res = run_batch(_store(args), [Path(f) for f in args.files], preset=args.preset, rights_basis=args.rights,
                    confirmed_by=args.confirmed_by, storyboard_mode=args.mode, pause_seconds=args.pause,
                    low_res=args.low_res, include_short=not args.no_short)
    print(json.dumps(res, indent=2))
    return 0 if all(r["status"] != "error" for r in res) else 1


def cmd_retry(args) -> int:
    from .batch import retry_waiting
    print(json.dumps(retry_waiting(_store(args)), indent=2))
    return 0


def cmd_library_add(args) -> int:
    from .media import Library
    s = Settings.load(env_file=args.env)
    item = Library(s.library_dir).add(Path(args.file), args.tags.split(","), args.license)
    print(json.dumps(item, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="adnis-studio", description="ADNIS Video Studio")
    p.add_argument("--env", default=".env", help="path to .env file")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="start the web interface")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_serve)

    sub.add_parser("doctor", help="check tools, keys and guardrails").set_defaults(fn=cmd_doctor)

    def job_source(sp):
        sp.add_argument("--preset", default="brio-career-en", choices=list(PRESETS))
        sp.add_argument("--rights", default="owned", choices=list(RIGHTS_BASES))
        sp.add_argument("--confirmed-by", required=True, help="person confirming the article rights")
        sp.add_argument("--low-res", action="store_true", help="720p, faster render for modest PCs")
        sp.add_argument("--mode", default="auto", choices=["auto", "gemini", "offline"])
        sp.add_argument("--no-short", action="store_true", help="skip the vertical short")

    n = sub.add_parser("new", help="create a job from a file, URL or stdin")
    g = n.add_mutually_exclusive_group(required=True)
    g.add_argument("--file")
    g.add_argument("--url")
    g.add_argument("--stdin", action="store_true")
    n.add_argument("--title", default="")
    n.add_argument("--rights-note", default="")
    n.add_argument("--run", action="store_true", help="run the whole pipeline now")
    job_source(n)
    n.set_defaults(fn=cmd_new)

    r = sub.add_parser("run", help="(re)run a job up to approval")
    r.add_argument("job")
    r.add_argument("--mode", default="auto", choices=["auto", "gemini", "offline"])
    r.add_argument("--no-short", action="store_true")
    r.set_defaults(fn=cmd_run)

    st = sub.add_parser("status", help="list jobs or show one")
    st.add_argument("job", nargs="?")
    st.set_defaults(fn=cmd_status)

    a = sub.add_parser("approve", help="record human approval of the rendered video")
    a.add_argument("job")
    a.add_argument("--by", required=True)
    a.add_argument("--note", default="")
    a.set_defaults(fn=cmd_approve)

    w = sub.add_parser("wordpress", help="create/update the WordPress DRAFT (requires approval)")
    w.add_argument("job")
    w.add_argument("--youtube-url", default="")
    w.set_defaults(fn=cmd_wordpress)

    b = sub.add_parser("batch", help="process up to 3 article files one after another")
    b.add_argument("files", nargs="+")
    b.add_argument("--pause", type=float, default=20.0, help="seconds between articles")
    job_source(b)
    b.set_defaults(fn=cmd_batch)

    sub.add_parser("retry", help="retry jobs waiting for Gemini quota").set_defaults(fn=cmd_retry)

    la = sub.add_parser("library-add", help="add your own image/video to the reusable library")
    la.add_argument("file")
    la.add_argument("--tags", required=True, help="comma-separated keywords")
    la.add_argument("--license", default="Owned by ADNIS")
    la.set_defaults(fn=cmd_library_add)

    add_voicelab_parser(sub)
    return p


# ---------------------------------------------------------------------- Voice Lab

def _lab(args):
    from .voicelab.service import VoiceLab
    return VoiceLab(Settings.load(env_file=args.env))


def cmd_vl_install(args) -> int:
    from .voicelab.installer import Installer
    s = Settings.load(env_file=args.env)
    res = Installer(s, gpu=args.gpu, python=args.python, torch_index=args.torch_index,
                    skip_models=args.skip_models, force=args.force).run()
    print(json.dumps(res))
    return 0


def cmd_vl_status(args) -> int:
    from .voicelab.client import status
    st = status(Settings.load(env_file=args.env))
    for k, v in st.items():
        print(f"{k:>16}: {v}")
    return 0 if st["ready"] else 1


def cmd_vl_list(args) -> int:
    for p in _lab(args).library.list():
        print(f"{p['slug']:<24} {'prête ' if p['ready'] else 'à extraire'} {p['name']} · {p['role']} · "
              f"{','.join(p['languages'])} · {p['reference_seconds']:.0f}s · {p['consent']['label']}")
    return 0


def cmd_vl_create(args) -> int:
    if not args.i_have_consent:
        print("Refusé : ajoutez --i-have-consent pour confirmer que vous avez le droit de cloner cette voix.")
        return 2
    lab = _lab(args)
    prof = lab.create_profile(name=args.name, references=[(Path(r), Path(r).name) for r in args.reference],
                              consent_basis=args.consent, speaker_name=args.speaker, confirmed_by=args.confirmed_by,
                              consent_note=args.note, role=args.role,
                              consent_document=(Path(args.consent_doc), Path(args.consent_doc).name)
                              if args.consent_doc else None,
                              aliases=[a for a in args.alias], default_speed=args.speed)
    print(f"Voix créée : {prof['slug']} ({'prête' if prof['ready'] else prof.get('extract_error', 'à extraire')})")
    for w in prof.get("warnings", []):
        print("  ! " + w)
    return 0 if prof["ready"] else 1


def cmd_vl_say(args) -> int:
    p = _lab(args).generate(args.voice, args.text, args.language, speed=args.speed, fmt=args.format)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), args.out)
        p = Path(args.out)
    print(p)
    return 0


def cmd_vl_dialogue(args) -> int:
    from .voicelab import dialogue
    lab = _lab(args)
    items = dialogue.parse(Path(args.script).read_text(encoding="utf-8"), args.language)
    cast = dict(c.split("=", 1) for c in args.cast)
    cast = dialogue.resolve_cast(items, lab.library, cast)
    res = dialogue.render(lab, items, cast, Path(args.out), name=Path(args.script).stem,
                          formats=tuple(args.format or ("wav", "mp3")), speed_factor=args.speed,
                          progress=lambda d, t: print(f"  {d}/{t}", end="\r", flush=True))
    print(json.dumps(res["outputs"], indent=2))
    return 0


def cmd_vl_batch(args) -> int:
    from .voicelab import batch
    lab = _lab(args)
    rows = batch.load_rows(Path(args.file).read_text(encoding="utf-8-sig"))
    res = batch.run_batch(lab, rows, Path(args.out), default_format=args.format,
                          progress=lambda d, t: print(f"  {d}/{t}", end="\r", flush=True))
    print(f"{res['ok']} ok, {res['failed']} échec(s) → {res['zip']}")
    for r in res["results"]:
        if not r["ok"]:
            print(f"  {r['id']}: {r['error']}")
    return 0 if not res["failed"] else 1


def cmd_vl_backup(args) -> int:
    from .voicelab.backup import create_backup
    print(create_backup(_lab(args).library, Path(args.out))["path"])
    return 0


def cmd_vl_restore(args) -> int:
    from .voicelab.backup import restore_backup
    print(json.dumps(restore_backup(_lab(args).library, Path(args.file), args.on_conflict)))
    return 0


def add_voicelab_parser(sub) -> None:
    vl = sub.add_parser("voicelab", help="voice cloning (OpenVoice V2 + MeloTTS, local, free)")
    vs = vl.add_subparsers(dest="vl_cmd", required=True)
    i = vs.add_parser("install", help="create the isolated Voice Lab environment and download models")
    i.add_argument("--gpu", action="store_true", help="install CUDA PyTorch (NVIDIA)")
    i.add_argument("--python", default="", help="path to a Python 3.10/3.11 interpreter")
    i.add_argument("--torch-index", default="", help="custom PyTorch wheel index, or 'pypi'")
    i.add_argument("--skip-models", action="store_true")
    i.add_argument("--force", action="store_true", help="redo every step")
    i.set_defaults(fn=cmd_vl_install)
    vs.add_parser("status", help="check the engine (loads models)").set_defaults(fn=cmd_vl_status)
    vs.add_parser("list", help="list voice profiles").set_defaults(fn=cmd_vl_list)
    c = vs.add_parser("create", help="create a voice profile from authorized reference audio")
    c.add_argument("name")
    c.add_argument("--reference", "-r", action="append", required=True)
    c.add_argument("--consent", required=True, choices=["self", "written-consent", "licensed"])
    c.add_argument("--speaker", required=True, help="person recorded")
    c.add_argument("--confirmed-by", required=True)
    c.add_argument("--consent-doc", default="")
    c.add_argument("--note", default="")
    c.add_argument("--role", default="")
    c.add_argument("--alias", action="append", default=[])
    c.add_argument("--speed", type=float, default=1.0)
    c.add_argument("--i-have-consent", action="store_true")
    c.set_defaults(fn=cmd_vl_create)
    s = vs.add_parser("say", help="generate speech with a voice profile")
    s.add_argument("voice")
    s.add_argument("text")
    s.add_argument("--language", "-l", default="fr", choices=["fr", "en"])
    s.add_argument("--speed", type=float, default=None)
    s.add_argument("--format", default="wav", choices=["wav", "mp3"])
    s.add_argument("--out", "-o", default="")
    s.set_defaults(fn=cmd_vl_say)
    d = vs.add_parser("dialogue", help="render a dialogue script (NAME [fr|en] (speed x): text)")
    d.add_argument("script")
    d.add_argument("--out", "-o", default="dialogue-out")
    d.add_argument("--language", "-l", default="fr", choices=["fr", "en"])
    d.add_argument("--cast", action="append", default=[], help="CHARACTER=voice-slug")
    d.add_argument("--format", action="append", default=[], choices=["wav", "mp3"])
    d.add_argument("--speed", type=float, default=1.0, help="global speed factor")
    d.set_defaults(fn=cmd_vl_dialogue)
    b = vs.add_parser("batch", help="generate many clips from CSV/JSON (id,voice,language,text,speed,format)")
    b.add_argument("file")
    b.add_argument("--out", "-o", default="voicelab-batch")
    b.add_argument("--format", default="wav", choices=["wav", "mp3"])
    b.set_defaults(fn=cmd_vl_batch)
    bk = vs.add_parser("backup", help="save every voice profile to a zip")
    bk.add_argument("out")
    bk.set_defaults(fn=cmd_vl_backup)
    rs = vs.add_parser("restore", help="restore voice profiles from a backup zip")
    rs.add_argument("file")
    rs.add_argument("--on-conflict", default="skip", choices=["skip", "overwrite", "rename"])
    rs.set_defaults(fn=cmd_vl_restore)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        print("Interrupted. Re-run the same command to resume: finished scenes are kept.")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
