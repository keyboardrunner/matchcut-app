# Resumable multi-source enrichment and cross-source matching

## Architecture

TMDB is the canonical movie catalog and identity anchor. MDBList and Kinopoisk enrich TMDB records; they are not imported as independent catalogs.

- MDBList lookups use exact TMDB IDs.
- Kinopoisk lookups require an explicitly verified TMDB ↔ Kinopoisk ID pair.
- Ratings remain source-attributed observations. Do not average unrelated provider ratings into a universal score.
- Candidate matches and verified mappings are separate artifacts. Candidate output never drives enrichment.
- No review text, review authors, review aggregates, LLM processing or redistribution is included in the current enrichment scope.

## Resumable staging enrichment

The runner in matchcut_data.multisource_enrichment supports atomic checkpoints, provider-isolated retries and durable quota guards. It processes only explicitly approved field groups:

- MDBList: ratings.
- Kinopoisk: metadata and ratings.

The policy flags are technical safeguards, not a legal determination. Enable them only when written permission covers the relevant field groups and applicable upstream rights.

Kinopoisk is called only for IDs loaded from data/mappings/tmdb_kinopoisk_verified.jsonl where verified=true. Unverified rows are ignored. The current committed crosswalk contains only TMDB 550 ↔ Kinopoisk 361 (Fight Club), so the current pilot cannot test broad Kinopoisk coverage across the 2010–2024 catalog.

## Manual GitHub Actions workflow

The workflow .github/workflows/multisource-staging-enrichment.yml was added in merged PR #24. It downloads a reviewed TMDB catalog artifact and runs matchcut-enrich-multisource for 50 or 100 films. It requires the repository secrets MDBLIST_API_KEY and KINOPOISK_API_TOKEN, plus separate confirmations for MDBList ratings, Kinopoisk metadata and Kinopoisk ratings.

The pilot prioritizes verified mappings. It appends a minimal Fight Club fixture to the working input because the 1999 title is outside the 2010–2024 baseline; the original TMDB artifact is not modified. The workflow uploads the checkpoint, quota ledger and report as a short-lived staging artifact. It does not write to Supabase or production.

**Status:** workflow merged; a successful live run has not yet been confirmed.

## Cross-source candidate matching

The matchcut-cross-source-audit CLI and matchcut_data.cross_source_matching module accept:
- TMDB catalog JSONL;
- an operator-supplied Kinopoisk search-candidate JSONL export;
- the existing verified mapping JSONL.

Example:

```bash
matchcut-cross-source-audit \
  --catalog catalog.jsonl \
  --candidates kinopoisk-candidates.jsonl \
  --verified-mapping data/mappings/tmdb_kinopoisk_verified.jsonl \
  --output kinopoisk-candidates-matched.json \
  --audit cross-source-coverage.json
```

Candidate input fields may include kinopoisk_id, imdb_id, title_ru, title_original, title and year. The engine uses:
1. exact IMDb ID match when both records contain the same valid IMDb ID and the match is unique;
2. exact normalized title + year match as a weaker candidate.

Every output candidate has verified=false and review_status=needs_manual_verification. Duplicate/conflicting TMDB or Kinopoisk IDs are flagged as ambiguous_conflict; ambiguous title/year matches are rejected. The output contains identifiers and match evidence only, not copied provider descriptions or review content.

The audit separately reports catalog size, candidate coverage, verified mapping coverage, unmapped titles and the number of Kinopoisk calls currently eligible. A candidate is never counted as a verified mapping.

This is an offline matching and audit tool. It does not scrape, call provider APIs, auto-approve mappings, modify the verified crosswalk or write to production.

## Quotas, checkpoints and operational sequence

- Keep per-provider daily budgets below published limits and leave headroom for retries.
- Kinopoisk's current configured daily budget is 450 requests; a 1,000-film enrichment therefore cannot be assumed to complete in one day.
- MDBList's configured daily budget is 900 requests, intentionally below the documented 1,000/day ceiling.
- Quota exhaustion is checkpointed as quota_deferred; resume after the UTC daily reset.
- Provider errors store only the exception class, not exception text, URLs, credentials or response bodies.

Recommended sequence:
1. Export candidate results using an approved Kinopoisk API path for the 1,000 TMDB films.
2. Run offline candidate matching and inspect the coverage audit.
3. Manually verify exact IDs and resolve all conflicts; write only approved pairs to the verified crosswalk.
4. Run a small staging enrichment batch and inspect field coverage, attribution, missingness and provider statuses.
5. Expand to the full catalog in quota-aware batches.
6. Only after the staging audit, design the unified ingestion orchestration. Production persistence remains a separate reviewed step.


## Kinopoisk search-candidate export (PR #26)

The workflow `.github/workflows/kinopoisk-candidate-export.yml` and CLI `matchcut-kinopoisk-candidate-export` add a bounded API-backed candidate export step. It uses the Kinopoisk Unofficial API keyword-search endpoint and stores only minimal fields needed by the offline matcher: Kinopoisk ID, Russian/original title, year, optional IMDb ID, and the TMDB query hint. Descriptions, posters, review data and other provider payload fields are discarded.

Operational safeguards:
- Manual GitHub Actions dispatch only; requires `KINOPOISK_API_TOKEN`.
- Explicit confirmation is required for API use and temporary staging of candidate identifiers/title/year.
- Maximum 50 or 100 TMDB titles per invocation; durable quota ledger, request spacing, bounded retries and atomic checkpoint.
- Resume by supplying the previous candidate-export run ID. The catalog run ID should remain the same when resuming.
- Artifact retention is 7 days; no database or production writes.
- Search results remain unverified candidates. Run `matchcut-cross-source-audit`, inspect coverage/conflicts and manually verify mappings before changing the verified crosswalk.
- The configured search budget is 450 requests/day and 100 requests per invocation; it is intentionally conservative and may need adjustment against the API account's current limits.

The workflow has been added in PR #26; it has not yet been run against the live API. API access and temporary candidate export must be covered by the applicable provider terms and permissions before dispatch.
