# Catalog Coverage Criteria

## Purpose and non-goal

These criteria determine whether a TMDB staging sample is structurally usable and broad enough to proceed with catalog and Movie DNA experiments.

They do **not** measure the real-world distribution of films, guarantee cultural representation, or establish that a catalog is complete. TMDB discovery rankings and metadata are not a neutral census. Keep recommendation-quality evaluation on a separate, deliberately designed test set.

## 1. Hard gates: data integrity

A sample must meet all of the following before it can be considered for promotion or downstream processing:

- Every record parses as JSON and conforms to the normalized catalog contract.
- Every record has a unique, positive TMDB ID; no duplicate IDs.
- Every record has a non-empty title and a valid canonical release date/year in the requested range.
- The canonical detail response year matches the staged release date.
- Required/core metadata fields have complete coverage for the fields currently defined as required by the schema.
- No validation errors. Warnings must be reviewed and dispositioned; they are not silently ignored.
- The per-year quota is met, with quotas differing by no more than one, unless the source demonstrably cannot supply the quota. Any shortfall must be reported explicitly rather than backfilled into another year.

These are structural gates. A passing result says nothing by itself about representativeness.

## 2. Coverage diagnostics: warning thresholds

Track the following metrics for every sample and compare them with the 1,000-film baseline:

| Dimension | 1,000-film baseline | Review trigger for the next sample |
|---|---:|---|
| Original languages | 24 | Fewer than 24 distinct languages |
| Production countries | 61 | Fewer than 61 distinct countries |
| Genres | 19 | Fewer than 19 distinct genres |
| Top original-language share | 61.4% | Above 65% |
| US-involved production share | 59.2% | Above 65% |

These are **review triggers, not hard pass/fail thresholds**. A larger sample can change proportions naturally. A trigger requires investigation of the titles and sampling lanes; it does not automatically mean the sample is unusable.

Country and genre counts are multi-label. A film can count toward multiple countries and genres. US-involved production means the United States appears in the production-country metadata, not that the film is exclusively American.

## 3. Title-level audit: long-tail and blind spots

Aggregate counts can conceal poor selection. Inspect actual titles and record counts for at least:

- Documentary
- Animation
- Horror
- Western
- Music
- War
- History
- Mystery / Thriller
- Films from countries and languages that appear only rarely in the sample

For each category, ask:

1. Are there enough distinct titles to make the category usable for discovery and a small Movie DNA pilot?
2. Are selections concentrated in a few highly popular titles?
3. Are there obvious omissions caused by the current language, genre, country, vote-count, or popularity filters?
4. Are the titles genuinely feature films, and do their metadata and release dates look plausible?
5. Does the category need a dedicated discovery lane, or is the low count appropriate for the product's intended catalog?

Do not impose equal genre quotas. Genres overlap, category sizes differ, and some labels are not equally useful for Matchcut's initial use cases. Record the reasoning for any targeted lane changes.

## 4. Temporal and cultural coverage

- Keep the configured release-year range balanced; do not let fallback lanes silently shift records into other years.
- Review language and production-country distributions together. Original language and production country describe different aspects of a film.
- Inspect multi-country productions and films whose original language differs from the dominant production country.
- Treat the English-language and US-involved shares as concentration indicators, not as direct measures of cultural diversity.
- Record the most visible blind spots and the sampling changes made in response.

## 5. Decision outcomes

Each sample review should conclude with one of three outcomes:

- **Accept for the next experiment:** hard gates pass; coverage warnings are understood; no blocking title-level blind spot for the intended experiment.
- **Revise sampling and rerun:** hard gates pass, but coverage or title-level review identifies correctable blind spots.
- **Reject sample:** integrity gates fail, the year range is materially incomplete without an accepted explanation, or the data is unsuitable for downstream processing.

A sample accepted for Movie DNA experimentation is not automatically approved for production publication.

## 6. 1,000-film baseline and next checkpoint

The 1,000-film staging run (#7) provides the current baseline:

- 1,000 unique films; zero validation errors and warnings.
- 24 original languages; English share 61.4%.
- 19 genres.
- 61 production countries; US-involved production share 59.2%.
- 66–67 films per year across 2010–2024.
- Core metadata fields reported at 100%; keywords at 89.6%.

The baseline is structurally clean and more diverse than the earlier 100-film sample, but it is still heuristic. Documentary and several niche genres are thinly represented. The next step is to audit the 1,000-film titles against section 3, adjust targeted discovery lanes only where justified, and then run the 5,000-film staging experiment.

No sample reviewed under this document is written to production automatically.
