# Local movie data

This directory contains local working copies only. Generated provider data is intentionally excluded from Git.

## Directories

- `staging/` — downloaded, unreviewed staging exports.
- `catalog/` — manually reviewed and validated local catalog snapshots.
- `samples/` — small synthetic examples for documentation and tests.

## Promotion flow

1. Download a staging artifact from a successful GitHub Actions run.
2. Validate it with `matchcut-catalog-validate`.
3. Inspect the records and the validation report.
4. Promote only after manual review with `matchcut-catalog-promote --confirm-reviewed`.

Promotion creates `catalog/movies.jsonl` and `catalog/manifest.json`. It does not publish to Supabase or deploy production data.

Do not commit provider dumps, generated catalogs, credentials, or raw API responses.
