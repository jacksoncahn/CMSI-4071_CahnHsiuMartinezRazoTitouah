# Reference inspection and integration boundaries

See [Current simulations schema](#current-simulations-schema) for the
migration 007 contract. The original frontend inspection below predates it.

The frontend reference is
[Molecular-Dynamics-GUI/md-gooey](https://github.com/Molecular-Dynamics-GUI/md-gooey).
The database integration was checked on `dev` at
[`d9dc9d6`](https://github.com/Molecular-Dynamics-GUI/md-gooey/commit/d9dc9d66f748ae148c513e24c20d47f39a63c652).
The repository's default `development` branch at `8d75856` still uses browser
storage; use the pinned `dev` source for the API mapping described here.

An earlier inspection used `../md-gooey-reference only/`. Frontend code is a
read-only reference; all worker code lives in `src/`. These findings describe
the available source, not a verified live database.

The [live demo](live-demo.md) describes the current worker. Earlier browser
integration findings below are retained as historical context.

## Simulation data flow

1. `src/contexts/SimulationProvider.tsx` holds `simName` and
   `SimulationParamsDraftInput` while the wizard edits settings. It loads saved
   records through `getSimulation`, retains the ID and current version, and
   calls `createSimulation` or `updateSimulation` when saving.
2. `src/lib/backend/api.ts` validates names and draft settings with Zod. Before
   saving, `cleanSettingsForSave` in `client/mapping.ts` changes empty strings to
   null, treats a cleared box distance as unset, and normalizes protein keywords
   into a list. Updates send only changed fields and an expected version;
   HTTP 409 becomes a conflict requiring a reload.
3. `src/lib/backend/client/data-api.ts` calls the Neon SDK's `from(...).select`
   and `rpc(...)` methods. The logical operations present in that code are:

   | Operation | Observed resource and arguments |
   | --- | --- |
   | List simulations | `simulations`, ordered by `updated_at` descending |
   | Read simulation | `simulations`, filtered by UUID `id` |
   | List versions | `simulation_versions`, filtered by `simulation_id`, newest version first |
   | Verify identity / warm up | RPC `current_user_id` |
   | Create | RPC `create_simulation`: `sim_name`, `settings`, `script_generator_version` |
   | Edit | RPC `update_simulation`: `simulation_id`, `expected_version`, `changes`, `script_generator_version` |

   The URL-like strings in this wrapper are translated to SDK calls. They are
   not sufficient evidence of the HTTP headers or authentication needed by a
   Python workstation client. Cold-start errors receive bounded retries; the
   frontend specifically recognizes certain 403 and PostgREST 404 responses.
4. `client/mapping.ts` identifies the returned resources as the
   `api.simulations` and `api.simulation_versions` **views**. It converts flat
   snake_case rows into the frontend's record shape. The SQL defining the views,
   their underlying tables, grants, row policies, and write functions is absent.
5. `src/pages/Dashboard.tsx` reads mapped records. The wizard's final step calls
   `generateCompleteBashScriptFromSettings` in `src/utils/gromacs.utils.ts` to
   preview, copy, or download a script. The save calls send settings, not scripts.
   There is no observed submit-to-worker or atomic job-claim operation.

## Observed record contract

`SimulationRow` contains `id`, `sim_name`, `status`, `current_version`,
`created_at`, `updated_at`, `is_complete`, and flattened settings. The settings
columns include GROMACS executable choice, protein ID and metadata, force field,
water model, box geometry, ion options, GPU selection, equilibration selection,
verification flags, and warning flags/counts. Draft values can be null.

`SimulationRecord`, the mapped shape used by this milestone's mock fixtures, is:

```text
id: UUID string
simName: string
created_at, updated_at: timestamps
status: "paused" | "running" | "complete" | "unknown"
currentVersion: positive integer
isComplete: boolean
simulation_params: camelCase settings, with nested proteinMetadata and verificationParams
```

Version rows have a separate version `id`, parent `simulation_id`,
`version_number`, `script_generator_version`, `changed_fields`, and
`change_summary`. They contain saved configuration snapshots and their own
`created_at`, without the simulation's `status`, `updated_at`, or
`current_version`. They do not describe execution attempts.

`is_complete` / `isComplete` means **all required settings are filled in**. It
must never be interpreted as execution success or as a request to run. The
mapping explicitly says `status` is reserved for a future runner and currently
stays `unknown`. Neither `queued`, `failed`, nor `interrupted` exists in this
source's status enum. There is no observed priority column, submission timestamp,
claim owner, lease, retry counter, or results-upload contract.

The worker validates fixture records against
`src/lib/backend/schemas/simulation.ts`. This is preferable to the older
`src/types/simulation.types.ts`, whose legacy `Simulation` still has numeric
IDs. The schema and the UI's force-field map also disagree on `amber03` water
model choices; the mock validator follows the backend schema. The integration
notes reference old filenames and partially outdated UI wiring, so executable
source takes precedence over those notes.

## Earlier version-history reference

The original `public.simulation_versions.loaded-rows.json` export contained 76
versions across 24 simulations: 66 drafts and 10 marked complete. Its first
screenshot had 44 columns; a later screenshot added nineteen nullable MDP
choices and `verification_density`, bringing that table to 64 columns.

The earlier implementation was checked against all 76 exported rows and the
pinned TypeScript `rowToSettings`, including 162 combinations of nullable
verification flags, metadata presence, and keyword arrays. Those were history
rows with a separate parent simulation ID and caller-supplied parent context.
The user subsequently identified `simulations` as the required source table.
The current raw-row API and fixtures therefore use the contract below; the
original version export is no longer valid input to this unpacker.

## Current simulations schema

The 2026-12-16 comparison uses `API-Database-Test/migrations/006_mdp_settings.sql`,
`007_daemon_job_runner.sql` and both projects' `client/mapping.ts` files in
`Reference-ONLY/`. These files are development references. The unpacker and
tests run without them.

Use `SimulationRow.from_dict(row)` for a single raw simulation and
`unpack_simulations(rows)` for an ordered list. Both formats share `id`,
`sim_name`, `current_version`, `created_at`, `updated_at`, `is_complete` and
55 settings columns. UUIDs are canonicalized and timestamps normalize to UTC.

| Source | Additional columns | Mapped record |
| --- | --- | --- |
| `public.simulations` | `owner_user_id` | `ownerUserId` preserves the original text. The record omits `status`. |
| `api.simulations` | `status`, `latest_run_id`, `stop_requested` | `status`, `latestRunId`, `stopRequested` |
| Pre-007 public exports | `owner_user_id` and `status` | `ownerUserId` and the original status |

Migration 007 computes the view's status from the latest run. Active `queued`
and `running` runs can point to a previous version even when the current
configuration is incomplete. `finished` and `failed` apply to unacknowledged
runs of the current version. Otherwise the view returns `ready` or `incomplete`.
These rows can still have a latest run ID. A stop request is true only while
running. The MD-Gooey reference omits the flag in its projection, so an absent
flag remains distinct from an explicit false. `cancelled` belongs to run history.

`SimulationRow.to_dict()` returns copies of the raw settings with omitted
nullable columns expanded to null. `parameters` follows the frontend's
`rowToSettings` mapping. Metadata requires an entry ID, null keywords become
`[]`, and verification stays `None` until at least one flag is set. Remaining
null flags then map to false. `to_simulation_record()` validates the mapped
record. Standalone `simulation_versions` rows and history-only fields are
rejected as flat simulations.

### Migration 007 worker responses and history

The following `src.unpacker` functions take decoded JSON values. They perform
no I/O and never submit, claim, acknowledge or execute work.

| Source | Decoder | Output |
| --- | --- | --- |
| `worker.daemon_get_pending_simulations` | `unpack_pending_simulations` | FIFO list of run IDs, simulation IDs, pinned versions and request times |
| `worker.daemon_claim_simulation` | `unpack_claim` | `ClaimedSimulation` or `None` for SQL NULL |
| `worker.daemon_update_status` | `unpack_status_update` | Run ID, resulting status and stop flag observed before the update |
| `worker.daemon_add_sim_results` | `unpack_result_receipt` | Run ID, terminal status and `already_recorded` |
| `worker.daemon_recover_stale_runs` | `unpack_recovery` | Lists of requeued, failed and cancelled run IDs |
| `simulation_runs` | `unpack_simulation_runs` | Run history with lifecycle timestamps and attempts. Only public exports include `claimed_by`. |
| `simulation_results` | `unpack_simulation_results` | Per-run timing, exit code, metrics, summary and log tail |

The claim's `run_id` identifies one execution. Its `simulation_id` and
`simulation_version` identify the configuration. `claim.settings` retains the
pinned snake_case fields. The unpacker checks migration 006's 38 required
settings before normalizing nullable verification flags. Use
`generate_mdp(claim.parameters)` to generate files for that version.
`claim.to_simulation_record()` uses the simulation creation time and the
version's timestamp and number. The original claim retains `requested_at`
and `claimed_at`.

Local `--jobs` input accepts explicit complete public exports, ready API rows
and legacy unknown-status exports. Public exports alone cannot tell the worker
whether the server has a run in progress. Each local submission gets its own
execution ID. Pending entries, claims and server-managed queued or running
rows cannot enter this path.

## Expanded saved MDP schema

The nineteen MDP choices and density flag are shared by both tables, so the
source-table correction leaves settings mapping and generation unchanged.
Types and mappings remain centralized in `src/unpacker/mdp_fields.py`; the
[MDP guide](mdp-generation.md#saved-neon-fields) lists every SQL column, mapped
setting, and generator option. The current frontend and database references
agree on all 55 settings mappings.

`generate_mdp(simulation.parameters)` uses non-null saved choices. Explicit
local overrides take precedence; missing/null saved values use versioned
defaults. The effective energy interval controls both energy and log frequency
unless a local log override is supplied. Metadata records each option's source.
Density remains a verification selection. Owner, status, current version, and
timestamps do not affect generated files.

`tests/fixtures/simulations.json` contains three synthetic rows without the
optional MDP fields. `tests/fixtures/simulation_mdp.json` covers the full
legacy 63-column schema with non-default settings. `tests/test_migration_007.py`
derives public rows, API rows and pinned claims from this fixture. Tests cover round trips,
required metadata, rejection of version-only fields, mapped-record conversion,
unchanged MDP output, nullable choices, overrides, density, and resource limits.
Neither unpacking nor generation performs live database operations.

## Script generation

`generateStepCommand` builds steps 2–9 from settings; the complete-script helper
combines them with a Bash header and progress messages:

1. Download the PDB from RCSB with `wget`; optionally filter `HOH` with `grep`.
2. Run `pdb2gmx` using the selected force field and water model.
3. Run `editconf` and `solvate`, using the UI's water coordinate-file mapping.
4. Prepare ions with `grompp` and run `genion`, supplying `SOL` through stdin.
5. Run minimization and extract potential energy.
6. Optionally run NVT, NPT, or both equilibrations.
7. Optionally extract temperature, pressure, and volume.
8. Prepare and execute production MD; selected runs can add `-nb gpu`.

Interactive selections are piped with `echo -e` in downloaded scripts. Missing
draft values can produce placeholders. The scripts refer to `ions.mdp`,
`minim.mdp`, `nvt.mdp`, `npt.mdp`, and `md.mdp`, but no `.mdp` files are present.
Some branches reference an energy-minimization checkpoint; its availability
needs verification before porting the workflow. Warning settings can also be
enabled with null counts in the current schema. This inspection establishes
the intended workflow, not that these templates are ready for unattended use.

The database worker uses the existing Python runner and its validated
arguments. The mock demo remains offline.

## Authentication and missing integration information

`src/services/auth.ts` creates a unified `@neondatabase/neon-js` client with
`BetterAuthReactAdapter`. Browser configuration uses `VITE_NEON_AUTH_URL` and
`VITE_NEON_DATA_API_URL`; sign-in, sign-up, session restoration, and sign-out use
the SDK's auth methods. This is a browser-user session, not a documented
workstation credential. No credential values are copied into this project.

Migration 007 in **API-Database-Test** defines FIFO claims, version pinning,
heartbeat recovery and result reporting through direct PostgreSQL functions.
Live integration still needs verification of the deployed migration, worker
credentials, grants and recovery behavior on the development branch.

## Deliberately local prototype data

Mock fixture envelopes add `priority` (high 3, normal 2, low 1), `submitted_at`,
and `mock_failure` **outside** the observed `simulation` record. These fields
are local test controls, not proposed Neon columns. Only explicitly loaded
fixture records are submitted; merely saving a complete configuration does not
enqueue it.

The local state file and its queued/running/complete/failed/interrupted lifecycle
exist solely to demonstrate scheduling and restart behavior. They do not update
the source record's `status` or `isComplete`. The worker uses Neon as
the authoritative queue. It runs approved submissions and marks excluded
reservations failed in the same transaction that reserved them. It keeps
local attempt artifacts and retries outstanding result reports. See the
[database extension request](../src/daemon_allowlists.md) for owner filtering.
