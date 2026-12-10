# Movie Database Architecture

> Status: proposed implementation contract. This repository currently contains documentation; no production database or populated catalog is deployed.

## Goals

Build a canonical, provider-independent catalog of 10,000–15,000 feature films initially, with a path to 50,000+. One film must have one canonical identity even when several providers use different IDs. Provider metadata, provider ratings, source evidence, and derived Movie DNA must remain separate.

## Logical entities

### movies
Canonical film identity and provider-independent facts:
- id: UUID primary key
- title, original_title
- release_date, release_year
- runtime_minutes
- original_language
- production_countries JSONB
- genres JSONB
- synopsis (nullable; language/source tracked)
- status: active | needs_review | suppressed
- created_at, updated_at

Do not use a provider ID as the canonical primary key.

### movie_external_ids
- id, movie_id
- provider: tmdb | imdb | letterboxd | kinopoisk | rotten_tomatoes
- external_id
- match_method: provider_native | exact_external_id | manual_review | probabilistic
- match_confidence, verified_at
- unique(provider, external_id)

### movie_provider_snapshots
- id, movie_id, provider
- payload JSONB
- fetched_at, provider_updated_at
- access_basis, terms_reviewed_at, retention_until
Only retain fields/payloads that the provider permits.

### movie_ratings
- movie_id, provider
- rating_type: user_rating | critic_score | audience_score
- score, scale_min, scale_max, vote_count
- fetched_at, source_url
Never average the five providers into one score. Preserve the native scale and vote count.

### movie_source_evidence
- id, movie_id, provider
- evidence_type: synopsis | keywords | review_aggregate | critic_consensus | metadata | other
- source_reference, language, content_hash
- excerpt_or_payload only if storage and LLM processing are permitted
- collected_at, usage_basis, retention_until
Do not store full review text by default. A source reference/hash or ephemeral processing may be more appropriate.

### movie_dna
Current published profile:
- movie_id primary key
- schema_version
- content_dna JSONB
- audience_dna JSONB
- overall_confidence
- status: pending | ready | needs_review | insufficient_evidence | failed
- generated_at, generator_version, evidence_manifest

### movie_dna_versions
Append-only profile history:
- id, movie_id, schema_version, generator_version
- content_dna, audience_dna, confidence, evidence_manifest
- validation_status, created_at

## Identity resolution

1. TMDB ID is the first external ID for initial imports.
2. Attach other IDs only via trusted crosswalk, exact provider mapping, or reviewed match.
3. Never match on title alone.
4. Ambiguous matches remain needs_review.
5. Remakes and distinct cuts remain separate records when they are distinct works.

## Catalog selection

Target 10,000–15,000 films. Avoid a pure popularity list. Use year partitions, popularity and vote-count discovery passes, language/country and genre coverage, and a modest exploration allowance. Record the query and selection reason for each import. Initial scope is feature films only.

## PostgreSQL / Supabase

Use relational tables for identity, provider IDs, ratings, import jobs, and version history. Use JSONB for versioned DNA groups and provider payloads. Do not create 60+ physical columns in movies. Index release_year, original_language, provider IDs, and only the JSONB paths used by measured queries.

## Import jobs

Record provider, adapter version, query strategy, timestamps, requested/fetched/inserted/updated/skipped/failed counts, retries, rate-limit events, and checkpoint. Imports must be idempotent and resumable. Never commit API keys or bulk data.

## Acceptance criteria

- One canonical movie can link to multiple provider IDs.
- Ratings remain separate and preserve their source scales.
- DNA is versioned and traceable to permitted evidence.
- Missing evidence yields null, not an invented neutral score.
- Imports resume safely and create no duplicate provider IDs.
- No provider adapter is enabled until its access basis and retention rules are documented.


## Multi-source enrichment contract (2026-12-10)

TMDB remains the canonical movie record and initial identity anchor. MDBList and Kinopoisk are enrichment providers, not competing catalog authorities.

- Attach MDBList using its exact TMDB or IMDb cross-reference. Preserve all returned source IDs, but never match on title alone.
- Attach Kinopoisk using its exact IMDb ID where available; otherwise require an exact verified mapping or manual review. A title/year match alone is insufficient for automatic linking.
- Store source-specific ratings independently, including original provider, rating type, score, scale, vote count, source reference and fetched_at. IMDb ratings returned through MDBList or Kinopoisk remain IMDb-origin ratings.
- Keep budget/revenue, certification, runtime, genres, countries and language as provider-attributed observations until conflicts are reconciled. Do not silently overwrite TMDB canonical values.
- Treat streaming availability as a short-lived provider snapshot with a fetched_at timestamp.
- Store review aggregates separately from review text. Full review text, author names and LLM processing remain disabled unless rights explicitly permit them.
- Use policy flags per provider and field group. Unknown storage, retention, redistribution or LLM permission is false.
- Enrichment must be idempotent and resumable; repeated runs update provider snapshots without duplicating movie identities or rating observations.

No production SQL migration or database publication is part of the API smoke-test milestone.
