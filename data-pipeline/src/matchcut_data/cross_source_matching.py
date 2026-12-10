"""Conservative, offline cross-source candidate matching and coverage audit.

Candidate matches are never promoted to verified mappings automatically. The
input is an operator-supplied JSONL export of Kinopoisk search candidates; this
module does not scrape providers or make network requests.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL on line {line_number}.") from exc
            if not isinstance(row, dict):
                raise ValueError(f"JSONL row {line_number} must be an object.")
            rows.append(row)
    return rows


def _norm_title(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _year(row: dict[str, Any]) -> int | None:
    value = row.get("release_year")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    date_value = row.get("release_date")
    if isinstance(date_value, str) and len(date_value) >= 4 and date_value[:4].isdigit():
        return int(date_value[:4])
    value = row.get("year")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _imdb_id(row: dict[str, Any]) -> str:
    value = row.get("imdb_id")
    if not isinstance(value, str):
        return ""
    value = value.strip().lower()
    return value if re.fullmatch(r"tt\d{7,10}", value) else ""


def _positive_id(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def build_candidate_crosswalk(
    catalog_rows: list[dict[str, Any]],
    provider_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Match provider candidates to TMDB rows; all outputs require human review."""
    by_imdb: dict[str, list[dict[str, Any]]] = {}
    by_title_year: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for movie in catalog_rows:
        imdb = _imdb_id(movie)
        if imdb:
            by_imdb.setdefault(imdb, []).append(movie)
        year = _year(movie)
        if year is not None:
            for field in ("title", "original_title"):
                title = _norm_title(movie.get(field))
                if title:
                    by_title_year.setdefault((title, year), []).append(movie)

    output: list[dict[str, Any]] = []
    rejected = Counter()
    for candidate in provider_candidates:
        kp_id = _positive_id(candidate.get("kinopoisk_id"))
        if kp_id is None:
            rejected["invalid_kinopoisk_id"] += 1
            continue
        imdb = _imdb_id(candidate)
        matches: list[dict[str, Any]] = []
        method = ""
        if imdb and len(by_imdb.get(imdb, [])) == 1:
            matches = by_imdb[imdb]
            method = "imdb_id_exact"
        elif imdb and len(by_imdb.get(imdb, [])) > 1:
            rejected["ambiguous_imdb_id"] += 1
            continue
        else:
            year = _year(candidate)
            titles = {_norm_title(candidate.get(field)) for field in ("title_ru", "title_original", "title")}
            titles.discard("")
            possible: dict[int, dict[str, Any]] = {}
            if year is not None:
                for title in titles:
                    for movie in by_title_year.get((title, year), []):
                        possible[movie["tmdb_id"]] = movie
            if len(possible) == 1:
                matches = list(possible.values())
                method = "title_year_exact"
            elif len(possible) > 1:
                rejected["ambiguous_title_year"] += 1
                continue
            else:
                rejected["no_match"] += 1
                continue

        tmdb_id = _positive_id(matches[0].get("tmdb_id"))
        if tmdb_id is None:
            rejected["invalid_tmdb_id"] += 1
            continue
        output.append({
            "tmdb_id": tmdb_id,
            "kinopoisk_id": kp_id,
            "match_method": method,
            "review_status": "needs_manual_verification",
            "verified": False,
        })

    # A provider ID or TMDB ID appearing in multiple candidate pairs is a conflict.
    tmdb_counts = Counter(row["tmdb_id"] for row in output)
    kp_counts = Counter(row["kinopoisk_id"] for row in output)
    for row in output:
        if tmdb_counts[row["tmdb_id"]] > 1 or kp_counts[row["kinopoisk_id"]] > 1:
            row["review_status"] = "ambiguous_conflict"

    return {
        "schema_version": 1,
        "candidate_count": len(output),
        "rejected_candidate_counts": dict(sorted(rejected.items())),
        "candidates": sorted(output, key=lambda row: (row["tmdb_id"], row["kinopoisk_id"])),
    }


