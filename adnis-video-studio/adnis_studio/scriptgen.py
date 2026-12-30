"""Article -> editable script + storyboard (Sprint 1).

Two generators produce the same JSON shape:
- Gemini (free tier only, local daily cap, never silently falls back to paid);
- an offline extractive builder that needs no API at all.

Storyboard shape:
{
  "title", "language", "summary", "youtube_title", "youtube_description", "tags",
  "scenes": [{"id", "section", "narration", "on_screen_text", "search_terms",
              "visual_type", "est_seconds"}],
  "short": {"scenes": [...]},
  "sources": [...], "fact_check": [...], "generator", "warnings": [...]
}
"""
from __future__ import annotations

import json
import re
from collections import Counter

import httpx

from .ledger import DailyLimitReached, Ledger
from .presets import SECTIONS

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class QuotaUnavailable(RuntimeError):
    """Gemini quota exhausted / unavailable. Job should be queued for retry or use offline mode."""


class StoryboardError(ValueError):
    pass


# --------------------------------------------------------------------------- helpers

STOPWORDS = set("""
a an the and or but if then so to of in on at for with from by as is are was were be been being this that
these those it its you your yours we our us they their them he she his her i me my not no yes can will
would should could may might must do does did done have has had having about into over under more most
less very just also than too only own same such what which who whom when where why how all any both each
few other some here there out up down off again further once one two three get got make made use using
used like need needs way ways step steps really thing things lot many much even still while because
le la les un une des du de et ou mais si donc à au aux en dans sur pour par avec sans est sont été être
ce cet cette ces il elle ils elles vous nous on son sa ses leur leurs votre vos notre nos qui que quoi
dont où comme plus moins très aussi pas ne se sa faire fait peut peuvent doit tout tous toute toutes
""".split())


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"^\s*[•\-\*]\s*", "", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ0-9\"“«(])", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 2]


def word_count(text: str) -> int:
    return len(re.findall(r"\w+", text))


def est_seconds(text: str, wpm: int) -> float:
    return round(word_count(text) / wpm * 60 + 0.6, 1)


def keywords(text: str, n: int = 3) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'\-]{2,}", text)]
    counts = Counter(w for w in words if w not in STOPWORDS and len(w) > 3)
    return [w for w, _ in counts.most_common(n)]


