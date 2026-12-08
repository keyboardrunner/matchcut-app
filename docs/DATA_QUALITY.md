# Movie Data Quality & Validation

## Quality dimensions

Evaluate identity integrity, metadata completeness, source freshness, source permission, cross-source consistency, DNA completeness, confidence, and evidence coverage.

## Catalog validation

A publishable movie needs a stable canonical ID, at least one verified external ID, a title/original title, feature-film type, and provider/source timestamp. Optional fields remain null when absent. Never fabricate runtime, country, cast, language, or synopsis.

## Identity checks

- Unique provider + external ID.
- Duplicate TMDB ID is a hard failure.
- Same title/year is a review candidate, not an automatic merge.
- Ambiguous cross-provider matches stay unlinked pending review.

## Movie DNA checks

- Numeric dimensions are null or in [0,1]; booleans are invalid.
- Confidence is null or in [0,1].
- Unknown values remain null.
- Tags belong to the controlled vocabulary.
- Enums match the schema.
- Audience DNA requires audience evidence.
- Every non-null inferred value references evidence and a method.
- Schema and generator versions are present.

## Confidence guidance

Indicative, to be calibrated:
- 0.00–0.39: very weak; do not rank on it without fallback.
- 0.40–0.59: weak; apply substantial uncertainty penalty.
- 0.60–0.79: moderate; use cautiously.
- 0.80–1.00: strong, subject to evidence checks.

Confidence is not a probability that the film is good or that a user will like it.

## Human evaluation set

Create a stratified gold set of 100–200 films across decades, regions, languages, genres, popularity levels, and stylistic extremes. Have reviewers independently assess a subset of dimensions using the same rubric. Inspect agreement and drift by genre, language, decade, and source coverage.

## Release gates

Do not publish if JSON Schema validation fails, source permission is unknown/false, provenance is missing, the model invents unsupported facts, or a numeric value is outside [0,1].

Track metadata fill rate, DNA fill rate/null rate by dimension, mean confidence, source coverage, validation failures, manual corrections, and disagreement by genre/language/decade.
