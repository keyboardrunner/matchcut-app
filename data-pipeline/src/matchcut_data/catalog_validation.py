"""Validate normalized Matchcut movie catalog JSONL files."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


def validate_catalog(input_path: Path) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen: set[int] = set()
    rows = 0
    valid_rows = 0
    field_presence: Counter[str] = Counter()
    year_distribution: Counter[str] = Counter()
    genre_distribution: Counter[str] = Counter()
    language_distribution: Counter[str] = Counter()
    country_distribution: Counter[str] = Counter()
    us_involved_records = 0
    optional_fields = (
        "original_title", "release_date", "runtime_minutes", "original_language",
        "production_countries", "genres", "synopsis", "keywords", "directors",
        "cast", "tmdb_rating", "poster_path", "backdrop_path",
    )

    if not input_path.exists() or not input_path.is_file():
        return {
            "status": "failed",
            "input": str(input_path),
            "record_count": 0,
            "valid_record_count": 0,
            "error_count": 1,
            "warning_count": 0,
            "errors": [{"line": None, "code": "input_not_found", "message": "Input JSONL file does not exist."}],
            "warnings": [],
            "field_fill_rates": {},
        }

    with input_path.open("r", encoding="utf-8") as source:
        for line_number, raw_line in enumerate(source, start=1):
            if not raw_line.strip():
                continue
            rows += 1
            try:
                movie = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                errors.append({"line": line_number, "code": "invalid_json", "message": str(exc)})
                continue
            if not isinstance(movie, dict):
                errors.append({"line": line_number, "code": "record_not_object", "message": "Each JSONL record must be an object."})
                continue

            row_error_count = len(errors)
            tmdb_id = movie.get("tmdb_id")
            if isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int) or tmdb_id <= 0:
                errors.append({"line": line_number, "code": "invalid_tmdb_id", "message": "tmdb_id must be a positive integer."})
            elif tmdb_id in seen:
                errors.append({"line": line_number, "code": "duplicate_tmdb_id", "message": f"Duplicate TMDB ID: {tmdb_id}."})
            else:
                seen.add(tmdb_id)

            if movie.get("provider") != "tmdb":
                errors.append({"line": line_number, "code": "invalid_provider", "message": "provider must be 'tmdb'."})
            if not isinstance(movie.get("title"), str) or not movie["title"].strip():
                errors.append({"line": line_number, "code": "missing_title", "message": "title must be a non-empty string."})

            release_year_value = movie.get("release_year")
            if isinstance(release_year_value, int) and not isinstance(release_year_value, bool):
                year_distribution[str(release_year_value)] += 1
            language_value = movie.get("original_language")
            if isinstance(language_value, str) and language_value:
                language_distribution[language_value] += 1
            genres_value = movie.get("genres")
            if isinstance(genres_value, list):
                for genre in genres_value:
                    if isinstance(genre, dict) and isinstance(genre.get("name"), str) and genre["name"]:
                        genre_distribution[genre["name"]] += 1
            countries_value = movie.get("production_countries")
            if isinstance(countries_value, list):
                has_us_production = False
                for country in countries_value:
                    if isinstance(country, dict):
                        country_name = country.get("name") or country.get("iso_3166_1")
                        country_code = country.get("iso_3166_1")
                        if isinstance(country_name, str) and country_name:
                            country_distribution[country_name] += 1
                        if country_code == "US" or country_name == "United States":
                            has_us_production = True
                if has_us_production:
                    us_involved_records += 1

            release_date = movie.get("release_date")
            if release_date is not None:
                try:
                    parsed_date = date.fromisoformat(release_date)
                    release_year = movie.get("release_year")
                    if release_year is not None and release_year != parsed_date.year:
                        errors.append({"line": line_number, "code": "release_year_mismatch", "message": "release_year does not match release_date."})
                except (TypeError, ValueError):
                    errors.append({"line": line_number, "code": "invalid_release_date", "message": "release_date must be an ISO 8601 date or null."})

            runtime = movie.get("runtime_minutes")
            if runtime is not None and (isinstance(runtime, bool) or not isinstance(runtime, int) or runtime <= 0):
                errors.append({"line": line_number, "code": "invalid_runtime", "message": "runtime_minutes must be a positive integer or null."})

            for field in ("genres", "keywords", "cast", "directors", "production_countries"):
                value = movie.get(field)
                if value is not None and not isinstance(value, list):
                    errors.append({"line": line_number, "code": "invalid_list_field", "message": f"{field} must be an array or null."})

            rating = movie.get("tmdb_rating")
            if rating is not None:
                if not isinstance(rating, dict):
                    errors.append({"line": line_number, "code": "invalid_rating", "message": "tmdb_rating must be an object or null."})
                else:
                    score = rating.get("score")
                    if score is not None and (
                        isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 10
                    ):
                        errors.append({"line": line_number, "code": "invalid_rating_score", "message": "TMDB rating score must be between 0 and 10."})
                    vote_count = rating.get("vote_count")
                    if vote_count is not None and (
                        isinstance(vote_count, bool) or not isinstance(vote_count, int) or vote_count < 0
                    ):
                        errors.append({"line": line_number, "code": "invalid_vote_count", "message": "TMDB vote_count must be a non-negative integer."})

            for field in optional_fields:
                if movie.get(field) not in (None, "", []):
                    field_presence[field] += 1

            if len(errors) == row_error_count:
                valid_rows += 1

    if rows == 0:
        errors.append({"line": None, "code": "empty_catalog", "message": "The input contains no movie records."})

    fill_rates = {
        field: round(count / rows, 4) if rows else 0
        for field, count in sorted(field_presence.items())
    }
    # Keep every tracked optional field in the report, including fields with zero coverage.
    for field in optional_fields:
        fill_rates.setdefault(field, 0)

    return {
        "status": "passed" if not errors else "failed",
        "input": str(input_path),
        "record_count": rows,
        "valid_record_count": valid_rows,
        "unique_tmdb_id_count": len(seen),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "field_fill_rates": fill_rates,
        "unique_year_count": len(year_distribution),
        "release_year_distribution": dict(sorted(year_distribution.items())),
        "original_language_distribution": dict(language_distribution.most_common(20)),
        "genre_distribution": dict(genre_distribution.most_common(20)),
        "production_country_distribution": dict(country_distribution.most_common(20)),
        "diversity_metrics": {
            "unique_original_language_count": len(language_distribution),
            "unique_genre_count": len(genre_distribution),
            "unique_production_country_count": len(country_distribution),
            "top_original_language_share": round(max(language_distribution.values()) / rows, 4) if rows and language_distribution else 0,
            "us_involved_production_share": round(us_involved_records / rows, 4) if rows else 0,
        },
        "validated_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a normalized Matchcut movie catalog JSONL file.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    report = validate_catalog(args.input)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "record_count", "valid_record_count", "error_count", "warning_count", "field_fill_rates")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
