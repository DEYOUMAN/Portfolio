import json
import zipfile

import pytest

from adnis_studio.voicelab import ConsentRequired, VoiceLabError, VoiceLabUnavailable
from adnis_studio.voicelab.backup import create_backup, inspect_backup, restore_backup
from adnis_studio.voicelab.client import WorkerClient, status
from adnis_studio.voicelab.service import VoiceLab

from .voicelab_helpers import CONSENT, fake_settings, speech_like


@pytest.fixture
def lab(settings):
    lab = VoiceLab(fake_settings(settings))
    yield lab
    lab.client.close()


@pytest.fixture
def ref(tmp_path):
    return speech_like(tmp_path / "ref.mp3", 8)


def test_missing_environment_is_reported(tmp_path):
    c = WorkerClient(tmp_path / "nope" / "python")
    with pytest.raises(VoiceLabUnavailable, match="voicelab install"):
        c.call("info")


def test_status_not_installed(settings, tmp_path):
    settings.voicelab_python = str(tmp_path / "missing-python")
    st = status(settings)
    assert not st["installed"] and not st["ready"] and "install" in st["error"]


def test_status_fake_ready(lab):
    st = status(lab.settings)
    assert st["ready"] and st["backend"] == "fake"


def test_consent_is_required(lab, ref):
    with pytest.raises(ConsentRequired):
        lab.create_profile(name="Awa", references=[(ref, "ref.mp3")], consent_basis="", speaker_name="x",
                           confirmed_by="y")
    with pytest.raises(ConsentRequired):
        lab.create_profile(name="Awa", references=[(ref, "ref.mp3")], consent_basis="written-consent",
                           speaker_name="Awa K.", confirmed_by="Aissata")
    assert lab.library.list() == []


def test_reference_too_short_cleans_up(lab, tmp_path):
    short = speech_like(tmp_path / "short.wav", 2)
    with pytest.raises(VoiceLabError, match="trop court"):
        lab.create_profile(name="Short", references=[(short, "short.wav")], **CONSENT)
    assert lab.library.list() == []


def test_bad_file_rejected(lab, tmp_path):
    bad = tmp_path / "notes.txt"
    bad.write_text("hello")
    with pytest.raises(VoiceLabError, match="non pris en charge"):
        lab.create_profile(name="Bad", references=[(bad, "notes.txt")], **CONSENT)


def test_profile_extract_and_generate_fr_en(lab, ref):
    prof = lab.create_profile(name="Narratrice Brio", references=[(ref, "ref.mp3")], role="Narratrice",
                              aliases=["Narrator"], **CONSENT)
    assert prof["slug"] == "narratrice-brio" and prof["ready"]
    assert prof["consent"]["speaker_name"] == "Aissata"
    assert prof["embedding_sha256"] and prof["warnings"]  # 8 s < 20 s recommended
    assert lab.library.find("narrator")["slug"] == prof["slug"]
    wav = lab.generate(prof["slug"], "Bonjour et bienvenue sur Brio Career.", "fr")
    mp3 = lab.generate(prof["slug"], "Welcome to Brio Career.", "en", fmt="mp3", speed=1.2)
    from adnis_studio.ffmpeg import probe
    assert probe(wav)["streams"][0]["codec_name"] == "pcm_s16le"
    assert probe(mp3)["streams"][0]["codec_name"] == "mp3"
    with pytest.raises(VoiceLabError, match="vitesse"):
        lab.generate(prof["slug"], "x", "en", speed=3)
    with pytest.raises(VoiceLabError, match="Langue"):
        lab.generate(prof["slug"], "x", "de")


def test_duplicate_names_get_unique_slugs(lab, ref):
    a = lab.create_profile(name="Awa", references=[(ref, "a")], extract=False, **CONSENT)
    b = lab.create_profile(name="Awa", references=[(ref, "a")], extract=False, **CONSENT)
    assert (a["slug"], b["slug"]) == ("awa", "awa-2")
    assert not a["ready"]
    with pytest.raises(VoiceLabError, match="empreinte"):
        lab.generate("awa", "Bonjour", "fr")


