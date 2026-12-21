"""Command line: adnis-studio {serve,doctor,new,run,status,approve,wordpress,batch,retry,library-add}."""
from __future__ import annotations

import argparse
import json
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
    return p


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
