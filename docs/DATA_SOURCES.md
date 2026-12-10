# Data Sources & Access Matrix

> Reviewed: 2026-12-10. Technical API access and permission to retain, redistribute, or process provider data are separate questions.

## Canonical source roles

1. **TMDB — canonical catalog and identity anchor.** Initial discovery, TMDB ID, base metadata, credits, keywords, synopsis and images, subject to TMDB terms and attribution.
2. **MDBList — cross-provider ratings and supplemental metadata.** Use its lookup by TMDB/IMDb ID to retrieve available source-specific ratings, vote counts and selected metadata. MDBList is an aggregator; retain the original rating provider identity rather than treating MDBList as the creator of every score.
3. **Kinopoisk Unofficial API — Russian-market enrichment.** Third-party API for Kinopoisk IDs, Russian-language metadata, Kinopoisk ratings/votes, critic ratings and review aggregates. This is not an official Kinopoisk API.
4. **IMDb, Letterboxd, Rotten Tomatoes, Metacritic, Trakt — upstream signals only when returned by MDBList.** Their appearance in an MDBList response does not grant Matchcut independent access or rights to their underlying datasets.

## Technical verification (2026-12-10)

GitHub Actions workflow `.github/workflows/multisource-api-smoke-test.yml` successfully returned HTTP 200 for all five checks in run [48545194070](https://github.com/keyboardrunner/matchcut-app/actions/runs/48545194070):

- MDBList lookup by IMDb ID `tt0137523`.
- MDBList lookup by TMDB ID `550`.
- Kinopoisk keyword search for Fight Club.
- Kinopoisk film details for Kinopoisk ID `361`.
- Kinopoisk reviews endpoint for film `361`.

The artifact confirms response shapes and technical reachability only. It is not a license or approval to retain, redistribute, or submit the returned content to an LLM.

## Provider capability and limits

| Provider | Intended role | Technically verified fields | Limits / status |
|---|---|---|---|
| TMDB | Canonical catalog | IDs, metadata, credits, keywords, native TMDB rating | Active staging importer; follow TMDB terms and attribution |
| MDBList | Rating aggregator and supplemental metadata | IMDb/Metacritic ratings in the Fight Club sample; source, score, votes, IDs, genres, runtime, budget/revenue, language, country, certification, streaming fields | Free tier: 1,000 requests/day; max 1,000 reads and 300 writes per 5-minute window. API access works. Reuse/retention rights need confirmation |
| Kinopoisk Unofficial API | Russian metadata, ratings and audience aggregates | Kinopoisk ID, IMDb ID, KP/IMDb/critic scores and vote counts, Russian synopsis, genres, countries, runtime, age rating, review totals and sentiment counts | New-user daily quota is documented as 500 requests/day; 25 requests/sec also applies, with endpoint-specific limits. Third-party API; retention and processing rights need confirmation |
| IMDb | Upstream rating source via MDBList | IMDb rating and vote count may be present in MDBList response | Do not independently ingest IMDb datasets or reviews; MDBList pass-through does not waive IMDb restrictions |
| Letterboxd | Upstream rating source via MDBList | May be present depending on title/response | Letterboxd API access policy excludes recommendation/data-analysis/LLM use cases currently; do not treat MDBList aggregation as a workaround |
| Rotten Tomatoes | Upstream critic/audience source via MDBList | May be present depending on title/response | RT licensing required for direct use; MDBList response does not prove a sublicense |
| Metacritic | Upstream critic/user rating source via MDBList | Critic score and vote count were present in smoke-test sample | Confirm MDBList and upstream rights before persistent use |

Official/reference documentation:
- MDBList API: https://docs.mdblist.com/docs/api and https://api.mdblist.com/docs/
- MDBList terms: https://mdblist.com/terms/
- Kinopoisk Unofficial API docs: https://kinopoiskapiunofficial.tech/documentation/api/
- Kinopoisk Unofficial API rate information: https://kinopoiskapiunofficial.tech/rates
- TMDB developer docs: https://developer.themoviedb.org/docs/getting-started
- IMDb dataset terms: https://developer.imdb.com/non-commercial-datasets/
- Letterboxd API access: https://letterboxd.com/api-beta/access/
- Rotten Tomatoes licensing: https://www.rottentomatoes.com/help_desk/licensing

## Data mapping

### MDBList

Preserve each rating as its own record with its upstream source key (for example `imdb`, `metacritic`, `letterboxd`, `tomato`, `tmdb`, `trakt` when present), native score, normalized score if explicitly supplied, vote count, and source URL/reference. Never average sources into a universal rating.

Potential supplemental catalog fields: external IDs, genres, runtime, original/spoken language, country, certification/age rating, budget, revenue, production companies, awards, trailer, and streaming/watch-provider availability. Streaming availability is volatile and must be treated as a timestamped snapshot, not canonical movie metadata.

### Kinopoisk

Potential fields: `kinopoiskId`, `imdbId`, Russian/original titles, year, runtime, genres, countries, age rating, Russian synopsis, Kinopoisk rating and vote count, IMDb rating and vote count, film-critic rating and vote count, and review aggregate counts (total / positive / neutral / negative).

IMDb values returned by Kinopoisk are still IMDb-origin values. Keep their provider identity and do not duplicate them as Kinopoisk ratings.

Review text is not part of the default ingestion contract. Do not retain full review bodies, author names, or submit review text to an LLM until written permission explicitly covers storage, derived analysis, retention, and redistribution. Aggregate counts may also require confirmation before persistent use.

## Rights and processing policy

A successful API response is not permission. For each provider and field group, record:
- `access_basis`;
- `can_store_metadata`;
- `can_store_ratings`;
- `can_store_review_aggregates`;
- `can_store_review_text`;
- `can_process_with_llm`;
- `can_redistribute`;
- attribution requirements;
- retention policy and review date.

Unknown permission is false. Until confirmed, adapters may run controlled smoke tests and inspect temporary diagnostics, but persistent catalog import and LLM processing remain disabled for that provider. Never use scraping, private endpoints, or access-control workarounds.

## Existing restrictions retained

- IMDb public TSV datasets are limited to personal, non-commercial use and cannot be repurposed into a shared movie database without written permission.
- Letterboxd's current API access policy excludes recommendation, data-analysis/visualization and LLM/GPT use cases.
- Rotten Tomatoes requires a licensing proposal for API/data feeds and brand use.
- Kinopoisk Unofficial API is a third-party service; its token does not establish rights to underlying Kinopoisk content.
- MDBList terms require compliance with applicable laws and third-party provider terms. Its API key is for access, not an automatic sublicense to every upstream source.

## Activation sequence

1. Keep TMDB as the canonical catalog and ID anchor.
2. Complete written rights/retention review for MDBList and Kinopoisk with the API operators, including upstream rights where relevant.
3. Implement isolated, policy-gated adapters and normalized staging outputs.
4. Run a small staging enrichment sample; compare field coverage, match accuracy, API cost/quota and data quality.
5. Enable only approved field groups. Keep full review text and LLM processing disabled until explicitly approved.