def test_backup_restore_roundtrip_and_conflicts(lab, ref, tmp_path):
    p = lab.create_profile(name="Kofi", references=[(ref, "k")], **CONSENT)
    zip_path = tmp_path / "voices.zip"
    assert create_backup(lab.library, zip_path)["profiles"] == 1
    assert inspect_backup(zip_path)["profiles"][0]["slug"] == "kofi"
    assert restore_backup(lab.library, zip_path)["skipped"] == ["kofi"]
    assert restore_backup(lab.library, zip_path, "rename")["renamed"] == {"kofi": "kofi-2"}
    lab.library.delete("kofi")
    rep = restore_backup(lab.library, zip_path)
    assert rep["restored"] == ["kofi"]
    restored = lab.library.get("kofi")
    assert restored["embedding_sha256"] == p["embedding_sha256"] and restored["ready"]
    lab.generate("kofi", "Still works after restore.", "en")


def test_restore_rejects_tampering(lab, ref, tmp_path):
    lab.create_profile(name="Kofi", references=[(ref, "k")], **CONSENT)
    good = tmp_path / "good.zip"
    create_backup(lab.library, good)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(good) as zin, zipfile.ZipFile(bad, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename.endswith("embedding.pth"):
                data = b"tampered"
            zout.writestr(item, data)
    lab.library.delete("kofi")
    with pytest.raises(VoiceLabError, match="corrompu"):
        restore_backup(lab.library, bad)
    assert not lab.library.exists("kofi")
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "adnis-voicelab-backup", "version": 1, "profiles": []}))
        z.writestr("../../escape.txt", "x")
    with pytest.raises(VoiceLabError, match="dangereux"):
        restore_backup(lab.library, evil)
    notzip = tmp_path / "x.zip"
    notzip.write_text("nope")
    with pytest.raises(VoiceLabError, match="valide"):
        restore_backup(lab.library, notzip)


def test_worker_crash_is_reported(lab, ref):
    lab.create_profile(name="Awa", references=[(ref, "a")], **CONSENT)
    lab.client._proc.kill()
    lab.client._proc.wait()
    # The client restarts the worker transparently on the next call
    assert lab.generate("awa", "Encore une fois.", "fr").is_file()


def test_cli_voicelab(settings, tmp_path, monkeypatch, capsys):
    from adnis_studio import cli
    from adnis_studio.voicelab.client import shutdown_all

    env = tmp_path / "test.env"
    env.write_text(f"ADNIS_DATA_DIR={settings.data_dir}\nVOICELAB_PYTHON={__import__('sys').executable}\n"
                   "VOICELAB_BACKEND=fake\nTTS_ENGINE=none\n")
    ref = speech_like(tmp_path / "me.wav", 8)
    base = ["--env", str(env), "voicelab"] if "--env" in cli.build_parser().format_help() else ["voicelab"]
    try:
        assert cli.main([*base, "create", "Moi", "-r", str(ref), "--consent", "self", "--speaker", "A",
                         "--confirmed-by", "A"]) == 2
        assert cli.main([*base, "create", "Moi", "-r", str(ref), "--consent", "self", "--speaker", "A",
                         "--confirmed-by", "A", "--i-have-consent", "--alias", "ME"]) == 0
        assert cli.main([*base, "status"]) == 0
        out = tmp_path / "hello.mp3"
        assert cli.main([*base, "say", "moi", "Hello", "-l", "en", "--format", "mp3", "-o", str(out)]) == 0
        assert out.is_file()
        script = tmp_path / "ep.txt"
        script.write_text("ME [fr]: Bonjour.\n(pause 0.3)\nME [en]: Hello.\n")
        assert cli.main([*base, "dialogue", str(script), "-o", str(tmp_path / "dlg")]) == 0
        assert (tmp_path / "dlg" / "ep.mp3").is_file() and (tmp_path / "dlg" / "ep.wav").is_file()
        csvf = tmp_path / "b.csv"
        csvf.write_text("id,voice,language,text\nx,moi,fr,Salut\n")
        assert cli.main([*base, "batch", str(csvf), "-o", str(tmp_path / "lot")]) == 0
        assert cli.main([*base, "backup", str(tmp_path / "bk.zip")]) == 0
        assert cli.main([*base, "restore", str(tmp_path / "bk.zip")]) == 0
        assert '"skipped": ["moi"]' in capsys.readouterr().out
        assert cli.main([*base, "list"]) == 0
    finally:
        shutdown_all()
