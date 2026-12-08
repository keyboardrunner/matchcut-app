# Movie DNA Generator

> Proposed processing contract. The generator is separate from ingestion and must not process a provider's data with an LLM unless that provider permits it.

## Responsibility

Convert permitted evidence into a versioned Movie DNA profile. It does not judge film quality or replace deterministic recommendation ranking.

## Input evidence

Depending on provider permission:
- metadata and synopsis;
- genres and keywords;
- permitted critic/editorial descriptions;
- permitted audience review aggregates or text;
- permitted rating aggregates;
- human-reviewed annotations.

Each evidence item records provider, source reference, language, collection time, usage basis, and LLM-processing permission. Do not pass full review text to an LLM merely because it can be fetched.

## Output groups

- Narrative DNA: themes, subthemes, plot complexity, narrative structure, storytelling pace, conflict types, character/plot-driven balance, ambiguity, ending type, twist intensity.
- Emotional DNA: tension, suspense, anxiety, sadness, joy, humor, warmth, awe, discomfort, hopefulness, melancholy.
- Aesthetic DNA: visual style, cinematography, color palette, lighting, atmosphere, editing rhythm, sound design, music style, visual density, realism, surrealism.
- Viewing Experience: cognitive demand, emotional intensity, pacing, accessibility, rewatchability, conversation potential, group suitability, casual viewing, attention required, mood dependency.
- Audience DNA: sentiment, emotional impact, controversy, divisiveness, perceived pacing/complexity, discussion frequency, audience tags, and provider-specific rating summaries.

Metadata (title, cast, release date, runtime, genres, IDs) stays outside DNA.

## Numeric scale

All intensity/degree values are continuous [0,1], never booleans. Example for tension: 0.0 = almost no sustained tension; 0.5 = moderate; 1.0 = extremely intense/sustained. The number describes degree, not probability. Null means insufficient evidence. Confidence is separate and describes evidence quality/consistency, not feature intensity.

Do not assume 0.5 is neutral for every axis. Each dimension needs a documented direction and anchor examples in MOVIE_DNA.md.

## Evidence and confidence

For each inferred dimension, store value, confidence, evidence_refs, and method (llm_inferred | rule_based | human_reviewed). Do not infer Audience DNA from synopsis alone or Content DNA from aggregate ratings alone.

## Extraction

1. Validate source permissions.
2. Normalize language and deduplicate evidence.
3. Build a compact evidence packet with source labels.
4. Request strict JSON matching the versioned schema.
5. Require short evidence-based rationale for each non-null value.
6. Validate enums, tags, ranges, and required fields.
7. Check consistency between related axes.
8. Store profile version and evidence manifest.
9. Route low-confidence/conflicting outputs to needs_review.
10. Preserve all prior versions.

The model must return null when evidence is insufficient, distinguish plot facts from audience interpretation, avoid unsupported claims, avoid spoilers unless explicitly required, and not copy long copyrighted passages.

## Processing modes

- Metadata-only baseline: provisional Content DNA from synopsis, keywords and metadata, conservative confidence.
- Evidence-enriched Content DNA: permitted critic/editorial descriptions and film-content evidence.
- Audience DNA: requires representative, permitted audience evidence; otherwise leave null.
- Human review: calibrate difficult axes and resolve conflicts.

Store schema_version, generator_version, model provider/id, prompt_version, evidence_manifest, generated_at, and validation_status.
