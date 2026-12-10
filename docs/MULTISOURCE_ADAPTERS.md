# Multi-source adapters: first implementation slice

## What is implemented

- Isolated MDBList lookup by exact TMDB ID.
- Isolated Kinopoisk film-details lookup by an already verified Kinopoisk ID.
- Normalizers that preserve upstream rating identity instead of combining scores.
- A fail-closed policy object. API fetching, metadata storage, rating storage, review aggregates, review text, LLM processing and redistribution are separate permissions.
- Unit tests using mocked HTTP responses; tests do not require provider credentials or make live requests.

## Deliberate limitations

This is an adapter foundation, not an enabled enrichment job. Both providers' API access flags default to false. Even when a caller explicitly enables a diagnostic fetch, the adapter only returns an in-memory response. It does not write JSONL, a database, logs or artifacts. Storage checks fail unless the relevant field-group permission is explicitly true.

The Kinopoisk adapter accepts only an exact verified Kinopoisk ID. Keyword search is intentionally not used for automatic identity linking. Review bodies and author-identifiable fields are not normalized. No LLM integration is present.

## Next implementation stages

1. Obtain and document written permission for each provider and field group, including upstream rights where applicable.
2. Add a verified ID-crosswalk resolver and fixture-based matching tests.
3. Add a resumable, quota-aware staging job with explicit approved policy configuration and redacted diagnostics.
4. Add schema/validation support for provider snapshots and source-specific rating observations.
5. Run a 50–100 film staging experiment only for approved field groups; compare match rate, coverage, conflicts, quota use and failures.
6. Connect permitted evidence to Movie DNA only after its source-level LLM permission is confirmed.

No production database writes are part of this milestone.
