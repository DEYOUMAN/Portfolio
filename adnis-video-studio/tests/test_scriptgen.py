import json

import httpx
import pytest

from adnis_studio import scriptgen
from adnis_studio.presets import get_preset


def test_offline_structure(article, preset):
    sb = scriptgen.offline_storyboard(article, preset)
    sections = [s["section"] for s in sb["scenes"]]
    assert sections[0] == "hook" and sections[1] == "problem" and sections[-1] == "cta"
    assert "tool" in sections  # the article recommends ChatGPT/Gemini/Claude
    chapters = [s["chapter"] for s in sb["scenes"] if s["chapter"]]
    assert 3 <= len(chapters) <= 5
    assert all(s["search_terms"] for s in sb["scenes"])
    assert len({s["id"] for s in sb["scenes"]}) == len(sb["scenes"])
    assert 2 <= len(sb["short"]["scenes"]) <= 4
    assert sb["generator"] == "offline"
    assert sb["fact_check"] == []  # offline builder only reuses article sentences


def test_offline_french(article):
    sb = scriptgen.offline_storyboard(article, get_preset("brio-career-fr"))
    assert sb["language"] == "fr"
    assert sb["scenes"][-1]["narration"].startswith("Si cette vidéo")


def test_invented_numbers_are_flagged(article, preset):
    sb = {"scenes": [{"section": "hook", "narration": "73% of recruiters reject CVs in 6 seconds."},
                     {"section": "cta", "narration": "Get the pack."}]}
    sb = scriptgen.validate_storyboard(sb, article, preset)
    assert any("73%" in f for f in sb["fact_check"])
    assert any("below" in w for w in sb["warnings"])


def _gemini_payload(article):
    sb = {"title": "T", "youtube_title": "YT", "summary": "S", "youtube_description": "D", "tags": ["a"],
          "scenes": [{"section": "hook", "narration": "Hook line.", "on_screen_text": "Hook",
                      "search_terms": ["office"], "visual_type": "video"},
                     {"section": "lesson", "narration": "Lesson line.", "search_terms": "desk, laptop",
                      "chapter": "Step 1"},
                     {"section": "cta", "narration": "Get the pack.", "visual_type": "card"}],
          "short": {"scenes": [{"section": "hook", "narration": "Short hook."}]}, "sources": [], "fact_check": []}
    return {"candidates": [{"content": {"parts": [{"text": "```json\n" + json.dumps(sb) + "\n```"}]}}],
            "usageMetadata": {"totalTokenCount": 1234}}


def test_gemini_success_logs_zero_cost(article, preset, ledger):
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        return httpx.Response(200, json=_gemini_payload(article))
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        sb = scriptgen.gemini_storyboard(article, preset, api_key="k", model="gemini-2.5-flash",
                                         ledger=ledger, client=c, job_id="j1")
    assert "gemini-2.5-flash:generateContent" in seen["url"]
    assert sb["generator"] == "gemini:gemini-2.5-flash"
    assert sb["scenes"][1]["search_terms"] == ["desk", "laptop"]
    assert sb["scenes"][1]["chapter"] == "Step 1"
    e = ledger.entries()[-1]
    assert e["provider"] == "gemini" and e["cost_usd"] == 0 and e["units"] == 1234


def test_gemini_quota_raises_and_never_falls_back(article, preset, ledger):
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, json={}))) as c:
        with pytest.raises(scriptgen.QuotaUnavailable):
            scriptgen.gemini_storyboard(article, preset, api_key="k", model="m", ledger=ledger, client=c)


def test_gemini_daily_cap(article, preset, ledger):
    for _ in range(2):
        ledger.record("gemini", "generateContent")
    with pytest.raises(scriptgen.QuotaUnavailable, match="Daily"):
        scriptgen.gemini_storyboard(article, preset, api_key="k", model="m", ledger=ledger, daily_limit=2)


def test_manual_script(article, preset):
    sb = scriptgen.manual_storyboard("Hook.\n\nProblem.\n\nLesson one.\n\nBuy it.", article, preset)
    assert [s["section"] for s in sb["scenes"]] == ["hook", "problem", "lesson", "cta"]


def test_paid_spend_blocked(ledger):
    from adnis_studio.ledger import SpendBlocked
    with pytest.raises(SpendBlocked):
        ledger.record("someapi", "call", cost_usd=0.01)
