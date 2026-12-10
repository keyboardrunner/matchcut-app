# Matchcut Data Pipeline

Initial implementation: TMDB catalog staging importer, JSONL validator, and explicit local catalog promotion command. It does not write to production Supabase or call an LLM.

## Requirements

- Python 3.11+
- TMDB API Read Access Token for imports
- Network access to api.themoviedb.org for imports

## Setup

    python -m venv .venv
    source .venv/bin/activate
    pip install -e .
    export TMDB_API_READ_ACCESS_TOKEN="..."

Create a token in your TMDB account API settings. Never commit it.

## Import exact benchmark films

For a contrastive benchmark, fetch exact TMDB IDs instead of relying on discovery sampling:

    matchcut-tmdb-import --movie-ids 335984,8363,244786

This writes only those exact movie records to the normal staging output and keeps the usual ID checkpoint. The GitHub Actions workflow exposes the same optional `movie_ids` input. Exact-ID mode bypasses year quotas and discovery; it does not change the default stratified import.

## Import a small sample

    matchcut-tmdb-import --limit 100 --from-year 2010 --to-year 2024

The sample target is distributed evenly across all requested release years. Each year's sample combines broad popularity/vote-count discovery with rotating original-language, genre, and origin-country lanes; broad fallback lanes fill any gaps. The validation report includes year, language, genre, production-country, and diversity metrics. See [`docs/CATALOG_SAMPLING.md`](../docs/CATALOG_SAMPLING.md).

## Validate staging

    matchcut-catalog-validate --input data/normalized/movies.jsonl --report data/validation/report.json

The validator checks JSONL structure, unique positive TMDB IDs, provider identity, title, release-date consistency, runtime, list fields, and rating bounds. Missing optional metadata is allowed and reported through field fill rates.

## Promote after manual review

Download the staging artifact from GitHub Actions and inspect the records and report. Copy the reviewed JSONL file into `../data/staging/movies.jsonl`, then run:

    matchcut-catalog-promote --input ../data/staging/movies.jsonl --confirm-reviewed

Promotion refuses files that fail validation and refuses to overwrite an existing catalog unless `--overwrite` is explicitly supplied. It writes:

- `../data/catalog/movies.jsonl`
- `../data/catalog/manifest.json`

This is a local approved snapshot only. It does not publish to Supabase, deploy production data, or call an LLM.

## Import output

- data/raw/tmdb/discover.jsonl
- data/raw/tmdb/details.jsonl
- data/normalized/movies.jsonl
- data/state/tmdb_seen_ids.txt
- data/validation/report.json

The pipeline data directory is ignored by Git. Never commit tokens, raw provider dumps, generated catalogs, or review text.

## GitHub Actions

1. In GitHub repository Settings → Secrets and variables → Actions, add repository secret `TMDB_API_READ_ACCESS_TOKEN`.
2. Open Actions → TMDB catalog staging import → Run workflow.
3. Start with 100 films (2010–2024).
4. Download the `matchcut-tmdb-catalog-<run_id>` artifact after the run. It contains the normalized JSONL and validation report.
5. Inspect both before any local promotion.

Artifacts expire after 7 days. The workflow does not commit catalog data, deploy the database, or call an LLM. See `docs/DATA_SOURCES.md` for TMDB attribution and terms.

## Multi-source staging enrichment pilot

The bounded MDBList/Kinopoisk pilot is launched from GitHub Actions → **Multi-source staging enrichment**. It downloads a reviewed TMDB catalog artifact from a prior successful run, prioritizes films with manually verified TMDB↔Kinopoisk mappings, and writes only a checkpoint, quota ledger, and report to a short-lived Actions artifact.

Required repository secrets:
- `MDBLIST_API_KEY`
- `KINOPOISK_API_TOKEN`

The workflow requires separate explicit confirmations for the exact persistent field groups used by this runner: MDBList ratings, Kinopoisk metadata, and Kinopoisk ratings. These are operator confirmations, not legal advice or a substitute for retaining the written approvals.

The initial checked-in crosswalk contains only the Fight Club pair (TMDB 550 ↔ Kinopoisk 361), cross-checked through IMDb ID `tt0137523`. Because the baseline 1,000-film catalog covers 2010–2024 and does not contain this 1999 film, the workflow appends a minimal, explicit Fight Club fixture to the input (without modifying the source artifact). This guarantees one verified Kinopoisk request in the first pilot. All other Kinopoisk IDs are ignored unless separately added with `verified: true` after manual cross-check.

The workflow is limited to 50 or 100 films per invocation. It uses conservative daily ceilings, a durable UTC quota ledger, bounded retries, and resumable checkpoints. It excludes review text, review authors, review aggregates, LLM processing, redistribution, and all production database writes. Artifacts expire after 7 days. See `docs/MULTISOURCE_ENRICHMENT.md` and `docs/QUOTA_AWARE_ENRICHMENT.md`.
