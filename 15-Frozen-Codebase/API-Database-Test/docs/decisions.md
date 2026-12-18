# Decision log

Why the backend is shaped the way it is, grouped by topic. Dates are 2026.
Before proposing to change a decision, read its reasoning here.

## Architecture

**No application server; the browser calls the Neon Data API directly** (Oct).
The project first scaffolded Vercel Functions with server-side token checks.
It moved to Neon's Data API so there is nothing to deploy or secure besides
the database. All Vercel code was removed. Consequence: every security rule
must live in Postgres, through grants, RLS, and functions.

**Only the `api` schema is exposed** (Nov 2). Base tables live in `public`,
which the Data API does not serve. `api` holds `security_invoker` read views
and the callable functions. This keeps the public surface a short, reviewable
list, decouples it from table layout, and keeps helper functions uncallable.
Exposing `public` was rejected because every table and function there would
become reachable through one mis-grant. Postgres also lets PUBLIC execute new
functions by default.

**Default grants off** (Nov 2). Neon's "grant public schema access" would give
signed-in users full CRUD on every `public` table, including future ones. We
grant explicitly instead.

**Writes only through SECURITY DEFINER functions** (Nov 2). `authenticated`
has SELECT only. `api.create_simulation` and `api.update_simulation` run as
the table owner with `search_path = ''` and check ownership with
`auth.user_id()`. Creating a simulation plus version 1, and editing plus
writing a new version, must be atomic with an expected-version check, which
plain PostgREST table writes cannot do.

**Default PUBLIC EXECUTE revoked for `neondb_owner`'s new functions** (Nov 2).
This stops future helpers from becoming API-callable by accident.

## Scope

**Only the force fields built into GROMACS** (Dec 2). These are the 15
already offered: AMBER, CHARMM27, GROMOS and OPLS-AA/L. Third-party force
fields (for example the CHARMM36 port used by the 2025 lysozyme tutorial) and
ligand tooling (CGenFF, Avogadro) are out of scope for now. The target
workflow is protein in water, as in the 2018 lysozyme tutorial (OPLS-AA/L,
SPC/E).

**`.mdp` generation is the core priority; a density check is nice to have**
(Dec 2). The generated commands call `grompp -f ions.mdp`, `minim.mdp`,
`nvt.mdp`, `npt.mdp` and `md.mdp`, but MD Gooey never produces those files,
so a job runner could not run a saved simulation. The `.mdp` files will be
generated from stored settings by trusted code, like scripts, and never
stored or accepted from the client (see "Scripts are never stored" below).
Their nonbonded settings depend on the force field, so they are derived from
`forceField`, not asked for. A density check after NPT (`Density` from
`npt.edr`) comes after.

## Data model

**Scripts are never stored; settings are the only source of truth** (Nov 7,
replacing a Nov 2 decision). The long-term goal is to run users' GROMACS
scripts on shared hardware, where a script accepted from the browser would be
arbitrary code execution. On Nov 2 we stored the frontend-generated script as
an untrusted download copy. On Nov 7 the team decided not to store it at all,
for security and simplicity: the frontend generates the script from saved
settings when it is shown (as the local-storage version already does), and a
future job runner will generate its own with trusted code. Migration 005
drops `generated_script`. `script_generator_version` stays, as an
informational record of which generator version the user had when saving.

**`.mdp` run settings are typed columns with database defaults** (Dec 6,
migration 006). Following the Dec 2 scope decision, 18 run settings plus an
optional cutoff override and a density check were added the same way as the
other settings: one column each, with CHECK ranges mirrored in Zod. Basic and
advanced settings are both user-editable because MD Gooey is for general use,
not one tutorial. Choices:

- The defaults are column DEFAULTs on `simulations`, so existing and new
  simulations stay complete before the frontend has inputs for them.
  `mdpDefaults` in Zod mirrors them, and a unit test compares the two.
- Old version rows keep NULL for these columns, because those versions
  predate the settings.
- `cutoffNm` NULL means "use the force field's cutoff"; it is not required.
- Production is capped at 50 million steps to protect shared hardware.
- Defaults and ranges are proof-of-concept assumptions to be reviewed with
  Dr. Alavi after a demo, rather than blocking on them now.

**Strict formats on free-text settings** (Nov 2). Anything stored now will
feed a future job runner, and the frontend's generator interpolates values
into shell commands unquoted. So:

- `proteinId` must match `^[1-9][A-Za-z0-9]{3}$`. Users only type 4-character
  RCSB IDs; there are no uploads.
- `simName` must match `^[A-Za-z0-9 _.-]{1,100}$`.
- Metadata text has length limits.
- `box_distance > 0`, matching the frontend's own step-4 validator.

Cleaning bad data later would cost far more than these rules.

**Drafts are saved; every field is editable** (Nov 2). Users get value from
saving progress, so every setting except `sim_name` is nullable. CHECKs still
validate any present value. Box-only editing was the original scope but makes
drafts useless, so `update_simulation` accepts any setting and `simName`. An
absent key leaves a setting unchanged, `null` clears it, and `""` also clears
text choices.

**`is_complete` is computed by the database** (Nov 2). It is a generated
column, true when every required setting is set. It replaces the frontend's
use of `status = 'complete'`.

**`status` is reserved for a future job runner** (Nov 2). No client-callable
function sets it; new rows are `unknown`. Replaced in migration 007 by a
status worked out on every read (see "Job runner" below).

**`changed_fields` instead of `changed_step`** (Nov 2). Once every field is
editable, recording the list of changed keys is simpler and exact.

**The frontend decides allowed scientific values** (Nov 2). Example: the
frontend offers `amber03` with every water model, because its compatibility
map lacks an entry and falls back to all models. The backend therefore
accepts that. Security formats remain backend decisions.

