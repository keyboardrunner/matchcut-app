# Data Ingestion Pipeline

> Initial runnable adapter: TMDB staging exporter. The project owner has confirmed the rights required to permanently store and transform accepted API data from all agreed providers.

## Stages

1. Discover candidate feature films with year-partitioned TMDB queries.
2. Normalize provider fields into a canonical staging record.
3. Resolve identity by TMDB ID; never title alone.
4. Enrich with movie details, credits, and keywords.
5. Write JSONL staging files locally.
6. Validate JSONL syntax, required identity fields, types, dates, rating bounds, and duplicate TMDB IDs.
7. Review the validation report and inspect the actual records.
8. Explicitly promote a manually reviewed file into the local approved catalog.
9. Generate Movie DNA in a separate job.
10. Publish the reviewed catalog to PostgreSQL/Supabase through the separate manually dispatched importer.

## Catalog strategy

Target 10,000–15,000 films. Use year-partitioned /discover/movie requests and multiple ranking passes (popularity.desc and vote_count.desc), deduplicated by TMDB ID. This is less repetitive than a single global top list.

The initial 100-film engineering sample uses an even per-year quota across the requested inclusive year range. Within each year, the quota is split between popularity and vote-count ranking passes. The importer continues paging when the second pass returns IDs already collected by the first pass. Checkpointing also counts existing staged records by release year so interrupted runs can resume without concentrating the remainder in the first year.

Initial filters: include_adult=false, include_video=false, feature films only. Use a low vote-count floor (10 for the initial sample), not a hard minimum rating. `language=en-US` localizes TMDB response text; it does not restrict films to English-language productions. Original language and production-country coverage are measured separately. The validation report includes release-year, original-language, genre, and production-country distributions. Equal year allocation is an engineering coverage rule, not a claim that the resulting sample represents real-world viewing demand. See `CATALOG_SAMPLING.md` for the sampling rationale and next-stage criteria.

## Reliability

- Bearer token from environment variables.
- Respect 429 and Retry-After; bounded exponential backoff for transient 5xx/network errors.
- Timeouts, request delay, checkpointing, and idempotent output.
- Do not retry permanent 4xx responses.
- Log request counts and failures, never credentials.
- Do not aggressively parallelize.

## Local directories

- `data-pipeline/data/raw/tmdb/` — raw provider responses; local and Git-ignored.
- `data-pipeline/data/normalized/movies.jsonl` — unreviewed normalized staging output.
- `data-pipeline/data/state/` — importer checkpoint; local and Git-ignored.
- `data-pipeline/data/validation/report.json` — machine-readable validation report.
- `data/staging/` — downloaded staging files for local review.
- `data/catalog/` — manually reviewed local catalog snapshots.
- `data/samples/` — synthetic examples only.

All generated/provider data remains out of Git. The TMDB staging importer remains local/artifact-only. The separate Supabase publisher is the only catalog write path; it validates the complete JSONL and supports a local no-network dry-run before a separately confirmed production apply.

## Commands

From `data-pipeline/`:

    python -m venv .venv
    source .venv/bin/activate
    pip install -e .
    export TMDB_API_READ_ACCESS_TOKEN="..."

Import a small sample:

    matchcut-tmdb-import --limit 100 --from-year 2010 --to-year 2024

Validate the staging export:

    matchcut-catalog-validate --input data/normalized/movies.jsonl --report data/validation/report.json

After downloading the GitHub artifact, inspect both the JSONL records and validation report. Copy the reviewed JSONL file into `data/staging/`, then promote it explicitly:

    matchcut-catalog-promote --input ../data/staging/movies.jsonl --confirm-reviewed

Use `--overwrite` only when intentionally replacing an existing local approved catalog. Promotion writes `data/catalog/movies.jsonl` and `data/catalog/manifest.json`; it does not deploy or publish to Supabase.

## GitHub Actions

1. Add repository secret `TMDB_API_READ_ACCESS_TOKEN`.
2. Open Actions → TMDB catalog staging import → Run workflow.
3. Start with 100 films (2010–2024).
4. The workflow imports, validates, and uploads the normalized JSONL plus a validation report as an artifact.
5. A validation failure fails the run, but the artifact is still uploaded when available for debugging.
6. Download and manually inspect the artifact before local promotion.

Artifacts expire after 7 days. The workflow never commits catalog data or publishes to the production database.

## First milestone acceptance

- 100-film sample imports successfully.
- Duplicate TMDB IDs are absent.
- Required metadata is normalized; missing optional values remain null.
- TMDB rating preserves scale and vote count.
- Validation report passes with zero hard errors.
- Retry/checkpoint behavior works.
- Re-run does not duplicate IDs within a single local staging workspace.
- No token or data dump is committed.


## Supabase catalog publishing

The production publishing path is documented in `docs/SUPABASE_CATALOG_MAPPING.md` and implemented by `matchcut-supabase-import`.

- Source: a selected TMDB catalog artifact from a GitHub Actions run.
- Dry-run: validates and maps the entire file locally; no Supabase network calls or writes.
- Apply: requires explicit manual-review and production-write confirmations in the dedicated workflow.
- Server-only secrets: `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`; never expose the service-role key to frontend code.
- Writes are made through the transactional `import_tmdb_catalog_batch` RPC in batches of at most 250 (workflow default 100).
- Re-importing the same source observation is idempotent; rating observations remain provider-specific snapshots.
- The first production pilot is 100 films. Reconcile database rows and repeat-import behavior before scaling.

## Multi-source enrichment (new planned stage)

The successful API smoke test proves that MDBList and Kinopoisk endpoints are reachable; it does not enable persistent ingestion. Use the already-confirmed project data rights and keep the adapters isolated by provider.

1. Load canonical TMDB staging rows and their TMDB/IMDb IDs.
2. Request MDBList by TMDB ID (preferred) or IMDb ID as a fallback; do not perform title-only matching.
3. Request Kinopoisk details using a verified Kinopoisk ID crosswalk. Search is a discovery aid, not sufficient identity proof by itself.
4. Normalize provider-specific values into provider snapshots and separate rating observations.
5. Record upstream source identity for every rating returned by MDBList/Kinopoisk.
6. Keep streaming availability timestamped and separate from durable movie facts.
7. Do not fetch full review pages during routine catalog enrichment. Review text storage and LLM analysis require explicit written permission.
8. Enforce per-provider quotas, bounded retries, caching, checkpoints and idempotency. MDBList free tier is documented at 1,000 requests/day; Kinopoisk Unofficial API currently documents 500 requests/day for new users, plus request-per-second and endpoint-specific limits.
9. Write only to staging JSONL/artifacts until a separate publishing workflow. No automatic production DB writes.

### Initial enrichment experiment

Use 50–100 films already in the TMDB staging catalog. Report:
- exact ID match rate per provider;
- records enriched and fields filled;
- provider rating coverage by upstream source;
- conflicts in runtime/year/genres/countries;
- null/missing field rates;
- API calls, quota remaining, retries and failures;
- separate count of records blocked by rights policy.

Do not run a 5,000-film enrichment sweep until this experiment passes and the daily quota plan is understood.
