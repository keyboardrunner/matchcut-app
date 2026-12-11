"""Conservative, evidence-based TMDB ↔ Kinopoisk matching.

Only a unique exact IMDb-ID match with consistent title/year/type metadata can
be marked high-confidence for human review. No candidate becomes a verified
mapping automatically.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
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
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[\w]+", value, flags=re.UNICODE))


def _year(row: dict[str, Any]) -> int | None:
    for key in ("release_year", "year"):
        value = row.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    date_value = row.get("release_date")
    if isinstance(date_value, str) and len(date_value) >= 4 and date_value[:4].isdigit():
        return int(date_value[:4])
    return None


def _runtime(row: dict[str, Any]) -> int | None:
    for key in ("runtime_minutes", "filmLength", "runtime"):
        value = row.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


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


def _titles(row: dict[str, Any]) -> set[str]:
    result = set()
    for key in ("title", "original_title", "title_ru", "title_original", "nameRu", "nameOriginal"):
        value = _norm_title(row.get(key))
        if value:
            result.add(value)
    return result


def _candidate_detail_index(candidates: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    details = {}
    for row in candidates:
        kp_id = _positive_id(row.get("kinopoisk_id"))
        if kp_id and row.get("detail_status") == "fetched":
            details[kp_id] = row
    return details


def build_candidate_crosswalk(
    catalog_rows: list[dict[str, Any]],
    provider_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build review candidates; mark only a unique, consistent IMDb anchor high-confidence."""
    catalog_by_imdb: dict[str, list[dict[str, Any]]] = defaultdict(list)
    catalog_by_id: dict[int, dict[str, Any]] = {}
    for movie in catalog_rows:
        tmdb_id = _positive_id(movie.get("tmdb_id"))
        if tmdb_id:
            catalog_by_id[tmdb_id] = movie
        imdb = _imdb_id(movie)
        if imdb:
            catalog_by_imdb[imdb].append(movie)

    detail_by_kp = _candidate_detail_index(provider_candidates)
    rows_by_kp: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in provider_candidates:
        kp_id = _positive_id(row.get("kinopoisk_id"))
        if kp_id:
            rows_by_kp[kp_id].append(row)

    proposed: list[dict[str, Any]] = []
    rejected = Counter()
    for kp_id, source_rows in rows_by_kp.items():
        detail = detail_by_kp.get(kp_id)
        hints = sorted({
            value for row in source_rows
            if (value := _positive_id(row.get("source_tmdb_id_hint"))) is not None
        })
        imdb = _imdb_id(detail or {})
        matched_movies = catalog_by_imdb.get(imdb, []) if imdb else []
        tmdb_id = _positive_id(matched_movies[0].get("tmdb_id")) if len(matched_movies) == 1 else None
        # The query hint narrows review context; it is never accepted as identity proof.
        if tmdb_id is None and len(hints) == 1:
            tmdb_id = hints[0]
        movie = catalog_by_id.get(tmdb_id) if tmdb_id else None
        if not movie:
            rejected["no_unique_tmdb_candidate"] += 1
            continue

        evidence: list[str] = []
        movie_titles, kp_titles = _titles(movie), _titles(detail or {})
        title_exact = bool(movie_titles & kp_titles)
        if title_exact:
            evidence.append("exact_normalized_title")
        tmdb_year, kp_year = _year(movie), _year(detail or {})
        year_exact = tmdb_year is not None and kp_year is not None and tmdb_year == kp_year
        if year_exact:
            evidence.append("exact_release_year")
        tmdb_runtime, kp_runtime = _runtime(movie), _runtime(detail or {})
        runtime_delta = abs(tmdb_runtime - kp_runtime) if tmdb_runtime and kp_runtime else None
        if runtime_delta is not None and runtime_delta <= 2:
            evidence.append("runtime_within_2_minutes")
        elif runtime_delta is not None:
            evidence.append("runtime_conflict")
        imdb_exact = bool(imdb and _imdb_id(movie) == imdb)
        if imdb_exact:
            evidence.append("exact_imdb_id")
        kp_type = (detail or {}).get("type")
        type_is_film = kp_type in (None, "", "FILM")
        if type_is_film and kp_type:
            evidence.append("kinopoisk_type_film")

        conflicts = []
        if tmdb_year is not None and kp_year is not None and tmdb_year != kp_year:
            conflicts.append("release_year_mismatch")
        if runtime_delta is not None and runtime_delta > 2:
            conflicts.append("runtime_mismatch")
        if kp_type and kp_type != "FILM":
            conflicts.append("not_a_feature_film")
        if imdb and _imdb_id(movie) and imdb != _imdb_id(movie):
            conflicts.append("imdb_id_mismatch")

        # High-confidence review requires a unique external identifier plus
        # independent title/year/type checks; human approval is still mandatory.
        status = "needs_manual_verification"
        verified = False
        high_confidence = False
        method = "metadata_evidence_only"
        if imdb_exact and len(catalog_by_imdb.get(imdb, [])) == 1 and title_exact and year_exact and type_is_film and not conflicts:
            status = "high_confidence_review"
            verified = False
            method = "unique_imdb_id_plus_title_year"
            high_confidence = True
        elif conflicts:
            status = "rejected_conflict"
            method = "conflicting_metadata"
        elif not detail:
            status = "detail_required"
            method = "search_candidate_only"
        elif title_exact and year_exact:
            status = "needs_manual_verification"
            method = "exact_title_year_without_unique_imdb"

        proposed.append({
            "tmdb_id": tmdb_id,
            "kinopoisk_id": kp_id,
            "imdb_id": imdb or None,
            "match_method": method,
            "review_status": status,
            "verified": verified,
            "high_confidence": high_confidence,
            "evidence": evidence,
            "conflicts": conflicts,
            "tmdb_year": tmdb_year,
            "kinopoisk_year": kp_year,
            "runtime_delta_minutes": runtime_delta,
            "source_tmdb_id_hints": hints,
        })

    # A provider ID or TMDB ID may participate in only one high-confidence suggestion.
    auto = [row for row in proposed if row.get("high_confidence")]
    tmdb_counts = Counter(row["tmdb_id"] for row in auto)
    kp_counts = Counter(row["kinopoisk_id"] for row in auto)
    for row in auto:
        if tmdb_counts[row["tmdb_id"]] != 1 or kp_counts[row["kinopoisk_id"]] != 1:
            row["high_confidence"] = False
            row["review_status"] = "ambiguous_one_to_one_conflict"
            row["conflicts"].append("one_to_one_conflict")

    return {
        "schema_version": 2,
        "candidate_count": len(proposed),
        "high_confidence_candidate_count": sum(1 for row in proposed if row.get("high_confidence")),
        "rejected_candidate_counts": dict(sorted(rejected.items())),
        "review_status_counts": dict(sorted(Counter(row["review_status"] for row in proposed).items())),
        "candidates": sorted(proposed, key=lambda row: (row["tmdb_id"], row["kinopoisk_id"])),
    }


