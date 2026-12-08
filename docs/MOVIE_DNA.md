# Movie DNA

> Schema status: v1.0.0 proposal. Numeric values are estimates of degree/intensity, not objective truths or probabilities. Validate the rubric on a stratified human-reviewed sample before using it as a strong ranking signal.

## 1. Purpose and boundaries

Movie DNA is a structured, versioned profile of a film used by Candidate Retrieval, Vibe Match, Taste Match, and Session Model.

Keep three concepts separate:
- **Movie metadata**: factual catalog fields such as title, release year, runtime, genres, cast, crew, language, countries, and external IDs.
- **Content DNA**: characteristics inferred from the film itself or permitted descriptions of its content.
- **Audience DNA**: how audiences describe and respond to the film, based on permitted audience evidence.

Provider ratings are stored separately in movie_ratings. Do not copy or average provider ratings into Content DNA. A provider's rating scale and vote count must remain intact.

## 2. Numeric scale contract

- All intensity/degree measurements use continuous numbers in [0,1].
- These are not booleans. 0.0 means the minimum expression of that characteristic; 1.0 means the maximum expression.
- For example, tension 0.0 = almost no sustained tension, 0.5 = moderate tension, 1.0 = extremely intense/sustained tension.
- Null means insufficient evidence. It does not mean zero, neutral, or average.
- Confidence is a separate [0,1] measure of evidence quality/consistency, not the strength of the characteristic.
- Each axis needs a written definition, direction, and anchor examples.
- Avoid false precision: values such as 0.73 are model estimates, not laboratory measurements.

## 3. Content DNA v1.0.0

### 3.1 Narrative DNA

| Field | Type | Meaning |
|---|---|---|
| core_themes | string[] | Main ideas explored |
| subthemes | string[] | Secondary ideas |
| plot_complexity | float/null | Complexity of plot construction and interpretation |
| narrative_structure | enum/null | linear, nonlinear, episodic, fragmented, circular, anthology |
| storytelling_pace | enum/null | slow_burn, moderate, fast_paced, variable |
| conflict_types | string[] | e.g. internal, interpersonal, social, political, survival |
| character_driven | float/null | Degree to which character choices drive the film |
| plot_driven | float/null | Degree to which events/mechanics drive the film |
| narrative_ambiguity | float/null | Degree of unresolved interpretation |
| ending_type | enum/null | closed, open, ambiguous, tragic, optimistic, bittersweet |
| twist_intensity | float/null | Strength/prominence of major reversals or reveals |

### 3.2 Emotional DNA

All numeric fields are float/null in [0,1].

| Field | Meaning |
|---|---|
| tension | Sustained pressure from threat, conflict, or uncertainty |
| suspense | Anticipation about what will happen next |
| anxiety | Unease, worry, or dread experienced by the viewer |
| sadness | Degree of sadness the film tends to evoke |
| joy | Degree of positive delight or happiness |
| humor | Prominence/intensity of comic effect |
| warmth | Emotional warmth, affection, or tenderness |
| awe | Wonder, grandeur, or astonishment |
| discomfort | Deliberately unsettling or uncomfortable effect |
| hopefulness | Optimism or sense of possibility |
| melancholy | Reflective, wistful, or subdued sadness |
| darkness | Thematic/tonal bleakness and grimness |

These dimensions can coexist. High humor does not imply low tension; high sadness does not imply low warmth. They describe the overall film experience, not individual scenes.

### 3.3 Aesthetic DNA

| Field | Type | Meaning |
|---|---|---|
| visual_style | string[] | e.g. naturalistic, expressionist, surreal, minimalist |
| cinematography_style | string[] | e.g. handheld, symmetrical, long takes, static framing |
| color_palette | string[] | e.g. muted, saturated, monochrome, warm, cold |
| lighting_style | string[] | e.g. high contrast, natural light, low-key |
| atmosphere | string[] | e.g. oppressive, dreamlike, intimate, expansive |
| editing_rhythm | enum/null | deliberate, measured, brisk, rapid, variable |
| sound_design | string[] | e.g. immersive, sparse, abrasive, ambient |
| music_style | string[] | e.g. orchestral, electronic, jazz, minimal, none |
| visual_density | float/null | Degree of visual information/detail |
| realism | float/null | Degree of grounded realism |
| surrealism | float/null | Degree of dreamlike/unreal imagery or logic |
| weirdness | float/null | Degree of unconventional form, world, or storytelling |

### 3.4 Viewing Experience

All numeric fields are float/null in [0,1].

