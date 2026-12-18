# MD Gooey — Neon Data API backend

## Purpose and behavior

This repository is the database backend proof of concept for saving MD Gooey molecular-dynamics simulation configurations. There is no application server. The MD Gooey frontend (a separate repository, hosted on GitHub Pages) will sign users in with Neon Managed Better Auth and call Neon's Data API directly. PostgreSQL grants, row-level security (RLS), and database functions, not anything the client claims, decide who can see or change each simulation.

The workflow:

- A signed-in user creates a simulation. It can be a **draft** with any subset of settings filled in; only the name is required.
- The simulation and its first immutable version are stored together.
- The user reads their own simulations and saved versions. Scripts are not stored; the frontend generates them from the saved settings when shown.
- **Every setting and the name are editable.** An edit sends only the changed fields, must match the current `expected_version`, and atomically creates a new immutable version. If the simulation changed since the user read it, the edit fails with a conflict instead of overwriting newer work.
- The database computes `is_complete`: true only when every required setting is filled in. The frontend's "finished" state should come from this flag.
- `status` is decided by the database, never by the client. Until migration 007 is applied it is always `unknown`. From 007 it is worked out on every read: `incomplete`, `ready`, `queued`, `running`, `finished` or `failed` (see "Running simulations" below).

### Running simulations (migration 007)

Migration 007 adds the job runner ("daemon"). It was applied to `data-api-dev` on 2026-12-12. The project owner set its password on 2026-12-12; it is shared only through the team's password manager and the runner's local config, never in the repo or chat.

- A user submits the simulation's **current version**, which must be complete. The run is pinned to that version (`simulation_runs.simulation_version`), so later edits never change a queued or running job.
- One queued or running run per simulation, and at most 3 per user (an assumption for shared hardware).
- **Simulation status** comes from `is_complete` and the latest run. Users change it only through actions:

  | From | To | Triggered by |
  | --- | --- | --- |
  | incomplete ↔ ready | — | editing settings (`is_complete`) |
  | ready | queued | user submits (`submit_simulation`) |
  | queued | ready | user cancels (`cancel_simulation_run`) |
  | queued | running | job runner claims it |
  | running | running, `stop_requested` | user asks to stop (`stop_simulation_run`); show "Stopping…" |
  | running | ready | job runner confirms the stop (next heartbeat, within about a minute) |
  | running | finished / failed | job runner reports results |
  | running | queued / failed | crash recovery (automatic) |
  | finished / failed | ready | user acknowledges (`acknowledge_run`), resubmits, or edits the simulation |

  Acknowledging only marks the run as seen; runs and results are kept. If a run finishes before the runner notices a stop request, it simply finishes.
- The job runner logs in to Postgres directly as `daemon` (not through the Data API) and only calls the functions in the `worker` schema: claim the oldest queued run with its frozen settings, send heartbeats with the current step, and record results, which finishes the run in one transaction.
- **Crash recovery:** a running run with no heartbeat for 10 minutes is put back in the queue, keeping its place. After 3 lost attempts it fails with an explanation, so a run that crashes the runner cannot loop forever. A worker that comes back after its run was taken gets error code `PT409` on its next call and must stop. The runner must heartbeat at least every minute, including during long GROMACS steps.
- Users read their runs and results through `api.simulation_runs` and `api.simulation_results`. `api.simulations` gains `latest_run_id` (the run to cancel, stop or acknowledge) and `stop_requested`.
- The job runner's heartbeat reply includes `stop_requested`; when it is true, the runner stops GROMACS and confirms with status `cancelled`. Crash recovery cancels (rather than re-queues) a lost run the user had asked to stop.
- `private.schema_migrations` records which migrations have run (from 007 on).

### Scripts are never stored

Users currently copy or download their script and run it themselves. The frontend generates the script from the saved settings every time it is shown, the same way the local-storage version does, and the database never stores a script. Each version records only `script_generator_version`, the version of the frontend's generator the user had when saving, so the app can tell when regenerating today may give a different script. A future job runner that executes scripts on shared hardware must generate its own scripts from the stored settings with trusted code, and only for `is_complete` simulations.