def build_cross_source_coverage_audit(
    catalog_rows: list[dict[str, Any]],
    candidate_crosswalk: dict[str, Any],
    verified_mapping_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize join coverage without treating candidates as verified mappings."""
    catalog_ids = {
        value for row in catalog_rows
        if (value := _positive_id(row.get("tmdb_id"))) is not None
    }
    candidates = candidate_crosswalk.get("candidates", [])
    candidate_ids = {
        row["tmdb_id"] for row in candidates
        if isinstance(row, dict) and _positive_id(row.get("tmdb_id")) is not None
    }
    verified_pairs: list[tuple[int, int]] = []
    invalid_verified_rows = 0
    for row in verified_mapping_rows:
        if row.get("verified") is not True:
            continue
        tmdb_id = _positive_id(row.get("tmdb_id"))
        kp_id = _positive_id(row.get("kinopoisk_id"))
        if tmdb_id is None or kp_id is None:
            invalid_verified_rows += 1
            continue
        if tmdb_id in catalog_ids:
            verified_pairs.append((tmdb_id, kp_id))

    verified_tmdb_counts = Counter(tmdb_id for tmdb_id, _ in verified_pairs)
    verified_kp_counts = Counter(kp_id for _, kp_id in verified_pairs)
    conflicting_verified_pairs = sum(
        1 for tmdb_id, kp_id in verified_pairs
        if verified_tmdb_counts[tmdb_id] > 1 or verified_kp_counts[kp_id] > 1
    )
    verified = {
        tmdb_id: kp_id
        for tmdb_id, kp_id in verified_pairs
        if verified_tmdb_counts[tmdb_id] == 1 and verified_kp_counts[kp_id] == 1
    }

    candidate_statuses = Counter(
        row.get("review_status", "unknown")
        for row in candidates if isinstance(row, dict)
    )
    verified_ids = set(verified)
    return {
        "schema_version": 1,
        "catalog_film_count": len(catalog_ids),
        "candidate_tmdb_match_count": len(candidate_ids & catalog_ids),
        "verified_tmdb_mapping_count": len(verified_ids),
        "unmapped_catalog_count": len(catalog_ids - verified_ids),
        "candidate_only_count": len((candidate_ids & catalog_ids) - verified_ids),
        "candidate_review_status_counts": dict(sorted(candidate_statuses.items())),
        "invalid_verified_mapping_rows": invalid_verified_rows,\n        "conflicting_verified_mapping_rows": conflicting_verified_pairs,
        "kinopoisk_calls_eligible": len(verified_ids),
        "policy": {
            "candidate_matches_are_not_verified": True,
            "only_verified_mapping_file_may_drive_kinopoisk_enrichment": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a conservative TMDB↔Kinopoisk candidate crosswalk and coverage audit.")
    parser.add_argument("--catalog", type=Path, required=True, help="TMDB normalized catalog JSONL.")
    parser.add_argument("--candidates", type=Path, required=True, help="Operator-supplied Kinopoisk search candidate JSONL.")
    parser.add_argument("--verified-mapping", type=Path, required=True, help="Existing manually verified crosswalk JSONL.")
    parser.add_argument("--output", type=Path, required=True, help="Candidate crosswalk JSON output.")
    parser.add_argument("--audit", type=Path, required=True, help="Coverage audit JSON output.")
    args = parser.parse_args()
    for path in (args.catalog, args.candidates, args.verified_mapping):
        if not path.is_file():
            print("Catalog, candidate export and verified mapping files must exist.", file=sys.stderr)
            return 2
    try:
        catalog = _read_jsonl(args.catalog)
        provider_candidates = _read_jsonl(args.candidates)
        verified_rows = _read_jsonl(args.verified_mapping)
        crosswalk = build_candidate_crosswalk(catalog, provider_candidates)
        audit = build_cross_source_coverage_audit(catalog, crosswalk, verified_rows)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.audit.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(crosswalk, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        args.audit.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"candidate_count": crosswalk["candidate_count"], "coverage": audit}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cross-source audit failed: {type(exc).__name__}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
