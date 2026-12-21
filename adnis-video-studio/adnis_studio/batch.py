"""Safe batch queue (Sprint 5): a few articles, one at a time, with rate limits and retry.

Jobs that hit the Gemini quota are left in 'waiting_quota' and retried on the next
run; nothing ever falls back to a paid service.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from .pipeline import JobStore
from .scriptgen import QuotaUnavailable

MAX_BATCH = 3


def run_batch(store: JobStore, files: list[Path], *, preset: str, rights_basis: str, confirmed_by: str,
              storyboard_mode: str = "auto", pause_seconds: float = 20.0, low_res: bool = False,
              include_short: bool = True, max_items: int = MAX_BATCH,
              echo: Callable[[str], None] = print) -> list[dict]:
    if len(files) > max_items:
        raise ValueError(f"Batch limited to {max_items} articles until the single-item pipeline is proven")
    results = []
    for i, f in enumerate(files):
        if i:
            echo(f"Pause {pause_seconds:.0f} s (rate limit)…")
            time.sleep(pause_seconds)
        job = store.create_from_input(preset=preset, rights_basis=rights_basis, confirmed_by=confirmed_by,
                                      file=Path(f), low_res=low_res)
        echo(f"[{i + 1}/{len(files)}] {job.id}: {job.state['title']}")
        try:
            st = job.run_all(include_short=include_short, storyboard_mode=storyboard_mode)
            results.append({"job": job.id, "status": st["status"],
                            "minutes": round(st["renders"]["long"]["duration_seconds"] / 60, 2)})
        except QuotaUnavailable as exc:
            results.append({"job": job.id, "status": "waiting_quota", "error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - keep going with the next article
            results.append({"job": job.id, "status": "error", "error": f"{type(exc).__name__}: {exc}"})
        echo(f"    -> {results[-1]['status']}")
    return results


def retry_waiting(store: JobStore, echo: Callable[[str], None] = print) -> list[dict]:
    out = []
    for j in store.list():
        if j["status"] != "waiting_quota":
            continue
        job = store.get(j["id"])
        try:
            job.run_all(storyboard_mode="gemini") if not job.storyboard else job.run_all()
            out.append({"job": job.id, "status": job.state["status"]})
        except QuotaUnavailable as exc:
            out.append({"job": job.id, "status": "waiting_quota", "error": str(exc)})
            break  # quota still exhausted: stop for today
        echo(f"{job.id}: {out[-1]['status']}")
    return out
