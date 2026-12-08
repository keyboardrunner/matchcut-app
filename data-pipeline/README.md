# Matchcut Data Pipeline

Initial implementation: TMDB catalog staging importer. It writes local JSONL files; it does not write to production Supabase or call an LLM.

## Requirements

- Python 3.11+
- TMDB API Read Access Token
- Network access to api.themoviedb.org

## Setup

    python -m venv .venv
    source .venv/bin/activate
    pip install -e .
    export TMDB_API_READ_ACCESS_TOKEN="..."

Create a token in your TMDB account API settings. Never commit it.

## Run a small sample first

    matchcut-tmdb-import --limit 100 --from-year 2010 --to-year 2024

After inspecting the output and terms:

    matchcut-tmdb-import --limit 15000 --from-year 1900 --to-year 2026

## Output

- data/raw/tmdb/discover.jsonl
- data/raw/tmdb/details.jsonl
- data/normalized/movies.jsonl
- data/state/tmdb_seen_ids.txt

The data directory is ignored by Git. Never commit tokens, raw provider dumps, or review text.

## Notes

The importer uses TMDB /discover/movie and /movie/{id}?append_to_response=credits,keywords. It is resumable using a local set of seen TMDB IDs. Default limit is 100 as a safety measure. TMDB attribution and terms apply. See docs/DATA_SOURCES.md.


## Optional GitHub Actions run

1. In GitHub repository Settings -> Secrets and variables -> Actions, add repository secret TMDB_API_READ_ACCESS_TOKEN.
2. Open Actions -> TMDB catalog staging import -> Run workflow.
3. Start with 100 films (2010–2024) and inspect the artifact.
4. Only after reviewing coverage and output, run with target total 15,000 and years 1900–2026.
5. Download the normalized JSONL artifact from the completed workflow run. Artifacts expire after 7 days.

The workflow uploads only the normalized staging file. It does not commit catalog data, deploy the database, or call an LLM.
