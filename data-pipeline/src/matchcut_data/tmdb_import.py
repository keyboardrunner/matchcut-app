"""Resumable TMDB movie catalog staging importer.

Uses only the Python standard library. No scraping, review collection, LLM calls,
or production database writes are performed by this command.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "https://api.themoviedb.org/3"
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class TMDBError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def request_json(path: str, params: dict[str, Any], token: str, timeout: int = 30) -> dict[str, Any]:
    query = urlencode(params)
    url = f"{API_BASE}{path}?{query}" if query else f"{API_BASE}{path}"
    request = Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "MatchcutDataPipeline/0.1",
    })
    for attempt in range(6):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code == 429 or 500 <= exc.code < 600:
                retry_after = exc.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else min(60.0, 2**attempt + random.random())
                if attempt == 5:
                    raise TMDBError(f"TMDB HTTP {exc.code} after retries") from exc
                time.sleep(delay)
                continue
            body = exc.read().decode("utf-8", errors="replace")[:500]
            raise TMDBError(f"TMDB HTTP {exc.code}: {body}") from exc
        except (URLError, TimeoutError) as exc:
            if attempt == 5:
                raise TMDBError(f"TMDB request failed after retries: {exc}") from exc
            time.sleep(min(60.0, 2**attempt + random.random()))
    raise TMDBError("Request retry loop exited unexpectedly")


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")


def load_seen(path: Path) -> set[int]:
    if not path.exists():
        return set()
    return {int(line.strip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip().isdigit()}


def save_seen(path: Path, seen: set[int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text("\n".join(str(value) for value in sorted(seen)) + "\n", encoding="utf-8")
    temp.replace(path)


def normalize_movie(discover: dict[str, Any], details: dict[str, Any]) -> dict[str, Any]:
    credits = details.get("credits") or {}
    crew = credits.get("crew") or []
    cast = credits.get("cast") or []
    keyword_payload = details.get("keywords") or {}
    keywords = keyword_payload.get("keywords") or keyword_payload.get("results") or []
    release_date = details.get("release_date") or discover.get("release_date") or None
    try:
        release_year = int(release_date[:4]) if release_date and len(release_date) >= 4 else None
    except (TypeError, ValueError):
        release_year = None

    movie_id = details.get("id") or discover.get("id")
    return {
        "provider": "tmdb",
        "tmdb_id": movie_id,
        "imdb_id": details.get("imdb_id"),
        "title": details.get("title") or discover.get("title"),
        "original_title": details.get("original_title") or discover.get("original_title"),
        "release_date": release_date,
        "release_year": release_year,
        "runtime_minutes": details.get("runtime"),
        "original_language": details.get("original_language") or discover.get("original_language"),
        "production_countries": [
            {"iso_3166_1": x.get("iso_3166_1"), "name": x.get("name")}
            for x in details.get("production_countries", [])
        ],
        "genres": [{"tmdb_id": x.get("id"), "name": x.get("name")} for x in details.get("genres", [])],
        "synopsis": details.get("overview") or discover.get("overview") or None,
        "keywords": [{"tmdb_id": x.get("id"), "name": x.get("name")} for x in keywords],
        "directors": [
            {"tmdb_person_id": x.get("id"), "name": x.get("name")}
            for x in crew if x.get("job") == "Director"
        ],
        "cast": [
            {"tmdb_person_id": x.get("id"), "name": x.get("name"), "character": x.get("character"), "order": x.get("order")}
            for x in cast[:20]
        ],
        "tmdb_rating": {
            "score": details.get("vote_average", discover.get("vote_average")),
            "scale_min": 0,
            "scale_max": 10,
            "vote_count": details.get("vote_count", discover.get("vote_count")),
            "fetched_at": utc_now(),
        },
        "popularity": details.get("popularity", discover.get("popularity")),
        "poster_path": details.get("poster_path") or discover.get("poster_path"),
        "backdrop_path": details.get("backdrop_path") or discover.get("backdrop_path"),
        "source_url": f"https://www.themoviedb.org/movie/{movie_id}",
        "fetched_at": utc_now(),
    }


def allocate_year_quotas(limit: int, from_year: int, to_year: int) -> dict[int, int]:
    """Split a target evenly across every inclusive release year."""
    if limit < 0 or from_year > to_year:
        raise ValueError("Invalid limit or year range.")
    years = list(range(from_year, to_year + 1))
    base, remainder = divmod(limit, len(years))
    return {year: base + (1 if index < remainder else 0) for index, year in enumerate(years)}


# Rotating coverage targets. These are discovery lanes, not claims about
# the real-world share of films in each language, genre, or country.
TARGET_LANGUAGES = (
    "ja", "ko", "fr", "es", "de", "it", "hi", "zh", "ru", "pt",
    "tr", "ar", "pl", "sv", "da", "nl", "th", "id", "fa",
)
TARGET_GENRES = (
    18, 35, 80, 27, 99, 16, 10749, 9648, 53, 36,
    10402, 37, 10752, 14, 878, 10751, 12, 28,
)
TARGET_ORIGIN_COUNTRIES = (
    "JP", "KR", "FR", "DE", "IT", "ES", "IN", "CN", "HK", "TW",
    "BR", "MX", "AR", "GB", "CA", "AU", "SE", "DK", "NO", "PL",
    "TR", "IR", "RU", "TH", "ID", "BE", "NL", "CH", "AT", "ZA",
)


def _rotating_targets(targets: tuple[Any, ...], year_index: int, count: int) -> list[Any]:
    """Return a deterministic, wrapping window of targets for one release year."""
    if not targets or count <= 0:
        return []
    start = (year_index * count) % len(targets)
    return [targets[(start + offset) % len(targets)] for offset in range(min(count, len(targets)))]


def _split_lane_quota(total: int, lane_count: int, rotation: int) -> list[int]:
    """Split a category allocation evenly across lanes, rotating remainder slots."""
    if total <= 0 or lane_count <= 0:
        return []
    result = [total // lane_count] * lane_count
    for offset in range(total % lane_count):
        result[(rotation + offset) % lane_count] += 1
    return result


def build_year_sampling_plan(year: int, quota: int, year_index: int) -> list[tuple[str, dict[str, str], int]]:
    """Build deterministic per-year lanes for broad and multi-target discovery.

    At larger per-year quotas, each diversity dimension is spread across several
    rotating targets instead of assigning one genre/language/country to an
    entire year. Small smoke-test quotas naturally use fewer targets.
    """
    if quota <= 0:
        return []
    popularity_quota = max(1, (quota * 2) // 5)
    vote_quota = 1 if quota >= 2 else 0
    diversity_slots = max(0, quota - popularity_quota - vote_quota)
    allocations = {
        "language": diversity_slots // 3,
        "genre": diversity_slots // 3,
        "country": diversity_slots // 3,
    }
    for offset in range(diversity_slots % 3):
        allocations[("language", "genre", "country")[(year_index + offset) % 3]] += 1

    lanes: list[tuple[str, dict[str, str], int]] = [
        ("popularity", {"sort_by": "popularity.desc"}, popularity_quota),
    ]
    if vote_quota:
        lanes.append(("vote_count", {"sort_by": "vote_count.desc"}, vote_quota))

    target_specs = (
        ("language", TARGET_LANGUAGES, "with_original_language", 4),
        ("genre", TARGET_GENRES, "with_genres", 5),
        ("country", TARGET_ORIGIN_COUNTRIES, "with_origin_country", 5),
    )
    for dimension, targets, filter_name, desired_lanes in target_specs:
        allocation = allocations[dimension]
        if allocation <= 0:
            continue
        lane_count = min(desired_lanes, len(targets), allocation)
        selected = _rotating_targets(targets, year_index, lane_count)
        lane_quotas = _split_lane_quota(allocation, lane_count, year_index)
        for target, lane_quota in zip(selected, lane_quotas):
            if lane_quota:
                lanes.append((
                    dimension,
                    {"sort_by": "vote_count.desc", filter_name: str(target)},
                    lane_quota,
                ))
    return lanes


def load_year_counts(path: Path) -> dict[int, int]:
    """Count already staged records by release year for resumable imports."""
    counts: dict[int, int] = {}
    if not path.exists():
        return counts
    with path.open("r", encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                year = record.get("release_year") if isinstance(record, dict) else None
                if isinstance(year, int) and not isinstance(year, bool):
                    counts[year] = counts.get(year, 0) + 1
            except json.JSONDecodeError:
                continue
    return counts


def parse_movie_ids(value: str | None) -> list[int] | None:
    """Parse an optional comma-separated list of exact TMDB movie IDs."""
    if value is None or not value.strip():
        return None
    parts = [part.strip() for part in value.split(",")]
    if any(not part.isdigit() or int(part) <= 0 for part in parts):
        raise argparse.ArgumentTypeError("Movie IDs must be positive integers separated by commas.")
    return list(dict.fromkeys(int(part) for part in parts))


def import_movies_by_ids(
    movie_ids: list[int], *, token: str, raw_details_path: Path,
    normalized_path: Path, state_path: Path, language: str = "en-US",
    delay: float = 0.0, fetcher: Any = None,
) -> dict[str, int]:
    """Import exact movie IDs without relying on discovery sampling."""
    seen = load_seen(state_path)
    request = fetcher or request_json
    imported = 0
    skipped = 0
    for movie_id in movie_ids:
        if movie_id in seen:
            skipped += 1
            continue
        details = request(f"/movie/{movie_id}", {"language": language, "append_to_response": "credits,keywords"}, token)
        if details.get("id") != movie_id:
            raise TMDBError(f"TMDB returned an unexpected ID for requested movie {movie_id}.")
        movie = normalize_movie({}, details)
        append_jsonl(raw_details_path, {"tmdb_id": movie_id, "fetched_at": utc_now(), "response": details})
        append_jsonl(normalized_path, movie)
        seen.add(movie_id)
        save_seen(state_path, seen)
        imported += 1
        if delay > 0:
            time.sleep(delay)
    return {"imported": imported, "skipped": skipped, "total_seen": len(seen)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage a bounded TMDB feature-film catalog sample as JSONL.")
    parser.add_argument("--limit", type=int, default=100, help="Target total unique films in local checkpoint, not additional films for this run.")
    parser.add_argument("--movie-ids", type=parse_movie_ids, default=None, help="Optional comma-separated exact TMDB movie IDs; bypasses discovery sampling.")
    parser.add_argument("--from-year", type=int, default=2000)
    parser.add_argument("--to-year", type=int, default=datetime.now(timezone.utc).year)
    parser.add_argument("--language", default="en-US")
    parser.add_argument("--min-votes", type=int, default=10)
    parser.add_argument("--delay", type=float, default=0.25)
    parser.add_argument("--max-pages-per-year", type=int, default=500)
    parser.add_argument("--include-adult", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    token = os.environ.get("TMDB_API_READ_ACCESS_TOKEN", "").strip()
    if not token:
        print("Missing TMDB_API_READ_ACCESS_TOKEN.", file=sys.stderr)
        return 2
    if args.limit < 1 or args.from_year > args.to_year:
        print("Invalid limit or year range.", file=sys.stderr)
        return 2

    raw_discover = DATA_DIR / "raw/tmdb/discover.jsonl"
    raw_details = DATA_DIR / "raw/tmdb/details.jsonl"
    normalized_file = DATA_DIR / "normalized/movies.jsonl"
    state_file = DATA_DIR / "state/tmdb_seen_ids.txt"
    seen = load_seen(state_file)
    imported = 0
    calls = 0
    remaining_target = max(0, args.limit - len(seen))

    if remaining_target == 0 and not args.movie_ids:
        print(f"Target already reached: {len(seen)} unique IDs in checkpoint.")
        return 0
    year_quotas = allocate_year_quotas(args.limit, args.from_year, args.to_year)
    year_counts = load_year_counts(normalized_file)
    print(
        f"Starting stratified TMDB import; already seen IDs: {len(seen)}; "
        f"target total: {args.limit}; remaining: {remaining_target}; "
        f"year quotas: {year_quotas}."
    )
    attempted_this_run: set[int] = set()
    try:
        if args.movie_ids:
            result = import_movies_by_ids(
                args.movie_ids, token=token, raw_details_path=raw_details,
                normalized_path=normalized_file, state_path=state_file,
                language=args.language, delay=args.delay,
            )
            print(
                f"Finished exact-ID import. New films staged: {result['imported']}; "
                f"already seen: {result['skipped']}; total seen IDs: {result['total_seen']}."
            )
            print(f"Normalized output: {normalized_file}")
            return 0

        for year_index, (year, year_quota) in enumerate(year_quotas.items()):
            if imported >= remaining_target:
                break
            missing_for_year = max(0, year_quota - year_counts.get(year, 0))
            if missing_for_year == 0:
                continue

            plan = build_year_sampling_plan(year, missing_for_year, year_index)
            # If targeted lanes overlap or are exhausted, broad passes get a
            # chance to fill the remaining year quota.
            plan.extend([
                ("popularity_fallback", {"sort_by": "popularity.desc"}, missing_for_year),
                ("vote_count_fallback", {"sort_by": "vote_count.desc"}, missing_for_year),
            ])

            for lane_name, lane_params, lane_quota in plan:
                if imported >= remaining_target or year_counts.get(year, 0) >= year_quota:
                    break
                pass_added = 0
                page = 1

                while (
                    pass_added < lane_quota
                    and year_counts.get(year, 0) < year_quota
                    and imported < remaining_target
                    and page <= args.max_pages_per_year
                ):
                    params: dict[str, Any] = {
                        "language": args.language,
                        "page": page,
                        "include_adult": str(args.include_adult).lower(),
                        "include_video": "false",
                        "primary_release_date.gte": f"{year}-01-01",
                        "primary_release_date.lte": f"{year}-12-31",
                        **lane_params,
                    }
                    if args.min_votes > 0:
                        params["vote_count.gte"] = args.min_votes
                    response = request_json("/discover/movie", params, token)
                    calls += 1
                    append_jsonl(raw_discover, {"query": params, "fetched_at": utc_now(), "response": response})
                    results = response.get("results") or []
                    if not results:
                        break

                    for candidate in results:
                        if (
                            imported >= remaining_target
                            or pass_added >= lane_quota
                            or year_counts.get(year, 0) >= year_quota
                        ):
                            break
                        tmdb_id = candidate.get("id")
                        if (
                            not isinstance(tmdb_id, int)
                            or tmdb_id in seen
                            or tmdb_id in attempted_this_run
                        ):
                            continue
                        candidate_date = candidate.get("release_date") or ""
                        if not candidate_date.startswith(f"{year}-"):
                            continue

                        attempted_this_run.add(tmdb_id)
                        time.sleep(max(0.0, args.delay))
                        details = request_json(
                            f"/movie/{tmdb_id}",
                            {"language": args.language, "append_to_response": "credits,keywords"},
                            token,
                        )
                        calls += 1
                        movie = normalize_movie(candidate, details)
                        # Keep year quotas based on the canonical detail record,
                        # not just the Discover search result.
                        if movie.get("release_year") != year:
                            continue

                        append_jsonl(raw_details, {"tmdb_id": tmdb_id, "fetched_at": utc_now(), "response": details})
                        append_jsonl(normalized_file, movie)
                        seen.add(tmdb_id)
                        imported += 1
                        pass_added += 1
                        year_counts[year] = year_counts.get(year, 0) + 1
                        save_seen(state_file, seen)
                        if imported % 10 == 0:
                            print(
                                f"Staged {len(seen)}/{args.limit}; "
                                f"year {year}: {year_counts[year]}/{year_quota}; "
                                f"last lane: {lane_name}; this run added {imported}"
                            )
                        time.sleep(max(0.0, args.delay))

                    if page >= min(int(response.get("total_pages") or page), args.max_pages_per_year):
                        break
                    page += 1
                    time.sleep(max(0.0, args.delay))

            if year_counts.get(year, 0) < year_quota:
                print(
                    f"Warning: year {year} reached {year_counts.get(year, 0)}/"
                    f"{year_quota}; available TMDB results may be exhausted."
                )
        save_seen(state_file, seen)
    except KeyboardInterrupt:
        save_seen(state_file, seen)
        print("Interrupted. Checkpoint saved; rerun to continue.", file=sys.stderr)
        return 130
    except TMDBError as exc:
        save_seen(state_file, seen)
        print(str(exc), file=sys.stderr)
        return 1

    print(f"Finished. New films staged this run: {imported}; total seen IDs: {len(seen)}; API calls: {calls}.")
    print(f"Normalized output: {normalized_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
