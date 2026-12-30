"""Creates the isolated Voice Lab environment: venv + torch + MeloTTS + OpenVoice + weights.

Nothing here touches the main application's environment. Re-running is safe (each step is
skipped when already done, unless --force).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .errors import VoiceLabError

WORKER_DIR = Path(__file__).parent / "worker"
MELO_URL = "https://github.com/myshell-ai/MeloTTS/archive/209145371cff8fc3bd60d7be902ea69cbdb7965a.zip"
OPENVOICE_URL = "https://github.com/myshell-ai/OpenVoice/archive/74a1d147b17a8c3092dd5430504bd83ef6c7eb23.zip"
TORCH_VERSION = "2.2.2"
TORCHAUDIO_VERSION = "2.2.2"
TORCH_INDEX = {"cpu": "https://download.pytorch.org/whl/cpu", "cuda": "https://download.pytorch.org/whl/cu121"}
SUPPORTED = ((3, 10), (3, 11))


def runtime_env(settings) -> dict[str, str]:
    """Environment for the worker and installer: caches inside the Voice Lab folder."""
    root = settings.voicelab_dir
    return {"HF_HOME": str(root / "hf"), "NLTK_DATA": str(root / "nltk"),
            "TOKENIZERS_PARALLELISM": "false", "PYTHONIOENCODING": "utf-8"}


def offline_env(settings) -> dict[str, str]:
    return {**runtime_env(settings), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}


def _version(python: str) -> tuple[int, int] | None:
    try:
        out = subprocess.run([python, "-c", "import sys;print(sys.version_info[0], sys.version_info[1])"],
                             capture_output=True, text=True, timeout=30)
        major, minor = out.stdout.split()
        return int(major), int(minor)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def find_python(explicit: str = "") -> list[str]:
    """Command prefix for a Python 3.10/3.11 interpreter."""
    if explicit:
        v = _version(explicit)
        if v not in SUPPORTED:
            raise VoiceLabError(f"{explicit} est Python {v}; Voice Lab demande Python 3.10 ou 3.11")
        return [explicit]
    candidates = ["python3.10", "python3.11"]
    if os.name == "nt":
        for ver in ("3.10", "3.11"):
            if shutil.which("py") and _version_py(ver):
                return ["py", f"-{ver}"]
    for c in candidates:
        path = shutil.which(c)
        if path and _version(path) in SUPPORTED:
            return [path]
    if _version(sys.executable) in SUPPORTED:
        return [sys.executable]
    return []


def _version_py(ver: str) -> bool:
    try:
        return subprocess.run(["py", f"-{ver}", "-c", "pass"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def detect_gpu() -> str:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return ""
    try:
        out = subprocess.run([smi, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                             timeout=20)
        return out.stdout.strip().splitlines()[0] if out.returncode == 0 and out.stdout.strip() else ""
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


class Installer:
    def __init__(self, settings, *, gpu: bool = False, python: str = "", torch_index: str = "",
                 skip_models: bool = False, force: bool = False, log: Callable[[str], None] = print):
        self.s = settings
        self.gpu = gpu
        self.python = python
        self.torch_index = torch_index
        self.skip_models = skip_models
        self.force = force
        self.log = log
        self.env_dir = settings.voicelab_dir / "env"
        self.py = settings.voicelab_python_path
        self.state_file = settings.voicelab_dir / "install.json"

    # -- helpers
    def _state(self) -> dict:
        try:
            return json.loads(self.state_file.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def _mark(self, step: str, **info) -> None:
        st = self._state()
        st[step] = info or True
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(st, indent=2))

    def _done(self, step: str) -> bool:
        return not self.force and step in self._state()

    def _run(self, cmd: list[str], what: str, env_extra: dict | None = None) -> None:
        self.log(f"→ {what}")
        env = dict(os.environ, **runtime_env(self.s), **(env_extra or {}))
        env.pop("PYTHONPATH", None)
        proc = subprocess.run(cmd, env=env)
        if proc.returncode != 0:
            raise VoiceLabError(f"Échec : {what} (code {proc.returncode}). Relancez la commande ; "
                                "les étapes déjà faites seront sautées.")

    def _pip(self, *args: str, what: str) -> None:
        self._run([str(self.py), "-m", "pip", "install", "--disable-pip-version-check", *args], what)

    # -- steps
    def create_env(self) -> None:
        if self.py.exists() and not self.force:
            self.log(f"✓ Environnement existant : {self.env_dir}")
            return
        base = find_python(self.python)
        if base:
            self._run([*base, "-m", "venv", "--clear", str(self.env_dir)], f"Création de l'environnement isolé ({base[-1]})")
        elif shutil.which("uv"):
            self._run(["uv", "venv", "--seed", "--python", "3.10", str(self.env_dir)],
                      "Création de l'environnement isolé avec uv (Python 3.10)")
        else:
            raise VoiceLabError("Python 3.10 ou 3.11 est requis pour Voice Lab (l'application principale peut rester "
                                "sur une version plus récente). Installez-le depuis python.org, ou installez uv, "
                                "ou passez --python CHEMIN.")
        self._pip("--upgrade", "pip", "setuptools<70", "wheel", what="Mise à jour de pip")

    def install_torch(self) -> None:
        if self._done("torch"):
            self.log("✓ PyTorch déjà installé")
            return
        idx = self.torch_index or TORCH_INDEX["cuda" if self.gpu else "cpu"]
        args = [f"torch=={TORCH_VERSION}", f"torchaudio=={TORCHAUDIO_VERSION}"]
        if idx != "pypi" and sys.platform != "darwin":  # macOS wheels come from PyPI (CPU/MPS)
            args += ["--index-url", idx]
        self._pip(*args, what=f"PyTorch {TORCH_VERSION} ({'GPU CUDA' if self.gpu else 'CPU'})")
        self._mark("torch", index=idx, gpu=self.gpu)

    def install_packages(self) -> None:
        if self._done("packages"):
            self.log("✓ Dépendances déjà installées")
            return
        self._pip("-r", str(WORKER_DIR / "requirements.txt"), what="Dépendances MeloTTS / OpenVoice (versions figées)")
        self._pip("--no-deps", MELO_URL, OPENVOICE_URL, what="MeloTTS + OpenVoice (commits figés, licence MIT)")
        self._mark("packages", melo=MELO_URL, openvoice=OPENVOICE_URL)

    def download_models(self) -> None:
        if self.skip_models:
            self.log("… téléchargement des modèles ignoré (--skip-models)")
            return
        if self._done("models"):
            self.log("✓ Modèles déjà téléchargés")
            return
        self._run([str(self.py), "-I", str(WORKER_DIR / "fetch_models.py"), "--models", str(self.s.voicelab_models_dir)],
                  "Téléchargement des modèles (≈ 1,5 Go, une seule fois)")
        self._mark("models", dir=str(self.s.voicelab_models_dir))

    def selftest(self) -> dict:
        env = dict(os.environ, **offline_env(self.s))
        env.pop("PYTHONPATH", None)
        proc = subprocess.run([str(self.py), "-I", str(WORKER_DIR / "selftest.py")], capture_output=True, text=True,
                              env=env, timeout=900)
        try:
            res = json.loads(proc.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            res = {"ok": False, "error": (proc.stderr or proc.stdout)[-800:]}
        return res

    def run(self) -> dict:
        gpu = detect_gpu()
        if self.gpu and not gpu:
            self.log("⚠ --gpu demandé mais aucune carte NVIDIA détectée (nvidia-smi absent) : installation CUDA quand même")
        elif gpu and not self.gpu:
            self.log(f"ℹ Carte NVIDIA détectée ({gpu}). Relancez avec --gpu --force pour l'accélération CUDA.")
        self.create_env()
        self.install_torch()
        self.install_packages()
        self.download_models()
        res = self.selftest() if not self.skip_models else {"ok": None, "skipped": True}
        if res.get("ok"):
            self.log(f"✓ Voice Lab prêt · torch {res.get('torch')} · GPU : {res.get('gpu') or 'non (CPU)'}")
        elif res.get("ok") is False:
            raise VoiceLabError(f"Vérification échouée : {res.get('error')}")
        return res
