# MDBList enrichment: 1,000-film staging run

## Goal

Enrich the reviewed 1,000-film TMDB staging catalog from TMDB's exact numeric IDs. This provider-specific run is independent of Kinopoisk candidate search and verified TMDB ↔ Kinopoisk mappings.

## Data scope

- Request: one MDBList movie lookup per TMDB ID.
- Persist in the temporary staging checkpoint: normalized rating observations only.
- Each observation retains its upstream identity (provider), rating type, score, scale, vote count, source URL when supplied, retrieval provider (mdblist) and fetch timestamp.
- Do not collapse IMDb, Metacritic or other upstream ratings into one universal score.
- Excluded: Kinopoisk calls, review text/authors/aggregates, LLM processing, production database writes and redistribution.

## Execution

Workflow: .github/workflows/mdblist-1000-staging-enrichment.yml

- Source catalog run: 48523488314 (1,000 unique TMDB IDs).
- Batch size: 100 films (50 is also available).
- Internal MDBList budget: 900 attempts per UTC day, below the documented 1,000/day ceiling.
- Per-run cap: 100 attempts; minimum spacing: 1 second; bounded retries for retryable errors.
- Each film is checkpointed atomically. Completed films are skipped on resume; failed and quota-deferred films can be retried.
- The previous run ID restores both checkpoint and quota ledger. Keep the same source catalog run ID for every batch.
- Each run uploads a 7-day staging artifact; nothing is written to production.

## First run

Set:
- catalog_run_id = 48523488314
- resume_run_id = (empty)
- limit = 100
- confirm_mdblist_ratings_storage = true

For each continuation, use the same catalog run ID and the immediately previous workflow run ID as resume_run_id.

## Completion criteria

The 1,000-film pass is complete when the checkpoint contains a terminal MDBList status (completed or no_rating_observations) for every valid catalog TMDB ID. Review the report for failed calls, quota deferrals, no-rating responses, and source-attributed rating coverage before using the data downstream.
