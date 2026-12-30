import time

from fastapi.testclient import TestClient

from adnis_studio.web.app import create_app

from .conftest import SAMPLE


def test_web_flow(settings):
    settings.tts_engine = "none"  # espeak is test-only and blocks approval
    app = create_app(settings)
    c = TestClient(app)
    assert c.get("/").status_code == 200
    assert c.get("/system").status_code == 200
    assert c.get("/library").status_code == 200
    # rights confirmation is mandatory
    r = c.post("/jobs", data={"preset": "smoke-test", "rights_basis": "owned", "confirmed_by": "A",
                              "text": SAMPLE.read_text()}, follow_redirects=False)
    assert r.status_code == 400
    r = c.post("/jobs", data={"preset": "smoke-test", "rights_basis": "owned", "confirmed_by": "A",
                              "rights_confirm": "1", "autorun": "1", "text": SAMPLE.read_text()},
               follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    job_id = url.rsplit("/", 1)[1]
    for _ in range(240):
        s = c.get(f"/jobs/{job_id}/status").json()
        if not s["running"]:
            break
        time.sleep(0.5)
    assert s["status"] == "awaiting_approval", s
    page = c.get(url)
    assert page.status_code == 200 and "Valider la vidéo" in page.text
    assert c.get(f"/files/{job_id}/output/video.mp4").status_code == 200
    assert c.get(f"/files/{job_id}/../../usage-ledger.jsonl").status_code == 404
    # approval requires the full checklist
    assert c.post(f"/jobs/{job_id}/approve", data={"by": "A", "checklist": ["facts"]}).status_code == 400
    r = c.post(f"/jobs/{job_id}/approve", data={"by": "A", "checklist": ["facts", "media", "audio", "disclosure", "cta"]},
               follow_redirects=False)
    assert r.status_code == 303
    # storyboard edit form round-trip
    r = c.post(f"/jobs/{job_id}/storyboard/save", data={"title": "New title", "narration_s01": "Edited hook."},
               follow_redirects=False)
    assert r.status_code == 303
    assert "New title" in c.get(url).text
