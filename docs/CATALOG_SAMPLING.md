# Catalog Sampling Strategy

## Purpose

The first catalog sample is an engineering dataset used to verify ingestion, normalization, validation, and early recommendation experiments. It is not intended to estimate the distribution of films watched by the general population.

## v1: balanced year coverage

For a requested target of **N** films across an inclusive year range:

1. Split N as evenly as possible across every release year. The per-year quotas differ by at most one.
2. Within each year's quota, allocate roughly half to `popularity.desc` and the remainder to `vote_count.desc`.
3. Deduplicate globally by TMDB ID. If the second ranking pass returns films already staged by the first, continue paging until that pass's quota is met or TMDB has no more pages.
4. Save progress after each film. On resume, count staged records by release year and fill only the remaining per-year quota.
5. Keep adult content and videos excluded. Use a low vote-count floor for the first sample; do not filter on a minimum rating.

For 100 films from 2010 through 2024, this produces 6–7 films per year, rather than allowing the first year to consume the entire target.

## Coverage diagnostics

Every validation report includes:

- release-year distribution;
- original-language distribution;
- genre distribution (multi-label);
- production-country distribution (multi-label);
- optional metadata fill rates.

These metrics answer different questions. Year quotas are enforced during collection. Language, genre, and country are initially observed rather than forced into equal quotas, because doing so with a 100-film sample would create brittle and artificial selection rules.

The TMDB `language=en-US` request parameter controls localized response fields; it does **not** mean the importer selects only English-language films. Use `original_language` to inspect production language.

## How to interpret the first sample

A passing validation report means the file is structurally sound and meets the current schema checks. It does not prove that the sample is balanced across every cultural, genre, popularity, or audience dimension.

Review the coverage report before using the sample to judge recommendation quality. A 100-film sample is suitable for pipeline smoke tests and basic UX prototyping, not for meaningful claims about ranking quality or long-tail discovery.

## Next-stage catalog plan

Before expanding toward the 10,000–15,000 film target:

1. Review the first sample's language, genre, and country distributions.
2. Define explicit coverage goals for decades, genres, original languages, countries/regions, and popularity bands.
3. Add targeted discovery passes for underrepresented strata, with a documented cap per stratum.
4. Preserve source query, ranking pass, retrieval timestamp, and provider IDs as provenance.
5. Keep popularity and vote-count selection signals separate from user ratings and Matchcut's own recommendation scores.
6. Re-run validation and compare coverage reports between catalog versions.

Do not force all dimensions into equal proportions. The production catalog should be broad enough to support discovery, while recommendation evaluation should use a separate, deliberately designed test set.
