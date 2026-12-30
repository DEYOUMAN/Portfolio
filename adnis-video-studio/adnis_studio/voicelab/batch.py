"""Batch generation from CSV or JSON.

CSV columns (header required): id, voice, language, text[, speed][, format]
JSON: a list of objects with the same keys.
All rows are validated before anything is generated; one failing row does not stop the others.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Callable

from . import LANGUAGES
from .errors import VoiceLabError
from .service import FORMATS

MAX_ROWS = 500


def load_rows(data: str, kind: str = "auto") -> list[dict]:
    data = data.lstrip("\ufeff")
    if kind == "json" or (kind == "auto" and data.lstrip().startswith("[")):
        try:
            rows = json.loads(data)
        except json.JSONDecodeError as exc:
            raise VoiceLabError(f"JSON invalide : {exc}") from exc
        if not isinstance(rows, list):
            raise VoiceLabError("Le JSON doit être une liste d'objets")
    else:
        sample = data[:2000]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        rows = list(csv.DictReader(io.StringIO(data), delimiter=delim))
    return [{str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in r.items() if k}
            for r in rows if isinstance(r, dict)]


def validate(rows: list[dict], library, default_format: str = "wav") -> tuple[list[dict], list[str]]:
    if not rows:
        raise VoiceLabError("Aucune ligne à générer")
    if len(rows) > MAX_ROWS:
        raise VoiceLabError(f"{len(rows)} lignes : maximum {MAX_ROWS} par lot")
    clean, errors, ids = [], [], set()
    for n, r in enumerate(rows, 1):
        rid = re.sub(r"[^A-Za-z0-9_.-]+", "_", r.get("id") or f"{n:03d}")[:80]
        if rid in ids:
            errors.append(f"ligne {n} : id « {rid} » en double")
        ids.add(rid)
        prof = library.find(r.get("voice", "")) if r.get("voice") else None
        if not prof:
            errors.append(f"ligne {n} : voix « {r.get('voice', '')} » introuvable")
        elif not prof["ready"]:
            errors.append(f"ligne {n} : la voix « {prof['slug']} » n'a pas d'empreinte vocale")
        lang = (r.get("language") or r.get("langue") or "").lower()
        if lang not in LANGUAGES:
            errors.append(f"ligne {n} : langue « {lang} » (fr ou en)")
        text = r.get("text") or r.get("texte") or ""
        if not text:
            errors.append(f"ligne {n} : texte vide")
        try:
            speed = float((r.get("speed") or r.get("vitesse") or "0").replace(",", ".")) or None
        except ValueError:
            speed = None
            errors.append(f"ligne {n} : vitesse invalide")
        if speed is not None and not 0.5 <= speed <= 2.0:
            errors.append(f"ligne {n} : vitesse {speed} hors limites (0,5 à 2,0)")
        fmt = (r.get("format") or default_format).lower()
        if fmt not in FORMATS:
            errors.append(f"ligne {n} : format « {fmt} » (wav ou mp3)")
        clean.append({"id": rid, "voice": prof["slug"] if prof else "", "language": lang, "text": text,
                      "speed": speed, "format": fmt})
    return clean, errors


def run_batch(lab, rows: list[dict], out_dir: Path, *, default_format: str = "wav",
              progress: Callable[[int, int], None] | None = None) -> dict:
    clean, errors = validate(rows, lab.library, default_format)
    if errors:
        raise VoiceLabError("Lot invalide :\n" + "\n".join(errors[:30]))
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i, r in enumerate(clean):
        if progress:
            progress(i, len(clean))
        try:
            p = lab.generate(r["voice"], r["text"], r["language"], speed=r["speed"], fmt=r["format"],
                             name=f"batch-{out_dir.name}-{r['id']}")
            final = out_dir / f"{r['id']}.{r['format']}"
            p.replace(final)
            results.append({**r, "ok": True, "file": final.name})
        except VoiceLabError as exc:
            results.append({**r, "ok": False, "error": str(exc)})
    if progress:
        progress(len(clean), len(clean))
    (out_dir / "report.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    zpath = out_dir.with_suffix(".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for r in results:
            if r["ok"]:
                z.write(out_dir / r["file"], r["file"])
        z.write(out_dir / "report.json", "report.json")
    return {"ok": sum(r["ok"] for r in results), "failed": sum(not r["ok"] for r in results),
            "results": results, "zip": str(zpath), "dir": str(out_dir)}
