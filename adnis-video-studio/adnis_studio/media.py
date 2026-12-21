"""Scene visuals (Sprint 2): reusable library -> local cache -> stock APIs -> branded card.

Providers are free stock libraries with documented licences (no web scraping):
- Pixabay videos + photos (Pixabay Content License), key required;
- Pexels videos + photos (Pexels License), existing key only.
Every chosen asset carries provenance: provider, page URL, author, licence, local path.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .graphics import text_card
from .ledger import Ledger

VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}

_index_lock = threading.Lock()


def media_kind(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    return "video" if ext in VIDEO_EXT else "image" if ext in IMAGE_EXT else "unknown"


# --------------------------------------------------------------------------- providers

class Provider:
    name = "base"
    license = ""

    def search(self, query: str, kind: str, per_page: int = 8) -> list[dict]:  # pragma: no cover
        raise NotImplementedError


class PixabayProvider(Provider):
    name = "pixabay"
    license = "Pixabay Content License (https://pixabay.com/service/license-summary/)"

    def __init__(self, api_key: str, client: httpx.Client, ledger: Ledger, job_id: str = ""):
        self.key, self.client, self.ledger, self.job_id = api_key, client, ledger, job_id

    def search(self, query: str, kind: str, per_page: int = 8) -> list[dict]:
        if kind == "video":
            url = "https://pixabay.com/api/videos/"
            params = {"key": self.key, "q": query, "per_page": per_page, "safesearch": "true"}
        else:
            url = "https://pixabay.com/api/"
            params = {"key": self.key, "q": query, "per_page": per_page, "safesearch": "true",
                      "image_type": "photo", "orientation": "horizontal"}
        resp = self.client.get(url, params=params)
        self.ledger.record("pixabay", f"search_{kind}", job_id=self.job_id, ok=resp.status_code == 200)
        resp.raise_for_status()
        out = []
        for hit in resp.json().get("hits", []):
            if kind == "video":
                vids = hit.get("videos", {})
                best = vids.get("large") or vids.get("medium") or vids.get("small") or {}
                if not best.get("url"):
                    continue
                out.append({"provider": self.name, "id": f"pixabay-v-{hit['id']}", "kind": "video",
                            "url": best["url"], "width": best.get("width"), "height": best.get("height"),
                            "duration": hit.get("duration"), "page_url": hit.get("pageURL", ""),
                            "author": hit.get("user", ""), "license": self.license, "query": query})
            else:
                link = hit.get("largeImageURL") or hit.get("webformatURL")
                if not link:
                    continue
                out.append({"provider": self.name, "id": f"pixabay-i-{hit['id']}", "kind": "image",
                            "url": link, "width": hit.get("imageWidth"), "height": hit.get("imageHeight"),
                            "page_url": hit.get("pageURL", ""), "author": hit.get("user", ""),
                            "license": self.license, "query": query})
        return out


class PexelsProvider(Provider):
    name = "pexels"
    license = "Pexels License (https://www.pexels.com/license/)"

    def __init__(self, api_key: str, client: httpx.Client, ledger: Ledger, job_id: str = ""):
        self.key, self.client, self.ledger, self.job_id = api_key, client, ledger, job_id

    def search(self, query: str, kind: str, per_page: int = 8) -> list[dict]:
        headers = {"Authorization": self.key}
        if kind == "video":
            resp = self.client.get("https://api.pexels.com/videos/search", headers=headers,
                                   params={"query": query, "per_page": per_page, "orientation": "landscape"})
        else:
            resp = self.client.get("https://api.pexels.com/v1/search", headers=headers,
                                   params={"query": query, "per_page": per_page, "orientation": "landscape"})
        self.ledger.record("pexels", f"search_{kind}", job_id=self.job_id, ok=resp.status_code == 200)
        resp.raise_for_status()
        data = resp.json()
        out = []
        if kind == "video":
            for v in data.get("videos", []):
                files = sorted((f for f in v.get("video_files", []) if f.get("width") and f["width"] <= 1920),
                               key=lambda f: f["width"], reverse=True)
                if not files:
                    continue
                out.append({"provider": self.name, "id": f"pexels-v-{v['id']}", "kind": "video",
                            "url": files[0]["link"], "width": files[0]["width"], "height": files[0].get("height"),
                            "duration": v.get("duration"), "page_url": v.get("url", ""),
                            "author": (v.get("user") or {}).get("name", ""), "license": self.license,
                            "query": query})
        else:
            for p in data.get("photos", []):
                src = p.get("src", {})
                link = src.get("large2x") or src.get("large") or src.get("original")
                if not link:
                    continue
                out.append({"provider": self.name, "id": f"pexels-i-{p['id']}", "kind": "image", "url": link,
                            "width": p.get("width"), "height": p.get("height"), "page_url": p.get("url", ""),
                            "author": p.get("photographer", ""), "license": self.license, "query": query})
        return out


# --------------------------------------------------------------------------- library

class Library:
    """User's own reusable assets with tags and declared licence."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"

    def items(self) -> list[dict]:
        if not self.index_path.is_file():
            return []
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def _save(self, items: list[dict]) -> None:
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.index_path)

    def add(self, src: Path, tags: list[str], license: str, source: str = "own media",
            original_name: str = "") -> dict:
        kind = media_kind(original_name or src)
        if kind == "unknown":
            raise ValueError("Library accepts images (jpg/png/webp) and videos (mp4/mov/webm/mkv)")
        digest = hashlib.sha1(Path(src).read_bytes()).hexdigest()[:12]
        ext = Path(original_name or src).suffix.lower()
        dest = self.root / f"{digest}{ext}"
        if Path(src).resolve() != dest.resolve():
            shutil.copyfile(src, dest)
        item = {"id": f"lib-{digest}", "file": dest.name, "kind": kind,
                "tags": sorted({t.strip().lower() for t in tags if t.strip()}),
                "license": license or "Owned by ADNIS", "source": source,
                "original_name": original_name or Path(src).name,
                "added": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with _index_lock:
            items = [i for i in self.items() if i["id"] != item["id"]] + [item]
            self._save(items)
        return item

    def search(self, terms: list[str], kind: str | None = None) -> list[dict]:
        words = {w.lower() for t in terms for w in re.findall(r"\w+", t) if len(w) > 2}
        scored = []
        for it in self.items():
            if kind and it["kind"] != kind:
                continue
            tagwords = {w for t in it["tags"] for w in re.findall(r"\w+", t)}
            score = len(words & tagwords)
            if score:
                scored.append((score, it))
        scored.sort(key=lambda x: -x[0])
        return [dict(it, provider="library", local_path=str(self.root / it["file"]), page_url="",
                     author="ADNIS") for _, it in scored]


# --------------------------------------------------------------------------- selector

class MediaSelector:
    def __init__(self, settings, ledger: Ledger, job_id: str = "", client: httpx.Client | None = None):
        self.settings = settings
        self.ledger = ledger
        self.job_id = job_id
        self.client = client or httpx.Client(timeout=60, follow_redirects=True,
                                             headers={"User-Agent": "ADNIS-Video-Studio/0.1"})
        self.library = Library(settings.library_dir)
        self.cache_dir = settings.cache_dir / "media"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.query_cache = settings.cache_dir / "queries"
        self.query_cache.mkdir(parents=True, exist_ok=True)
        self.providers: list[Provider] = []
        if settings.pixabay_api_key:
            self.providers.append(PixabayProvider(settings.pixabay_api_key, self.client, ledger, job_id))
        if settings.pexels_api_key:
            self.providers.append(PexelsProvider(settings.pexels_api_key, self.client, ledger, job_id))
        self.errors: list[str] = []

    def _cached_search(self, provider: Provider, query: str, kind: str) -> list[dict]:
        key = hashlib.sha1(f"{provider.name}|{kind}|{query.lower()}".encode()).hexdigest()[:16]
        f = self.query_cache / f"{key}.json"
        if f.is_file():
            return json.loads(f.read_text(encoding="utf-8"))
        results = provider.search(query, kind)
        f.write_text(json.dumps(results), encoding="utf-8")
        return results

    def download(self, cand: dict) -> Path:
        ext = Path(cand["url"].split("?")[0]).suffix.lower() or (".mp4" if cand["kind"] == "video" else ".jpg")
        if ext not in VIDEO_EXT | IMAGE_EXT:
            ext = ".mp4" if cand["kind"] == "video" else ".jpg"
        dest = self.cache_dir / f"{cand['id']}{ext}"
        if dest.is_file() and dest.stat().st_size > 0:
            return dest
        tmp = dest.with_suffix(dest.suffix + ".part")
        with self.client.stream("GET", cand["url"]) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(1 << 16):
                    fh.write(chunk)
        tmp.replace(dest)
        self.ledger.record(cand["provider"], "download", job_id=self.job_id, note=cand["id"])
        return dest

    def candidates(self, terms: list[str], kind: str) -> list[dict]:
        out: list[dict] = []
        out.extend(self.library.search(terms, kind))
        for provider in self.providers:
            for q in terms:
                try:
                    out.extend(self._cached_search(provider, q, kind))
                except httpx.HTTPError as exc:
                    self.errors.append(f"{provider.name} '{q}': {exc}")
        return out

    def choose(self, scene: dict, used: set[str], brand: dict, size: tuple[int, int], out_dir: Path) -> dict:
        """Return an asset dict with local_path and provenance for one scene."""
        terms = scene.get("search_terms") or ["office"]
        order = ["video", "image"] if scene.get("visual_type", "video") == "video" else ["image", "video"]
        if scene.get("visual_type") != "card":
            for kind in order:
                for cand in self.candidates(terms, kind):
                    if cand["id"] in used:
                        continue
                    try:
                        local = Path(cand["local_path"]) if cand.get("local_path") else self.download(cand)
                    except (httpx.HTTPError, OSError) as exc:
                        self.errors.append(f"download {cand['id']}: {exc}")
                        continue
                    used.add(cand["id"])
                    return {k: cand.get(k) for k in ("provider", "id", "kind", "page_url", "author", "license",
                                                     "query")} | {"local_path": str(local)}
        # Fallback: branded text card (always available, owned by ADNIS)
        card = text_card(out_dir / f"card-{scene['id']}.jpg", scene.get("on_screen_text") or "", brand, size)
        return {"provider": "generated", "id": f"card-{scene['id']}", "kind": "image", "page_url": "",
                "author": brand["name"], "license": "Generated by ADNIS Video Studio", "query": "",
                "local_path": str(card)}

    def close(self) -> None:
        self.client.close()
