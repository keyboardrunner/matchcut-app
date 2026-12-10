# TMDB → Supabase catalog mapping

> Status: importer implementation is in progress in PR. The live schema was verified read-only before this extension.

## 1. Verified production schema

GitHub Actions run [48637275533](https://github.com/keyboardrunner/matchcut-app/actions/runs/48637275533) dumped the linked Supabase production schema and confirmed all seven expected public tables exist with RLS enabled:

- `movies`
- `movie_external_ids`
- `movie_ratings`
- `movie_source_evidence`
- `movie_dna`
- `movie_dna_versions`
- `movie_import_jobs`

This does not mean catalog rows have been imported or that the application is connected to Supabase.

## 2. Field mapping

The importer accepts normalized TMDB JSONL from a GitHub Actions catalog artifact. The operator selects the source run explicitly; the workflow requires a separate manual-review confirmation before production apply.

| JSONL field | Supabase destination | Mapping |
|---|---|---|
| `tmdb_id` | `movies.tmdb_id` | Canonical identity and upsert key |
| `title`, `original_title` | `movies.title`, `movies.original_title` | Required title and nullable original title |
| `release_date`, `release_year` | matching `movies` columns | ISO date and integer year |
| `runtime_minutes`, `original_language` | matching `movies` columns | Positive runtime and language code |
| `production_countries`, `genres` | matching `movies` JSONB columns | Preserve normalized arrays |
| `synopsis` | `movies.synopsis` | Nullable text |
| `keywords`, `directors`, `cast` | `movies` JSONB columns | Preserve normalized TMDB ID/name/person objects |
| `poster_path`, `backdrop_path` | matching `movies` text columns | Store provider paths, not constructed image URLs |
| `popularity` | `movies.popularity` | Numeric discovery signal, not Movie DNA or recommendation quality |
| `tmdb_id`, `imdb_id` | `movie_external_ids` | Exact provider-native identifiers |
| `tmdb_rating` | `movie_ratings` | TMDB `user_rating`, native 0–10 scale, vote count and fetched timestamp |
| `source_url` | `movie_ratings.source_url` | Provider attribution |
| `fetched_at` | `movie_ratings.fetched_at` | Source observation time |

The initial catalog importer does not populate `movie_source_evidence`, `movie_dna`, or `movie_dna_versions`. Movie DNA remains a separate versioned pipeline.

## 3. Database extension

Migration `20261210000000_supabase_catalog_import.sql` adds:

- `movies.keywords jsonb not null default []`
- `movies.directors jsonb not null default []`
- `movies.cast jsonb not null default []`
- `movies.poster_path text`
- `movies.backdrop_path text`
- `movies.popularity numeric`
- Unique rating snapshot key `(movie_id, provider, rating_type, fetched_at)`.

The migration also creates `public.import_tmdb_catalog_batch(jsonb)`. It runs each batch in a database transaction, records a `movie_import_jobs` row, upserts movies and exact external IDs, and upserts TMDB rating snapshots. A conflicting IMDb mapping fails the whole batch; an existing mapping is never silently reassigned. The function is executable only by `service_role`; public, anon and authenticated execution is revoked.

## 4. Import behavior

- Input is validated in full before any write.
- Dry-run is local-only: it validates the file, checks mapping shape, calculates batch count, and makes **no network calls or database writes**. It does not claim to know the current remote insert/update diff.
- Apply requires `--confirm-reviewed`, HTTPS `SUPABASE_URL`, and server-only `SUPABASE_SERVICE_ROLE_KEY`.
- Batches are bounded to 250 records; workflow default is 100.
- Movie upserts preserve existing non-empty values when the incoming record has null/empty fields.
- Ratings remain provider-specific snapshots; no cross-provider averaging.
- Every successful or failed database batch is recorded in `movie_import_jobs`.
- The GitHub workflow is manual-only. Production apply additionally requires both `confirm_reviewed=true` and `confirm_production_write=true`.
- Never expose the service-role key to client/browser code.

## 5. Rights and data handling

The project owner has confirmed that Matchcut has the necessary rights to permanently store and transform API data accepted from all agreed providers. This is an established project assumption and must not be re-requested at each implementation stage.

Keep provider attribution and source timestamps. Do not silently substitute one provider's rating for another. Do not place API keys or raw credentials in Git, artifacts, logs, or client code.

## 6. Production pilot status and read-only audit

The schema extension has been applied to the linked Supabase project. The 100-record production import completed successfully in GitHub Actions run [48647039913](https://github.com/keyboardrunner/matchcut-app/actions/runs/48647039913). The importer reported 100 processed records in one batch. This confirms successful importer execution, but does not by itself independently verify the resulting table contents.

A dedicated `matchcut-supabase-audit` command and manual workflow (`Supabase catalog audit`) perform GET-only checks against `movies`, `movie_external_ids`, `movie_ratings`, `movie_import_jobs`, and `movie_dna`. The audit reports table counts, missing identities, duplicate provider mappings, orphan references, and missing/mismatched TMDB external-ID crosswalks. It never writes to the database and uses the service-role secret only inside GitHub Actions.

Next: run the audit against the 100-film pilot; investigate any integrity issues; verify idempotency with a controlled repeat import; then import the existing reviewed 1,000-film staging artifact and run the audit again.

## 7. Next operational steps

1. Run **Actions → Supabase catalog audit → Run workflow** on `main` and inspect the JSON report artifact. The workflow is read-only and uses the existing `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` repository secrets.
2. Resolve any reported identity, duplicate, or referential-integrity issues.
3. Verify idempotency by repeating the reviewed 100-record import and comparing before/after counts and job records.
4. Import the reviewed 1,000-record TMDB staging artifact with the existing manual production confirmations.
5. Run the read-only audit again and retain its report as the production catalog baseline.

The catalog importer and audit are separate manual workflows. The audit never performs production writes.
