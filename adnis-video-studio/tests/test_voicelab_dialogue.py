import json
import zipfile

import pytest

from adnis_studio.ffmpeg import probe_duration
from adnis_studio.voicelab import VoiceLabError
from adnis_studio.voicelab import batch, dialogue
from adnis_studio.voicelab.service import VoiceLab

from .voicelab_helpers import CONSENT, fake_settings, speech_like

SCRIPT = """# Episode 1
AWA [fr]: Tu as reçu la lettre ?
KOFI (speed 0.9, pause 0.6): Oui. Je ne l'ai pas encore ouverte.
(pause 1)
Narrator [en] (vitesse 1,2): Two weeks earlier...
"""


@pytest.fixture
def lab(settings, tmp_path):
    lab = VoiceLab(fake_settings(settings))
    for i, (name, alias) in enumerate((("Awa", ""), ("Kofi Mensah", "Kofi"), ("Narratrice", "Narrator"))):
        ref = speech_like(tmp_path / f"r{i}.wav", 7, 150 + 40 * i)
        lab.create_profile(name=name, references=[(ref, "r.wav")], aliases=[alias] if alias else [], **CONSENT)
    yield lab
    lab.client.close()


def test_parse_script():
    items = dialogue.parse(SCRIPT, "fr")
    lines = [i for i in items if i["kind"] == "line"]
    assert [l["character"] for l in lines] == ["AWA", "KOFI", "Narrator"]
    assert [l["language"] for l in lines] == ["fr", "fr", "en"]
    assert lines[1]["speed"] == 0.9 and lines[1]["pause_after"] == 0.6
    assert lines[2]["speed"] == 1.2
    assert items[2] == {"kind": "pause", "seconds": 1.0, "line_no": 4}


def test_parse_errors_are_precise():
    with pytest.raises(VoiceLabError) as e:
        dialogue.parse("AWA [de]: Hallo\njust text\nKOFI (speed 3): hi", "fr")
    msg = str(e.value)
    assert "ligne 1" in msg and "ligne 2" in msg and "ligne 3" in msg
    with pytest.raises(VoiceLabError, match="aucune réplique"):
        dialogue.parse("# nothing\n(pause 1)")


def test_cast_resolution(lab):
    items = dialogue.parse(SCRIPT)
    cast = dialogue.resolve_cast(items, lab.library)
    assert cast == {"AWA": "awa", "KOFI": "kofi-mensah", "Narrator": "narratrice"}
    assert dialogue.resolve_cast(items, lab.library, {"AWA": "kofi-mensah"})["AWA"] == "kofi-mensah"
    with pytest.raises(VoiceLabError, match="ZED"):
        dialogue.resolve_cast(dialogue.parse("ZED: hello"), lab.library)


def test_render_dialogue(lab, tmp_path):
    items = dialogue.parse(SCRIPT)
    cast = dialogue.resolve_cast(items, lab.library)
    seen = []
    res = dialogue.render(lab, items, cast, tmp_path / "out", name="ep1", progress=lambda d, t: seen.append((d, t)))
    assert res["lines"] == 3 and seen[-1] == (3, 3)
    t = res["timings"]
    assert t[0]["start"] == 0 and t[1]["start"] > t[0]["end"] and t[2]["start"] >= t[1]["end"] + 1.6
    assert abs(probe_duration(tmp_path / "out" / "ep1.wav") - res["duration"]) < 0.3
    assert (tmp_path / "out" / "ep1.mp3").is_file()
    assert "KOFI: Oui." in (tmp_path / "out" / "ep1.srt").read_text()
    assert json.loads((tmp_path / "out" / "ep1.json").read_text())["cast"]["AWA"] == "awa"
    assert not list((tmp_path / "out").glob(".ep1-parts"))


def test_batch_csv(lab, tmp_path):
    csv_text = "id;voice;language;text;speed;format\nintro;Narrator;en;Welcome back.;1.1;mp3\n" \
               "fr01;awa;fr;Bonjour à toutes et à tous.;;wav\n"
    rows = batch.load_rows(csv_text)
    res = batch.run_batch(lab, rows, tmp_path / "lot1")
    assert res["ok"] == 2 and res["failed"] == 0
    assert (tmp_path / "lot1" / "intro.mp3").is_file() and (tmp_path / "lot1" / "fr01.wav").is_file()
    with zipfile.ZipFile(res["zip"]) as z:
        assert sorted(z.namelist()) == ["fr01.wav", "intro.mp3", "report.json"]


def test_batch_validation_before_generation(lab, tmp_path):
    rows = batch.load_rows(json.dumps([{"id": "a", "voice": "ghost", "language": "de", "text": ""},
                                       {"id": "a", "voice": "awa", "language": "fr", "text": "ok", "speed": "9"}]))
    with pytest.raises(VoiceLabError) as e:
        batch.run_batch(lab, rows, tmp_path / "lot2")
    msg = str(e.value)
    for needle in ("ghost", "langue", "texte vide", "en double", "vitesse"):
        assert needle in msg
    assert not (tmp_path / "lot2").exists()
