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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage a bounded TMDB feature-film catalog sample as JSONL.")
    parser.add_argument("--limit", type=int, default=100, help="Target total unique films in local checkpoint, not additional films for this run.")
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

    if remaining_target == 0:
        print(f"Target already reached: {len(seen)} unique IDs in checkpoint.")
        return 0
    year_quotas = allocate_year_quotas(args.limit, args.from_year, args.to_year)
    year_counts = load_year_counts(normalized_file)
    print(
        f"Starting stratified TMDB import; already seen IDs: {len(seen)}; "
        f"target total: {args.limit}; remaining: {remaining_target}; "
        f"year quotas: {year_quotas}."
    )
    try:
        for year, year_quota in year_quotas.items():
            if imported >= remaining_target:
                break
            already_in_year = year_counts.get(year, 0)
            popularity_quota = (year_quota + 1) // 2
            popularity_remaining = max(0, popularity_quota - min(already_in_year, popularity_quota))
            passes = [
                ("popularity.desc", popularity_remaining),
                ("vote_count.desc", None),
            ]

            for sort_by, configured_target in passes:
                if imported >= remaining_target:
                    break
                if sort_by == "vote_count.desc":
                    pass_target = max(0, year_quota - year_counts.get(year, 0))
                else:
                    pass_target = configured_target or 0
                pass_added = 0
                page = 1

                while pass_added < pass_target and page <= args.max_pages_per_year:
                    params: dict[str, Any] = {
                        "language": args.language,
                        "page": page,
                        "sort_by": sort_by,
                        "include_adult": str(args.include_adult).lower(),
                        "include_video": "false",
                        "primary_release_date.gte": f"{year}-01-01",
                        "primary_release_date.lte": f"{year}-12-31",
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
                        if imported >= remaining_target or pass_added >= pass_target:
                            break
                        tmdb_id = candidate.get("id")
                        if not isinstance(tmdb_id, int) or tmdb_id in seen:
                            continue
                        time.sleep(max(0.0, args.delay))
                        details = request_json(
                            f"/movie/{tmdb_id}",
                            {"language": args.language, "append_to_response": "credits,keywords"},
                            token,
                        )
                        calls += 1
                        append_jsonl(raw_details, {"tmdb_id": tmdb_id, "fetched_at": utc_now(), "response": details})
                        append_jsonl(normalized_file, normalize_movie(candidate, details))
                        seen.add(tmdb_id)
                        imported += 1
                        pass_added += 1
                        year_counts[year] = year_counts.get(year, 0) + 1
                        save_seen(state_file, seen)
                        if imported % 10 == 0:
                            print(
                                f"Staged {len(seen)}/{args.limit}; "
                                f"year {year}: {year_counts[year]}/{year_quota}; "
                                f"this run added {imported}"
                            )
                        time.sleep(max(0.0, args.delay))

                    if page >= min(int(response.get("total_pages") or page), args.max_pages_per_year):
                        break
                    page += 1
                    time.sleep(max(0.0, args.delay))

                if year_counts.get(year, 0) >= year_quota:
                    break
        save_seen(state_file, seen)
    except KeyboardInterrupt:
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
