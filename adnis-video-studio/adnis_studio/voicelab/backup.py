"""Backup and restore of the voice library (ZIP with a checksummed manifest)."""
from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .errors import VoiceLabError
from .library import SLUG_RE, VoiceLibrary, sha256

FORMAT = "adnis-voicelab-backup"
VERSION = 1
MAX_UNCOMPRESSED = 2 * 1024 ** 3  # 2 GB safety limit


def create_backup(lib: VoiceLibrary, dest: Path, slugs: list[str] | None = None) -> dict:
    profiles = [p for p in lib.list() if slugs is None or p["slug"] in slugs]
    if not profiles:
        raise VoiceLabError("Aucune voix à sauvegarder")
    manifest = {"format": FORMAT, "version": VERSION,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "profiles": []}
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for prof in profiles:
            d = lib.dir(prof["slug"])
            files = {}
            for f in sorted(d.rglob("*")):
                if f.is_file() and not f.name.endswith(".tmp"):
                    rel = f.relative_to(d).as_posix()
                    files[rel] = sha256(f)
                    zf.write(f, f"profiles/{prof['slug']}/{rel}")
            manifest["profiles"].append({"slug": prof["slug"], "name": prof["name"], "files": files})
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    tmp.replace(dest)
    return {"path": str(dest), "profiles": len(profiles)}


def _safe_member(name: str) -> PurePosixPath:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
        raise VoiceLabError(f"Sauvegarde refusée : chemin dangereux {name!r}")
    return p


def inspect_backup(src: Path) -> dict:
    try:
        with zipfile.ZipFile(src) as zf:
            manifest = json.loads(zf.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
        raise VoiceLabError("Ce fichier n'est pas une sauvegarde Voice Lab valide") from exc
    if manifest.get("format") != FORMAT:
        raise VoiceLabError("Ce fichier n'est pas une sauvegarde Voice Lab")
    if manifest.get("version", 0) > VERSION:
        raise VoiceLabError("Sauvegarde créée par une version plus récente du studio")
    return manifest


def restore_backup(lib: VoiceLibrary, src: Path, on_conflict: str = "skip") -> dict:
    """on_conflict: skip | overwrite | rename"""
    if on_conflict not in ("skip", "overwrite", "rename"):
        raise VoiceLabError("Politique de conflit inconnue")
    manifest = inspect_backup(src)
    report = {"restored": [], "skipped": [], "renamed": {}}
    with zipfile.ZipFile(src) as zf:
        if sum(i.file_size for i in zf.infolist()) > MAX_UNCOMPRESSED:
            raise VoiceLabError("Sauvegarde trop volumineuse")
        for i in zf.infolist():
            _safe_member(i.filename)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for entry in manifest.get("profiles", []):
                slug = entry.get("slug", "")
                if not SLUG_RE.match(slug):
                    raise VoiceLabError(f"Identifiant invalide dans la sauvegarde : {slug!r}")
                stage = tmp / slug
                for rel, digest in entry.get("files", {}).items():
                    relp = _safe_member(rel)
                    out = stage / Path(*relp.parts)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with zf.open(f"profiles/{slug}/{rel}") as fh, open(out, "wb") as o:
                            shutil.copyfileobj(fh, o)
                    except KeyError as exc:
                        raise VoiceLabError(f"Fichier manquant dans la sauvegarde : {slug}/{rel}") from exc
                    if sha256(out) != digest:
                        raise VoiceLabError(f"Fichier corrompu dans la sauvegarde : {slug}/{rel}")
                if not (stage / "profile.json").is_file():
                    raise VoiceLabError(f"profile.json manquant pour {slug}")
                target = slug
                if lib.exists(slug):
                    if on_conflict == "skip":
                        report["skipped"].append(slug)
                        continue
                    if on_conflict == "rename":
                        n = 2
                        while lib.exists(f"{slug}-{n}"):
                            n += 1
                        target = f"{slug}-{n}"
                        report["renamed"][slug] = target
                    else:
                        shutil.rmtree(lib.dir(slug))
                prof = json.loads((stage / "profile.json").read_text(encoding="utf-8"))
                prof["slug"] = target
                (stage / "profile.json").write_text(json.dumps(prof, indent=2, ensure_ascii=False), encoding="utf-8")
                shutil.move(str(stage), str(lib.dir(target)))
                report["restored"].append(target)
    return report
