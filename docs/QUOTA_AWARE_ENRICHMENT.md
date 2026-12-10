# Quota-aware provider orchestration

## Purpose

Wrap the existing two-argument provider fetchers before passing them to
`run_resumable_enrichment`. The wrapper applies a durable UTC-day request
budget, a per-invocation budget, minimum spacing, and bounded transient retries.

## Configuration baseline

Conservative initial ceilings (not provider guarantees):
- MDBList: at most 900 attempts per UTC day; at most 100 per process invocation.
- Kinopoisk Unofficial API: at most 450 attempts per UTC day; at most 100 per process invocation.
- Minimum spacing: 1.0 second between calls to either provider.
- Retry: up to 3 retries for HTTP 429/5xx and connection/time-out errors.
- Honor a provider-provided `retry_after_seconds` attribute when available;
  otherwise use exponential backoff starting at 2 seconds.

These are safety ceilings, not permission to access or store data. Reconfirm
current account-specific limits before any live run. Retry attempts count
against both budgets.

## Durable ledger

The JSON ledger stores only schema version, UTC date, provider attempt counts,
and last attempt timestamps. It contains no film IDs, credentials, URLs,
response bodies, or provider data. It is reset on the next UTC date.

The ledger is written atomically **before** each network attempt. A crash may
therefore consume budget without a completed request; this is deliberate
fail-safe accounting. If the ledger is corrupt or unreadable, calls fail closed.

## Integration

Construct one `QuotaAwareFetcher` per provider, sharing a ledger path but
using distinct provider keys, then pass them as `mdblist_fetcher` and
`kinopoisk_fetcher` to `run_resumable_enrichment`. Recreate wrappers for a
new process invocation; the durable daily budget survives process restarts.

This module does not enable provider policies, establish legal rights, launch
workflows, run live calls, or write production data. Live staging remains
blocked until written rights approval is confirmed.