## Job runner (migration 007)

Written by the service layer (Dec 9), finished and tested offline Dec 10. Not
yet applied.

**Runs are pinned to a version.** `simulation_runs` records `simulation_id` and
`simulation_version`, and the daemon reads settings from that frozen
`simulation_versions` row, not the live simulation. A user can keep editing
while a run waits; results always match a known set of settings; and a draft
saved mid-edit can never be run by accident. Submitting requires the current
version (`expected_version`) and a complete one.

**One queue, first in first out; limits for shared hardware.** One queued or
running run per simulation, and at most 3 per user (an assumption). The
`priority` column first asked for is deferred until there is a need to order
runs differently.

**The daemon connects directly, as `daemon`, and only through `worker`
functions.** The Data API exposes only `api`, so the runner never goes through
it. Every worker function checks `pg_has_role(session_user, 'daemon')`. The
role has no other powers; 007 refuses to run if a `daemon` role already
exists with any (the console-created one did). One runner machine means one
login: `daemon` itself logs in, rather than a separate login role inheriting
from it. Its password is set by hand after the migration and never stored in
the repo. A separate login per machine can be added later without changing
any function.

**Crash recovery by heartbeat** (Dec 10). Without it, a runner that died
mid-run would leave the run "running" forever, blocking that simulation and
one of the user's 3 slots. The runner heartbeats at least every minute; a run
with no heartbeat for 10 minutes goes back to the queue, keeping its place.
Claiming a run counts an attempt (handing one back on purpose does not), and a
run lost 3 times fails with an explanation, so a run that crashes the runner
cannot loop forever. Recovery runs automatically before every claim, so it
cannot be forgotten. A worker that returns after losing its run gets `PT409`
and must stop; worker names are unique per process start so a restarted
worker never mistakes an old run for its own.

**Simulation status is worked out, not stored; users act, they never set it**
(Dec 12, proposed by the service layer). The states are `incomplete`,
`ready`, `queued`, `running`, `finished` and `failed`, replacing
`paused`/`running`/`complete`/`unknown`. "complete" used to mean both
"settings filled in" (`is_complete`) and "run done"; the run outcome is now
`finished`. The `api.simulations` view computes the status from `is_complete`
and the latest run on every read, so it cannot go stale (for example when a
ready simulation is edited back into a draft), and the stored column is
dropped. Users move between states only through functions that check the
move: submit, cancel (queued), stop (running) and acknowledge (finished or
failed). A frontend that could write `status` could fake `running` or
`finished`.

- **Stopping is a request, not a state.** The run stays `running` with
  `stop_requested` until the job runner sees it on its next heartbeat, stops
  GROMACS and confirms; the run is then `cancelled`. If it finishes first, it
  finishes. A lost run with a stop request is cancelled, not re-queued.
- **Acknowledging marks a run as seen;** runs and results are kept. Editing
  the simulation or resubmitting also returns it to `ready`, because a
  finished or failed run only counts while it matches the current version.
- Runs keep their own statuses: `queued`, `running`, `finished`, `failed`,
  `cancelled` (cancelled while queued, or stopped while running).

**Results arrive in one transaction.** `daemon_add_sim_results` inserts the
result row and finishes the run together, and is safe to call twice (a lost
reply returns the existing outcome).

**The database records which migrations ran** (Dec 10). Before 007, the only
record was the README. `private.schema_migrations` lists 001–007 (001–005 with
unknown dates), and every later migration adds its own row.

## Reliability

**Read policies raise instead of silently filtering** (Nov 2, migration 004).
After a cold start, `auth.user_id()` can be NULL for a request. A policy
comparing to NULL returns no rows, so a user's data would look missing.
Policies use `api.current_user_id()`, which raises "Sign-in required".
It is SECURITY DEFINER because `authenticated` cannot use Neon's `auth`
schema from plpgsql. As first applied without that, every read failed until
it was fixed the same day.

**The client retries only connection warm-up failures** (Nov 2). Measured over
six cold starts, the first request on each new Data API database connection
can fail with 403 "Sign-in required" or 404 `PGRST202`/`PGRST205`. Retrying
exactly those is safe because the functions check identity before writing.
A warm-up gate on first use and after idle reduces how often retries are
needed. Blanket retries were rejected because a retried `create_simulation`
after a timeout could duplicate. Not yet reported to Neon.

**The shared client is the frontend's neon-js version; the old one is kept
for the cold-start test** (Dec 6). Jackson rewrote `data-api.ts` on md-gooey's
`dev` branch to use the neon-js `client`, which already handles the URL and
sign-in token, in place of hand-built `fetch` calls. The retry rules did not
change. The frontend is where the file runs, so this repo adopted it as
`src/client/data-api.ts` and stays the place where changes are made and
tested. Two consequences:

- That file imports `@/services/auth`, which exists only in the frontend. Unit
  tests point the import at an offline fake (`tests/fakes/neon-auth-client.ts`)
  instead of the real Data API. Tests can then script exact failures, such as
  two cold starts followed by success, and run in about a second without the
  network. The frontend still resolves the import to its real client.
- The cold-start diagnostic runs under plain Node with real sign-ins, where
  the frontend module cannot load. It keeps the earlier fetch-based client,
  moved to `tests/e2e/fetch-data-api-client.ts`, which has the same retry
  rules. Rewriting the diagnostic around neon-js was not worth it for a
  32-minute manual check.

## Process

**Change control for Neon** (Oct). Every Neon-side change needs a plain-language
description of the target, the exact action, and its effects, then explicit
owner approval. Read-only checks are fine.

**Dev target** (Nov 2). Work happens on `MD-Database` → `data-api-dev` →
`neondb`. The whole Neon organization exists for this proof of concept; the
`production` branch holds nothing important but is never touched.
