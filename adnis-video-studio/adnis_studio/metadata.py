"""YouTube metadata (title, description with chapters, sources, disclosures) and the
WordPress post body (Sprint 4)."""
from __future__ import annotations

import html
import re

_LABELS = {
    "en": {"intro": "Intro", "tool": "Tool tip", "cta": "Next steps", "chapters": "Chapters",
           "sources": "Sources", "credits": "Media credits", "video_placeholder":
           "[VIDEO PLACEHOLDER: the YouTube video will be embedded here once it is uploaded and approved.]",
           "watch": "Watch the video"},
    "fr": {"intro": "Introduction", "tool": "Astuce outil", "cta": "Prochaines étapes", "chapters": "Chapitres",
           "sources": "Sources", "credits": "Crédits médias", "video_placeholder":
           "[EMPLACEMENT VIDÉO : la vidéo YouTube sera intégrée ici après mise en ligne et validation.]",
           "watch": "Regarder la vidéo"},
}


def _label(lang: str) -> dict:
    return _LABELS.get(lang, _LABELS["en"])


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def chapters(scenes: list[dict], starts: list[float], lang: str) -> list[tuple[float, str]]:
    """YouTube rules: first at 00:00, at least 3 chapters, each at least 10 s long."""
    L = _label(lang)
    raw: list[tuple[float, str]] = [(0.0, L["intro"])]
    for sc, st in zip(scenes, starts):
        title = ""
        if sc.get("chapter"):
            title = sc["chapter"]
        elif sc["section"] == "tool":
            title = L["tool"]
        elif sc["section"] == "cta":
            title = L["cta"]
        if title and st > 0:
            raw.append((st, title))
    kept: list[tuple[float, str]] = []
    for st, title in raw:
        if kept and st - kept[-1][0] < 10:
            continue
        kept.append((st, title))
    return kept if len(kept) >= 3 else []


def youtube_metadata(storyboard: dict, preset: dict, starts: list[float], assets: dict) -> dict:
    lang = preset["language"]
    L = _label(lang)
    parts = [storyboard.get("youtube_description") or storyboard.get("summary", "")]
    if preset.get("cta_description"):
        parts.append(preset["cta_description"])
    ch = chapters(storyboard["scenes"], starts, lang)
    if ch:
        parts.append(L["chapters"] + ":\n" + "\n".join(f"{fmt_ts(st)} {t}" for st, t in ch))
    if storyboard.get("sources"):
        parts.append(L["sources"] + ":\n" + "\n".join(f"- {s}" for s in storyboard["sources"]))
    credits = sorted({f"{a.get('provider')}: {a.get('author') or '—'} {a.get('page_url') or ''}".strip()
                      for a in assets.values() if a.get("provider") in ("pixabay", "pexels")})
    if credits:
        parts.append(L["credits"] + ":\n" + "\n".join(f"- {c}" for c in credits))
    if preset.get("disclosures"):
        parts.append("\n".join(preset["disclosures"]))
    tags = storyboard.get("tags", [])
    # YouTube: total tag characters <= 500
    kept, total = [], 0
    for t in tags:
        if total + len(t) + 1 > 480:
            break
        kept.append(t)
        total += len(t) + 1
    return {
        "title": storyboard.get("youtube_title", storyboard["title"])[:100],
        "description": "\n\n".join(p for p in parts if p).strip()[:4900],
        "tags": kept,
        "category_id": "27",  # Education
        "default_language": lang,
        "made_for_kids": False,
        "contains_synthetic_media": True,
        "privacy_status": "private",
        "chapters": [{"start": st, "title": t} for st, t in ch],
    }


def slugify(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:80]


def youtube_embed_block(url: str) -> str:
    u = html.escape(url, quote=True)
    return ('<!-- wp:embed {"url":"%s","type":"video","providerNameSlug":"youtube","responsive":true} -->\n'
            '<figure class="wp-block-embed is-type-video is-provider-youtube wp-block-embed-youtube">'
            '<div class="wp-block-embed__wrapper">\n%s\n</div></figure>\n<!-- /wp:embed -->') % (u, u)


def wordpress_html(article: dict, storyboard: dict, preset: dict, youtube_url: str = "") -> str:
    L = _label(preset["language"])
    out: list[str] = []
    out.append(youtube_embed_block(youtube_url) if youtube_url
               else f"<p><em>{html.escape(L['video_placeholder'])}</em></p>")
    for b in article.get("blocks", []):
        txt = html.escape(b["text"])
        if b["kind"] == "h":
            out.append(f"<h2>{txt}</h2>")
        elif txt.startswith("• "):
            out.append(f"<ul><li>{txt[2:]}</li></ul>")
        else:
            out.append(f"<p>{txt}</p>")
    html_out = "\n".join(out).replace("</ul>\n<ul>", "\n")
    if storyboard.get("sources"):
        items = "".join(f'<li><a href="{html.escape(s, quote=True)}">{html.escape(s)}</a></li>'
                        if s.startswith("http") else f"<li>{html.escape(s)}</li>" for s in storyboard["sources"])
        html_out += f"\n<h2>{L['sources']}</h2>\n<ul>{items}</ul>"
    if preset.get("disclosures"):
        html_out += "\n" + "\n".join(f"<p><small>{html.escape(d)}</small></p>" for d in preset["disclosures"])
    return html_out
