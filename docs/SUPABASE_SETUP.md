# Supabase setup for Matchcut

This guide connects the repository's version-controlled SQL migrations to the Supabase project. The workflow is manual: it previews changes by default and only changes the remote database when an operator explicitly selects **apply**.

## GitHub Actions secrets

In the GitHub repository, open **Settings → Secrets and variables → Actions → New repository secret**. Add:

| Secret name | Value |
| --- | --- |
| `SUPABASE_ACCESS_TOKEN` | Personal access token created in the Supabase account's Access Tokens settings |
| `SUPABASE_DB_PASSWORD` | Database password chosen when the Supabase project was created |
| `SUPABASE_PROJECT_ID` | Project reference ID shown in Project Settings → General |

Do not paste any of these values into issues, pull requests, commits, chat messages, or workflow logs. Never use the `service_role` key as a substitute for the Supabase access token or database password.

## First migration run

1. Confirm the three repository secrets exist.
2. Open **Actions → Supabase database migrations → Run workflow**.
3. Keep mode set to **dry-run** and run it. Review the workflow output; it should identify the pending migration(s) without changing the database.
4. If the preview is expected and the target project is the new, empty Matchcut project, run the workflow again with mode **apply**.
5. Verify the migration run succeeds.
6. Run the same workflow with mode **verify**. This read-only check dumps the remote `public` schema and fails unless all seven catalog tables exist and have RLS enabled.

The workflow explicitly passes `--remote` to database commands so the Supabase CLI targets the linked hosted project rather than a local database. The database password is passed to `db push`, where the CLI uses it for the remote connection.

The workflow pins Supabase CLI to **3.6.0** rather than resolving `latest` on every run. It uses `actions/checkout@v6` and `supabase/setup-cli@v3`, whose current implementations support GitHub Actions' Node.js 24 runtime. Review and update these pins deliberately when upgrading the toolchain.

The current migration creates the canonical movie catalog, external IDs, provider ratings, source evidence, Movie DNA, DNA versions, and import-job tables. It enables Row Level Security (RLS) on these tables and intentionally creates no client-facing policies. Do not disable RLS or add broad `anon` access to make the tables appear in the client.

## Security notes

- The workflow uses the Supabase CLI and the repository's checked-in `supabase/migrations/` files. It does not expose database credentials to the application.
- The workflow does not seed/import movie records and does not deploy Edge Functions. Its **verify** mode performs a read-only schema dump; it does not alter database objects or data.
- Keep database credentials and Supabase personal access tokens in GitHub Actions secrets only.
- The Supabase `service_role` key bypasses RLS. It must never be shipped to a browser, mobile app, Telegram Mini App, or public repository.
- RLS being enabled without policies means ordinary API roles cannot read or write these tables. That is intentional until explicit server-side and user-scoped access policies are designed.
- A successful migration run records migration history in the remote Supabase database. Do not edit an already-applied migration; add a new migration for subsequent schema changes.

## Troubleshooting

- If linking fails, check the project reference ID and that the access token belongs to an account with access to the project.
- If the CLI reports a database password/authentication error, update the GitHub secret with the database password from project setup. Do not share it in chat.
- If a database command reports that it is targeting the local stack, confirm the workflow command includes `--remote`.
- If the dry-run reports migration-history divergence or unexpected remote changes, stop and inspect the remote migration history before choosing **apply**.
