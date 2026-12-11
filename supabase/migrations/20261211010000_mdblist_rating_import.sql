-- Support source-attributed MDBList rating observations without collapsing upstream providers.
alter table public.movie_ratings
  add column if not exists retrieved_via text not null default 'direct',
  add column if not exists source_reference text;

alter table public.movie_ratings
  drop constraint if exists movie_ratings_provider_check,
  drop constraint if exists movie_ratings_rating_type_check;

alter table public.movie_ratings
  add constraint movie_ratings_provider_check check (provider in (
    'tmdb', 'imdb', 'letterboxd', 'kinopoisk', 'rotten_tomatoes',
    'metacritic', 'metacritic_user', 'trakt',
    'rotten_tomatoes_popcornmeter', 'roger_ebert', 'myanimelist'
  )),
  add constraint movie_ratings_rating_type_check check (
    rating_type in ('user_rating', 'critic_score', 'audience_score')
  );

create or replace function public.import_mdblist_rating_batch(p_records jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_job_id uuid;
  v_record jsonb;
  v_movie_id uuid;
  v_tmdb_id bigint;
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
    'mdblist', 'mdblist-ratings-import-v1',
    jsonb_build_object('operation', 'source_attributed_rating_batch', 'batch_size', jsonb_array_length(p_records)),
    'running', jsonb_array_length(p_records), jsonb_array_length(p_records), now()
  ) returning id into v_job_id;

  begin
    for v_record in select value from jsonb_array_elements(p_records)
    loop
      v_tmdb_id := nullif(v_record->>'tmdb_id', '')::bigint;
      if v_tmdb_id is null or v_tmdb_id <= 0 then
        raise exception 'Invalid TMDB identity in MDBList rating record';
      end if;

      select id into v_movie_id
      from public.movies
      where tmdb_id = v_tmdb_id;
      if not found then
        raise exception 'TMDB movie % is missing from canonical catalog', v_tmdb_id;
      end if;

      insert into public.movie_ratings (
        movie_id, provider, rating_type, score, scale_min, scale_max,
        vote_count, source_url, source_reference, retrieved_via, fetched_at
      ) values (
        v_movie_id,
        v_record->>'provider',
        v_record->>'rating_type',
        (v_record->>'score')::numeric,
        (v_record->>'scale_min')::numeric,
        (v_record->>'scale_max')::numeric,
        nullif(v_record->>'vote_count', '')::bigint,
        nullif(v_record->>'source_url', ''),
        nullif(v_record->>'source_reference', ''),
        'mdblist',
        (v_record->>'fetched_at')::timestamptz
      )
      on conflict (movie_id, provider, rating_type, fetched_at) do update set
        score = excluded.score,
        scale_min = excluded.scale_min,
        scale_max = excluded.scale_max,
        vote_count = excluded.vote_count,
        source_url = coalesce(excluded.source_url, movie_ratings.source_url),
        source_reference = coalesce(excluded.source_reference, movie_ratings.source_reference),
        retrieved_via = excluded.retrieved_via
      returning (xmax = 0) into v_was_inserted;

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
      'updated_count', v_updated, 'failed_count', 0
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

revoke all on function public.import_mdblist_rating_batch(jsonb) from public;
revoke all on function public.import_mdblist_rating_batch(jsonb) from anon;
revoke all on function public.import_mdblist_rating_batch(jsonb) from authenticated;
grant execute on function public.import_mdblist_rating_batch(jsonb) to service_role;
notify pgrst, 'reload schema';
