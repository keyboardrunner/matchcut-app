"""Bounded Kinopoisk search-candidate export for offline cross-source matching.

Only minimal identifiers and title/year fields are retained. Search results are
never treated as verified mappings. Network access is isolated behind an explicit
API-access policy and quota ledger.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .multisource import ProviderPolicy, ProviderError, _request_json
from .quota import QuotaAwareFetcher, QuotaExceededError


BASE_URL = "https://kinopoiskapiunofficial.tech/api/v2.1/films/search-by-keyword"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as source:
        for line_no, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid catalog JSONL at line {line_no}.") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Catalog row {line_no} must be an object.")
            rows.append(row)
    return rows


def _positive_id(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _search_keyword(keyword: str, token: str, policy: ProviderPolicy) -> dict[str, Any]:
    policy.require_fetch()
    if not keyword.strip():
        raise ValueError("Search keyword cannot be empty.")
    url = BASE_URL + "?" + urlencode({"keyword": keyword[:120], "page": 1})
    return _request_json(url, headers={"X-API-KEY": token})


def _minimal_candidates(payload: dict[str, Any]) -> list[dict[str, Any]]:
    films = payload.get("films")
    if not isinstance(films, list):
        films = payload.get("items")
    if not isinstance(films, list):
        return []
    output = []
    seen = set()
    for item in films:
        if not isinstance(item, dict):
            continue
        kp_id = _positive_id(item.get("filmId") or item.get("kinopoiskId"))
        if kp_id is None or kp_id in seen:
            continue
        seen.add(kp_id)
        row: dict[str, Any] = {"kinopoisk_id": kp_id}
        for source, target in (
            ("nameRu", "title_ru"),
            ("nameEn", "title_original"),
            ("nameOriginal", "title_original"),
            ("name", "title"),
            ("year", "year"),
            ("imdbId", "imdb_id"),
        ):
            value = item.get(source)
            if value is not None and target not in row:
                if target == "year":
                    if isinstance(value, int) and not isinstance(value, bool):
                        row[target] = value
                elif isinstance(value, str) and value.strip():
                    row[target] = value.strip()
        output.append(row)
    return output


def export_candidates(
    catalog_rows: list[dict[str, Any]],
    *,
    token: str,
    checkpoint_path: Path,
    ledger_path: Path,
    limit: int,
    daily_limit: int = 450,
    per_run_limit: int = 100,
    min_interval_seconds: float = 2.2,
    fetcher: Any = None,
) -> dict[str, Any]:
    if not token.strip():
        raise ValueError("Kinopoisk API token is required.")
    if limit <= 0 or per_run_limit <= 0 or daily_limit <= 0:
        raise ValueError("Limits must be positive.")
    policy = ProviderPolicy(api_access_enabled=True)
    checkpoint: dict[str, Any] = {"schema_version": 1, "completed_tmdb_ids": [], "candidates": [], "errors": []}
    if checkpoint_path.exists():
        try:
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Candidate checkpoint is unreadable; refusing API calls.") from exc
        if not isinstance(checkpoint, dict) or checkpoint.get("schema_version") != 1:
            raise ValueError("Candidate checkpoint schema is invalid.")
    completed = set(checkpoint.get("completed_tmdb_ids", []))
    candidates = list(checkpoint.get("candidates", []))
    errors = list(checkpoint.get("errors", []))
    request = fetcher or (lambda keyword: _search_keyword(keyword, token, policy))
    guarded = QuotaAwareFetcher(
        request,
        provider="kinopoisk_candidate_search",
        ledger_path=ledger_path,
        daily_limit=daily_limit,
        per_run_limit=per_run_limit,
        min_interval_seconds=min_interval_seconds,
        max_retries=2,
    )
    processed = 0
    status = "completed"
    for movie in catalog_rows:
        tmdb_id = _positive_id(movie.get("tmdb_id"))
        if tmdb_id is None or tmdb_id in completed:
            continue
        if processed >= limit:
            status = "run_limit_reached"
            break
        title = movie.get("original_title") or movie.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append({"tmdb_id": tmdb_id, "error_type": "missing_search_title"})
            completed.add(tmdb_id)
            processed += 1
            continue
        try:
            payload = guarded(title.strip())
            for candidate in _minimal_candidates(payload):
                candidate["source_tmdb_id_hint"] = tmdb_id
                candidates.append(candidate)
            completed.add(tmdb_id)
            processed += 1
        except QuotaExceededError:
            status = "quota_deferred"
            break
        except Exception as exc:
            errors.append({"tmdb_id": tmdb_id, "error_type": type(exc).__name__})
            completed.add(tmdb_id)
            processed += 1
        checkpoint = {
            "schema_version": 1,
            "completed_tmdb_ids": sorted(completed),
            "candidates": candidates,
            "errors": errors,
        }
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
        temporary.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(checkpoint_path)
    checkpoint = {
        "schema_version": 1,
        "completed_tmdb_ids": sorted(completed),
        "candidates": candidates,
        "errors": errors,
    }
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    temporary.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(checkpoint_path)
    return {
        "status": status,
        "requested_limit": limit,
        "processed_this_run": processed,
        "completed_tmdb_count": len(completed),
        "candidate_row_count": len(candidates),
        "error_count": len(errors),
        "remaining_catalog_count": max(0, len(catalog_rows) - len(completed)),
        "checkpoint_path": str(checkpoint_path),
        "ledger_path": str(ledger_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export minimal Kinopoisk search candidates for manual cross-source matching.")
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--confirm-candidate-export", action="store_true")
    args = parser.parse_args()
    if not args.confirm_candidate_export:
        print("Candidate export requires explicit confirmation of API access and temporary staging of minimal candidate identifiers/title/year.", file=sys.stderr)
        return 2
    if not os.environ.get("KINOPOISK_API_TOKEN"):
        print("Missing KINOPOISK_API_TOKEN.", file=sys.stderr)
        return 2
    if not args.catalog.is_file():
        print("Catalog file does not exist.", file=sys.stderr)
        return 2
    try:
        report = export_candidates(
            _read_jsonl(args.catalog),
            token=os.environ["KINOPOISK_API_TOKEN"],
            checkpoint_path=args.checkpoint,
            ledger_path=args.ledger,
            limit=args.limit,
            per_run_limit=args.limit,
        )
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, ProviderError) as exc:
        print(f"Candidate export failed: {type(exc).__name__}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
