"""Channel presets: language, voice, branding, structure and disclosures.

Brio Career rules (from the Brio Career content plan):
- Structure: hook (~5 s), problem & promise (~20 s), main lesson in 3-5 steps,
  tool segment (only tools actually tested), call to action (~10 s) pointing
  to our own product first, affiliates second.
- Facts sourced, no invented statistics, no claimed personal credentials,
  AI/synthetic content disclosed, affiliate links disclosed, owner review
  before anything is posted.

Target duration follows the ADNIS Video Studio v2 brief (4-5 minutes, 16:9).
"""
from __future__ import annotations

import copy

SECTIONS = ("hook", "problem", "lesson", "tool", "cta")

_BASE = {
    "language": "en",
    "target_seconds": 270,  # 4.5 min
    "min_seconds": 240,
    "max_seconds": 300,
    "words_per_minute": 150,
    "resolution": [1920, 1080],
    "fps": 30,
    "burn_subtitles": True,
    "music_volume": 0.08,
    "brand": {
        "name": "ADNIS",
        "primary": "#0F2A4A",
        "accent": "#F5A623",
        "text": "#FFFFFF",
        "font": "DejaVuSans-Bold.ttf",
    },
    "structure": {
        "hook": 5,
        "problem": 20,
        "lesson_steps": [3, 5],
        "tool": 60,
        "cta": 10,
    },
    "cta_product": "",
    "disclosures": [],
    "default_tags": [],
    "wp_category_ids": [],
}

PRESETS: dict[str, dict] = {
    "brio-career-en": {
        "label": "Brio Career (English)",
        "language": "en",
        "tts_voice": {"espeak": "en-us", "rate": 160},
        "brand": {"name": "Brio Career", "primary": "#12355B", "accent": "#F2B134",
                  "text": "#FFFFFF", "font": "DejaVuSans-Bold.ttf"},
        "cta_product": "the Adnis CV and career template packs (link in the description)",
        "cta_description": "→ Adnis CV and career template packs: [ADD PRODUCT LINK BEFORE PUBLISHING]",
        "disclosures": [
            "This video was produced with AI assistance (script drafting, synthetic voice). "
            "It was reviewed by a human before publication.",
            "Some links in this description may be affiliate links. If you buy through them, "
            "we may earn a commission at no extra cost to you.",
        ],
        "default_tags": ["career", "AI", "job search", "Brio Career"],
        "outro": "Next: watch the next Brio Career video for your next step.",
    },
    "brio-career-fr": {
        "label": "Brio Career Français",
        "language": "fr",
        "tts_voice": {"espeak": "fr-fr", "rate": 155},
        "brand": {"name": "Brio Career", "primary": "#12355B", "accent": "#F2B134",
                  "text": "#FFFFFF", "font": "DejaVuSans-Bold.ttf"},
        "cta_product": "les modèles CV et carrière Adnis (lien en description)",
        "cta_description": "→ Modèles CV et carrière Adnis : [AJOUTER LE LIEN PRODUIT AVANT PUBLICATION]",
        "disclosures": [
            "Cette vidéo a été produite avec l'aide de l'IA (rédaction du script, voix synthétique). "
            "Elle a été relue par un humain avant publication.",
            "Certains liens de la description peuvent être des liens d'affiliation. Si vous achetez "
            "via ces liens, nous pouvons toucher une commission sans surcoût pour vous.",
        ],
        "default_tags": ["carrière", "IA", "emploi", "Brio Career"],
        "outro": "Ensuite : regardez la prochaine vidéo Brio Career.",
    },
    # Tiny, fast preset used by tests and quick smoke checks.
    "smoke-test": {
        "label": "Smoke test (tiny, fast)",
        "language": "en",
        "target_seconds": 12,
        "min_seconds": 6,
        "max_seconds": 30,
        "resolution": [320, 180],
        "fps": 15,
        "tts_voice": {"espeak": "en-us", "rate": 220},
        "structure": {"hook": 2, "problem": 3, "lesson_steps": [1, 2], "tool": 3, "cta": 2},
        "cta_product": "the test product",
        "disclosures": ["Test disclosure."],
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def get_preset(name: str) -> dict:
    if name not in PRESETS:
        raise KeyError(f"Unknown preset '{name}'. Available: {', '.join(PRESETS)}")
    p = _merge(_BASE, PRESETS[name])
    p["id"] = name
    return p


def list_presets() -> list[dict]:
    return [{"id": k, "label": v.get("label", k)} for k, v in PRESETS.items()]


def low_resource(preset: dict) -> dict:
    """Variant for modest CPUs (e.g. Core i5 laptop): 720p, no Ken Burns."""
    p = copy.deepcopy(preset)
    w, h = p["resolution"]
    if w > 1280:
        p["resolution"] = [1280, 720] if w >= h else [720, 1280]
    p["low_resource"] = True
    return p