| Field | Meaning |
|---|---|
| cognitive_demand | Attention and interpretation effort required |
| emotional_intensity | Overall strength of emotional engagement |
| pacing | Slow-to-fast perceived viewing pace |
| accessibility | Ease of following and entering the story |
| rewatchability | Potential to reward repeat viewing |
| conversation_potential | Likelihood of prompting discussion |
| group_suitability | Suitability for a shared/group viewing context |
| casual_viewing | Suitability for low-attention, casual viewing |
| attention_required | Degree of sustained attention required |
| mood_dependency | How much enjoyment may depend on the viewer's current mood |

Group suitability and casual viewing are hypotheses about a broad audience, not guarantees for every group.

## 4. Audience DNA v1.0.0

Audience DNA must be based on permitted, sufficiently representative audience evidence. Do not infer it from synopsis or metadata alone.

| Field | Type | Meaning |
|---|---|---|
| audience_sentiment | float/null [-1,1] | Aggregate positive/negative tone of audience reactions |
| emotional_impact | float/null [0,1] | How strongly viewers report being affected |
| controversy | float/null [0,1] | Degree of public disagreement/controversy |
| divisiveness | float/null [0,1] | Degree to which audience reactions split into opposing groups |
| perceived_slow_pacing | float/null [0,1] | Frequency/intensity of audience perception that pacing is slow |
| perceived_complexity | float/null [0,1] | Audience perception of complexity |
| discussion_frequency | float/null [0,1] | Relative frequency of substantive discussion |
| audience_tags | string[] | Recurrent audience descriptors |

Audience DNA is a summary of audience response, not an objective description of the film. Keep audience cohorts and provider origins separate where data permits.

## 5. Source ratings

Store each provider rating independently in movie_ratings:
- provider: tmdb, imdb, letterboxd, kinopoisk, rotten_tomatoes;
- rating_type: user_rating, critic_score, audience_score;
- score and original scale min/max;
- vote_count;
- fetched_at and source URL.

Examples of distinct measures include IMDb/TMDB-style user ratings, Letterboxd member ratings, Kinopoisk rating, Rotten Tomatoes Tomatometer (critics) and Popcornmeter (audience). Do not average them into one universal score.

## 6. Provenance and confidence

For each non-null inferred dimension store:
- value;
- confidence;
- evidence references (source IDs or hashes);
- method: rule_based, llm_inferred, human_reviewed, hybrid;
- optional short rationale.

The JSON contract is schemas/movie-dna.schema.json. The top-level dimension_evidence map uses paths such as content_dna.emotional.tension. Store schema_version, generator_version, model/prompt version, and generated_at.

## 7. Legacy core dimensions

The earlier 10-axis prototype (energy, mood, tone, complexity, atmosphere, tension, emotionality, pacing, darkness, weirdness) is retained as a conceptual reference, not a second competing schema. Map these concepts into v1.0.0 as follows:
- energy -> emotional / viewing_experience interpretation; add only if tests show it is useful as a distinct axis;
- mood -> audience-independent emotional tone, to be represented by the combination of emotional fields rather than one overloaded axis;
- tone -> narrative/overall tone, represented by darkness and emotional profile;
- complexity -> narrative.plot_complexity and viewing_experience.cognitive_demand;
- atmosphere -> aesthetic.atmosphere;
- tension -> emotional.tension;
- emotionality -> viewing_experience.emotional_intensity;
- pacing -> narrative.storytelling_pace and viewing_experience.pacing;
- darkness -> emotional.darkness;
- weirdness -> aesthetic.weirdness.

Do not store duplicate aliases in the production schema unless a measured retrieval use case requires them.

## 8. Processing principles

1. Metadata ingestion and DNA generation are separate jobs.
2. Use only source material whose storage and LLM processing are permitted.
3. Do not infer Audience DNA from Content DNA.
4. Do not infer Content DNA from ratings alone.
5. Missing evidence yields null and lower overall completeness.
6. LLM outputs must pass JSON Schema and semantic validation.
7. Preserve every prior DNA version; never overwrite history.
8. Route low-confidence or contradictory profiles to needs_review.

## 9. Not in scope

- a universal film-quality score;
- prediction that a specific person will like a film;
- box-office prediction;
- individual critic taste profiles;
- scene-by-scene annotation;
- streaming availability without a current licensed source.

## 10. Quality criteria

- Values are null or within the documented range.
- Booleans are invalid for intensity axes.
- Confidence is separate from value.
- Audience claims have audience evidence.
- Every inferred value has provenance.
- Tags use stable machine-readable identifiers.
- Schema and generator versions are present.
- The profile can be recalculated without losing prior versions.
