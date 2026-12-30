"""Named, reusable voice profiles (the character voice library).

Layout: <data>/voicelab/profiles/<slug>/
    profile.json        metadata, consent, character fields, defaults
    references/*.wav    normalized copies of the authorized reference audio
    consent/<file>      optional signed consent document
    embedding.pth       OpenVoice tone-colour embedding (one per profile, used for FR and EN)
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from . import LANGUAGES
from .audio import MIN_REFERENCE_SECONDS, RECOMMENDED_REFERENCE_SECONDS, normalize_reference
from .errors import ConsentRequired, VoiceLabError

CONSENT_BASES = {
    "self": "Ma propre voix",
    "written-consent": "Consentement écrit de la personne enregistrée",
    "licensed": "Voix sous licence (contrat ou banque de voix avec droits de clonage)",
}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify(name: str) -> str:
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60]
    return s or "voix"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class VoiceLibrary:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ read
    def dir(self, slug: str) -> Path:
        if not SLUG_RE.match(slug or ""):
            raise VoiceLabError(f"Identifiant de voix invalide : {slug!r}")
        return self.root / slug

    def exists(self, slug: str) -> bool:
        return SLUG_RE.match(slug or "") is not None and (self.root / slug / "profile.json").is_file()

    def get(self, slug: str) -> dict:
        p = self.dir(slug) / "profile.json"
        if not p.is_file():
            raise VoiceLabError(f"Voix « {slug} » introuvable")
        prof = json.loads(p.read_text(encoding="utf-8"))
        prof["ready"] = (self.dir(slug) / "embedding.pth").is_file()
        return prof

    def list(self) -> list[dict]:
        out = []
        for d in sorted(self.root.iterdir()):
            if (d / "profile.json").is_file():
                try:
                    out.append(self.get(d.name))
                except (VoiceLabError, json.JSONDecodeError):
                    continue
        return out

    def find(self, name_or_slug: str) -> dict | None:
        """Match a character name (case/accent-insensitive) or slug."""
        key = slugify(name_or_slug)
        for p in self.list():
            if p["slug"] == key or slugify(p["name"]) == key or key in [slugify(a) for a in p.get("aliases", [])]:
                return p
        return None

    def embedding(self, slug: str) -> Path:
        e = self.dir(slug) / "embedding.pth"
        if not e.is_file():
            raise VoiceLabError(f"La voix « {slug} » n'a pas encore d'empreinte vocale (extraction à lancer)")
        return e

    def fingerprint(self, slug: str) -> str:
        return self.get(slug).get("embedding_sha256", "")[:16]

    # ------------------------------------------------------------------ write
    def _save(self, prof: dict) -> dict:
        prof = {k: v for k, v in prof.items() if k != "ready"}
        prof["updated"] = _now()
        d = self.dir(prof["slug"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "profile.json.tmp"
        tmp.write_text(json.dumps(prof, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(d / "profile.json")
        return self.get(prof["slug"])

    def create(self, *, name: str, references: list[tuple[Path, str]], consent_basis: str, speaker_name: str,
               confirmed_by: str, consent_note: str = "", consent_document: tuple[Path, str] | None = None,
               description: str = "", role: str = "", notes: str = "", color: str = "#12355B",
               default_speed: float = 1.0, languages: list[str] | None = None, aliases: list[str] | None = None,
               slug: str = "") -> dict:
        """references: [(path, original_name)]. Audio is normalized; embedding extracted separately."""
        name = name.strip()
        if not name:
            raise VoiceLabError("Le nom de la voix est obligatoire")
        if consent_basis not in CONSENT_BASES:
            raise ConsentRequired("Choisissez la base du consentement (ma voix, consentement écrit, licence)")
        if not speaker_name.strip() or not confirmed_by.strip():
            raise ConsentRequired("Indiquez la personne enregistrée et qui confirme le consentement")
        if consent_basis == "written-consent" and consent_document is None and not consent_note.strip():
            raise ConsentRequired("Consentement écrit : joignez le document ou décrivez où il est conservé")
        if not references:
            raise VoiceLabError("Ajoutez au moins un enregistrement de référence")
        slug = slug or slugify(name)
        with _lock:
            base, n = slug, 2
            while (self.root / slug).exists():
                slug = f"{base}-{n}"
                n += 1
            d = self.dir(slug)
            (d / "references").mkdir(parents=True)
        try:
            refs, total = [], 0.0
            for i, (src, original) in enumerate(references, 1):
                dest = d / "references" / f"ref{i:02d}.wav"
                dur = normalize_reference(Path(src), dest)
                total += dur
                refs.append({"file": f"references/{dest.name}", "original_name": original,
                             "seconds": round(dur, 2), "sha256": sha256(dest)})
            if total < MIN_REFERENCE_SECONDS:
                raise VoiceLabError(f"Enregistrement trop court ({total:.1f} s). Minimum {MIN_REFERENCE_SECONDS:.0f} s, "
                                    f"idéalement {RECOMMENDED_REFERENCE_SECONDS:.0f} à 60 s de parole claire.")
            consent = {"basis": consent_basis, "label": CONSENT_BASES[consent_basis],
                       "speaker_name": speaker_name.strip(), "confirmed_by": confirmed_by.strip(),
                       "note": consent_note.strip(), "at": _now(), "document": None}
            if consent_document is not None:
                doc_src, doc_name = consent_document
                ext = Path(doc_name).suffix.lower()[:8] or ".bin"
                (d / "consent").mkdir(exist_ok=True)
                dest = d / "consent" / f"consent{ext}"
                shutil.copyfile(doc_src, dest)
                consent["document"] = {"file": f"consent/{dest.name}", "original_name": doc_name,
                                       "sha256": sha256(dest)}
            langs = [lang for lang in (languages or list(LANGUAGES)) if lang in LANGUAGES] or list(LANGUAGES)
            prof = {"slug": slug, "name": name, "description": description.strip(), "role": role.strip(),
                    "notes": notes.strip(), "color": color if re.match(r"^#[0-9a-fA-F]{6}$", color or "") else "#12355B",
                    "aliases": [a.strip() for a in (aliases or []) if a.strip()],
                    "default_speed": min(2.0, max(0.5, float(default_speed))), "languages": langs,
                    "engine": "openvoice-v2", "references": refs, "reference_seconds": round(total, 2),
                    "consent": consent, "embedding_sha256": "", "embedding_info": {}, "created": _now()}
            warnings = []
            if total < RECOMMENDED_REFERENCE_SECONDS:
                warnings.append(f"Seulement {total:.0f} s de référence : la ressemblance sera meilleure avec 20 à 60 s.")
            prof["warnings"] = warnings
            return self._save(prof)
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise

    def extract_embedding(self, slug: str, client) -> dict:
        prof = self.get(slug)
        d = self.dir(slug)
        refs = [str(d / r["file"]) for r in prof["references"]]
        tmp = d / "embedding.pth.tmp"
        res = client.call("extract", references=refs, out=str(tmp))
        tmp.replace(d / "embedding.pth")
        prof["embedding_sha256"] = sha256(d / "embedding.pth")
        prof["embedding_info"] = {"voiced_seconds": res.get("voiced_seconds"), "segments": res.get("segments"),
                                  "backend": client.backend, "at": _now()}
        return self._save(prof)

    def update(self, slug: str, **fields) -> dict:
        prof = self.get(slug)
        allowed = {"name", "description", "role", "notes", "color", "default_speed", "languages", "aliases"}
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k == "default_speed":
                v = min(2.0, max(0.5, float(v)))
            if k == "color" and not re.match(r"^#[0-9a-fA-F]{6}$", v):
                continue
            prof[k] = v
        return self._save(prof)

    def delete(self, slug: str) -> None:
        d = self.dir(slug)
        if not d.is_dir():
            raise VoiceLabError(f"Voix « {slug} » introuvable")
        shutil.rmtree(d)

    def scratch(self) -> Path:
        p = self.root.parent / "tmp"
        p.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(dir=p))
