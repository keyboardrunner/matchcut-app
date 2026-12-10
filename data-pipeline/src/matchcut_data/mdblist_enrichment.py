"""Resumable MDBList-only enrichment for a reviewed TMDB staging catalog."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from matchcut_data.multisource import ProviderPolicy, fetch_mdblist_by_tmdb_id, normalize_mdblist_ratings
from matchcut_data.quota import QuotaAwareFetcher, QuotaExceededError


def _read_catalog(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid catalog JSON on line {line_number}.") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Catalog row {line_number} must be an object.")
            rows.append(row)
    return rows


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_mdblist_enrichment(
    catalog_path: Path,
    checkpoint_path: Path,
    ledger_path: Path,
    *,
    policy: ProviderPolicy,
    limit: int = 100,
    daily_limit: int = 900,
    per_run_limit: int = 100,
    min_interval_seconds: float = 1.0,
    max_retries: int = 3,
    fetcher: Callable[..., dict[str, Any]] = fetch_mdblist_by_tmdb_id,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Fetch and checkpoint MDBList rating observations by exact TMDB ID."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer.")
    policy.require_fetch()
    policy.require_storage("ratings")

    catalog = _read_catalog(catalog_path)
    state: dict[str, Any] = {"schema_version": 1, "films": {}}
    if checkpoint_path.exists():
        state = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or state.get("schema_version") != 1 or not isinstance(state.get("films"), dict):
            raise ValueError("Unsupported or invalid MDBList checkpoint.")

    options: dict[str, Any] = {
        "ledger_path": ledger_path,
        "daily_limit": daily_limit,
        "per_run_limit": per_run_limit,
        "min_interval_seconds": min_interval_seconds,
        "max_retries": max_retries,
    }
    if clock is not None:
        options["clock"] = clock
    if sleep is not None:
        options["sleep"] = sleep
    guarded_fetcher = QuotaAwareFetcher(fetcher, provider="mdblist", **options)

    processed = failed = quota_deferred = skipped = 0
    terminal = {"completed", "no_rating_observations"}
    for movie in catalog:
        if processed >= limit:
            break
        tmdb_id = movie.get("tmdb_id")
        if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0:
            skipped += 1
            continue
        key = str(tmdb_id)
        previous = state["films"].get(key, {})
        provider_state = previous.get("mdblist", {})
        if provider_state.get("status") in terminal:
            continue
        try:
            payload = guarded_fetcher(tmdb_id, policy)
            ratings = normalize_mdblist_ratings(payload)
            provider_state = {
                "status": "completed" if ratings else "no_rating_observations",
                "ratings": ratings,
            }
        except QuotaExceededError:
            quota_deferred += 1
            provider_state = {"status": "quota_deferred"}
            state["films"][key] = {"tmdb_id": tmdb_id, "mdblist": provider_state}
            _atomic_write(checkpoint_path, state)
            break
        except Exception as exc:
            failed += 1
            provider_state = {"status": "failed", "error_type": type(exc).__name__}
        state["films"][key] = {"tmdb_id": tmdb_id, "mdblist": provider_state}
        _atomic_write(checkpoint_path, state)
        processed += 1

    statuses: dict[str, int] = {}
    for film in state["films"].values():
        status = film.get("mdblist", {}).get("status", "not_started")
        statuses[status] = statuses.get(status, 0) + 1
    completed = sum(statuses.get(status, 0) for status in terminal)
    return {
        "status": "completed_with_errors" if failed else ("quota_deferred" if quota_deferred else "completed"),
        "catalog_rows": len(catalog),
        "processed_this_run": processed,
        "checkpointed_films": len(state["films"]),
        "completed_films": completed,
        "failed_provider_calls": failed,
        "quota_deferred_provider_calls": quota_deferred,
        "skipped_invalid_rows": skipped,
        "provider_status_counts": statuses,
    }
