# CLAUDE.md

Context for Claude Code sessions in this repository. Read this first, then the
documents it points to.

## What this repo is

The backend for MD Gooey's saved simulations. There is no application server:
the MD Gooey frontend (separate repo, Vite + React on GitHub Pages) signs users
in with Neon Managed Better Auth and calls the Neon Data API (PostgREST)
directly. Postgres grants, RLS, and SECURITY DEFINER functions enforce
everything. This repo holds the SQL migrations, the shared Zod schemas, a
browser-ready Data API client, and the tests.

Key documents:

| File | What it covers |
| --- | --- |
| `README.md` | Behavior, the Data API contract, error codes, cold-start findings, current Neon state |
| `docs/frontend-integration.md` | Step-by-step plan for wiring the MD Gooey frontend to this backend |
| `docs/decisions.md` | Every design decision and why. Check here before proposing to change one |
| `docs/team-plan.md` | Who does what next: run settings (migration 006), `.mdp` generation, the job runner (007), and the settings contract table |
| `docs/mdp-proposal.md` | What `.mdp` files are and why MD Gooey generates them |
| `docs/production-vs-dev.md` | What `data-api-dev` provides, what is on `production`, and how to switch an app to `data-api-dev` |
| `migrations/*.sql` | The database, in order. 001–007 are applied to the dev branch (007, the job runner, on 2026-12-12) |

## Working on the frontend integration

The frontend lives in a separate repo (`md-gooey`). To work on both with this
context loaded, start Claude here and add the frontend checkout:

```powershell
claude --add-dir ..\path\to\md-gooey
```

Then follow `docs/frontend-integration.md`. Make frontend changes in the
`md-gooey` repo on a feature branch, in the PR order the guide gives. Use plan
mode before large edits.

`src/client/` and `src/schemas/` are the source of truth for code copied into
the frontend's `src/lib/backend/`. Change them here first, run `npm test`,
then `npm run sync:frontend -- <path>`. Never hand-edit the frontend copies.

`src/client/data-api.ts` is the frontend's neon-js client. Jackson wrote it on
md-gooey's `dev` branch and it was adopted here unchanged on 2026-12-06. It
gets its connection from `import { client } from '@/services/auth'`, a module
that exists only in the frontend. Here, `vitest.config.ts` (alias) and
`tsconfig.json` (`paths`) point that import at
`tests/fakes/neon-auth-client.ts`, an offline fake that scripts replies and
records calls. The unit tests exercise the real client logic against that
fake. md-gooey's `src/lib/backend/index.ts` (creates `backend`) and `api.ts`
are frontend-owned and not synced. Changes to `data-api.ts` still go here
first, then get synced. A sync adds the "Copied from" header to the frontend
copy, which is the only difference today.

Sign-in uses `@neon/neon-js` (`createAuthClient` with
`fetchOptions: { credentials: "include" }`, tokens from `authClient.token()`),
as shown in the integration guide, PR 1. Third-party cookie blocking (Safari)
is an open risk for a site on `github.io`; test it early.

## Rules that must not be broken

1. **No Neon changes without the project owner's explicit approval.** Before
   any Neon-side change (SQL, Data API settings, Auth settings, branches):
   state the exact project/branch/database, the exact action or SQL, and its
   effects and risks; then ask and wait. Approval for one change does not
   cover the next. Repo edits never change Neon by themselves. Read-only
   queries are fine. Never touch the `production` branch.
2. **Never store or trust a client-supplied script.** Scripts are not stored
   (migration 005). The frontend generates them from saved settings when
   shown; anything that executes scripts (a future job runner) must generate
   them from stored settings with trusted code, and only for `is_complete`
   rows. Never add a column or argument that accepts a script.
3. **Ownership comes only from `auth.user_id()`.** Never accept an owner or
   user ID from the client. Never add INSERT/UPDATE/DELETE grants on tables to
   `authenticated`; writes go through the `api` functions.
