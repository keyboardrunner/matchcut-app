-- Matchcut canonical movie catalog foundation.
-- Provider data retention and RLS must follow docs/DATA_SOURCES.md.
-- This migration intentionally does not expose provider evidence or import jobs to anon clients.

create extension if not exists pgcrypto;

create table if not exists public.movies (
  id uuid primary key default gen_random_uuid(),
  tmdb_id bigint unique,
  title text not null,
  original_title text,
  release_date date,
  release_year integer,
  runtime_minutes integer check (runtime_minutes is null or runtime_minutes > 0),
  original_language text,
  production_countries jsonb not null default '[]'::jsonb,
  genres jsonb not null default '[]'::jsonb,
  synopsis text,
  status text not null default 'active'
    check (status in ('active', 'needs_review', 'suppressed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (release_year is null or release_year between 1888 and 2200)
);

create table if not exists public.movie_external_ids (
  id uuid primary key default gen_random_uuid(),
  movie_id uuid not null references public.movies(id) on delete cascade,
  provider text not null check (provider in ('tmdb', 'imdb', 'letterboxd', 'kinopoisk', 'rotten_tomatoes')),
  external_id text not null,
  match_method text not null default 'provider_native'
    check (match_method in ('provider_native', 'exact_external_id', 'manual_review', 'probabilistic')),
  match_confidence numeric(4,3) check (match_confidence is null or match_confidence between 0 and 1),
  verified_at timestamptz,
  created_at timestamptz not null default now(),
  unique (provider, external_id),
  unique (movie_id, provider)
);

create table if not exists public.movie_ratings (
  id uuid primary key default gen_random_uuid(),
  movie_id uuid not null references public.movies(id) on delete cascade,
  provider text not null check (provider in ('tmdb', 'imdb', 'letterboxd', 'kinopoisk', 'rotten_tomatoes')),
  rating_type text not null check (rating_type in ('user_rating', 'critic_score', 'audience_score')),
  score numeric(8,3),
  scale_min numeric(8,3) not null,
  scale_max numeric(8,3) not null,
  vote_count bigint check (vote_count is null or vote_count >= 0),
  source_url text,
  fetched_at timestamptz not null default now(),
  check (scale_max > scale_min),
  check (score is null or (score >= scale_min and score <= scale_max))
);

create index if not exists movie_ratings_lookup_idx
  on public.movie_ratings (movie_id, provider, rating_type, fetched_at desc);

create table if not exists public.movie_source_evidence (
  id uuid primary key default gen_random_uuid(),
  movie_id uuid not null references public.movies(id) on delete cascade,
  provider text not null check (provider in ('tmdb', 'imdb', 'letterboxd', 'kinopoisk', 'rotten_tomatoes', 'internal')),
  evidence_type text not null check (evidence_type in ('synopsis', 'keywords', 'review_aggregate', 'critic_consensus', 'metadata', 'other')),
  source_reference text,
  language text,
  content_hash text,
  evidence_payload jsonb,
  usage_basis text not null,
  can_process_with_llm boolean not null default false,
  collected_at timestamptz not null default now(),
  retention_until timestamptz
);

create index if not exists movie_source_evidence_movie_idx
  on public.movie_source_evidence (movie_id, provider, collected_at desc);

create table if not exists public.movie_dna (
  movie_id uuid primary key references public.movies(id) on delete cascade,
  schema_version text not null,
  content_dna jsonb not null,
  audience_dna jsonb not null,
  confidence jsonb not null,
  dimension_evidence jsonb not null default '{}'::jsonb,
  status text not null default 'pending'
    check (status in ('pending', 'ready', 'needs_review', 'insufficient_evidence', 'failed')),
  generator_version text not null,
  generated_at timestamptz not null default now()
);

create table if not exists public.movie_dna_versions (
  id uuid primary key default gen_random_uuid(),
  movie_id uuid not null references public.movies(id) on delete cascade,
  schema_version text not null,
  content_dna jsonb not null,
  audience_dna jsonb not null,
  confidence jsonb not null,
  dimension_evidence jsonb not null default '{}'::jsonb,
  generator_version text not null,
  validation_status text not null,
  created_at timestamptz not null default now()
);

create index if not exists movie_dna_status_idx on public.movie_dna (status);
create index if not exists movies_release_year_idx on public.movies (release_year);
create index if not exists movies_language_idx on public.movies (original_language);
create index if not exists movies_genres_gin_idx on public.movies using gin (genres);

create table if not exists public.movie_import_jobs (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  adapter_version text not null,
  query_config jsonb not null default '{}'::jsonb,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  requested_count integer not null default 0,
  fetched_count integer not null default 0,
  inserted_count integer not null default 0,
  updated_count integer not null default 0,
  skipped_count integer not null default 0,
  failed_count integer not null default 0,
  started_at timestamptz,
  completed_at timestamptz,
  error_summary text,
  created_at timestamptz not null default now()
);

-- Enable RLS before exposing these tables through Supabase APIs.
-- Add explicit server/admin policies in the application migration when auth and service roles are configured.
alter table public.movies enable row level security;
alter table public.movie_external_ids enable row level security;
alter table public.movie_ratings enable row level security;
alter table public.movie_source_evidence enable row level security;
alter table public.movie_dna enable row level security;
alter table public.movie_dna_versions enable row level security;
alter table public.movie_import_jobs enable row level security;