Settings are the source of truth, and every value stored must be safe for that future runner to read. That is why `proteinId` must be a 4-character PDB ID and `simName` is limited to letters, numbers, spaces, `-`, `_`, and `.`.

### Allowed values follow the frontend

When the backend and the MD Gooey frontend disagree on allowed setting values (force fields, water models, compatibility), the backend follows the frontend. For example, the frontend offers `amber03` with every water model, so the backend accepts that. Security formats (PDB ID, name characters, length limits) remain backend decisions.

### Run settings for `.mdp` files

Migration 006 adds the settings the `.mdp` generator reads (see [`docs/mdp-proposal.md`](docs/mdp-proposal.md)): temperature, pressure, NVT/NPT/production lengths, frame and energy save intervals, time step, bond constraints, minimization algorithm and limits, thermostat and barostat with their coupling times, compressibility, protein restraints during equilibration, and an optional cutoff override (`cutoffNm`; null means the force field's cutoff). `verificationParams` gains an optional `density` check.

- A simulation created without these keys gets the defaults (`mdpDefaults` in `src/schemas/simulation.ts`, matched by column DEFAULTs), so it can still be complete. Clearing one with `null` makes it incomplete, except `cutoffNm`.
- Defaults and ranges are proof-of-concept assumptions from the 2018 GROMACS lysozyme tutorial, to be reviewed with Dr. Alavi.
- Production is capped at 50 million MD steps (`productionLengthNs * 1e6 / timeStepFs`) to protect shared hardware.
- `.mdp` text is never stored or accepted from the client.
- Versions saved before 006 have these columns empty: they predate the settings. Show them as "not recorded".
- Saved simulations return `verificationParams.density`. A frontend that rebuilds `verificationParams` must keep it, or every save records a spurious change.
- The daemon should run a pinned version (read settings from `simulation_versions`), not the live simulation.

Every key, column, default, range and the `.mdp` line it drives: [`docs/team-plan.md`](docs/team-plan.md), section 2. That document is also the plan for who does what next.

This is a development proof of concept, not production-approved. It does not run GROMACS or establish scientific correctness.

**What's next for the team?** See [`docs/team-plan.md`](docs/team-plan.md): run settings, `.mdp` generation, and the job runner, by owner and in order.

**Integrating the frontend?** Start with [`docs/frontend-integration.md`](docs/frontend-integration.md). [`CLAUDE.md`](CLAUDE.md) holds the rules for Claude Code sessions (run `claude --add-dir <path-to-md-gooey>` from this repo). [`docs/decisions.md`](docs/decisions.md) explains why the backend is shaped this way.

## Using the Data API

Endpoint: `https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1`

Every request needs `Authorization: Bearer <JWT>` from Neon Auth. Only the `api` schema is exposed.

| Action | Request |
| --- | --- |
| Confirm the database sees my sign-in | `GET /rpc/current_user_id` (returns the user ID) |
| List my simulations | `GET /simulations` |
| One simulation | `GET /simulations?id=eq.<uuid>` |
| Versions of a simulation | `GET /simulation_versions?simulation_id=eq.<uuid>&order=version_number.desc` |
| Create (draft or complete) | `POST /rpc/create_simulation` with `{"sim_name": "...", "settings": {...}, "script_generator_version": "..."}` |
| Edit any fields | `POST /rpc/update_simulation` with `{"simulation_id": "<uuid>", "expected_version": 3, "changes": {...}, "script_generator_version": "..."}` |
| Run the current version (007) | `POST /rpc/submit_simulation` with `{"simulation_id": "<uuid>", "expected_version": 3}`; returns `{"run_id", "simulation_id", "version", "status": "queued"}` |
| Cancel a queued run (007) | `POST /rpc/cancel_simulation_run` with `{"run_id": "<uuid>"}`; returns `{"run_id", "status": "cancelled"}` |
| Stop a running run (007) | `POST /rpc/stop_simulation_run` with `{"run_id": "<uuid>"}`; returns `{"run_id", "status": "running", "stop_requested": true}` |
| Acknowledge a finished or failed run (007) | `POST /rpc/acknowledge_run` with `{"run_id": "<uuid>"}`; returns `{"run_id", "status", "acknowledged": true}` |
| Runs of a simulation (007) | `GET /simulation_runs?simulation_id=eq.<uuid>&order=requested_at.desc` |
| Results of a run (007) | `GET /simulation_results?run_id=eq.<uuid>` |

- `settings` and `changes` use the frontend's camelCase `simulation_params` shape (see `simulationParamsDraftSchema` in `src/schemas/simulation.ts`). `changes` may also include `simName`.
- In `changes`, an absent key leaves the setting unchanged and `null` clears it. `""` also clears text choices such as `waterModel`.
- `proteinMetadata` and `verificationParams` are replaced as whole objects.
- `script_generator_version` is optional (at most 50 characters) and is recorded on the new version. There is no script argument.
- Both functions return `{"id", "version", "is_complete"}`.
- Reads are filtered by RLS, so another user's simulation is simply not returned.

Errors (confirmed by `npm run test:e2e`):

| Situation | Response |
| --- | --- |
| Stale `expected_version` | HTTP 409 "Simulation has a newer version; reload and try again" |
| Editing a missing or another user's simulation | HTTP 404 "Simulation not found" |
| Invalid or unknown settings, failed format rules | HTTP 400 with the database's message |
| Writing to a view directly | HTTP 403 |
| Missing or tampered token | HTTP 401 |
| Data API not ready after a cold start (see below) | HTTP 403 "Sign-in required", or HTTP 404 with code `PGRST202` / `PGRST205` |
| Submitting an incomplete simulation (007) | HTTP 400 "Simulation settings are incomplete" |
| Submitting with 3 runs already queued or running (007) | HTTP 400 "At most 3 simulations can be queued or running at once" |
| Submitting while that simulation is queued or running (007) | HTTP 409 "Simulation is already queued or running" |
| Cancelling a run that is not queued (007) | HTTP 409 "Only queued runs can be cancelled (this run is …)" |
| Stopping a run that is not running (007) | HTTP 409 "Only running runs can be stopped (this run is …)" |
| Acknowledging a run that is not finished or failed (007) | HTTP 409 "Only finished or failed runs can be acknowledged (this run is …)" |
| Cancelling, stopping or acknowledging a missing or another user's run (007) | HTTP 404 "Run not found" |

The 007 rows are confirmed offline (`npm run test:migrations`) and by `npm run test:e2e:runs` (24/24 on 2026-12-12).

### Cold starts and new connections: retry narrowly, warm up first

Neon behavior measured 2026-11-02 with `npm run test:cold-start` (six cold starts in total):

- **The first request on each new database connection the Data API opens can fail.** New connections open when the compute wakes from scale-to-zero (after about 5 idle minutes) and when more requests run at once than before.
- The evidence:
  - In a burst of 8 parallel requests at wake-up, all 8 failed.
  - After a single warm-up request succeeded, a burst of 8 parallel reads still had 5 fail. Each of those succeeded on its first retry.
  - Requests sent one at a time reuse an already-working connection and succeeded.
- It may also happen mid-session whenever load makes the Data API open new connections, not only after a cold start.
- Failures take two forms:
  1. The user identity is missing. The database refuses with HTTP 403 "Sign-in required"; migration 004 makes reads refuse too, so nothing is silently empty.
  2. The Data API's schema cache is not loaded. It answers HTTP 404 with PostgREST code `PGRST202` (function) or `PGRST205` (table/view).
- No request ever returned wrong data or wrote anything while failing. The write functions check identity before doing anything.

**Use `src/client/data-api.ts`.** It implements the workaround and is the client the frontend uses. Since 2026-12-06 it is the frontend's neon-js version: requests go through the neon-js `client` (`client.rpc`, `client.from(...)`), which supplies the URL and token. The earlier fetch-based version, with identical retry rules, now lives in `tests/e2e/fetch-data-api-client.ts` for the cold-start diagnostic. With that version, a real cold start with 8 parallel reads and a save had 0 failures seen by the caller (`COLD_START_CYCLES=client npm run test:cold-start`). Both apply these rules:

1. **Narrow retry on every request, at all times (the fix).** Up to 3 retries with backoff (300 ms, 800 ms, 1500 ms). Retry only on:
   - HTTP 403 whose message is exactly "Sign-in required" (the same code is also used for real permission errors);
   - HTTP 404 with code `PGRST202` or `PGRST205` (not the function's own "Simulation not found").

   These retries are safe for saves. Do not add blanket retries on timeouts or network errors for `create_simulation`, which could duplicate.
2. **Warm-up gate (reduces failures).** On the first request, and after the app has been idle for more than 4 minutes, it calls `GET /rpc/current_user_id` on its own and holds back other requests until that succeeds. It retries up to 5 times (200 ms, 400 ms, ...). On a cold start this costs about a second.
3. An **expired token** (about 15 minutes) is a different error. Refresh it through the auth client instead of retrying.

Not yet observed: whether other events (for example, a Neon maintenance restart) behave differently; the retry net is there for that. The root cause is in Neon and has not been reported to them yet. Rerun `npm run test:cold-start` (about 25 minutes) to recheck, for example after a Neon update.

The frontend should validate with `simulationParamsDraftSchema` before every save and with `simulationParamsSchema` before treating a simulation as finished or offering its script. The database enforces the same rules either way.

## Repository contents

- `migrations/001_initial_schema.sql`: the `public.simulations` and `public.simulation_versions` tables and their indexes.
- `migrations/002_data_api_read_surface.sql`: RLS with owner-scoped read policies, and `security_invoker` read views in the `api` schema.
- `migrations/003_write_functions.sql`: draft support (nullable settings, computed `is_complete`), `amber03`, strict formats, `changed_fields` history, the `private` helper schema, and the write functions `api.create_simulation` and `api.update_simulation`.
- `migrations/004_require_user_id.sql`: `api.current_user_id()`, which refuses when the user identity is missing. The read policies use it so a cold-start glitch fails loudly. It is `SECURITY DEFINER` because `authenticated` cannot use Neon's `auth` schema directly; as first applied without that, every read failed with "permission denied for schema auth" until fixed the same day.
- `migrations/005_drop_stored_scripts.sql`: removes `generated_script` from versions and the script argument from both write functions. `script_generator_version` stays.
- `migrations/006_mdp_settings.sql`: run settings for `.mdp` generation, the density check, and the production steps cap. Applied 2026-12-06.
- `migrations/007_daemon_job_runner.sql`: the job runner (see "Running simulations" above): the `daemon` login role, the `worker` schema and functions, `simulation_runs` and `simulation_results` with their `api` views, submit and cancel, crash recovery, stop and acknowledge, and `private.schema_migrations`. Applied 2026-12-12.
- `tests/db/migrations.check.mjs`: applies every migration in order to PGlite (Postgres running inside Node, with stand-ins for Neon's roles and `auth.user_id()`), then exercises 007 as two users and as the daemon: submit and cancel, ownership, the 3-run limit, claim, heartbeat, results, and crash recovery. No Neon access or passwords (`npm run test:migrations`, a few seconds).
- `tests/e2e/runs.e2e.ts`: live checks of submit and cancel through the dev Data API (`npm run test:e2e:runs`). It cancels every run it queues.
- `tests/e2e/helpers.ts`: sign-up, request and reporting helpers shared by the e2e scripts.
- `src/schemas/simulation.ts`: Zod schemas mirroring the database rules. They include complete settings, draft settings, the create body, and the edit body. They are meant to be copied into or shared with the frontend.
- `tests/simulation-schema.test.ts`: unit tests for those schemas. They do not touch Neon.
- `src/client/data-api.ts`: the frontend's Data API client (neon-js), with the cold-start workaround and typed helpers for every request in the table above. It imports `client` from `@/services/auth`, which exists only in the frontend.
- `tests/fakes/neon-auth-client.ts`: an offline stand-in for `@/services/auth`. Tests script its replies (for example, two cold-start failures and then success), and it records every call. `vitest.config.ts` and `tsconfig.json` point the import at it; the frontend still gets the real client. `tests/data-api-client.test.ts` uses it to unit-test warm-up, the narrow retries and their limits, that a save conflict is never retried, and the argument names sent to each function.
- `tests/e2e/fetch-data-api-client.ts`: the earlier dependency-free, `fetch`-based client. It is kept only because the cold-start diagnostic runs under plain Node with real sign-ins, where the frontend's `@/services/auth` cannot load.
- `src/client/mapping.ts`: `rowToSettings` (view row → camelCase settings), `rowToSimulation` / `versionRowToVersion` (view rows → the frontend's record shapes), `diffSettings` (changed fields for edits), and `cleanSettingsForSave` (wizard `""` and a cleared `boxDistance` → `null`; RCSB's keywords string → a list), tested in `tests/mapping.test.ts`.
- `CLAUDE.md`, `docs/frontend-integration.md`, `docs/decisions.md`: onboarding for the frontend team and their Claude sessions.
- `tests/e2e/data-api.e2e.ts`: end-to-end checks against the dev Data API. They sign up two new test users each run and use only public endpoints.
- `tests/e2e/cold-start.e2e.ts`: a cold-start diagnostic. It runs four cycles (parallel burst, read first, save first, and through the fetch-based client), each after waiting for the compute to suspend, and logs the timing and result of every request (about 32 minutes; pick cycles with `COLD_START_CYCLES`).

## Current Neon state (last checked 2026-12-06)

Project `MD-Database` (`round-brook-43607150`), branch `data-api-dev` (`br-red-voice-b54y390z`), database `neondb`. The whole Neon organization exists only for this proof of concept. Still use development-only test users and records.

**`production` is different and must not be used by the app.** As of 2026-11-05 it runs a separate, unreviewed Data API setup (`db` schema plus an `api.simulations` view) with a security flaw: the view bypasses row-level security. This work has never changed `production`. See [`docs/production-vs-dev.md`](docs/production-vs-dev.md) for what each branch has and how to switch an app to `data-api-dev`.

**Data API** (enabled 2026-11-02):

- Auth: Neon Managed Better Auth.
- Default grants: **off**.
- Exposed schemas: **`api` only**.
- Anonymous role: `anonymous`, with no access.
- CORS: unrestricted (development only).
- Neon created roles `authenticator`, `authenticated`, `anonymous`, the `pg_session_jwt` extension, and the Neon-owned `auth` schema with `auth.user_id()` (returns `text`).

**Neon Auth:**

- Email/password with sign-up allowed and no email verification.
- A shared Google provider is also enabled.
- `localhost` is allowed (development).
- Trusted origins: `https://molecular-dynamics-gui.github.io`, the GitHub Pages site for `Molecular-Dynamics-GUI/md-gooey`, added 2026-11-02. This trusts every Pages site under that GitHub organization.
- Sign-in requests from other origins get 403.

**Applied migrations:** 001 (copied from production at branch creation), 002, 003 and 004 (2026-11-02), 005 (2026-11-07), 006 (2026-12-06; e2e 38/38), 007 (2026-12-12; e2e 38/38, runs 24/24). From 007 on, `private.schema_migrations` lists them.

**`daemon` role:** a role named `daemon` was created in the Neon console on 2026-11-05. As a member of `neon_superuser` it could bypass row-level security and create roles and databases. It owned nothing and was deleted through the Neon API on 2026-12-12, before 007 recreated `daemon` with only `worker` access. Its old password is void. The new role's password was set by the project owner on 2026-12-12 (stored scrambled; not in the repo).

**Permissions after migration 004:**

- `authenticated`:
  - `USAGE` on `api` and `SELECT` on both views.
  - `SELECT` on both base tables, which the views require. RLS filters the rows to the caller's own.
  - `EXECUTE` on `api.create_simulation`, `api.update_simulation`, and `api.current_user_id` only.
  - No `INSERT`, `UPDATE`, or `DELETE` on any table.
- `anonymous`: no access to `api`, `private`, `public` tables, or `neon_auth`.
- `api.create_simulation`, `api.update_simulation`, and `api.current_user_id` are `SECURITY DEFINER` with an empty `search_path`. They run as the table owner, bypass RLS, and enforce ownership themselves through `auth.user_id()`.
- Helpers `private.apply_settings` and `private.snapshot_version` are executable by no API role.
- New functions created by `neondb_owner` are no longer executable by `PUBLIC` by default; grant each one explicitly.

**Tested (2026-11-02):** catalog checks of all of the above, and `npm run test:e2e` passes 26/26 with real Neon Auth users. It covers:

- isolation between two users, including guessed IDs;
- 404 and 409 responses;
- drafts and `is_complete`;
- `changed_fields`;
- refusal of ownership and status spoofing, bad formats, shell-injection names, incompatible settings, direct view writes, and tampered or missing tokens.

Test runs leave `mdgooey-e2e-*` / `mdgooey-coldstart-*` users (`@example.com`) and their simulations on the branch; they are kept as sample data.

## Change-control rule for Neon

Before every Neon-side change, describe in plain language:

1. The exact Neon project, branch, and database that would be changed.
2. The exact action or SQL to be applied.
3. What the action changes, what it enables, and relevant risks or data effects.
4. Then ask for approval and wait. Do not perform the change before approval.

Repository edits do not automatically change Neon. A migration is only a local SQL file until someone deliberately applies it to a specified Neon database.

## Next steps

Proceed in small, reviewable steps. Ask before each Neon-side change.

1. ~~**End-to-end test with two development users.**~~ Done 2026-11-02; rerun `npm run test:e2e` after every Neon change.
2. **Report the cold-start identity bug to Neon** (optional; shares a reproduction of this project's behavior).
3. **Integrate the frontend:**
   - Make all Data API calls through `src/client/data-api.ts` (cold-start retry and warm-up).
   - Sign-in.
   - Replace localStorage with the Data API.
   - UUID IDs instead of numbers.
   - Pass `expected_version` on edits.
   - Map "finished" to `is_complete`.
   - Add the GitHub Pages origin to Neon Auth trusted origins and the Data API CORS settings.
   - Add `VITE_` config for the Data API and Auth URLs.
4. **Frontend fixes found during review** (owned by the frontend):
   - Quote values interpolated into the generated script, especially `simName`.
   - Align the PDB ID check (`^[1-9]`).
   - Fix the crash when switching to `amber03` after choosing a water model (missing compatibility entry).
   - Send `null` rather than `0` or `""` for cleared fields.
   - Make the script header date deterministic.
5. **Run settings and the job runner** (details and owners in [`docs/team-plan.md`](docs/team-plan.md)):
   - Apply migration 006 (run settings) after approval, then sync the frontend.
   - Build the shared `.mdp` generator and fix the script commands (`em.cpt`, verification files, `set -e`).
   - Migration 007 (written and tested offline): after approval, delete the console-created `daemon` role, apply 007, set the `daemon` password by hand, and run `npm run test:e2e` and `npm run test:e2e:runs`.
   - Demo, then Dr. Alavi reviews the assumed defaults and ranges.

## Local checks

```powershell
npm run typecheck
npm test
npm run test:migrations  # every migration in PGlite, plus 007's job-runner checks
```

These validate TypeScript, the Zod schemas, the client, and the migrations. They do not connect to Neon.

```powershell
npm run test:e2e         # about 20 seconds; signs up two test users on data-api-dev
npm run test:e2e:runs    # submit, cancel, stop and acknowledge against data-api-dev
npm run test:cold-start  # about 32 minutes; four cold-start cycles
# PowerShell, client proof only (about 8 minutes):
# $env:COLD_START_CYCLES = "client"; npm run test:cold-start
```

These call the dev Neon Auth and Data API endpoints (override with `NEON_AUTH_BASE_URL` and `NEON_DATA_API_URL`). Never point them at production. End-to-end tests require development credentials or tokens and must use the development target only. Never commit PostgreSQL connection strings, access tokens, or other credentials.
