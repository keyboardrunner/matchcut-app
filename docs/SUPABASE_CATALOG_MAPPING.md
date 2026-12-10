# TMDB → Supabase catalog mapping

> Status: architecture specification. No production import is implemented or authorized by this document.

## 1. Verified production schema

On 2026-12-10, GitHub Actions run [48637275533](https://github.com/keyboardrunner/matchcut-app/actions/runs/48637275533) completed a read-only dump of the linked Supabase production database. The verification script found all seven expected public tables and confirmed RLS is enabled on all seven:

- `movies`
- `movie_external_ids`
- `movie_ratings`
- `movie_source_evidence`
- `movie_dna`
- `movie_dna_versions`
- `movie_import_jobs`

This proves the live schema matches the expected table/RLS checks. It does not prove that the application is connected to the database or that catalog rows have been imported.

## 2. Field mapping

The input is the normalized, manually reviewed TMDB JSONL produced by `tmdb-catalog-import` and explicitly promoted to the local approved catalog. Never import raw TMDB API responses directly.

| JSONL field | Supabase destination | Mapping |
|---|---|---|
| `tmdb_id` | `movies.tmdb_id` | Canonical identity; upsert key |
| `title` | `movies.title` | Required display title |
| `original_title` | `movies.original_title` | Nullable |
| `release_date` | `movies.release_date` | ISO date or null |
| `release_year` | `movies.release_year` | Integer or null |
| `runtime_minutes` | `movies.runtime_minutes` | Positive integer or null |
| `original_language` | `movies.original_language` | ISO 639-1 code |
| `production_countries` | `movies.production_countries` | Preserve normalized array of ISO code/name objects |
| `genres` | `movies.genres` | Preserve normalized array of TMDB ID/name objects |
| `synopsis` | `movies.synopsis` | Nullable plain text |
| `keywords` | schema extension required | JSONB array of TMDB ID/name objects |
| `directors` | schema extension required | JSONB array of TMDB person ID/name objects |
| `cast` | schema extension required | JSONB array of top-billed TMDB person ID/name/character/order objects |
| `poster_path` | schema extension required | Store TMDB path only; do not construct image URLs during import |
| `backdrop_path` | schema extension required | Store TMDB path only; do not construct image URLs during import |
| `popularity` | schema extension required | Numeric discovery signal; never treat as Movie DNA or recommendation quality |
| `imdb_id` | `movie_external_ids` | Insert only when present; provider `imdb`, exact provider-native ID |
| `tmdb_id` | `movie_external_ids` | Also register provider `tmdb` for uniform cross-source identity lookup |
| `tmdb_rating` | `movie_ratings` | One TMDB `user_rating` observation, native 0–10 scale, vote count and source timestamp |
| `source_url` | `movie_ratings.source_url` and evidence reference | Keep source attribution |
| `fetched_at` | `movie_ratings.fetched_at` | Preserve original observation time |

Do not create rows in `movie_dna` or `movie_dna_versions` during catalog import. Movie DNA is a separate, versioned generation stage.

## 3. Schema changes required before import

The current `movies` table does not represent all fields in the normalized JSONL. Add nullable/defaulted columns in a separate reviewed migration:

- `keywords jsonb not null default []`
- `directors jsonb not null default []`
- `cast jsonb not null default []`
- `poster_path text`
- `backdrop_path text`
- `popularity numeric`

Before implementing idempotent writes, add a stable uniqueness strategy for rating observations. Recommended semantics are historical snapshots, unique by `(movie_id, provider, rating_type, fetched_at)`; repeated import of the same JSONL record then becomes an upsert, while a later TMDB observation remains a new snapshot. Add a partial unique key for source evidence only if evidence rows are included in the first import. Do not silently drop fields or overwrite a prior rating snapshot.

The external ID table already has unique constraints on `(provider, external_id)` and `(movie_id, provider)`. The importer must treat conflicting mappings as hard errors, not reassign an existing provider ID to another movie.

## 4. Import semantics

The future importer must:

1. Accept only the approved local catalog artifact, not unreviewed staging or raw responses.
2. Validate every record and the entire batch before opening a write transaction.
3. Reject duplicate/invalid TMDB IDs, malformed dates, invalid rating scales, and conflicting external IDs.
4. Upsert `movies` by `tmdb_id`; never replace non-empty reviewed values with null/empty source values.
5. Upsert external IDs using the existing unique keys; fail closed on cross-movie conflicts.
6. Upsert TMDB rating observations using the stable snapshot key; never average provider ratings.
7. Write a `movie_import_jobs` ledger with requested/fetched/inserted/updated/skipped/failed counts and timestamps.
8. Use bounded transactions/batches and produce a machine-readable report with per-record rejects.
9. Support a no-write dry-run that reports the exact rows/fields that would change.
10. Require a separate explicit production apply workflow. No push-triggered or automatic production import.
11. Keep `movie_source_evidence` limited to provenance metadata/hash until retention and payload rights are explicitly confirmed. Do not persist raw provider responses by default.
12. Keep all seven tables behind RLS. Use a server-side credential only in a protected GitHub Actions secret; never expose a service-role key to browser code.

## 5. Rights gate

Technical access to TMDB and a successful API response are not, by themselves, permission for persistent storage, derived use, LLM processing, or redistribution. The current source policy is fail-closed when a field group's permission is unknown.

Before the first production write, confirm the applicable TMDB terms/attribution and the permitted storage/retention scope for every field group in the proposed import. The initial import must keep LLM processing and redistribution disabled unless separately approved. The importer should encode this gate so a dry-run can be tested without granting write permission, while production apply refuses to run until the approved scope is explicitly configured.

## 6. Safe rollout

1. Confirm field-level rights and attribution.
2. Add the schema extension and stable uniqueness constraints in a new migration.
3. Implement a deterministic mapper and unit tests against synthetic fixtures.
4. Run dry-run against the 100-record approved artifact; inspect every mapping and report.
5. Test idempotency by running the same dry-run twice and comparing planned changes.
6. Only after explicit approval, import the 100-record sample into production.
7. Query and reconcile row counts, foreign keys, rating snapshots, and sample records.
8. Scale only after the pilot is accepted.

No production data has been written as part of the schema verification run.
