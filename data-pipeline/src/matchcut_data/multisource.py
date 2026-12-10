"""Policy-gated, ephemeral adapters for MDBList and Kinopoisk.

These clients may fetch provider data for controlled diagnostics, but they do not
write files, databases, logs, or call an LLM. Persistent use is guarded separately
by explicit field-group permissions.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class ProviderError(RuntimeError):
    """Sanitized provider failure with retry metadata but no request URL."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.retryable = retryable


class ProviderPolicyError(PermissionError):
    """Raised when an operation is not allowed by the provider policy."""


@dataclass(frozen=True)
class ProviderPolicy:
    # Technical access and legal permission are deliberately independent.
    api_access_enabled: bool = False
    can_store_metadata: bool = False
    can_store_ratings: bool = False
    can_store_review_aggregates: bool = False
    can_store_review_text: bool = False
    can_process_with_llm: bool = False
    can_redistribute: bool = False

    def require_fetch(self) -> None:
        if not self.api_access_enabled:
            raise ProviderPolicyError("Provider API access is disabled by configuration.")

    def require_storage(self, field_group: str) -> None:
        allowed = {
            "metadata": self.can_store_metadata,
            "ratings": self.can_store_ratings,
            "review_aggregates": self.can_store_review_aggregates,
            "review_text": self.can_store_review_text,
        }
        if field_group not in allowed:
            raise ValueError(f"Unknown provider field group: {field_group}")
        if not allowed[field_group]:
            raise ProviderPolicyError(f"Persistent storage is not approved for {field_group}.")


@dataclass(frozen=True)
class ProviderPolicies:
    mdblist: ProviderPolicy = ProviderPolicy()
    kinopoisk: ProviderPolicy = ProviderPolicy()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    request_headers = {
        "Accept": "application/json",
        "User-Agent": "MatchcutDataPipeline/0.3",
    }
    request_headers.update(headers or {})
    request = Request(url, headers=request_headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Never include request URLs: MDBList credentials are passed in its query string.
        retry_after = None
        header = exc.headers.get("Retry-After") if exc.headers else None
        if header:
            try:
                retry_after = max(0.0, float(header))
            except ValueError:
                try:
                    retry_after = max(0.0, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    retry_after = None
        raise ProviderError(
            f"Provider returned HTTP {exc.code}.",
            status_code=exc.code,
            retry_after_seconds=retry_after,
            retryable=exc.code == 429 or 500 <= exc.code <= 599,
        ) from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ProviderError(
            f"Provider request failed: {type(exc).__name__}.",
            retryable=isinstance(exc, (URLError, TimeoutError)),
        ) from exc
    if not isinstance(payload, dict):
        raise ProviderError("Provider response must be a JSON object.")
    return payload


def fetch_mdblist_by_tmdb_id(
    tmdb_id: int,
    policy: ProviderPolicy,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Fetch one MDBList response in memory; no persistence is performed."""
    policy.require_fetch()
    if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0:
        raise ValueError("tmdb_id must be a positive integer.")
    key = (api_key or os.environ.get("MDBLIST_API_KEY", "")).strip()
    if not key:
        raise ProviderError("Missing MDBLIST_API_KEY.")
    url = f"https://api.mdblist.com/tmdb/movie/{tmdb_id}/?apikey={quote(key, safe='')}"
    return _request_json(url)


def fetch_kinopoisk_film(
    kinopoisk_id: int,
    policy: ProviderPolicy,
    api_token: str | None = None,
) -> dict[str, Any]:
    """Fetch one verified Kinopoisk ID in memory; search results are not auto-linked."""
    policy.require_fetch()
    if isinstance(kinopoisk_id, bool) or not isinstance(kinopoisk_id, int) or kinopoisk_id <= 0:
        raise ValueError("kinopoisk_id must be a positive integer.")
    token = (api_token or os.environ.get("KINOPOISK_API_TOKEN", "")).strip()
    if not token:
        raise ProviderError("Missing KINOPOISK_API_TOKEN.")
    return _request_json(
        f"https://kinopoiskapiunofficial.tech/api/v2.2/films/{kinopoisk_id}",
        headers={"X-API-KEY": token},
    )


def normalize_mdblist_ratings(payload: dict[str, Any], fetched_at: str | None = None) -> list[dict[str, Any]]:
    """Extract separate rating observations while preserving upstream identity."""
    observations: list[dict[str, Any]] = []
    ratings = payload.get("ratings")
    if not isinstance(ratings, list):
        return observations
    for item in ratings:
        if not isinstance(item, dict):
            continue
        source = item.get("source")
        value = item.get("value")
        if not isinstance(source, str) or not source.strip() or value is None:
            continue
        observations.append({
            "provider": source.strip().lower(),
            "rating_type": item.get("type") or "rating",
            "score": value,
            "scale_min": item.get("scale_min"),
            "scale_max": item.get("scale_max"),
            "vote_count": item.get("votes"),
            "source_url": item.get("url"),
            "retrieved_via": "mdblist",
            "fetched_at": fetched_at or _utc_now(),
        })
    return observations


def normalize_kinopoisk_snapshot(payload: dict[str, Any], fetched_at: str | None = None) -> dict[str, Any]:
    """Map only catalog fields and ratings; intentionally excludes review bodies."""
    timestamp = fetched_at or _utc_now()
    ratings = []
    for source, score_key, votes_key in (
        ("kinopoisk", "ratingKinopoisk", "ratingKinopoiskVoteCount"),
        ("imdb", "ratingImdb", "ratingImdbVoteCount"),
        ("film_critics", "ratingFilmCritics", "ratingFilmCriticsVoteCount"),
    ):
        score = payload.get(score_key)
        if score is not None:
            ratings.append({
                "provider": source,
                "rating_type": "rating",
                "score": score,
                "scale_min": 0,
                "scale_max": 10,
                "vote_count": payload.get(votes_key),
                "retrieved_via": "kinopoisk_unofficial_api",
                "fetched_at": timestamp,
            })
    return {
        "provider": "kinopoisk_unofficial_api",
        "kinopoisk_id": payload.get("kinopoiskId"),
        "imdb_id": payload.get("imdbId"),
        "title_ru": payload.get("nameRu"),
        "title_original": payload.get("nameOriginal"),
        "year": payload.get("year"),
        "runtime_minutes": payload.get("filmLength"),
        "description_ru": payload.get("description"),
        "genres": [x.get("genre") for x in payload.get("genres", []) if isinstance(x, dict) and x.get("genre")],
        "countries": [x.get("country") for x in payload.get("countries", []) if isinstance(x, dict) and x.get("country")],
        "age_rating": payload.get("ratingAgeLimits"),
        "ratings": ratings,
        "fetched_at": timestamp,
        # Review text and author-identifiable data are deliberately not mapped.
    }


def require_snapshot_storage(policy: ProviderPolicy, snapshot: dict[str, Any]) -> None:
    """Fail closed before a caller writes any normalized provider snapshot."""
    policy.require_storage("metadata")
    if snapshot.get("ratings"):
        policy.require_storage("ratings")
