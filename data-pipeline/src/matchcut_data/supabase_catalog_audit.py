"""Read-only integrity audit for the Matchcut Supabase catalog.

Uses only PostgREST GET requests. It never writes to the database.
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

# Keep requests below common Supabase/PostgREST max-rows limits.
PAGE_SIZE = 250


def fetch_table(url: str, key: str, table: str, columns: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    total: int | None = None
    while total is None or offset < total:
        endpoint = f"{url.rstrip('/')}/rest/v1/{table}?select={columns}&limit={PAGE_SIZE}&offset={offset}"
        request = Request(endpoint, headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Prefer": "count=exact",
            "User-Agent": "MatchcutSupabaseReadOnlyAudit/1.0",
        })
        try:
            with urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
                content_range = response.headers.get("Content-Range", "")
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:1000]
            details = f"HTTP {exc.code}"
            if body:
                details += f" — {body}"
            raise RuntimeError(f"Supabase read failed for {table}: {details}") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(f"Supabase read failed for {table}: {type(exc).__name__}") from exc
        if not isinstance(payload, list):
            raise RuntimeError(f"Unexpected response for {table}")
        rows.extend(payload)
        if "/" in content_range:
            raw_total = content_range.rsplit("/", 1)[1]
            if raw_total != "*":
                total = int(raw_total)
        if not payload:
            break
        offset += len(payload)
        if total is not None:
            if offset >= total:
                break
        elif len(payload) < PAGE_SIZE:
            break
    return rows


def audit_catalog(url: str, key: str) -> dict[str, Any]:
    movies = fetch_table(url, key, "movies", "id,tmdb_id,title")
    external_ids = fetch_table(url, key, "movie_external_ids", "movie_id,provider,external_id")
    ratings = fetch_table(url, key, "movie_ratings", "movie_id,provider,rating_type,score,retrieved_via")
    jobs = fetch_table(url, key, "movie_import_jobs", "id,provider,status,requested_count,inserted_count,updated_count,failed_count,created_at")
    dna = fetch_table(url, key, "movie_dna", "movie_id,status,schema_version,generator_version")

    issues: list[str] = []
    movie_ids = {row.get("id") for row in movies}
    tmdb_ids = [row.get("tmdb_id") for row in movies if row.get("tmdb_id") is not None]
    if len(tmdb_ids) != len(set(tmdb_ids)):
        issues.append("duplicate_tmdb_ids")
    missing_identity = sum(1 for row in movies if not row.get("tmdb_id") or not (row.get("title") or "").strip())
    if missing_identity:
        issues.append("movies_missing_tmdb_id_or_title")

    external_keys = [(row.get("provider"), row.get("external_id")) for row in external_ids]
    movie_provider_keys = [(row.get("movie_id"), row.get("provider")) for row in external_ids]
    if len(external_keys) != len(set(external_keys)):
        issues.append("duplicate_provider_external_ids")
    if len(movie_provider_keys) != len(set(movie_provider_keys)):
        issues.append("multiple_external_ids_for_same_movie_provider")
    orphan_external_ids = sum(1 for row in external_ids if row.get("movie_id") not in movie_ids)
    if orphan_external_ids:
        issues.append("orphan_external_id_rows")

    orphan_ratings = sum(1 for row in ratings if row.get("movie_id") not in movie_ids)
    if orphan_ratings:
        issues.append("orphan_rating_rows")
    orphan_dna = sum(1 for row in dna if row.get("movie_id") not in movie_ids)
    if orphan_dna:
        issues.append("orphan_movie_dna_rows")

    tmdb_external_map = {
        row.get("movie_id"): row.get("external_id")
        for row in external_ids if row.get("provider") == "tmdb"
    }
    missing_tmdb_crosswalk = sum(
        1 for row in movies
        if row.get("tmdb_id") is not None and tmdb_external_map.get(row.get("id")) != str(row.get("tmdb_id"))
    )
    if missing_tmdb_crosswalk:
        issues.append("missing_or_mismatched_tmdb_external_ids")

    rating_provider_counts: dict[str, int] = {}
    rating_retrieval_counts: dict[str, int] = {}
    for row in ratings:
        provider = row.get("provider") or "unknown"
        retrieved_via = row.get("retrieved_via") or "unknown"
        rating_provider_counts[provider] = rating_provider_counts.get(provider, 0) + 1
        rating_retrieval_counts[retrieved_via] = rating_retrieval_counts.get(retrieved_via, 0) + 1

    return {
        "status": "passed" if not issues else "issues_found",
        "read_only": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "movies": len(movies),
            "external_ids": len(external_ids),
            "ratings": len(ratings),
            "rating_rows_by_provider": dict(sorted(rating_provider_counts.items())),
            "rating_rows_by_retrieval_source": dict(sorted(rating_retrieval_counts.items())),
            "import_jobs": len(jobs),
            "movie_dna": len(dna),
            "tmdb_external_ids": sum(1 for row in external_ids if row.get("provider") == "tmdb"),
            "imdb_external_ids": sum(1 for row in external_ids if row.get("provider") == "imdb"),
            "completed_import_jobs": sum(1 for row in jobs if row.get("status") == "completed"),
            "failed_import_jobs": sum(1 for row in jobs if row.get("status") == "failed"),
        },
        "integrity": {
            "movies_missing_identity": missing_identity,
            "orphan_external_ids": orphan_external_ids,
            "orphan_ratings": orphan_ratings,
            "orphan_movie_dna": orphan_dna,
            "missing_or_mismatched_tmdb_external_ids": missing_tmdb_crosswalk,
            "duplicate_tmdb_ids": len(tmdb_ids) - len(set(tmdb_ids)),
            "duplicate_provider_external_ids": len(external_keys) - len(set(external_keys)),
            "duplicate_movie_provider_external_ids": len(movie_provider_keys) - len(set(movie_provider_keys)),
        },
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only audit of the Matchcut Supabase production catalog.")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key or not url.startswith("https://"):
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (HTTPS project URL) are required")
        report = audit_catalog(url, key)
    except (ValueError, RuntimeError) as exc:
        report = {"status": "failed", "read_only": True, "error": str(exc),
                  "generated_at": datetime.now(timezone.utc).isoformat()}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return 1
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report.get("counts"),
                      "issues": report.get("issues")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
