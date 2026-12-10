# Catalog Sampling Strategy

## Purpose

The catalog should support discovery across different kinds of cinema, not reproduce TMDB's global popularity ranking. Sampling is a controlled coverage strategy, not a statistically representative estimate of films watched by audiences or of the world's film production.

## v2: year-balanced, diversity-aware sampling

For a requested target of **N** films across an inclusive release-year range:

1. Split N as evenly as possible across every release year. Per-year quotas differ by at most one.
2. Within each year's quota, reserve roughly 40% for broad discovery: popularity and vote-count rankings.
3. Use the remaining slots for targeted discovery across all three dimensions. At larger per-year quotas, split each dimension across several rotating language, genre, and origin-country targets rather than assigning one target to an entire year.
4. Rotate target windows across years. The importer currently uses up to 4 language, 5 genre, and 5 country targets per year when the corresponding allocation is large enough; small smoke-test quotas use fewer targets. Split each dimension's quota as evenly as possible across its selected lanes.
5. Deduplicate globally by TMDB ID. If lanes overlap or a target lane runs out of results, continue paging and use broad popularity/vote-count fallback lanes to fill the year quota.
6. Verify the canonical release year from the movie details response before staging a record.
7. Save progress after each film. On resume, count staged records by release year and fill only the remaining per-year quota.

Adult content and videos remain excluded. The minimum vote-count filter is configurable; no minimum rating is applied.

The language, genre, and country target lists are discovery coverage targets, not a claim that every category deserves an equal share in the final catalog. The current rotating list is deliberately finite and should be revised using observed coverage and product needs.

## Coverage diagnostics

Every validation report includes:

- release-year distribution;
- original-language distribution;
- genre distribution (multi-label);
- production-country distribution (multi-label);
- optional metadata fill rates;
- distinct language, genre, and production-country counts;
- top original-language share;
- share of records with US production involvement.

These metrics answer different questions. Genre and country counts are multi-label: one film can contribute to multiple categories. The US production share means the US appears among a film's production countries; it does not mean the film is exclusively American.

The TMDB `language=en-US` request parameter controls localized response fields; it does **not** mean the importer selects only English-language films. `original_language` is the signal used for language coverage.

## Coverage acceptance criteria

Use the criteria in [CATALOG_COVERAGE_CRITERIA.md](CATALOG_COVERAGE_CRITERIA.md) when reviewing a staging sample. They deliberately separate hard data-quality gates from coverage warnings and manual title audits.

A passing structural validation report does not prove broad cultural or genre coverage. Coverage diagnostics must be reviewed independently, and no heuristic sample should be described as statistically representative.

## How to interpret a sample

A passing validation report means the file is structurally sound and meets the current schema checks. It does not prove that the sample is balanced across every cultural, genre, popularity, or audience dimension.

Review the coverage report before using the sample to judge recommendation quality. A 100-film sample is suitable for pipeline smoke tests and basic UX prototyping, not for meaningful claims about ranking quality or long-tail discovery.

Do not force every country, language, and genre into equal proportions. The production catalog should be broad enough to support discovery, while recommendation evaluation should use a separate, deliberately designed test set.

## Next-stage catalog plan

1. Apply the coverage review criteria to the 1,000-film baseline and inspect actual titles in underrepresented categories.
2. Use multi-target rotating discovery lanes so larger year quotas cover several genres, languages, and countries within each year; retain title-level review and do not blindly optimize aggregate counts.
3. Run a 5,000-film staging sample after the revised strategy is ready.
4. Compare coverage and title-level diversity with the 1,000-film baseline.
5. Preserve source query, ranking pass, retrieval timestamp, and provider IDs as provenance.
6. Keep popularity and vote-count selection signals separate from user ratings and Matchcut's own recommendation scores.
7. Re-run validation and compare coverage reports between catalog versions.
