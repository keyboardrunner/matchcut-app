# Resumable multi-source enrichment job

## Purpose

This module adds the controlled staging-job layer on top of the provider adapters. It is not connected to a CLI, GitHub Actions workflow, production database, or Movie DNA generator.

## Inputs

- A reviewed TMDB catalog JSONL file containing exact positive TMDB IDs.
- A separate JSONL crosswalk with tmdb_id, kinopoisk_id, and verified=true. Unverified rows are ignored. Conflicting verified mappings fail validation.
- Explicit ProviderPolicy objects supplied by the caller.

## Permissions

The job refuses to start unless both API access flags are enabled and the relevant storage permissions are explicitly true:
- MDBList: ratings.
- Kinopoisk: metadata and ratings.

These flags are technical safeguards, not a legal determination. Do not enable them until written permission for the relevant field groups and upstream rights has been confirmed. Review text, author data, review aggregates, LLM processing and redistribution are not used by this job.

## Checkpoint and quota behavior

- Processes at most limit not-yet-completed films per invocation (default 100).
- Atomically rewrites a local JSON checkpoint after each film.
- Completed TMDB IDs are skipped on subsequent invocations.
- Kinopoisk is called only for manually verified ID-crosswalk entries; title/year similarity never creates an automatic link.
- Provider failures are isolated per provider. The checkpoint stores only the exception class, never exception text, URLs, credentials or response bodies.
- Use `run_quota_aware_enrichment` to construct and apply the durable quota guards automatically. The lower-level `run_resumable_enrichment` remains available for tests and explicitly supplied fetchers.

Quota exhaustion is not treated as a provider failure: that provider step is marked `quota_deferred`, checkpointed, and retried on a later invocation after the UTC daily budget resets. The returned report includes `quota_deferred_provider_calls` and uses status `quota_deferred` when no ordinary provider errors occurred but work was deferred.

## Deliberate boundary

This is staging-only local output. No workflow, scheduled job, production write, catalog promotion, or Movie DNA generation is added. A 50–100 film live experiment remains blocked until rights review and quota scheduling are complete.


## Bounded live staging workflow

The manual GitHub Actions workflow `.github/workflows/multisource-staging-enrichment.yml`
downloads a reviewed TMDB catalog artifact from a prior successful import and
runs the CLI `matchcut-enrich-multisource` for 50 or 100 films. It requires the
repository secrets `MDBLIST_API_KEY` and `KINOPOISK_API_TOKEN`, plus three
separate workflow confirmations for MDBList ratings, Kinopoisk metadata, and
Kinopoisk ratings. The confirmations must only be selected when the written
approval actually covers the corresponding persistent field group.

The pilot prioritizes films with a verified mapping. The initial committed
crosswalk contains TMDB 550 ↔ Kinopoisk 361, cross-checked through IMDb ID
`tt0137523`. Since the baseline catalog covers 2010–2024 and does not contain
this 1999 title, the workflow appends a minimal Fight Club fixture to the
working input (not to the original TMDB artifact), guaranteeing one verified
Kinopoisk request in the first pilot. All other Kinopoisk IDs remain unmapped
until individually verified.

The workflow uploads only the checkpoint, quota ledger, and report as a
7-day staging artifact. It does not write to Supabase or production. The
workflow excludes review text, review authors, review aggregates, LLM
processing, and redistribution. The report separates provider statuses,
failures, quota deferrals, and the explicit field scope.
