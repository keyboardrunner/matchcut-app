"""Quota-aware wrapper for staging provider fetchers.

The ledger is written before each network attempt, so a crash may consume budget
without completing a request; this is intentional fail-safe accounting.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


class QuotaExceededError(RuntimeError):
    """Raised before a request when a configured request budget is exhausted."""


class QuotaAwareFetcher:
    """Wrap a two-argument provider fetcher with durable quotas and safe retries."""

    def __init__(
        self,
        fetcher: Callable[..., dict[str, Any]],
        *,
        provider: str,
        ledger_path: Path,
        daily_limit: int,
        per_run_limit: int,
        min_interval_seconds: float,
        max_retries: int = 3,
        base_backoff_seconds: float = 2.0,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not provider or daily_limit <= 0 or per_run_limit <= 0:
            raise ValueError("Provider and positive request limits are required.")
        if min_interval_seconds < 0 or max_retries < 0 or base_backoff_seconds < 0:
            raise ValueError("Timing and retry settings cannot be negative.")
        self.fetcher = fetcher
        self.provider = provider
        self.ledger_path = ledger_path
        self.daily_limit = daily_limit
        self.per_run_limit = per_run_limit
        self.min_interval_seconds = min_interval_seconds
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self.clock = clock
        self.sleep = sleep
        self.run_attempts = 0

    def _read_ledger(self) -> dict[str, Any]:
        today = datetime.fromtimestamp(self.clock(), timezone.utc).date().isoformat()
        if self.ledger_path.exists():
            try:
                ledger = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError("Quota ledger is unreadable; refusing provider calls.") from exc
            if not isinstance(ledger, dict):
                raise ValueError("Quota ledger must be a JSON object.")
        else:
            ledger = {}
        if ledger.get("utc_date") != today:
            ledger = {"schema_version": 1, "utc_date": today, "providers": {}}
        providers = ledger.setdefault("providers", {})
        if not isinstance(providers, dict):
            raise ValueError("Quota ledger providers must be an object.")
        entry = providers.setdefault(self.provider, {"attempts": 0, "last_attempt_at": None})
        if not isinstance(entry, dict) or not isinstance(entry.get("attempts"), int):
            raise ValueError("Quota ledger provider entry is invalid.")
        return ledger

    def _save_ledger(self, ledger: dict[str, Any]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.ledger_path.with_suffix(self.ledger_path.suffix + ".tmp")
        temporary.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.ledger_path)

    @staticmethod
    def _retry_delay(exc: Exception, attempt: int, base: float) -> float | None:
        status = getattr(exc, "status_code", None)
        retryable = bool(getattr(exc, "retryable", False)) or status == 429 or (isinstance(status, int) and 500 <= status <= 599)
        retry_after = getattr(exc, "retry_after_seconds", None)
        if isinstance(exc, (TimeoutError, ConnectionError)):
            retryable = True
        if not retryable:
            return None
        if isinstance(retry_after, (int, float)) and retry_after >= 0:
            return float(retry_after)
        return base * (2 ** attempt)

    def __call__(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        for retry_index in range(self.max_retries + 1):
            ledger = self._read_ledger()
            entry = ledger["providers"][self.provider]
            if entry["attempts"] >= self.daily_limit:
                raise QuotaExceededError(f"{self.provider} daily request budget exhausted.")
            if self.run_attempts >= self.per_run_limit:
                raise QuotaExceededError(f"{self.provider} per-run request budget exhausted.")
            now = self.clock()
            previous = entry.get("last_attempt_at")
            if isinstance(previous, (int, float)):
                wait = self.min_interval_seconds - (now - previous)
                if wait > 0:
                    self.sleep(wait)
                    now = self.clock()
            # Charge before the call: interruption cannot cause an uncounted retry.
            entry["attempts"] += 1
            entry["last_attempt_at"] = now
            self._save_ledger(ledger)
            self.run_attempts += 1
            try:
                return self.fetcher(*args, **kwargs)
            except Exception as exc:
                delay = self._retry_delay(exc, retry_index, self.base_backoff_seconds)
                if delay is None or retry_index >= self.max_retries:
                    raise
                self.sleep(delay)
        raise RuntimeError("Unreachable retry state.")
