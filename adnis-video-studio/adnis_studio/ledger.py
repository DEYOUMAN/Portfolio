"""Usage/cost ledger and no-spend guardrails.

Every external call is recorded (provider, operation, units, estimated cost).
Paid operations are refused unless ALLOW_PAID_APIS=true. A local daily cap
protects free-tier quotas (Gemini).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


class SpendBlocked(RuntimeError):
    """Raised when an operation would cost money and paid APIs are disabled."""


class DailyLimitReached(RuntimeError):
    """Raised when the local daily cap for a provider is reached."""


_lock = threading.Lock()


class Ledger:
    def __init__(self, path: Path, allow_paid: bool = False):
        self.path = Path(path)
        self.allow_paid = allow_paid
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, provider: str, operation: str, *, job_id: str = "", units: float = 1,
               cost_usd: float = 0.0, ok: bool = True, note: str = "") -> None:
        if cost_usd > 0 and not self.allow_paid:
            raise SpendBlocked(f"{provider}:{operation} would cost ${cost_usd:.4f}; paid APIs are disabled")
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "provider": provider, "operation": operation, "job_id": job_id,
            "units": units, "cost_usd": cost_usd, "ok": ok, "note": note,
        }
        with _lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def count_today(self, provider: str) -> int:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        return sum(1 for e in self.entries() if e["provider"] == provider and e["ts"].startswith(today))

    def check_daily(self, provider: str, limit: int) -> None:
        if limit > 0 and self.count_today(provider) >= limit:
            raise DailyLimitReached(f"Daily local limit of {limit} {provider} calls reached; try tomorrow")

    def job_report(self, job_id: str) -> dict:
        rows = [e for e in self.entries() if e.get("job_id") == job_id]
        by_provider: dict[str, dict] = {}
        for e in rows:
            p = by_provider.setdefault(e["provider"], {"calls": 0, "units": 0, "cost_usd": 0.0})
            p["calls"] += 1
            p["units"] += e.get("units", 0)
            p["cost_usd"] += e.get("cost_usd", 0.0)
        return {"job_id": job_id, "providers": by_provider,
                "total_cost_usd": round(sum(p["cost_usd"] for p in by_provider.values()), 4)}
