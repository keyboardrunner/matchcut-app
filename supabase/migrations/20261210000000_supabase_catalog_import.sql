-- Extend the canonical movie record with normalized TMDB enrichment fields.
alter table public.movies
  add column if not exists keywords jsonb not null default '[]'::jsonb,
  add column if not exists directors jsonb not null default '[]'::jsonb,
  add column if not exists cast_members jsonb not null default '[]'::jsonb,
  add column if not exists poster_path text,
  add column if not exists backdrop_path text,
  add column if not exists popularity numeric;

-- A repeated import of the same provider observation is idempotent.
-- A later fetched_at value remains a distinct historical snapshot.
create unique index if not exists movie_ratings_snapshot_uidx
  on public.movie_ratings (movie_id, provider, rating_type, fetched_at);

create or replace function public.import_tmdb_catalog_batch(p_records jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_job_id uuid;
  v_record jsonb;
  v_movie_id uuid;
  v_existing_movie_id uuid;
  v_tmdb_id bigint;
  v_imdb_id text;
  v_rating jsonb;
  v_fetched_at timestamptz;
  v_skipped integer := 0;
  v_processed integer := 0;
  v_inserted integer := 0;
  v_updated integer := 0;
  v_was_inserted boolean;
  v_error text;
begin
  if jsonb_typeof(p_records) <> 'array' or jsonb_array_length(p_records) = 0 then
    raise exception 'p_records must be a non-empty JSON array';
  end if;
  if jsonb_array_length(p_records) > 250 then
    raise exception 'Batch exceeds the 250-record transaction limit';
  end if;

  insert into public.movie_import_jobs (
    provider, adapter_version, query_config, status, requested_count,
    fetched_count, started_at
  ) values (
    'tmdb', 'supabase-import-v1',
    jsonb_build_object('operation', 'approved_catalog_batch', 'batch_size', jsonb_array_length(p_records)),
    'running', jsonb_array_length(p_records), jsonb_array_length(p_records), now()
  ) returning id into v_job_id;

  begin
    for v_record in select value from jsonb_array_elements(p_records)
    loop
      v_tmdb_id := (v_record->>'tmdb_id')::bigint;
      if v_tmdb_id is null or v_tmdb_id <= 0 or coalesce(nullif(trim(v_record->>'title'), ''), '') = '' then
        raise exception 'Invalid TMDB record identity (tmdb_id/title)';
      end if;

      insert into public.movies (
        tmdb_id, title, original_title, release_date, release_year, runtime_minutes,
        original_language, production_countries, genres, synopsis,
        keywords, directors, cast_members, poster_path, backdrop_path, popularity
      ) values (
        v_tmdb_id,
        v_record->>'title',
        nullif(v_record->>'original_title', ''),
        nullif(v_record->>'release_date', '')::date,
        nullif(v_record->>'release_year', '')::integer,
        nullif(v_record->>'runtime_minutes', '')::integer,
        nullif(v_record->>'original_language', ''),
        coalesce(v_record->'production_countries', '[]'::jsonb),
        coalesce(v_record->'genres', '[]'::jsonb),
        nullif(v_record->>'synopsis', ''),
        coalesce(v_record->'keywords', '[]'::jsonb),
        coalesce(v_record->'directors', '[]'::jsonb),
        coalesce(v_record->'cast', '[]'::jsonb),
        nullif(v_record->>'poster_path', ''),
        nullif(v_record->>'backdrop_path', ''),
        nullif(v_record->>'popularity', '')::numeric
      )
      on conflict (tmdb_id) do update set
        title = coalesce(nullif(excluded.title, ''), movies.title),
        original_title = coalesce(nullif(excluded.original_title, ''), movies.original_title),
        release_date = coalesce(excluded.release_date, movies.release_date),
        release_year = coalesce(excluded.release_year, movies.release_year),
        runtime_minutes = coalesce(excluded.runtime_minutes, movies.runtime_minutes),
        original_language = coalesce(nullif(excluded.original_language, ''), movies.original_language),
        production_countries = case when excluded.production_countries <> '[]'::jsonb then excluded.production_countries else movies.production_countries end,
        genres = case when excluded.genres <> '[]'::jsonb then excluded.genres else movies.genres end,
        synopsis = coalesce(nullif(excluded.synopsis, ''), movies.synopsis),
        keywords = case when excluded.keywords <> '[]'::jsonb then excluded.keywords else movies.keywords end,
        directors = case when excluded.directors <> '[]'::jsonb then excluded.directors else movies.directors end,
        cast_members = case when excluded.cast_members <> '[]'::jsonb then excluded.cast_members else movies.cast_members end,
        poster_path = coalesce(excluded.poster_path, movies.poster_path),
        backdrop_path = coalesce(excluded.backdrop_path, movies.backdrop_path),
        popularity = coalesce(excluded.popularity, movies.popularity),
        updated_at = now()
      returning id, (xmax = 0) into v_movie_id, v_was_inserted;

      -- Existing provider IDs may only ever resolve to the same canonical movie.
      v_imdb_id := nullif(v_record->>'imdb_id', '');
      if v_imdb_id is not null then
          select movie_id into v_existing_movie_id
          from public.movie_external_ids
          where provider = 'imdb' and external_id = v_imdb_id;
          if found and v_existing_movie_id <> v_movie_id then
            raise exception 'IMDb external ID conflict for TMDB ID %', v_tmdb_id;
          end if;
          select movie_id into v_existing_movie_id
          from public.movie_external_ids
          where movie_id = v_movie_id and provider = 'imdb';
          if found and exists (
            select 1 from public.movie_external_ids
            where movie_id = v_movie_id and provider = 'imdb' and external_id <> v_imdb_id
          ) then
            raise exception 'Movie % already has a different IMDb ID', v_tmdb_id;
          end if;
          insert into public.movie_external_ids (movie_id, provider, external_id, match_method, verified_at)
          values (v_movie_id, 'imdb', v_imdb_id, 'provider_native', now())
          on conflict (movie_id, provider) do update
            set external_id = excluded.external_id, match_method = excluded.match_method,
                verified_at = coalesce(movie_external_ids.verified_at, excluded.verified_at);
      end if;

      insert into public.movie_external_ids (movie_id, provider, external_id, match_method, verified_at)
      values (v_movie_id, 'tmdb', v_tmdb_id::text, 'provider_native', now())
      on conflict (movie_id, provider) do update
        set external_id = excluded.external_id, match_method = excluded.match_method,
            verified_at = coalesce(movie_external_ids.verified_at, excluded.verified_at);

      v_rating := v_record->'tmdb_rating';
      if v_rating is not null and jsonb_typeof(v_rating) = 'object'
         and nullif(v_rating->>'score', '') is not null then
        v_fetched_at := coalesce(
          nullif(v_rating->>'fetched_at', '')::timestamptz,
          nullif(v_record->>'fetched_at', '')::timestamptz,
          now()
        );
        insert into public.movie_ratings (
          movie_id, provider, rating_type, score, scale_min, scale_max,
          vote_count, source_url, fetched_at
        ) values (
          v_movie_id, 'tmdb', 'user_rating',
          (v_rating->>'score')::numeric,
          coalesce(nullif(v_rating->>'scale_min', '')::numeric, 0),
          coalesce(nullif(v_rating->>'scale_max', '')::numeric, 10),
          nullif(v_rating->>'vote_count', '')::bigint,
          nullif(v_record->>'source_url', ''),
          v_fetched_at
        )
        on conflict (movie_id, provider, rating_type, fetched_at) do update set
          score = excluded.score, scale_min = excluded.scale_min,
          scale_max = excluded.scale_max, vote_count = excluded.vote_count,
          source_url = coalesce(excluded.source_url, movie_ratings.source_url);
      end if;

      v_processed := v_processed + 1;
      if v_was_inserted then
        v_inserted := v_inserted + 1;
      else
        v_updated := v_updated + 1;
      end if;
    end loop;

    update public.movie_import_jobs set
      status = 'completed', inserted_count = v_inserted,
      updated_count = v_updated, completed_at = now()
    where id = v_job_id;

    return jsonb_build_object(
      'status', 'completed', 'job_id', v_job_id,
      'processed_count', v_processed, 'inserted_count', v_inserted,
      'updated_count', v_updated, 'skipped_count', v_skipped, 'failed_count', 0
    );
  exception when others then
    get stacked diagnostics v_error = message_text;
    update public.movie_import_jobs set
      status = 'failed', failed_count = jsonb_array_length(p_records),
      error_summary = left(v_error, 1000), completed_at = now()
    where id = v_job_id;
    return jsonb_build_object(
      'status', 'failed', 'job_id', v_job_id,
      'processed_count', v_processed, 'failed_count', jsonb_array_length(p_records),
      'error', v_error
    );
  end;
end;
$$;

revoke all on function public.import_tmdb_catalog_batch(jsonb) from public;
revoke all on function public.import_tmdb_catalog_batch(jsonb) from anon;
revoke all on function public.import_tmdb_catalog_batch(jsonb) from authenticated;
grant execute on function public.import_tmdb_catalog_batch(jsonb) to service_role;

-- Refresh PostgREST so the newly created RPC is available to the importer.
notify pgrst, 'reload schema';
