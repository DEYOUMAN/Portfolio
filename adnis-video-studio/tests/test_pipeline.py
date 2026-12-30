import json
import time

import httpx
import pytest

from adnis_studio.pipeline import ApprovalRequired, JobError, JobStore
from adnis_studio.wordpress import WordPressClient, WordPressError

from .conftest import SAMPLE


@pytest.fixture
def job(settings):
    settings.tts_engine = "none"  # publishable test voice (espeak blocks approval, see below)
    store = JobStore(settings)
    return store.create_from_input(preset="smoke-test", rights_basis="owned", confirmed_by="tester", file=SAMPLE)


def test_rights_required(settings):
    store = JobStore(settings)
    with pytest.raises(JobError):
        store.create_from_input(preset="smoke-test", rights_basis="owned", confirmed_by=" ", file=SAMPLE)
    with pytest.raises(JobError):
        store.create_from_input(preset="smoke-test", rights_basis="scraped", confirmed_by="x", file=SAMPLE)


def test_full_pipeline_resume_approval_and_wordpress(job):
    from adnis_studio.ffmpeg import probe
    st = job.run_all()
    assert st["status"] == "awaiting_approval"
    out = job.outputs()
    for key in ("video", "short", "srt", "thumbnail", "metadata", "wordpress", "cost"):
        assert key in out, key
    info = probe(job.dir / out["video"])
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (320, 180)
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    sv = next(s for s in probe(job.dir / out["short"])["streams"] if s["codec_type"] == "video")
    assert (sv["width"], sv["height"]) == (180, 320)
    yt = json.loads((job.dir / out["metadata"]).read_text())
    assert yt["privacy_status"] == "private" and yt["contains_synthetic_media"]
    assert "Test disclosure." in yt["description"]
    cost = json.loads((job.dir / out["cost"]).read_text())
    assert cost["total_cost_usd"] == 0

    # Resume: re-rendering reuses every cached segment
    seg = next((job.dir / "render" / "long").glob("seg-*.mp4"))
    mtime = seg.stat().st_mtime
    time.sleep(0.05)
    job.render("long")
    assert seg.stat().st_mtime == mtime

    # WordPress needs approval first
    with pytest.raises(ApprovalRequired):
        job.push_wordpress(client=object())
    job.approve("Aissata", "ok")
    assert job.state["approval"]["approved"]

    posts = []

    def handler(req):
        path = req.url.path
        if path.endswith("/media") and req.method == "POST":
            return httpx.Response(201, json={"id": 7})
        if "/media/" in path:
            return httpx.Response(200, json={"id": 7})
        if path.endswith("/tags") and req.method == "GET":
            return httpx.Response(200, json=[])
        if path.endswith("/tags"):
            return httpx.Response(201, json={"id": 3, "name": json.loads(req.content)["name"]})
        if path.endswith("/posts") and req.method == "POST":
            body = json.loads(req.content)
            posts.append(body)
            return httpx.Response(201, json={"id": 99, "status": body["status"], "link": "https://x/?p=99"})
        if path.endswith("/posts/99") and req.method == "GET":
            return httpx.Response(200, json={"id": 99, "status": "publish"})
        return httpx.Response(404)

    wp = WordPressClient("https://site.test", "u", "abcd efgh", job.ledger,
                         client=httpx.Client(transport=httpx.MockTransport(handler)))
    res = job.push_wordpress(client=wp)
    assert res["post_id"] == 99 and res["status"] == "draft"
    assert posts[0]["status"] == "draft" and posts[0]["featured_media"] == 7
    assert "VIDEO PLACEHOLDER" in posts[0]["content"]
    # The post was published by a human meanwhile: the studio must refuse to touch it
    with pytest.raises(WordPressError, match="not a draft"):
        job.push_wordpress(client=wp)


def test_edit_storyboard_invalidates_approval_and_keeps_assets(job):
    job.run_all(include_short=False)
    job.approve("A")
    sb = job.storyboard
    sb["scenes"][2]["narration"] = "A completely new narration for this scene, written by the editor."
    job.save_storyboard(sb)
    assert not job.state["approval"]["approved"]
    assert "video" not in job.outputs()
    assert job.storyboard["generator"].endswith("+edited")


def test_replace_asset_with_upload(job, tmp_path):
    from PIL import Image
    job.generate_storyboard("offline")
    job.fetch_media()
    img = tmp_path / "own.png"
    Image.new("RGB", (100, 60), (200, 0, 0)).save(img)
    a = job.replace_asset("s02", upload=img, original_name="own.png")
    assert a["provider"] == "library" and a["pinned"]
    job.save_storyboard(job.storyboard)  # pinned assets survive storyboard saves
    assert job.state["assets"]["s02"]["provider"] == "library"


def test_quota_mode_gemini_sets_waiting(settings):
    from adnis_studio.scriptgen import QuotaUnavailable
    settings.gemini_api_key = ""
    store = JobStore(settings)
    j = store.create_from_input(preset="smoke-test", rights_basis="owned", confirmed_by="t", file=SAMPLE)
    with pytest.raises(QuotaUnavailable):
        j.generate_storyboard("gemini")
    assert j.state["status"] == "waiting_quota"


def test_robotic_espeak_voice_cannot_be_approved(settings):
    import shutil
    if not shutil.which("espeak-ng"):
        pytest.skip("espeak-ng not installed")
    settings.tts_engine = "espeak"
    job = JobStore(settings).create_from_input(preset="smoke-test", rights_basis="owned", confirmed_by="t", file=SAMPLE)
    job.run_all(include_short=False)
    assert job.robotic_scenes()
    with pytest.raises(JobError, match="robotique"):
        job.approve("A")
    job.set_voice("none")
    job.narrate()
    job.render("long")
    assert not job.robotic_scenes()
    job.approve("A")
    assert job.state["approval"]["approved"]
