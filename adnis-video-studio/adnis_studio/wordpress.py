"""WordPress REST API client (LWS-hosted site). Only ever creates/updates DRAFTS.

Authentication: WordPress Application Passwords (Users > Profile > Application Passwords).
"""
from __future__ import annotations

from pathlib import Path

import httpx

from .ledger import Ledger


class WordPressError(RuntimeError):
    pass


class WordPressClient:
    def __init__(self, base_url: str, user: str, app_password: str, ledger: Ledger,
                 seo_plugin: str = "none", client: httpx.Client | None = None, job_id: str = ""):
        if not (base_url and user and app_password):
            raise WordPressError("WordPress is not configured (WP_URL, WP_USER, WP_APP_PASSWORD)")
        self.api = base_url.rstrip("/") + "/wp-json/wp/v2"
        self.ledger = ledger
        self.seo_plugin = seo_plugin
        self.job_id = job_id
        self.client = client or httpx.Client(timeout=60)
        self.auth = (user, app_password.replace(" ", ""))

    def _req(self, method: str, path: str, **kw) -> dict | list:
        resp = self.client.request(method, self.api + path, auth=self.auth, **kw)
        self.ledger.record("wordpress", f"{method} {path.split('?')[0]}", job_id=self.job_id,
                           ok=resp.status_code < 400)
        if resp.status_code >= 400:
            raise WordPressError(f"WordPress {method} {path} -> HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def check(self) -> dict:
        return self._req("GET", "/users/me?context=edit")  # type: ignore[return-value]

    def upload_media(self, path: Path, alt_text: str = "") -> int:
        ctype = "image/jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        data = self._req("POST", "/media", content=path.read_bytes(), headers={
            "Content-Disposition": f'attachment; filename="{path.name}"', "Content-Type": ctype})
        media_id = int(data["id"])  # type: ignore[index]
        if alt_text:
            self._req("POST", f"/media/{media_id}", json={"alt_text": alt_text})
        return media_id

    def tag_ids(self, names: list[str]) -> list[int]:
        ids = []
        for name in names[:10]:
            found = self._req("GET", "/tags", params={"search": name, "per_page": 20})
            match = next((t for t in found if t["name"].lower() == name.lower()), None)  # type: ignore[union-attr]
            if match is None:
                match = self._req("POST", "/tags", json={"name": name})
            ids.append(int(match["id"]))  # type: ignore[index]
        return ids

    def save_draft(self, *, title: str, content: str, excerpt: str, slug: str, tags: list[str],
                   categories: list[int], featured_media: int | None = None, post_id: int | None = None,
                   focus_keyword: str = "") -> dict:
        payload: dict = {"title": title, "content": content, "excerpt": excerpt, "slug": slug,
                         "status": "draft", "categories": categories, "tags": self.tag_ids(tags)}
        if featured_media:
            payload["featured_media"] = featured_media
        if self.seo_plugin == "yoast":
            payload["meta"] = {"_yoast_wpseo_metadesc": excerpt, "_yoast_wpseo_focuskw": focus_keyword}
        elif self.seo_plugin == "rankmath":
            payload["meta"] = {"rank_math_description": excerpt, "rank_math_focus_keyword": focus_keyword}
        if post_id:
            # Never touch a post that was published by a human in the meantime.
            current = self._req("GET", f"/posts/{post_id}?context=edit")
            if current.get("status") not in ("draft", "pending", "auto-draft"):  # type: ignore[union-attr]
                raise WordPressError(f"Post {post_id} is '{current.get('status')}', not a draft; refusing to edit")
            data = self._req("POST", f"/posts/{post_id}", json=payload)
        else:
            data = self._req("POST", "/posts", json=payload)
        if data.get("status") != "draft":  # type: ignore[union-attr]
            raise WordPressError(f"Unexpected post status {data.get('status')}")  # type: ignore[union-attr]
        return {"post_id": data["id"], "link": data.get("link", ""), "status": data["status"],  # type: ignore[index]
                "edit_link": f"{self.api.rsplit('/wp-json', 1)[0]}/wp-admin/post.php?post={data['id']}&action=edit"}  # type: ignore[index]

    def close(self) -> None:
        self.client.close()
