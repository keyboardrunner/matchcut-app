"""Quota-bounded Kinopoisk candidate export with detail enrichment.

Search results are only discovery hints. A candidate is never considered a
verified TMDB link until its detail record supplies independent identifiers.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .multisource import ProviderPolicy, ProviderError, _request_json
from .quota import QuotaAwareFetcher, QuotaExceededError

SEARCH_URL = "https://kinopoiskapiunofficial.tech/api/v2.1/films/search-by-keyword"
DETAIL_URL = "https://kinopoiskapiunofficial.tech/api/v2.2/films/{kinopoisk_id}"
MAX_DETAIL_CANDIDATES_PER_MOVIE = 3


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as source:
        for line_no, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Catalog JSONL is invalid at line {line_no}.") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Catalog row {line_no} must be an object.")
            rows.append(row)
    return rows


def _positive_id(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _norm_title(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _search_keyword(keyword: str, token: str, policy: ProviderPolicy) -> dict[str, Any]:
    policy.require_fetch()
    if not keyword.strip():
        raise ValueError("Search keyword cannot be empty.")
    url = SEARCH_URL + "?" + urlencode({"keyword": keyword[:120], "page": 1})
    return _request_json(url, headers={"X-API-KEY": token})


def _fetch_detail(kinopoisk_id: int, token: str, policy: ProviderPolicy) -> dict[str, Any]:
    policy.require_fetch()
    return _request_json(
        DETAIL_URL.format(kinopoisk_id=kinopoisk_id),
        headers={"X-API-KEY": token},
    )


def _minimal_candidates(payload: dict[str, Any]) -> list[dict[str, Any]]:
    films = payload.get("films")
    if not isinstance(films, list):
        films = payload.get("items")
    if not isinstance(films, list):
        return []
    output, seen = [], set()
    for item in films:
        if not isinstance(item, dict):
            continue
        kp_id = _positive_id(item.get("filmId") or item.get("kinopoiskId"))
        if kp_id is None or kp_id in seen:
            continue
        seen.add(kp_id)
        row: dict[str, Any] = {"kinopoisk_id": kp_id}
        for source, target in (
            ("nameRu", "title_ru"), ("nameEn", "title_original"),
            ("nameOriginal", "title_original"), ("name", "title"),
            ("year", "year"), ("imdbId", "imdb_id"), ("type", "type"),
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


def _detail_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Retain only compact identity evidence needed for deterministic matching."""
    def names(key: str, field: str) -> list[str]:
        values = payload.get(key)
        if not isinstance(values, list):
            return []
        return sorted({x[field].strip() for x in values if isinstance(x, dict)
                       and isinstance(x.get(field), str) and x[field].strip()})
    kp_id = _positive_id(payload.get("kinopoiskId") or payload.get("filmId"))
    year = payload.get("year")
    if isinstance(year, str) and year.strip().isdigit():
        year = int(year.strip())
    runtime = payload.get("filmLength")
    if isinstance(runtime, str) and runtime.strip().isdigit():
        runtime = int(runtime.strip())
    return {
        "kinopoisk_id": kp_id,
        "imdb_id": payload.get("imdbId") if isinstance(payload.get("imdbId"), str) else None,
        "title_ru": payload.get("nameRu") if isinstance(payload.get("nameRu"), str) else None,
        "title_original": payload.get("nameOriginal") if isinstance(payload.get("nameOriginal"), str) else None,
        "year": year if isinstance(year, int) and not isinstance(year, bool) else None,
        "runtime_minutes": runtime if isinstance(runtime, int) and not isinstance(runtime, bool) else None,
        "countries": names("countries", "country"),
        "genres": names("genres", "genre"),
        "type": payload.get("type") if isinstance(payload.get("type"), str) else None,
        "detail_status": "fetched",
        "detail_fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def _save_checkpoint(path: Path, checkpoint: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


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
    detail_fetcher: Any = None,
) -> dict[str, Any]:
    if not token.strip():
        raise ValueError("Kinopoisk API token is required.")
    if limit <= 0 or per_run_limit <= 0 or daily_limit <= 0:
        raise ValueError("Limits must be positive.")
    policy = ProviderPolicy(api_access_enabled=True)
    empty = {"schema_version": 2, "search_completed_tmdb_ids": [],
             "detail_completed_kinopoisk_ids": [], "completed_tmdb_ids": [],
             "candidates": [], "errors": []}
    checkpoint = empty
    if checkpoint_path.exists():
        try:
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Candidate checkpoint is unreadable; refusing API calls.") from exc
        if not isinstance(checkpoint, dict) or checkpoint.get("schema_version") not in (1, 2):
            raise ValueError("Candidate checkpoint schema is invalid.")
        if checkpoint.get("schema_version") == 1:
            legacy = set(checkpoint.get("completed_tmdb_ids", []))
            checkpoint = {**empty, "search_completed_tmdb_ids": sorted(legacy),
                          "candidates": list(checkpoint.get("candidates", [])),
                          "errors": list(checkpoint.get("errors", []))}
    searched = set(checkpoint.get("search_completed_tmdb_ids", []))
    detailed = set(checkpoint.get("detail_completed_kinopoisk_ids", []))
    completed = set(checkpoint.get("completed_tmdb_ids", []))
    candidates = list(checkpoint.get("candidates", []))
    errors = list(checkpoint.get("errors", []))

    def request(kind: str, value: Any) -> dict[str, Any]:
        if kind == "search":
            if fetcher is not None:
                return fetcher(value)
            return _search_keyword(value, token, policy)
        if detail_fetcher is not None:
            return detail_fetcher(value)
        return _fetch_detail(value, token, policy)

    guarded = QuotaAwareFetcher(
        request, provider="kinopoisk_candidate_search", ledger_path=ledger_path,
        daily_limit=daily_limit, per_run_limit=per_run_limit,
        min_interval_seconds=min_interval_seconds, max_retries=2,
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

        if tmdb_id not in searched:
            title = movie.get("original_title") or movie.get("title")
            if not isinstance(title, str) or not title.strip():
                errors.append({"tmdb_id": tmdb_id, "error_type": "missing_search_title"})
                searched.add(tmdb_id)
                completed.add(tmdb_id)
                processed += 1
                continue
            year = movie.get("release_year")
            query = f"{title.strip()} {year}" if isinstance(year, int) else title.strip()
            try:
                payload = guarded("search", query)
            except QuotaExceededError:
                status = "quota_deferred"
                break
            except Exception as exc:
                errors.append({"tmdb_id": tmdb_id, "error_type": type(exc).__name__})
                status = "completed_with_errors"
                _save_checkpoint(checkpoint_path, {
                    "schema_version": 2, "search_completed_tmdb_ids": sorted(searched),
                    "detail_completed_kinopoisk_ids": sorted(detailed),
                    "completed_tmdb_ids": sorted(completed), "candidates": candidates, "errors": errors})
                break
            for candidate in _minimal_candidates(payload):
                candidate["source_tmdb_id_hint"] = tmdb_id
                candidates.append(candidate)
            searched.add(tmdb_id)
            _save_checkpoint(checkpoint_path, {
                "schema_version": 2, "search_completed_tmdb_ids": sorted(searched),
                "detail_completed_kinopoisk_ids": sorted(detailed),
                "completed_tmdb_ids": sorted(completed), "candidates": candidates, "errors": errors})

        movie_titles = {_norm_title(movie.get(k)) for k in ("title", "original_title")}
        movie_titles.discard("")
        exact = []
        for candidate in candidates:
            if candidate.get("source_tmdb_id_hint") != tmdb_id:
                continue
            candidate_titles = {_norm_title(candidate.get(k)) for k in ("title", "title_ru", "title_original")}
            candidate_titles.discard("")
            if movie_titles & candidate_titles:
                exact.append(candidate)
        # Fetch detail records only for exact-title candidates. A hard cap prevents
        # broad/common titles from consuming the daily provider budget.
        shortlist = exact[:MAX_DETAIL_CANDIDATES_PER_MOVIE]
        quota_hit = False
        for candidate in shortlist:
            kp_id = _positive_id(candidate.get("kinopoisk_id"))
            if kp_id is None or kp_id in detailed:
                continue
            try:
                detail = guarded("detail", kp_id)
            except QuotaExceededError:
                quota_hit = True
                status = "quota_deferred"
                break
            except Exception as exc:
                candidate["detail_status"] = "error"
                candidate["detail_error_type"] = type(exc).__name__
                detailed.add(kp_id)
            else:
                fields = _detail_fields(detail)
                if fields.get("kinopoisk_id") != kp_id:
                    candidate["detail_status"] = "error"
                    candidate["detail_error_type"] = "kinopoisk_id_mismatch"
                    errors.append({"kinopoisk_id": kp_id, "error_type": "kinopoisk_id_mismatch"})
                else:
                    candidate.update(fields)
                detailed.add(kp_id)
            _save_checkpoint(checkpoint_path, {
                "schema_version": 2, "search_completed_tmdb_ids": sorted(searched),
                "detail_completed_kinopoisk_ids": sorted(detailed),
                "completed_tmdb_ids": sorted(completed), "candidates": candidates, "errors": errors})
        if quota_hit:
            break
        # More than the cap means the query remains explicitly ambiguous; the
        # uninspected candidates are not silently promoted.
        for candidate in exact[MAX_DETAIL_CANDIDATES_PER_MOVIE:]:
            candidate.setdefault("detail_status", "not_fetched_candidate_limit")
        completed.add(tmdb_id)
        processed += 1
        _save_checkpoint(checkpoint_path, {
            "schema_version": 2, "search_completed_tmdb_ids": sorted(searched),
            "detail_completed_kinopoisk_ids": sorted(detailed),
            "completed_tmdb_ids": sorted(completed), "candidates": candidates, "errors": errors})

    _save_checkpoint(checkpoint_path, {
        "schema_version": 2, "search_completed_tmdb_ids": sorted(searched),
        "detail_completed_kinopoisk_ids": sorted(detailed),
        "completed_tmdb_ids": sorted(completed), "candidates": candidates, "errors": errors})
    return {
        "status": status, "requested_limit": limit, "processed_this_run": processed,
        "completed_tmdb_count": len(completed), "candidate_row_count": len(candidates),
        "detail_record_count": sum(1 for row in candidates if row.get("detail_status") == "fetched"),
        "error_count": len(errors), "remaining_catalog_count": max(0, len(catalog_rows) - len(completed)),
        "checkpoint_path": str(checkpoint_path), "ledger_path": str(ledger_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Kinopoisk search candidates and compact detail evidence.")
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--confirm-candidate-export", action="store_true")
    args = parser.parse_args()
    if not args.confirm_candidate_export:
        print("Candidate export requires explicit confirmation of API access and temporary staging of minimal identity evidence.", file=sys.stderr)
        return 2
    if not os.environ.get("KINOPOISK_API_TOKEN"):
        print("Missing KINOPOISK_API_TOKEN.", file=sys.stderr)
        return 2
    if not args.catalog.is_file():
        print("Catalog file does not exist.", file=sys.stderr)
        return 2
    try:
        report = export_candidates(
            _read_jsonl(args.catalog), token=os.environ["KINOPOISK_API_TOKEN"],
            checkpoint_path=args.checkpoint, ledger_path=args.ledger, limit=args.limit,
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