def build_cross_source_coverage_audit(
    catalog_rows: list[dict[str, Any]],
    candidate_crosswalk: dict[str, Any],
    verified_mapping_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize coverage and keep algorithmic verification distinct from manual approval."""
    catalog_ids = {
        value for row in catalog_rows
        if (value := _positive_id(row.get("tmdb_id"))) is not None
    }
    candidates = candidate_crosswalk.get("candidates", [])
    candidate_ids = {
        value for row in candidates if isinstance(row, dict)
        if (value := _positive_id(row.get("tmdb_id"))) is not None
    }
    high_confidence_pairs = {
        (_positive_id(row.get("tmdb_id")), _positive_id(row.get("kinopoisk_id")))
        for row in candidates if isinstance(row, dict) and row.get("high_confidence") is True
    }
    high_confidence_pairs = {(tmdb, kp) for tmdb, kp in high_confidence_pairs if tmdb and kp and tmdb in catalog_ids}

    manual_pairs = []
    invalid_manual = 0
    for row in verified_mapping_rows:
        if row.get("verified") is not True:
            continue
        tmdb_id = _positive_id(row.get("tmdb_id"))
        kp_id = _positive_id(row.get("kinopoisk_id"))
        if tmdb_id is None or kp_id is None:
            invalid_manual += 1
            continue
        if tmdb_id in catalog_ids:
            manual_pairs.append((tmdb_id, kp_id))

    all_pairs = set(manual_pairs)
    tmdb_counts = Counter(tmdb for tmdb, _ in all_pairs)
    kp_counts = Counter(kp for _, kp in all_pairs)
    conflicts = sum(1 for tmdb, kp in all_pairs if tmdb_counts[tmdb] > 1 or kp_counts[kp] > 1)
    valid_pairs = {
        (tmdb, kp) for tmdb, kp in all_pairs
        if tmdb_counts[tmdb] == 1 and kp_counts[kp] == 1
    }
    verified_ids = {tmdb for tmdb, _ in valid_pairs}
    status_counts = candidate_crosswalk.get("review_status_counts", {})
    return {
        "schema_version": 2,
        "catalog_film_count": len(catalog_ids),
        "candidate_tmdb_match_count": len(candidate_ids & catalog_ids),
        "high_confidence_candidate_count": len(high_confidence_pairs),
        "manually_verified_mapping_count": len(set(manual_pairs)),
        "verified_tmdb_mapping_count": len(verified_ids),
        "unmapped_catalog_count": len(catalog_ids - verified_ids),
        "candidate_only_count": len((candidate_ids & catalog_ids) - verified_ids),
        "candidate_review_status_counts": status_counts,
        "invalid_verified_mapping_rows": invalid_manual,
        "conflicting_verified_mapping_rows": conflicts,
        "kinopoisk_calls_eligible": len(verified_ids),
        "policy": {
            "search_candidates_are_not_verified": True,
            "high_confidence_requires_unique_exact_imdb_id_and_consistent_title_year": True,
            "human_approval_required_before_verified_mapping": True,
            "title_year_runtime_evidence_alone_never_auto_verifies": True,
            "production_mapping_requires_separate_review_and_apply": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a conservative TMDB↔Kinopoisk crosswalk and coverage audit.")
    parser.add_argument("--catalog", type=Path, required=True, help="TMDB normalized catalog JSONL.")
    parser.add_argument("--candidates", type=Path, required=True, help="Kinopoisk search/detail candidate JSONL.")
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
        print(json.dumps({"candidate_count": crosswalk["candidate_count"], "high_confidence_candidate_count": crosswalk["high_confidence_candidate_count"], "coverage": audit}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"Cross-source audit failed: {type(exc).__name__}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
