import hashlib

import pytest

from adnis_studio.pipeline import JobError, JobStore
from adnis_studio.tts import engine_choices
from adnis_studio.voicelab.service import VoiceLab

from .conftest import SAMPLE
from .voicelab_helpers import CONSENT, fake_settings, speech_like


@pytest.fixture
def setup(settings, tmp_path):
    fake_settings(settings)
    lab = VoiceLab(settings)
    for name, f in (("Narratrice", 170), ("Kofi", 230)):
        lab.create_profile(name=name, references=[(speech_like(tmp_path / f"{name}.wav", 7, f), "r")], **CONSENT)
    store = JobStore(settings)
    job = store.create_from_input(preset="smoke-test", rights_basis="owned", confirmed_by="t", file=SAMPLE)
    yield settings, lab, job
    lab.client.close()


def test_engine_choices_list_ready_profiles(setup):
    settings, _, _ = setup
    ids = [c["id"] for c in engine_choices(settings)]
    assert ids[:2] == ["espeak", "piper"] and "voicelab:narratrice" in ids and "voicelab:kofi" in ids


def test_existing_engine_cache_key_unchanged(setup):
    settings, _, job = setup
    job.generate_storyboard("offline")
    job.narrate()
    sc = job.storyboard["scenes"][0]
    engine = settings.tts_engine
    key = hashlib.sha1(f"{engine}|{job.preset.get('tts_voice')}|{sc['narration']}".encode()).hexdigest()[:10]
    assert job.state["audio"][sc["id"]]["path"].endswith(f"{sc['id']}-{key}.wav")


def test_video_with_voicelab_narration_and_character_scene(setup):
    settings, lab, job = setup
    with pytest.raises(JobError):
        job.set_voice("voicelab:ghost")
    with pytest.raises(JobError):
        job.set_voice("kokoro-typo")
    job.set_voice("voicelab:narratrice")
    job.generate_storyboard("offline")
    sb = job.storyboard
    sb["scenes"][1]["voice"] = "kofi"
    job.save_storyboard(sb)
    assert job.storyboard["scenes"][1]["voice"] == "kofi"
    st = job.run_all(include_short=False)
    assert st["status"] == "awaiting_approval"
    audio = st["audio"]
    assert audio["s01"]["engine"] == "voicelab:narratrice"
    assert audio["s02"]["engine"] == "voicelab:kofi"
    assert st["renders"]["long"]["duration_seconds"] > 5
    old = audio["s01"]["path"]

    # Re-recording the voice (new embedding) must invalidate cached narration
    lab.library.extract_embedding("narratrice", lab.client)  # same refs -> same hash: cache kept
    job.narrate()
    assert job.state["audio"]["s01"]["path"] == old
    emb = settings.voicelab_dir / "profiles" / "narratrice" / "embedding.pth"
    emb.write_text('{"fake_embedding": "ffff0000"}')
    prof = lab.library.get("narratrice")
    prof["embedding_sha256"] = "different"
    lab.library._save(prof)
    job.narrate()
    assert job.state["audio"]["s01"]["path"] != old
