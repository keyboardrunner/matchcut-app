"""Command-line entry point for a bounded, policy-gated staging enrichment run."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from matchcut_data.multisource import ProviderPolicy
from matchcut_data.multisource_enrichment import (
    load_verified_kinopoisk_mapping,
    run_quota_aware_enrichment,
)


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


def _write_ordered_catalog(source: Path, destination: Path, mapping_path: Path) -> int:
    rows = _read_catalog(source)
    mapped_ids = set(load_verified_kinopoisk_mapping(mapping_path))
    # Python sorting is stable: mapped films move to the front while the original
    # TMDB sample order is preserved for every other film.
    rows.sort(key=lambda row: 0 if row.get("tmdb_id") in mapped_ids else 1)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return sum(1 for row in rows if row.get("tmdb_id") in mapped_ids)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run bounded MDBList/Kinopoisk staging enrichment.")
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--limit", type=int, choices=(1, 50, 100), default=50)
    parser.add_argument("--confirm-mdblist-ratings-storage", action="store_true")
    parser.add_argument("--confirm-kinopoisk-metadata-storage", action="store_true")
    parser.add_argument("--confirm-kinopoisk-ratings-storage", action="store_true")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    confirmations = (
        args.confirm_mdblist_ratings_storage,
        args.confirm_kinopoisk_metadata_storage,
        args.confirm_kinopoisk_ratings_storage,
    )
    if not all(confirmations):
        print("Missing explicit rights confirmations for the configured field groups.", file=sys.stderr)
        return 2
    if not args.catalog.is_file() or not args.mapping.is_file():
        print("Catalog and verified mapping files must exist.", file=sys.stderr)
        return 2
    if args.limit <= 0:
        print("Limit must be positive.", file=sys.stderr)
        return 2

    mdblist_policy = ProviderPolicy(
        api_access_enabled=True,
        can_store_ratings=True,
    )
    kinopoisk_policy = ProviderPolicy(
        api_access_enabled=True,
        can_store_metadata=True,
        can_store_ratings=True,
    )

    ordered_catalog = args.output.with_suffix(".ordered.jsonl")
    try:
        mapped_rows = _write_ordered_catalog(args.catalog, ordered_catalog, args.mapping)
        result = run_quota_aware_enrichment(
            ordered_catalog,
            args.output,
            args.mapping,
            args.ledger,
            mdblist_policy=mdblist_policy,
            kinopoisk_policy=kinopoisk_policy,
            limit=args.limit,
            mdblist_daily_limit=900,
            kinopoisk_daily_limit=450,
            per_run_limit=100,
            min_interval_seconds=1.0,
            max_retries=3,
        )
        checkpoint = json.loads(args.output.read_text(encoding="utf-8"))
        films = checkpoint.get("films", {})
        mdblist_statuses: dict[str, int] = {}
        kinopoisk_statuses: dict[str, int] = {}
        for film in films.values():
            providers = film.get("providers", {})
            for name, target in (("mdblist", mdblist_statuses), ("kinopoisk", kinopoisk_statuses)):
                status = providers.get(name, {}).get("status", "not_started")
                target[status] = target.get(status, 0) + 1
        report = {
            "schema_version": 1,
            "status": result["status"],
            "requested_limit": args.limit,
            "catalog_rows": result["catalog_rows"],
            "processed_this_run": result["processed_this_run"],
            "checkpointed_films": result["checkpointed_films"],
            "completed_films": result["completed_films"],
            "verified_mapping_rows_in_catalog": mapped_rows,
            "failed_provider_calls": result["failed_provider_calls"],
            "quota_deferred_provider_calls": result["quota_deferred_provider_calls"],
            "skipped_invalid_rows": result["skipped_invalid_rows"],
            "provider_status_counts": {
                "mdblist": mdblist_statuses,
                "kinopoisk": kinopoisk_statuses,
            },
            "scope": {
                "mdblist": ["ratings"],
                "kinopoisk": ["metadata", "ratings"],
                "excluded": ["review_text", "review_authors", "review_aggregates", "llm_processing", "redistribution"],
            },
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if result["status"] in ("completed", "quota_deferred") else 1
    except ValueError as exc:
        # ValueError messages here come from local input/checkpoint/quota validation.
        # Provider exceptions are handled inside the runner without exposing payloads.
        print(f"Enrichment failed: ValueError: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Keep unexpected exception details and provider URLs/credentials out of logs.
        print(f"Enrichment failed: {type(exc).__name__}.", file=sys.stderr)
        return 1
    finally:
        ordered_catalog.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
