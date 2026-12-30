#!/usr/bin/env python3
"""Import check run by the installer inside the Voice Lab environment (offline)."""
import json
import sys

out = {"python": sys.version.split()[0]}
try:
    import torch

    out["torch"] = torch.__version__
    out["cuda"] = torch.cuda.is_available()
    out["gpu"] = torch.cuda.get_device_name(0) if out["cuda"] else None
    from openvoice.api import ToneColorConverter  # noqa: F401
    from melo.api import TTS  # noqa: F401  (imports every Melo language, loads tokenizers)

    out["ok"] = True
except Exception as exc:  # noqa: BLE001
    out.update(ok=False, error=f"{type(exc).__name__}: {exc}")
print(json.dumps(out))
sys.exit(0 if out["ok"] else 1)
