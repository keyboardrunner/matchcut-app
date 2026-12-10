-- Allow the server-only service_role to read catalog tables for operational audits.
-- RLS remains enabled; anon and authenticated roles receive no additional access.
grant select on table
  public.movies,
  public.movie_external_ids,
  public.movie_ratings,
  public.movie_import_jobs,
  public.movie_dna
to service_role;

notify pgrst, 'reload schema';
