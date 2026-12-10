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
