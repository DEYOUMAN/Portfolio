import shutil
from pathlib import Path

import pytest

from adnis_studio.config import Settings
from adnis_studio.ledger import Ledger
from adnis_studio.presets import get_preset

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "tailor-your-cv-with-ai.md"


@pytest.fixture
def settings(tmp_path):
    return Settings.load(env_file=None, data_dir=tmp_path / "data", gemini_api_key="", pixabay_api_key="",
                         pexels_api_key="", wp_url="", wp_user="", wp_app_password="", allow_paid_apis=False,
                         tts_engine="espeak" if shutil.which("espeak-ng") else "none")


@pytest.fixture
def ledger(settings):
    return Ledger(settings.ledger_path)


@pytest.fixture
def preset():
    return get_preset("brio-career-en")


@pytest.fixture
def article():
    from adnis_studio.ingest import from_file
    return from_file(SAMPLE)
