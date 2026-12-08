# Data Ingestion Pipeline

> Initial runnable adapter: TMDB staging exporter. Other selected providers remain disabled until their access basis is confirmed.

## Stages

1. Discover candidate feature films with year-partitioned TMDB queries.
2. Normalize provider fields into a canonical staging record.
3. Resolve identity by TMDB ID; never title alone.
4. Enrich with movie details, credits, and keywords.
5. Write JSONL staging files locally.
6. Validate IDs, types, dates, runtime, and duplicates.
7. Generate Movie DNA in a separate job.
8. Publish approved records to PostgreSQL/Supabase in a later milestone.

## Catalog strategy

Target 10,000–15,000 films. Use year-partitioned /discover/movie requests and multiple ranking passes (popularity.desc and vote_count.desc), deduplicated by TMDB ID. This is less repetitive than a single global top list.

Initial filters: include_adult=false, include_video=false, feature films only. Keep a low-vote discovery pass for less popular titles; do not apply a hard minimum rating. Record the query and ranking pass for every imported candidate. Review language, region, decade, and genre coverage after the first sample.

## Reliability

- Bearer token from environment variables.
- Respect 429 and Retry-After; bounded exponential backoff for transient 5xx/network errors.
- Timeouts, request delay, checkpointing, and idempotent output.
- Do not retry permanent 4xx responses.
- Log request counts and failures, never credentials.
- Do not aggressively parallelize.

## Local staging

- data/raw/tmdb/discover.jsonl
- data/raw/tmdb/details.jsonl
- data/normalized/movies.jsonl
- data/state/tmdb_seen_ids.txt

The data directory is ignored by Git. Raw response retention must follow TMDB terms. The initial importer does not write to production Supabase, collect reviews, or call an LLM.

## Commands

From data-pipeline/:

    python -m venv .venv
    source .venv/bin/activate
    pip install -e .
    export TMDB_API_READ_ACCESS_TOKEN="..."

Small sample:

    matchcut-tmdb-import --limit 100 --from-year 2010 --to-year 2024

After inspecting sample quality and attribution:

    matchcut-tmdb-import --limit 15000 --from-year 1900 --to-year 2026

## First milestone acceptance

- 100-film sample imports successfully.
- Duplicate TMDB IDs are absent.
- Required metadata is normalized; missing values remain null.
- TMDB rating preserves scale and vote count.
- Retry/checkpoint behavior works.
- Re-run does not duplicate IDs.
- No token or data dump is committed.
