"""Import reviewed MDBList checkpoint ratings into the canonical Supabase catalog."""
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

PROVIDER_MAP = {
    "imdb": ("imdb", "user_rating", 0, 10),
    "metacritic": ("metacritic", "critic_score", 0, 100),
    "metacriticuser": ("metacritic_user", "user_rating", 0, 10),
    "trakt": ("trakt", "user_rating", 0, 100),
    "tomatoes": ("rotten_tomatoes", "critic_score", 0, 100),
    "popcorn": ("rotten_tomatoes_popcornmeter", "audience_score", 0, 100),
    "tmdb": ("tmdb", "user_rating", 0, 100),
    "letterboxd": ("letterboxd", "user_rating", 0, 5),
    "rogerebert": ("roger_ebert", "critic_score", 0, 4),
    "myanimelist": ("myanimelist", "user_rating", 0, 10),
}


def load_checkpoint(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1 or not isinstance(payload.get("films"), dict):
        raise ValueError("Unsupported MDBList checkpoint schema.")
    return payload


def normalize_checkpoint(payload: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for key, film in payload["films"].items():
        if not isinstance(film, dict) or film.get("mdblist", {}).get("status") != "completed":
            continue
        tmdb_id = film.get("tmdb_id")
        if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0 or str(tmdb_id) != str(key):
            raise ValueError(f"Invalid TMDB identity in checkpoint entry {key}.")
        ratings = film["mdblist"].get("ratings", [])
        if not isinstance(ratings, list):
            raise ValueError(f"Invalid ratings collection for TMDB ID {tmdb_id}.")
        for rating in ratings:
            if not isinstance(rating, dict):
                raise ValueError(f"Invalid rating row for TMDB ID {tmdb_id}.")
            source = str(rating.get("provider", "")).strip().lower()
            if source not in PROVIDER_MAP:
                raise ValueError(f"Unsupported MDBList upstream provider: {source or 'empty'}.")
            provider, rating_type, scale_min, scale_max = PROVIDER_MAP[source]
            try:
                score = float(rating["score"])
                votes = rating.get("vote_count")
                votes = None if votes is None else int(votes)
                fetched_at = datetime.fromisoformat(rating["fetched_at"].replace("Z", "+00:00"))
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise ValueError(f"Invalid rating values for TMDB ID {tmdb_id} ({source}).") from exc
            if not scale_min <= score <= scale_max:
                raise ValueError(f"Rating score outside expected {source} scale for TMDB ID {tmdb_id}.")
            if votes is not None and votes < 0:
                raise ValueError(f"Negative vote count for TMDB ID {tmdb_id} ({source}).")
            raw_reference = rating.get("source_url")
            source_reference = None if raw_reference is None else str(raw_reference)
            source_url = raw_reference if isinstance(raw_reference, str) and raw_reference.startswith(("https://", "http://")) else None
            records.append({
                "tmdb_id": tmdb_id,
                "provider": provider,
                "rating_type": rating_type,
                "score": score,
                "scale_min": scale_min,
                "scale_max": scale_max,
                "vote_count": votes,
                "source_url": source_url,
                "source_reference": source_reference if source_url is None else None,
                "fetched_at": fetched_at.astimezone(timezone.utc).isoformat(),
            })
    if not records:
        raise ValueError("Checkpoint contains no completed MDBList rating observations.")
    return records


def call_supabase_rpc(url: str, key: str, records: list[dict[str, Any]], timeout: int = 60) -> dict[str, Any]:
    endpoint = url.rstrip("/") + "/rest/v1/rpc/import_mdblist_rating_batch"
    request = Request(endpoint, data=json.dumps({"p_records": records}).encode("utf-8"), method="POST", headers={
        "apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "Accept": "application/json", "Prefer": "return=representation",
        "User-Agent": "MatchcutMDBListRatingsImporter/1.0",
    })
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"Supabase MDBList RPC returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Supabase MDBList RPC request failed: {type(exc).__name__}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Supabase MDBList RPC returned an unexpected response shape.")
    return result


def run_import(
    input_path: Path, *, mode: str, batch_size: int = 100,
    supabase_url: str | None = None, service_key: str | None = None,
    confirm_reviewed: bool = False, confirm_production_write: bool = False,
) -> dict[str, Any]:
    if mode not in {"dry-run", "apply"}:
        raise ValueError("mode must be dry-run or apply.")
    if not 1 <= batch_size <= 250:
        raise ValueError("batch_size must be between 1 and 250.")
    records = normalize_checkpoint(load_checkpoint(input_path))
    if mode == "dry-run":
        return {"status": "dry_run_passed", "mode": mode, "record_count": len(records),
                "batch_count": (len(records) + batch_size - 1) // batch_size,
                "unique_tmdb_ids": len({r["tmdb_id"] for r in records}),
                "provider_counts": _provider_counts(records), "no_network_calls": True,
                "no_database_writes": True}
    if not confirm_reviewed:
        raise ValueError("Apply requires manual review confirmation.")
    if not confirm_production_write:
        raise ValueError("Apply requires explicit production-write confirmation.")
    if not supabase_url or not service_key or not supabase_url.startswith("https://"):
        raise ValueError("Apply requires HTTPS SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    results = []
    for start in range(0, len(records), batch_size):
        batch = records[start:start + batch_size]
        try:
            result = call_supabase_rpc(supabase_url, service_key, batch)
        except RuntimeError as exc:
            return {"status": "partial_failure" if results else "failed", "mode": mode,
                    "record_count": len(records), "batch_count": len(results),
                    "batches": results, "failed_batch": len(results) + 1, "error": str(exc)}
        results.append(result)
        if result.get("status") != "completed":
            return {"status": "partial_failure" if len(results) > 1 else "failed", "mode": mode,
                    "record_count": len(records), "batch_count": len(results),
                    "batches": results, "failed_batch": len(results), "error": result.get("error", "unknown database error")}
    return {"status": "completed", "mode": mode, "record_count": len(records),
            "batch_count": len(results), "provider_counts": _provider_counts(records),
            "batches": results, "completed_at": datetime.now(timezone.utc).isoformat()}


def _provider_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        provider = record["provider"]
        counts[provider] = counts.get(provider, 0) + 1
    return dict(sorted(counts.items()))


def main() -> int:
    parser = argparse.ArgumentParser(description="Import reviewed MDBList rating observations into Supabase.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--mode", choices=("dry-run", "apply"), default="dry-run")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--confirm-production-write", action="store_true")
    args = parser.parse_args()
    try:
        report = run_import(args.input, mode=args.mode, batch_size=args.batch_size,
                            supabase_url=os.environ.get("SUPABASE_URL"),
                            service_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY"),
                            confirm_reviewed=args.confirm_reviewed,
                            confirm_production_write=args.confirm_production_write)
    except (ValueError, RuntimeError) as exc:
        report = {"status": "failed", "mode": args.mode, "error": str(exc),
                  "completed_at": datetime.now(timezone.utc).isoformat()}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "mode", "record_count", "batch_count") if k in report}, ensure_ascii=False))
    return 0 if report.get("status") in {"dry_run_passed", "completed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
