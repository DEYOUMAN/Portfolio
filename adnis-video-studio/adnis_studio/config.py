"""Settings loaded from environment variables (and an optional .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, does not override real env vars."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_daily_limit: int = 20
    pixabay_api_key: str = ""
    pexels_api_key: str = ""
    tts_engine: str = "espeak"
    piper_binary: str = "piper"
    piper_models: dict = field(default_factory=dict)
    wp_url: str = ""
    wp_user: str = ""
    wp_app_password: str = ""
    wp_seo_plugin: str = "none"
    allow_paid_apis: bool = False
    music_file: str = ""

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"

    @property
    def ledger_path(self) -> Path:
        return self.data_dir / "usage-ledger.jsonl"

    def ensure_dirs(self) -> None:
        for d in (self.jobs_dir, self.cache_dir, self.library_dir):
            d.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls, env_file: str | Path | None = ".env", **overrides) -> "Settings":
        if env_file:
            _load_dotenv(Path(env_file))
        env = os.environ
        s = cls(
            data_dir=Path(env.get("ADNIS_DATA_DIR", "./studio-data")).resolve(),
            gemini_api_key=env.get("GEMINI_API_KEY", ""),
            gemini_model=env.get("GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash",
            gemini_daily_limit=int(env.get("GEMINI_DAILY_LIMIT", "20") or 20),
            pixabay_api_key=env.get("PIXABAY_API_KEY", ""),
            pexels_api_key=env.get("PEXELS_API_KEY", ""),
            tts_engine=(env.get("TTS_ENGINE", "espeak") or "espeak").lower(),
            piper_binary=env.get("PIPER_BINARY", "piper") or "piper",
            piper_models={"en": env.get("PIPER_MODEL_EN", ""), "fr": env.get("PIPER_MODEL_FR", "")},
            wp_url=(env.get("WP_URL", "") or "").rstrip("/"),
            wp_user=env.get("WP_USER", ""),
            wp_app_password=env.get("WP_APP_PASSWORD", ""),
            wp_seo_plugin=(env.get("WP_SEO_PLUGIN", "none") or "none").lower(),
            allow_paid_apis=_bool(env.get("ALLOW_PAID_APIS"), False),
            music_file=env.get("MUSIC_FILE", ""),
        )
        for k, v in overrides.items():
            setattr(s, k, v)
        s.ensure_dirs()
        return s
