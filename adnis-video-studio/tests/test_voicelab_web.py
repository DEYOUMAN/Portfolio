import time

import pytest
from fastapi.testclient import TestClient

from adnis_studio.voicelab.client import shutdown_all
from adnis_studio.web.app import create_app

from .conftest import SAMPLE
from .voicelab_helpers import fake_settings, speech_like


@pytest.fixture
def client(settings):
    fake_settings(settings)
    yield TestClient(create_app(settings))
    shutdown_all()


def wait_task(c, location):
    tid = location.split("task=")[1]
    for _ in range(120):
        s = c.get(f"/voicelab/tasks/{tid}").json()
        if s["status"] != "running":
            return s
        time.sleep(0.25)
    raise AssertionError("task did not finish")


def create_voice(c, tmp_path, name="Narratrice", attest=True, basis="self"):
    ref = speech_like(tmp_path / f"{name}.wav", 8)
    data = {"name": name, "consent_basis": basis, "speaker_name": "Aissata", "confirmed_by": "Aissata",
            "aliases": "Narrator", "languages": ["fr", "en"]}
    if attest:
        data["attest"] = "1"
    with open(ref, "rb") as fh:
        return c.post("/voicelab/voices", data=data, files=[("references", (ref.name, fh, "audio/wav"))],
                      follow_redirects=False)


def test_voicelab_pages_and_flow(client, tmp_path):
    c = client
    assert "Voice Lab" in c.get("/").text
    assert c.get("/voicelab").status_code == 200
    assert "Prêt" in c.get("/voicelab?check=1").text
    assert create_voice(c, tmp_path, attest=False).status_code == 400
    r = create_voice(c, tmp_path, basis="")
    assert r.status_code == 400 and "consentement" in r.json()["detail"]
    r = create_voice(c, tmp_path)
    assert r.status_code == 303 and r.headers["location"] == "/voicelab/voices/narratrice"
    page = c.get("/voicelab/voices/narratrice").text
    assert "Ma propre voix" in page and "Tester la voix" in page

    r = c.post("/voicelab/voices/narratrice/generate", data={"text": "Bonjour", "language": "fr", "speed": "1.1",
                                                               "fmt": "mp3"}, follow_redirects=False)
    assert r.status_code == 303
    fname = r.headers["location"].split("file=")[1].split("#")[0]
    assert c.get(f"/voicelab/out/generated/{fname}").status_code == 200
    assert c.get("/voicelab/out/generated/../profiles/narratrice/profile.json").status_code == 404
    assert c.get("/voicelab/voices/narratrice/file/embedding.pth").status_code == 404
    assert c.get("/voicelab/voices/narratrice/file/references/ref01.wav").status_code == 200

    r = c.post("/voicelab/voices/narratrice/update", data={"name": "Narratrice Brio", "role": "Narratrice",
               "default_speed": "1.1", "color": "#F2B134", "aliases": "Narrator",
               "languages": ["fr", "en"]}, follow_redirects=False)
    assert r.status_code == 303 and "Narratrice Brio" in c.get("/voicelab/voices/narratrice").text

    # dialogue
    chk = c.post("/voicelab/dialogue/check", data={"script": "NARRATOR [en]: Hi.\nAWA: Salut.", "language": "fr"}).json()
    assert chk["ok"] and chk["guess"]["NARRATOR"] == "narratrice" and chk["guess"]["AWA"] == ""
    r = c.post("/voicelab/dialogue/render", data={"script": "NARRATOR [en]: Hi.\nAWA: Salut.", "language": "fr",
                                                  "fmt_mp3": "1"})
    assert r.status_code == 400 and "AWA" in r.json()["detail"]
    r = c.post("/voicelab/dialogue/render", data={"script": "NARRATOR [en]: Hi.\n(pause 0.5)\nAWA: Salut.",
                                                  "language": "fr", "fmt_mp3": "1", "cast:AWA": "narratrice",
                                                  "name": "test"}, follow_redirects=False)
    s = wait_task(c, r.headers["location"])
    assert s["status"] == "done", s
    assert c.get(f"/voicelab/out/dialogues/{s['result']['folder']}/dialogue.mp3").status_code == 200
    assert "dialogue.srt" in c.get("/voicelab/dialogue").text

    # batch
    r = c.post("/voicelab/batch", data={"data": "id,voice,language,text\na,narratrice,en,Hello there\nb,narratrice,fr,Salut"},
               follow_redirects=False)
    s = wait_task(c, r.headers["location"])
    assert s["status"] == "done" and s["result"]["ok"] == 2
    assert c.get("/voicelab/out/batches/" + s["result"]["zip"].split("/")[-1]).status_code == 200
    assert c.post("/voicelab/batch", data={"data": "id,voice,language,text\na,ghost,xx,"}).status_code == 400

    # backup / restore
    z = c.get("/voicelab/backup")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    assert c.post("/voicelab/voices/narratrice/delete", data={"confirm": "nope"}).status_code == 400
    assert c.post("/voicelab/voices/narratrice/delete", data={"confirm": "narratrice"},
                  follow_redirects=False).status_code == 303
    assert c.get("/voicelab/voices/narratrice").status_code == 404
    r = c.post("/voicelab/restore", files={"file": ("b.zip", z.content, "application/zip")}, follow_redirects=False)
    assert r.status_code == 303 and c.get("/voicelab/voices/narratrice").status_code == 200


def test_job_voice_selection(client, settings, tmp_path):
    c = client
    create_voice(c, tmp_path)
    r = c.post("/jobs", data={"preset": "smoke-test", "rights_basis": "owned", "confirmed_by": "A",
                              "rights_confirm": "1", "text": SAMPLE.read_text()}, follow_redirects=False)
    job_id = r.headers["location"].rsplit("/", 1)[1]
    for _ in range(120):
        if not c.get(f"/jobs/{job_id}/status").json()["running"]:
            break
        time.sleep(0.25)
    page = c.get(f"/jobs/{job_id}").text
    assert "Voice Lab · Narratrice" in page and 'name="voice_s01"' in page
    assert c.post(f"/jobs/{job_id}/voice", data={"engine": "voicelab:ghost"}).status_code == 400
    assert c.post(f"/jobs/{job_id}/voice", data={"engine": "voicelab:narratrice"},
                  follow_redirects=False).status_code == 303
    assert 'value="voicelab:narratrice" selected' in c.get(f"/jobs/{job_id}").text
    # per-scene voice survives a storyboard save
    r = c.post(f"/jobs/{job_id}/storyboard/save", data={"voice_s02": "voicelab:narratrice"}, follow_redirects=False)
    assert r.status_code == 303
    from adnis_studio.pipeline import JobStore
    sb = JobStore(settings).get(job_id).storyboard
    assert sb["scenes"][1]["voice"] == "narratrice" and "voice" not in sb["scenes"][0]
