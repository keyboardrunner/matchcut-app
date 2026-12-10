"""CLI for resumable MDBList-only staging enrichment."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from matchcut_data.mdblist_enrichment import run_mdblist_enrichment
from matchcut_data.multisource import ProviderPolicy


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enrich a TMDB staging catalog with MDBList ratings.")
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--limit", type=int, choices=(50, 100), default=100)
    parser.add_argument("--confirm-mdblist-ratings-storage", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if not args.confirm_mdblist_ratings_storage:
        print("Explicit MDBList ratings storage confirmation is required.", file=sys.stderr)
        return 2
    if not args.catalog.is_file():
        print("Catalog file must exist.", file=sys.stderr)
        return 2
    policy = ProviderPolicy(api_access_enabled=True, can_store_ratings=True)
    try:
        result = run_mdblist_enrichment(
            args.catalog, args.checkpoint, args.ledger,
            policy=policy, limit=args.limit, daily_limit=900,
            per_run_limit=100, min_interval_seconds=1.0, max_retries=3,
        )
        report = {
            "schema_version": 1, **result,
            "requested_limit": args.limit,
            "source": "mdblist",
            "scope": {
                "lookup": "exact_tmdb_id",
                "stored_fields": ["source-attributed rating observations"],
                "excluded": ["kinopoisk", "review_text", "review_authors", "review_aggregates", "llm_processing", "redistribution"],
            },
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if result["status"] in ("completed", "quota_deferred") else 1
    except Exception as exc:
        print(f"MDBList enrichment failed: {type(exc).__name__}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
