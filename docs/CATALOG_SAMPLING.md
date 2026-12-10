# Catalog Sampling Strategy

## Purpose

The catalog is intended to support discovery across different kinds of cinema, not to reproduce TMDB's global popularity ranking. Sampling is a controlled coverage strategy, not a statistically representative estimate of films watched by audiences.

## v2: year-balanced, diversity-aware sampling

For a requested target of **N** films across an inclusive release-year range:

1. Split N as evenly as possible across every release year. Per-year quotas differ by at most one.
2. Within each year's quota, reserve roughly 40% for broad discovery: popularity and vote-count rankings.
3. Use the remaining slots for targeted discovery lanes:
   - original-language filters (with_original_language);
   - genre filters (with_genres);
   - origin-country filters (with_origin_country).
4. Rotate the target language, genre, and country across years so the same few categories do not dominate every year.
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

The TMDB language=en-US request parameter controls localized response fields; it does **not** mean the importer selects only English-language films. original_language is the signal used for language coverage.

## How to interpret a sample

A passing validation report means the file is structurally sound and meets the current schema checks. It does not prove that the sample is balanced across every cultural, genre, popularity, or audience dimension.

Review the coverage report before using the sample to judge recommendation quality. A 100-film sample is suitable for pipeline smoke tests and basic UX prototyping, not for meaningful claims about ranking quality or long-tail discovery.

Do not force every country, language, and genre into equal proportions. The production catalog should be broad enough to support discovery, while recommendation evaluation should use a separate, deliberately designed test set.

## Next-stage catalog plan

Before expanding toward the 10,000–15,000 film target:

1. Run a 500–1,000 film sample using this strategy.
2. Compare its language, genre, and country distributions with the previous sample.
3. Inspect the actual titles, not only aggregate metrics, for obvious blind spots or repetitive selection.
4. Tune the target lists and per-lane allocation based on those results.
5. Preserve source query, ranking pass, retrieval timestamp, and provider IDs as provenance.
6. Keep popularity and vote-count selection signals separate from user ratings and Matchcut's own recommendation scores.
7. Re-run validation and compare coverage reports between catalog versions.
