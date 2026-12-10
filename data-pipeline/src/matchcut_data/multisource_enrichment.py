"""Resumable, policy-gated provider enrichment for reviewed TMDB staging rows.

The runner is intentionally not wired to a CLI or GitHub Actions workflow yet.
A caller must explicitly construct provider policies after rights review.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from matchcut_data.quota import QuotaAwareFetcher, QuotaExceededError
from matchcut_data.multisource import (
    ProviderPolicy,
    fetch_kinopoisk_film,
    fetch_mdblist_by_tmdb_id,
    normalize_kinopoisk_snapshot,
    normalize_mdblist_ratings,
)


def load_verified_kinopoisk_mapping(path: Path) -> dict[int, int]:
    """Load only explicit, manually verified TMDB ↔ Kinopoisk ID pairs."""
    mapping: dict[int, int] = {}
    if not path.exists():
        return mapping
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid mapping JSON on line {line_number}.") from exc
            if not isinstance(row, dict) or row.get("verified") is not True:
                continue
            tmdb_id, kp_id = row.get("tmdb_id"), row.get("kinopoisk_id")
            if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in (tmdb_id, kp_id)):
                raise ValueError(f"Invalid IDs in verified mapping on line {line_number}.")
            if tmdb_id in mapping and mapping[tmdb_id] != kp_id:
                raise ValueError(f"Conflicting Kinopoisk IDs for TMDB ID {tmdb_id}.")
            mapping[tmdb_id] = kp_id
    return mapping


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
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


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_resumable_enrichment(
    catalog_path: Path,
    output_path: Path,
    mapping_path: Path,
    *,
    mdblist_policy: ProviderPolicy,
    kinopoisk_policy: ProviderPolicy,
    limit: int = 100,
    mdblist_fetcher: Callable[..., dict[str, Any]] = fetch_mdblist_by_tmdb_id,
    kinopoisk_fetcher: Callable[..., dict[str, Any]] = fetch_kinopoisk_film,
) -> dict[str, Any]:
    """Enrich up to limit not-yet-completed films; output is an atomic checkpoint."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer.")
    mdblist_policy.require_fetch()
    kinopoisk_policy.require_fetch()
    mdblist_policy.require_storage("ratings")
    kinopoisk_policy.require_storage("metadata")
    kinopoisk_policy.require_storage("ratings")

    catalog = _read_jsonl(catalog_path)
    mapping = load_verified_kinopoisk_mapping(mapping_path)
    state: dict[str, Any] = {"schema_version": 1, "films": {}}
    if output_path.exists():
        state = json.loads(output_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or state.get("schema_version") != 1 or not isinstance(state.get("films"), dict):
            raise ValueError("Unsupported or invalid enrichment checkpoint.")

    processed_this_run = 0
    failed = 0
    quota_deferred = 0
    skipped = 0
    terminal = {"completed", "no_rating_observations", "no_verified_id_mapping"}
    for movie in catalog:
        if processed_this_run >= limit:
            break
        tmdb_id = movie.get("tmdb_id")
        if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0:
            skipped += 1
            continue
        key = str(tmdb_id)
        previous = state["films"].get(key, {})
        providers = dict(previous.get("providers", {}))
        touched = False

        if providers.get("mdblist", {}).get("status") not in terminal:
            try:
                payload = mdblist_fetcher(tmdb_id, mdblist_policy)
                ratings = normalize_mdblist_ratings(payload)
                providers["mdblist"] = {
                    "status": "completed" if ratings else "no_rating_observations",
                    "ratings": ratings,
                }
            except QuotaExceededError:
                quota_deferred += 1
                providers["mdblist"] = {"status": "quota_deferred"}
            except Exception as exc:
                failed += 1
                providers["mdblist"] = {"status": "failed", "error_type": type(exc).__name__}
            touched = True

        kp_id = mapping.get(tmdb_id)
        if kp_id is None:
            if providers.get("kinopoisk", {}).get("status") not in terminal:
                providers["kinopoisk"] = {"status": "no_verified_id_mapping"}
                touched = True
        elif providers.get("kinopoisk", {}).get("status") not in terminal:
            try:
                payload = kinopoisk_fetcher(kp_id, kinopoisk_policy)
                snapshot = normalize_kinopoisk_snapshot(payload)
                providers["kinopoisk"] = {"status": "completed", "snapshot": snapshot}
            except QuotaExceededError:
                quota_deferred += 1
                providers["kinopoisk"] = {"status": "quota_deferred"}
            except Exception as exc:
                failed += 1
                providers["kinopoisk"] = {"status": "failed", "error_type": type(exc).__name__}
            touched = True

        if not touched:
            continue
        status = "completed" if all(value.get("status") in terminal for value in providers.values()) else "partial"
        state["films"][key] = {"tmdb_id": tmdb_id, "status": status, "providers": providers}
        _atomic_write_json(output_path, state)
        processed_this_run += 1

    completed = sum(1 for value in state["films"].values() if value.get("status") == "completed")
    return {
        "status": "completed_with_errors" if failed else ("quota_deferred" if quota_deferred else "completed"),
        "catalog_rows": len(catalog),
        "processed_this_run": processed_this_run,
        "checkpointed_films": len(state["films"]),
        "completed_films": completed,
        "failed_provider_calls": failed,
        "quota_deferred_provider_calls": quota_deferred,
        "skipped_invalid_rows": skipped,
        "output": str(output_path),
    }


def run_quota_aware_enrichment(
    catalog_path: Path,
    output_path: Path,
    mapping_path: Path,
    ledger_path: Path,
    *,
    mdblist_policy: ProviderPolicy,
    kinopoisk_policy: ProviderPolicy,
    limit: int = 100,
    mdblist_daily_limit: int = 900,
    kinopoisk_daily_limit: int = 450,
    per_run_limit: int = 100,
    min_interval_seconds: float = 1.0,
    max_retries: int = 3,
    base_backoff_seconds: float = 2.0,
    mdblist_fetcher: Callable[..., dict[str, Any]] = fetch_mdblist_by_tmdb_id,
    kinopoisk_fetcher: Callable[..., dict[str, Any]] = fetch_kinopoisk_film,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Run resumable enrichment with durable per-provider request budgets."""
    wrapper_options: dict[str, Any] = {
        "ledger_path": ledger_path,
        "per_run_limit": per_run_limit,
        "min_interval_seconds": min_interval_seconds,
        "max_retries": max_retries,
        "base_backoff_seconds": base_backoff_seconds,
    }
    if clock is not None:
        wrapper_options["clock"] = clock
    if sleep is not None:
        wrapper_options["sleep"] = sleep

    mdblist_guard = QuotaAwareFetcher(
        mdblist_fetcher,
        provider="mdblist",
        daily_limit=mdblist_daily_limit,
        **wrapper_options,
    )
    kinopoisk_guard = QuotaAwareFetcher(
        kinopoisk_fetcher,
        provider="kinopoisk",
        daily_limit=kinopoisk_daily_limit,
        **wrapper_options,
    )
    return run_resumable_enrichment(
        catalog_path,
        output_path,
        mapping_path,
        mdblist_policy=mdblist_policy,
        kinopoisk_policy=kinopoisk_policy,
        limit=limit,
        mdblist_fetcher=mdblist_guard,
        kinopoisk_fetcher=kinopoisk_guard,
    )
