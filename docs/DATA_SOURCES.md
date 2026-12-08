# Data Sources & Access Matrix

> Reviewed: 2026-12-08. Provider selection is a product decision, not blanket permission to collect, retain, redistribute, or process data with an LLM.

## Selected providers

1. TMDB — canonical movie catalog.
2. IMDb — ratings and reviews.
3. Letterboxd — ratings and reviews.
4. Kinopoisk — ratings and reviews.
5. Rotten Tomatoes — critic and audience ratings/reviews.

## Current integration decision

| Provider | Intended role | Verified path / restriction | Decision |
|---|---|---|---|
| TMDB | Catalog, metadata, native rating | Official v3 API; bearer token or API key; developer use requires attribution | Implement first |
| IMDb | Rating and reviews | Official TSV datasets are limited to personal, non-commercial use and may not be repurposed into an online/offline movie database except individual personal use; review data is a separate licensed product | Do not ingest into shared Matchcut DB without written permission |
| Letterboxd | Ratings and reviews | API is request-only; current access page says it is not granting access for recommendation, data-analysis, LLM/GPT, private/personal projects, or recreating paid features | Blocked for Matchcut recommendation/LLM use unless written permission/policy change |
| Kinopoisk | Russian ratings and reviews | No general official public API identified; third-party unofficial APIs exist and expose review endpoints | Evaluate provider terms and rights before enabling |
| Rotten Tomatoes | Critic/audience scores and reviews | RT requests a licensing proposal for API/data feeds and brand use | Blocked pending written access |

## TMDB

Official docs:
- Getting started: https://developer.themoviedb.org/docs/getting-started
- Authentication: https://developer.themoviedb.org/docs/authentication-application
- FAQ / attribution: https://developer.themoviedb.org/docs/faq

API base: https://api.themoviedb.org/3

Use the read access bearer token in the Authorization header. Do not put credentials in code, URLs, logs, or Git. TMDB's developer API is available for non-commercial use subject to its terms and attribution requirements. Use /discover/movie and /movie/{id}?append_to_response=credits,keywords. Respect rate limits and attribution/logo requirements.

## IMDb

Official information: https://developer.imdb.com/non-commercial-datasets/

IMDb states that its public non-commercial datasets are for personal, non-commercial use and cannot be repurposed to create an online/offline movie database except for individual personal use. A shared friends-only app still creates a shared catalog; do not assume it qualifies. Do not scrape IMDb or import the public datasets into Matchcut without written permission for this exact use. Licensed products are a separate route.

## Letterboxd

- API access: https://letterboxd.com/api-beta/access/
- API docs: https://api-docs.letterboxd.com/

The current access page explicitly excludes recommendation, data-analysis/visualization, LLM/GPT, private/personal projects, and recreating paid features from the use cases for which API access is being granted. Do not scrape, reverse-engineer private endpoints, or use member exports as a workaround for populating Matchcut's recommendation corpus.

## Kinopoisk

No general official public developer API was identified. A third-party unofficial API documents film details and reviews: https://kinopoiskapiunofficial.tech/documentation/api/

This is not an official Kinopoisk API. A third-party token does not establish rights to reuse the underlying content. Confirm provider terms, quotas, source rights, review-text retention, and LLM-processing permission before enabling an adapter. Do not scrape kinopoisk.ru or bypass access controls.

## Rotten Tomatoes

Licensing information: https://www.rottentomatoes.com/help_desk/licensing

RT asks applications integrating data via APIs/data feeds to submit a proposal for review and access. Do not scrape scores, critic reviews, audience reviews, consensus text, or branded assets. Keep the adapter disabled until written access and attribution/linking requirements are confirmed.

## Required provider policy flags

Each adapter must declare:
- enabled
- access_basis: official_api | open_dataset | licensed_feed | third_party_api | manual
- can_store_metadata
- can_store_ratings
- can_store_review_text
- can_process_with_llm
- can_redistribute
- attribution_required
- retention_policy
- terms_reviewed_at

Unknown permission is false. A successful HTTP response does not imply permission.

## Sequence

1. Implement TMDB catalog import.
2. Keep IMDb disabled pending permission for a shared database.
3. Keep Letterboxd disabled for recommendation/LLM use under the currently published policy.
4. Evaluate Kinopoisk third-party provider rights and terms.
5. Request Rotten Tomatoes access and keep disabled pending approval.

Non-commercial intent does not override provider terms, copyright, database rights, rate limits, or LLM-processing restrictions.
