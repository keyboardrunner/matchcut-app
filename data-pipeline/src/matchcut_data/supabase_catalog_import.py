"""Import an explicitly reviewed TMDB JSONL catalog into Supabase.

Dry-run is local and performs no network calls. Apply uses a server-only
Supabase service-role key and a transactional PostgreSQL RPC per bounded batch.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from matchcut_data.catalog_validation import validate_catalog


def load_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as source:
        for line_number, raw in enumerate(source, start=1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"Line {line_number} is not a JSON object")
            records.append(value)
    return records


def validate_import_records(records: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    for index, record in enumerate(records, start=1):
        for field in ("keywords", "directors", "cast", "genres", "production_countries"):
            value = record.get(field)
            if value is not None and not isinstance(value, list):
                errors.append(f"record {index}: {field} must be an array or null")
        for field in ("poster_path", "backdrop_path", "source_url", "imdb_id"):
            value = record.get(field)
            if value is not None and not isinstance(value, str):
                errors.append(f"record {index}: {field} must be a string or null")
        popularity = record.get("popularity")
        if popularity is not None and (
            isinstance(popularity, bool) or not isinstance(popularity, (int, float))
        ):
            errors.append(f"record {index}: popularity must be numeric or null")
        rating = record.get("tmdb_rating")
        if rating is not None and isinstance(rating, dict):
            fetched_at = rating.get("fetched_at") or record.get("fetched_at")
            if fetched_at is not None and not isinstance(fetched_at, str):
                errors.append(f"record {index}: rating fetched_at must be an ISO timestamp")
    return errors


def call_supabase_rpc(url: str, service_key: str, records: list[dict[str, Any]], timeout: int = 60) -> dict[str, Any]:
    endpoint = url.rstrip("/") + "/rest/v1/rpc/import_tmdb_catalog_batch"
    payload = json.dumps({"p_records": records}, ensure_ascii=False).encode("utf-8")
    request = Request(endpoint, data=payload, method="POST", headers={
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Prefer": "return=representation",
        "User-Agent": "MatchcutCatalogImporter/1.0",
    })
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Never include response bodies: providers may echo sensitive request data.
        raise RuntimeError(f"Supabase RPC returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Supabase RPC request failed: {type(exc).__name__}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Supabase RPC returned an unexpected response shape")
    return result


def run_import(
    input_path: Path, *, mode: str, batch_size: int = 100,
    supabase_url: str | None = None, service_key: str | None = None,
    confirm_reviewed: bool = False,
) -> dict[str, Any]:
    if mode not in {"dry-run", "apply"}:
        raise ValueError("mode must be dry-run or apply")
    if batch_size < 1 or batch_size > 250:
        raise ValueError("batch_size must be between 1 and 250")

    validation = validate_catalog(input_path)
    if validation["status"] != "passed":
        raise ValueError(f"Catalog validation failed: {validation['error_count']} error(s)")
    records = load_records(input_path)
    extra_errors = validate_import_records(records)
    if extra_errors:
        raise ValueError("Import validation failed: " + "; ".join(extra_errors[:10]))

    if mode == "dry-run":
        return {
            "status": "dry_run_passed",
            "mode": mode,
            "record_count": len(records),
            "batch_count": (len(records) + batch_size - 1) // batch_size,
            "unique_tmdb_id_count": validation["unique_tmdb_id_count"],
            "planned_tables": ["movies", "movie_external_ids", "movie_ratings", "movie_import_jobs"],
            "no_network_calls": True,
            "no_database_writes": True,
            "validation": validation,
        }

    if not confirm_reviewed:
        raise ValueError("Apply requires --confirm-reviewed after manual inspection of the source artifact")
    if not supabase_url or not service_key:
        raise ValueError("Apply requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY environment variables")
    if not supabase_url.startswith("https://"):
        raise ValueError("SUPABASE_URL must use HTTPS")

    results: list[dict[str, Any]] = []
    for start in range(0, len(records), batch_size):
        batch = records[start:start + batch_size]
        try:
            result = call_supabase_rpc(supabase_url, service_key, batch)
        except RuntimeError as exc:
            return {
                "status": "partial_failure" if results else "failed",
                "mode": mode,
                "record_count": len(records),
                "batch_count": len(results),
                "batches": results,
                "failed_batch": len(results) + 1,
                "error": str(exc),
            }
        results.append(result)
        if result.get("status") != "completed":
            return {
                "status": "partial_failure" if len(results) > 1 else "failed",
                "mode": mode,
                "record_count": len(records),
                "batch_count": len(results),
                "batches": results,
                "failed_batch": len(results),
                "error": result.get("error", "unknown database error"),
            }

    return {
        "status": "completed",
        "mode": mode,
        "record_count": len(records),
        "batch_count": len(results),
        "batches": results,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Dry-run or import an approved TMDB JSONL catalog into Supabase.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--mode", choices=("dry-run", "apply"), default="dry-run")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--confirm-reviewed", action="store_true")
    args = parser.parse_args()

    try:
        report = run_import(
            args.input,
            mode=args.mode,
            batch_size=args.batch_size,
            supabase_url=os.environ.get("SUPABASE_URL"),
            service_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY"),
            confirm_reviewed=args.confirm_reviewed,
        )
    except (ValueError, RuntimeError) as exc:
        report = {
            "status": "failed",
            "mode": args.mode,
            "error": str(exc),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "mode", "record_count", "batch_count") if key in report}, ensure_ascii=False))
    return 0 if report.get("status") in {"dry_run_passed", "completed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