4. **Only the `api` schema is exposed.** Client-callable functions and views go
   in `api`; helpers go in `private`. Every new function needs an explicit
   `REVOKE EXECUTE ... FROM PUBLIC` / `GRANT ... TO authenticated` (default
   PUBLIC execute is turned off for `neondb_owner`). SECURITY DEFINER functions
   must `SET search_path = ''` and check ownership themselves. A plpgsql
   function that calls `auth.user_id()` must be SECURITY DEFINER, because
   `authenticated` has no USAGE on Neon's `auth` schema.
5. **Every frontend Data API call goes through `src/client/data-api.ts`.** The
   first request on each new Data API connection can fail (cold starts, new
   connections); the client retries exactly those failures. Do not bypass it
   and do not add blanket retries (they could duplicate saves).
6. **The frontend decides allowed scientific values.** When enum lists or the
   force-field/water-model map disagree between frontend and backend, update
   the backend (migration + Zod) to match the frontend. Security formats
   (PDB ID, name characters, length limits) stay backend decisions.
7. **Keep the database CHECKs and the Zod schemas in sync.** Any rule change
   needs a new migration (never edit an applied one), the matching Zod change,
   and tests.

## Neon target

Project `MD-Database` (`round-brook-43607150`), dev branch `data-api-dev`
(`br-red-voice-b54y390z`), database `neondb`. The organization exists only for
this proof of concept.

**Do not build on `production`.** It runs a separate, unreviewed setup (`db`
schema, `api.simulations` view that bypasses RLS) with its own Data API and
Auth endpoints (`ep-sparkling-glitter-…`). If frontend code or a `.env` points
at `ep-sparkling-glitter`, switch it to the endpoints below. See
`docs/production-vs-dev.md`.

`data-api-dev` endpoints (public, not secrets):

- Data API: `https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1`
- Neon Auth: `https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth`

To refresh the Data API schema cache after a migration, call
`update_data_api` with the full current settings (`db_schemas: ["api"]`,
`db_anon_role: "anonymous"`, `db_aggregates_enabled: true`,
`jwt_role_claim_key: ".role"`, `openapi_mode: "disabled"`). An empty update
resets `db_schemas` to `public` and breaks every request (happened 2026-12-12;
restored within a minute).

The Neon MCP server is optional for frontend work. If connected, rule 1 applies
to every tool that changes anything.

## Commands

```powershell
npm run typecheck        # TypeScript
npm test                 # unit tests: schemas, client, mapping (no network)
npm run test:migrations  # every migration in PGlite (offline), plus 007 user + daemon checks
npm run test:e2e         # ~20 s, real Neon Auth users against data-api-dev
npm run test:e2e:runs    # submit/cancel/stop/acknowledge against data-api-dev
npm run test:cold-start  # ~32 min; cold-start diagnostic (uses the fetch-based copy in tests/e2e/)
npm run sync:frontend -- <path-to-md-gooey>   # copy src/client + src/schemas into the frontend
npm run check:frontend -- <path-to-md-gooey>  # fail if those copies drifted
```

Slash commands (in `.claude/commands/`): `/onboard`, `/sync-frontend`,
`/verify-backend`, `/neon-change`. Start a new session with `/onboard`.

Run `npm run test:e2e` after any Neon change. E2E runs sign up throwaway
`@example.com` users on the dev branch; that is expected.

## Conventions

- TypeScript, Node 24, Zod 4, Vitest. E2E scripts run with plain `node` (type
  stripping), so they import local files with `.ts` extensions and use only
  erasable TypeScript syntax.
- Vitest runs with `pool: "threads"` (`vitest.config.ts`). The default forks
  pool crashed intermittently on the owner's Windows PC with "Cannot read
  properties of undefined (reading 'config')".
- Migrations are numbered, applied in order, and each runs as one transaction.
  From 008 on, each migration ends by inserting its row into
  `private.schema_migrations` (created by 007), so the database itself shows
  what has run. Run `npm run test:migrations` after writing or changing one;
  add checks there for new database behavior.
- Commit messages describe the change and why; end with the attribution line
  the session specifies.
