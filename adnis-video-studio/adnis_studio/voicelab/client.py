"""Main-app side of the Voice Lab: starts and talks to the isolated worker process."""
from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import threading
from pathlib import Path

from .errors import VoiceLabError, VoiceLabUnavailable
from .installer import offline_env

WORKER = Path(__file__).parent / "worker" / "voicelab_worker.py"


class WorkerClient:
    def __init__(self, python: Path, *, backend: str = "openvoice", device: str = "auto",
                 models_dir: Path | None = None, log_path: Path | None = None, timeout: float = 600,
                 extra_env: dict | None = None):
        self.python = Path(python)
        self.backend = backend
        self.device = device
        self.models_dir = Path(models_dir) if models_dir else Path(".")
        self.log_path = log_path
        self.timeout = timeout
        self.extra_env = extra_env or {}
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._next_id = 0
        self._log_fh = None

    # ------------------------------------------------------------------ process
    def _start(self) -> None:
        if not self.python.exists():
            raise VoiceLabUnavailable(
                f"Environnement Voice Lab introuvable ({self.python}). "
                "Installez-le avec : adnis-studio voicelab install")
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_fh = open(self.log_path, "a", encoding="utf-8")  # noqa: SIM115
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **self.extra_env}
        # Keep the worker from seeing the main app's site-packages / sources.
        env.pop("PYTHONPATH", None)
        self._proc = subprocess.Popen(
            [str(self.python), "-I", "-u", str(WORKER), "--backend", self.backend, "--device", self.device,
             "--models", str(self.models_dir)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log_fh or subprocess.DEVNULL,
            text=True, encoding="utf-8", env=env, cwd=str(self.models_dir) if self.models_dir.is_dir() else None)
        self._lines = queue.Queue()
        proc = self._proc

        def reader():
            for line in proc.stdout:  # type: ignore[union-attr]
                self._lines.put(line)
            self._lines.put(None)

        threading.Thread(target=reader, daemon=True).start()
        pong = self._send({"op": "ping"}, timeout=120)
        if not pong.get("loaded"):
            msg = pong.get("load_error") or "unknown error"
            self.close()
            raise VoiceLabUnavailable(f"Voice Lab indisponible : {msg}")

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _send(self, req: dict, timeout: float) -> dict:
        self._next_id += 1
        req = dict(req, id=self._next_id)
        try:
            self._proc.stdin.write(json.dumps(req) + "\n")  # type: ignore[union-attr]
            self._proc.stdin.flush()  # type: ignore[union-attr]
        except (BrokenPipeError, OSError) as exc:
            self.close()
            raise VoiceLabUnavailable("Le processus Voice Lab s'est arrêté (voir voicelab/worker.log)") from exc
        while True:
            try:
                line = self._lines.get(timeout=timeout)
            except queue.Empty:
                self.close()
                raise VoiceLabError(f"Délai dépassé ({timeout:.0f} s) pour l'opération '{req['op']}'")
            if line is None:
                self.close()
                raise VoiceLabUnavailable("Le processus Voice Lab s'est arrêté (voir voicelab/worker.log)")
            try:
                resp = json.loads(line)
            except json.JSONDecodeError:
                continue
            if resp.get("id") == req["id"]:
                return resp

    def call(self, op: str, timeout: float | None = None, **params) -> dict:
        with self._lock:
            if not self._alive():
                self._start()
            resp = self._send({"op": op, **params}, timeout or self.timeout)
        if not resp.get("ok"):
            kind = resp.get("kind")
            cls = VoiceLabUnavailable if kind in ("unavailable", "models_missing", "device") else VoiceLabError
            raise cls(resp.get("error", "erreur inconnue"))
        return resp

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.stdin.write(json.dumps({"op": "shutdown", "id": -1}) + "\n")  # type: ignore[union-attr]
                proc.stdin.flush()  # type: ignore[union-attr]
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                proc.kill()
        if self._log_fh:
            self._log_fh.close()
            self._log_fh = None


_clients: dict[tuple, WorkerClient] = {}
_clients_lock = threading.Lock()


def get_client(settings) -> WorkerClient:
    key = (str(settings.voicelab_python_path), settings.voicelab_backend, settings.voicelab_device,
           str(settings.voicelab_models_dir))
    with _clients_lock:
        c = _clients.get(key)
        if c is None:
            c = WorkerClient(settings.voicelab_python_path, backend=settings.voicelab_backend,
                             device=settings.voicelab_device, models_dir=settings.voicelab_models_dir,
                             log_path=settings.voicelab_dir / "worker.log", timeout=settings.voicelab_timeout,
                             extra_env=offline_env(settings))
            _clients[key] = c
        return c


def shutdown_all() -> None:
    with _clients_lock:
        for c in _clients.values():
            c.close()
        _clients.clear()


atexit.register(shutdown_all)


def status(settings) -> dict:
    """Cheap status for the UI/doctor. Starts the worker only if the env exists."""
    st = {"python": str(settings.voicelab_python_path), "installed": settings.voicelab_python_path.exists(),
          "backend": settings.voicelab_backend, "device_setting": settings.voicelab_device,
          "models_dir": str(settings.voicelab_models_dir), "ready": False, "error": ""}
    if not st["installed"]:
        st["error"] = "Non installé : adnis-studio voicelab install"
        return st
    try:
        info = get_client(settings).call("info", timeout=300)
        st.update({k: v for k, v in info.items() if k not in ("id", "ok")})
        st["ready"] = bool(info.get("models_ready"))
        if not st["ready"]:
            st["error"] = f"Modèles manquants : {', '.join(info.get('missing_languages', []))}"
    except VoiceLabError as exc:
        st["error"] = str(exc)
    return st