def short_text(text: str, max_chars: int = 60) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    first = split_sentences(text)[0] if split_sentences(text) else text
    if len(first) <= max_chars:
        return first.rstrip(".")
    cut = first[:max_chars].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def numbers_in(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?\s?%?", text.replace("\u202f", " ")))


# --------------------------------------------------------------------------- validation

def validate_storyboard(sb: dict, article: dict, preset: dict) -> dict:
    """Normalize a storyboard in place-safe way and attach warnings."""
    if not isinstance(sb, dict) or not isinstance(sb.get("scenes"), list) or not sb["scenes"]:
        raise StoryboardError("Storyboard must contain a non-empty 'scenes' list")
    wpm = preset["words_per_minute"]
    warnings: list[str] = []

    def norm_scenes(scenes: list, prefix: str) -> list[dict]:
        out = []
        for i, sc in enumerate(scenes, 1):
            if not isinstance(sc, dict):
                continue
            narration = re.sub(r"\s+", " ", str(sc.get("narration", ""))).strip()
            if not narration:
                continue
            section = sc.get("section", "lesson")
            if section not in SECTIONS:
                section = "lesson"
            terms = sc.get("search_terms") or []
            if isinstance(terms, str):
                terms = [t.strip() for t in terms.split(",")]
            terms = [str(t).strip() for t in terms if str(t).strip()][:4] or keywords(narration, 2) or ["office"]
            visual = sc.get("visual_type", "video")
            out.append({
                "id": f"{prefix}{len(out) + 1:02d}",
                "section": section,
                "narration": narration,
                "on_screen_text": str(sc.get("on_screen_text") or short_text(narration)).strip()[:90],
                "search_terms": terms,
                "visual_type": visual if visual in ("video", "image", "card") else "video",
                "chapter": str(sc.get("chapter") or "").strip()[:60],
                "est_seconds": est_seconds(narration, wpm),
            })
            if str(sc.get("voice") or "").strip():
                out[-1]["voice"] = str(sc["voice"]).strip()[:64]
        return out

    sb["scenes"] = norm_scenes(sb["scenes"], "s")
    if not sb["scenes"]:
        raise StoryboardError("All scenes were empty")
    short = sb.get("short") or {}
    sb["short"] = {"scenes": norm_scenes(short.get("scenes", []) if isinstance(short, dict) else [], "sh")}

    sb.setdefault("title", article.get("title", "Untitled"))
    sb["language"] = preset["language"]
    sb["youtube_title"] = (sb.get("youtube_title") or sb["title"])[:100]
    sb["summary"] = (sb.get("summary") or short_text(article["text"], 155))[:160]
    sb.setdefault("youtube_description", sb["summary"])
    tags = sb.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    merged = []
    for t in list(tags) + preset.get("default_tags", []):
        if t and t.lower() not in [m.lower() for m in merged]:
            merged.append(t)
    sb["tags"] = merged[:15]
    sb.setdefault("sources", [])
    src = article.get("source", {})
    if src.get("url") and src["url"] not in sb["sources"]:
        sb["sources"].insert(0, src["url"])
    sb.setdefault("fact_check", [])

    total = sum(s["est_seconds"] for s in sb["scenes"])
    sb["est_total_seconds"] = round(total, 1)
    if total < preset["min_seconds"]:
        warnings.append(f"Estimated length {total/60:.1f} min is below the {preset['min_seconds']/60:.1f} min target; "
                        "add content or accept a shorter video.")
    if total > preset["max_seconds"]:
        warnings.append(f"Estimated length {total/60:.1f} min is above the {preset['max_seconds']/60:.1f} min target; "
                        "trim narration.")
    sections = {s["section"] for s in sb["scenes"]}
    for needed in ("hook", "cta"):
        if needed not in sections:
            warnings.append(f"No '{needed}' scene found.")

    # Guard against invented statistics: numbers in narration absent from the article.
    art_numbers = numbers_in(article.get("text", ""))
    for s in sb["scenes"] + sb["short"]["scenes"]:
        for num in numbers_in(s["narration"]):
            core = num.strip().rstrip("%").strip()
            if len(core) <= 1:
                continue  # single digits ("3 steps") are structural, not statistics
            if not any(core in a for a in art_numbers):
                msg = f"VERIFY scene {s['id']}: '{num.strip()}' does not appear in the source article."
                if msg not in sb["fact_check"]:
                    sb["fact_check"].append(msg)
    sb["warnings"] = warnings
    return sb


# --------------------------------------------------------------------------- offline builder

_TXT = {
    "en": {
        "hook": "{title}. In the next few minutes, you'll see exactly how, step by step.",
        "problem_prefix": "",
        "step": "Step {n}: {heading}.",
        "tool": "Tool tip: {sentence}",
        "cta": "If this helped, check out {product}. {outro}",
        "step_label": "Step {n}",
    },
    "fr": {
        "hook": "{title} : dans les prochaines minutes, vous allez voir comment, étape par étape.",
        "problem_prefix": "",
        "step": "Étape {n} : {heading}.",
        "tool": "Astuce outil : {sentence}",
        "cta": "Si cette vidéo vous a aidé, découvrez {product}. {outro}",
        "step_label": "Étape {n}",
    },
}

NAMED_TOOLS = re.compile(r"\b(chatgpt|gemini|claude|copilot|notion|excel|canva|grammarly|trello|linkedin)\b", re.I)

TOOL_HINTS = re.compile(
    r"\b(tool|outil|chatgpt|gemini|claude|copilot|notion|excel|canva|linkedin|google docs|word|"
    r"trello|grammarly|template|modèle|app|application|software|logiciel)\b", re.I)


def _sections_from_article(article: dict) -> list[dict]:
    """Group article blocks into sections keyed by heading."""
    sections: list[dict] = []
    current = {"heading": "", "sentences": []}
    for b in article["blocks"]:
        if b["kind"] == "h":
            if current["sentences"] or current["heading"]:
                sections.append(current)
            current = {"heading": b["text"], "sentences": []}
        else:
            current["sentences"].extend(split_sentences(b["text"]))
    if current["sentences"] or current["heading"]:
        sections.append(current)
    return [s for s in sections if s["sentences"]]


def offline_storyboard(article: dict, preset: dict) -> dict:
    lang = preset["language"] if preset["language"] in _TXT else "en"
    T = _TXT[lang]
    wpm = preset["words_per_minute"]
    budget_words = int(preset["target_seconds"] * wpm / 60)
    title = article["title"].strip().rstrip(".")

    sections = _sections_from_article(article)
    all_sentences = [s for sec in sections for s in sec["sentences"]]
    if not all_sentences:
        raise StoryboardError("No usable sentences in article")

    scenes: list[dict] = []
    scenes.append({"section": "hook", "narration": T["hook"].format(title=title),
                   "on_screen_text": title, "search_terms": keywords(title, 2) + ["career"]})

    # Problem & promise: opening sentences (intro section if headings exist)
    intro = sections[0] if sections and not sections[0]["heading"] else None
    pool = intro["sentences"] if intro else all_sentences
    problem_sents, used = [], set()
    for s in pool:
        if word_count(" ".join(problem_sents + [s])) > max(45, int(wpm / 60 * preset["structure"]["problem"] * 1.3)):
            break
        problem_sents.append(s)
        used.add(s)
    if not problem_sents:
        problem_sents = [pool[0]]
        used.add(pool[0])
    problem = " ".join(problem_sents)
    scenes.append({"section": "problem", "narration": problem, "search_terms": keywords(problem, 2)})

    # Lesson steps
    body = [sec for sec in sections if sec is not intro]
    lo, hi = preset["structure"]["lesson_steps"]
    if len(body) < lo:
        remaining = [s for s in all_sentences if s not in used]
        k = max(lo, min(hi, len(remaining) // 3 or 1))
        size = max(1, -(-len(remaining) // k))
        body = [{"heading": "", "sentences": remaining[i:i + size]} for i in range(0, len(remaining), size)]
    body = body[:hi]

    # Tool segment candidate (only from the article; never invented)
    scored = [(len(TOOL_HINTS.findall(s)) + 2 * len(NAMED_TOOLS.findall(s)), -i, s)
              for i, s in enumerate(all_sentences) if s not in used and TOOL_HINTS.search(s)]
    tool_sentence = max(scored)[2] if scored else ""
    reserved = word_count(scenes[0]["narration"]) + word_count(problem) + 30 + (word_count(tool_sentence) + 4)
    per_step = max(25, (budget_words - reserved) // max(1, len(body)))

    for n, sec in enumerate(body, 1):
        sents = [s for s in sec["sentences"] if s not in used and s != tool_sentence]
        chosen, words = [], 0
        for s in sents:
            wc = word_count(s)
            if chosen and words + wc > per_step:
                break
            chosen.append(s)
            words += wc
        if not chosen:
            continue
        heading = sec["heading"] or short_text(chosen[0], 50)
        label = T["step_label"].format(n=n)
        # One scene per ~35 words for visual rhythm
        chunk: list[str] = []
        first = True
        for s in chosen:
            chunk.append(s)
            if word_count(" ".join(chunk)) >= 35:
                narr = " ".join(chunk)
                if first and sec["heading"]:
                    narr = T["step"].format(n=n, heading=sec["heading"].rstrip(".")) + " " + narr
                scenes.append({"section": "lesson", "narration": narr,
                               "on_screen_text": f"{label} · {heading}" if first else short_text(narr),
                               "chapter": f"{label}: {heading}" if first else "",
                               "search_terms": keywords(heading + " " + narr, 2)})
                chunk, first = [], False
        if chunk:
            narr = " ".join(chunk)
            if first and sec["heading"]:
                narr = T["step"].format(n=n, heading=sec["heading"].rstrip(".")) + " " + narr
            scenes.append({"section": "lesson", "narration": narr,
                           "on_screen_text": f"{label} · {heading}" if first else short_text(narr),
                           "chapter": f"{label}: {heading}" if first else "",
                           "search_terms": keywords(heading + " " + narr, 2)})

    if tool_sentence:
        scenes.append({"section": "tool", "narration": T["tool"].format(sentence=tool_sentence),
                       "search_terms": keywords(tool_sentence, 2) + ["laptop"]})

    cta = T["cta"].format(product=preset.get("cta_product") or preset["brand"]["name"],
                          outro=preset.get("outro", "")).strip()
    scenes.append({"section": "cta", "narration": cta, "on_screen_text": preset["brand"]["name"],
                   "visual_type": "card", "search_terms": ["success", "career"]})

    lessons = [s for s in scenes if s["section"] == "lesson"]
    short = [dict(scenes[0])]
    if lessons:
        short.append(dict(lessons[0]))
    if tool_sentence:
        short.append(dict(scenes[-2]))
    short.append(dict(scenes[-1]))

    sb = {
        "title": title,
        "youtube_title": title,
        "summary": short_text(problem, 155),
        "youtube_description": problem,
        "tags": list(dict.fromkeys(keywords(title, 4) + keywords(" ".join(article["headings"]), 4))),
        "scenes": scenes,
        "short": {"scenes": short},
        "sources": [],
        "fact_check": [],
        "generator": "offline",
    }
    return validate_storyboard(sb, article, preset)


# --------------------------------------------------------------------------- Gemini

PROMPT = """You are the script writer for the YouTube channel "{channel}" ({language_name}).
Turn the ARTICLE below (owned or licensed by the channel) into an explainer video script and storyboard.

Hard rules:
- Use ONLY facts present in the article. Never invent statistics, numbers, names, quotes, studies or tools.
- If a claim needs checking, add it to "fact_check".
- Do not claim personal experience or credentials. No hype, no guarantees.
- Total narration about {target_words} words (~{target_min:.1f} minutes at {wpm} wpm).
- Structure: one "hook" scene (~5 s), one "problem" scene (problem + promise, ~20 s),
  {steps_lo}-{steps_hi} lesson steps split into "lesson" scenes of 25-45 words each,
  optionally one "tool" scene ONLY if the article itself recommends a tool,
  and one final "cta" scene pointing to {product}.
- Each scene: narration (spoken, natural, {language_name}), on_screen_text (max 8 words),
  search_terms (2-3 concrete English stock-footage queries, e.g. "woman typing laptop"),
  visual_type ("video", "image" or "card" for text/diagram cards),
  chapter (short YouTube chapter title on the FIRST scene of each lesson step, else "").
- Also write a 45-60 second vertical "short" (3-4 scenes: hook, key tip, optional tool, cta).
- summary: SEO meta description, max 155 characters. tags: 5-10.

Return JSON only with keys:
title, youtube_title, summary, youtube_description, tags, scenes, short{{scenes}}, sources, fact_check.

ARTICLE TITLE: {title}
ARTICLE:
{text}
"""


def gemini_storyboard(article: dict, preset: dict, *, api_key: str, model: str, ledger: Ledger,
                      daily_limit: int = 20, job_id: str = "", client: httpx.Client | None = None) -> dict:
    if not api_key:
        raise QuotaUnavailable("No GEMINI_API_KEY configured")
    try:
        ledger.check_daily("gemini", daily_limit)
    except DailyLimitReached as exc:
        raise QuotaUnavailable(str(exc)) from exc

    wpm = preset["words_per_minute"]
    lo, hi = preset["structure"]["lesson_steps"]
    prompt = PROMPT.format(
        channel=preset["brand"]["name"],
        language_name="French" if preset["language"] == "fr" else "English",
        target_words=int(preset["target_seconds"] * wpm / 60),
        target_min=preset["target_seconds"] / 60, wpm=wpm, steps_lo=lo, steps_hi=hi,
        product=preset.get("cta_product") or preset["brand"]["name"],
        title=article["title"], text=article["text"][:60000],
    )
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
    }
    c = client or httpx.Client(timeout=120)
    try:
        resp = c.post(GEMINI_ENDPOINT.format(model=model), params={"key": api_key}, json=body)
    except httpx.HTTPError as exc:
        ledger.record("gemini", "generateContent", job_id=job_id, ok=False, note=type(exc).__name__)
        raise QuotaUnavailable(f"Gemini unreachable: {exc}") from exc
    finally:
        if client is None:
            c.close()

    if resp.status_code in (429, 403):
        ledger.record("gemini", "generateContent", job_id=job_id, ok=False, note=f"HTTP {resp.status_code}")
        raise QuotaUnavailable(f"Gemini quota/permission refused (HTTP {resp.status_code}); "
                               "job queued - no paid fallback is used")
    if resp.status_code >= 400:
        ledger.record("gemini", "generateContent", job_id=job_id, ok=False, note=f"HTTP {resp.status_code}")
        raise StoryboardError(f"Gemini error HTTP {resp.status_code}: {resp.text[:300]}")

    data = resp.json()
    usage = data.get("usageMetadata", {})
    ledger.record("gemini", "generateContent", job_id=job_id,
                  units=usage.get("totalTokenCount", 0), cost_usd=0.0, note=f"model={model} free-tier")
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
        sb = json.loads(text)
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        raise StoryboardError(f"Gemini returned an unreadable storyboard: {exc}") from exc
    sb["generator"] = f"gemini:{model}"
    return validate_storyboard(sb, article, preset)


def manual_storyboard(script_text: str, article: dict, preset: dict) -> dict:
    """User-provided script: one scene per paragraph. First = hook, last = cta."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", script_text) if p.strip()]
    if not paras:
        raise StoryboardError("Script is empty")
    scenes = []
    for i, p in enumerate(paras):
        section = "hook" if i == 0 else "cta" if i == len(paras) - 1 and len(paras) > 1 else (
            "problem" if i == 1 else "lesson")
        scenes.append({"section": section, "narration": p, "search_terms": keywords(p, 2)})
    sb = {"title": article["title"], "scenes": scenes, "short": {"scenes": [scenes[0], scenes[-1]]},
          "generator": "manual"}
    return validate_storyboard(sb, article, preset)
