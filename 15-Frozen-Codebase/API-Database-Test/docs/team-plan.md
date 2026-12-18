# Team plan: run settings, `.mdp` files and the job runner

Who does what next, in what order, and what each part of the team needs to
know about migration 006 and the job runner's results. Read [`mdp-proposal.md`](mdp-proposal.md) first if
`.mdp` files are new to you.

**Goal:** a saved, complete simulation holds everything needed to run it, so
the job runner (daemon) can generate the script and all five `.mdp` files with
trusted code and run them without asking the user for any file, and the
results come back to the user through the database and object storage.

---

## 1. Where things stand (Dec 6)

| Piece | Owner | Status |
| --- | --- | --- |
| Migrations 001–005 (saving, drafts, versions, no stored scripts) | Backend (this repo) | Applied to `data-api-dev` |
| Migration 006 (run settings, density check, step cap) | Backend | Applied to `data-api-dev` 2026-12-06; e2e 38/38. Frontend sync next |
| Frontend reading and saving through the backend | Jackson (`md-gooey` `dev`) | Working: create, update, list, detail |
| Migration 007 (`worker` schema, daemon login, `simulation_runs`, `simulation_results`, submit/cancel, crash recovery) | Service layer + backend | Written (Dec 9) and finished and tested offline (Dec 10, `npm run test:migrations`). Applied to `data-api-dev` on Dec 12 after deleting the console-created `daemon` role. See section 4 |
| Result files in object storage, download links | Service layer + backend | Designed (section 5); download approach to decide |
| `.mdp` generator | Backend | Not started (next after 006) |
| Command fixes in the script generator | Frontend + backend | Not started |
| Wizard inputs for run settings, `.mdp` downloads | Jackson | Not started |

## 2. What migration 006 adds

Eighteen run settings, an optional cutoff override, and a density check. Every
saved simulation has them once 006 is applied.

The table is the contract between the frontend, the database and the
generator. "Drives" is where the value ends up.

| Setting key (frontend) | Column (database) | Default ⚠️ | Allowed ⚠️ | Drives |
| --- | --- | --- | --- | --- |
| `temperatureK` | `temperature_k` | 300 | 200–500 | `ref_t`, `gen_temp` (NVT, NPT, MD) |
| `pressureBar` | `pressure_bar` | 1 | >0–1000 | `ref_p` (NPT, MD) |
| `nvtLengthPs` | `nvt_length_ps` | 100 | >0–10,000 | `nsteps` in `nvt.mdp` (length ÷ time step) |
| `nptLengthPs` | `npt_length_ps` | 100 | >0–10,000 | `nsteps` in `npt.mdp` |
| `productionLengthNs` | `production_length_ns` | 1 | >0–100 | `nsteps` in `md.mdp` |
| `frameIntervalPs` | `frame_interval_ps` | 10 | 1–1000 | `nstxout-compressed` (MD) |
| `timeStepFs` | `time_step_fs` | 2 | 0.5–2 | `dt` (in ps: fs ÷ 1000) |
| `bondConstraints` | `bond_constraints` | `h-bonds` | `h-bonds`, `all-bonds`, `none` | `constraints` (NVT, NPT, MD) |
| `minimizationAlgorithm` | `minimization_algorithm` | `steep` | `steep`, `cg` | `integrator` (`ions.mdp`, `minim.mdp`) |
| `minimizationForceTolerance` | `minimization_force_tolerance` | 1000 | 1–100,000 | `emtol` |
| `minimizationMaxSteps` | `minimization_max_steps` | 50,000 | 1–1,000,000 | `nsteps` in `minim.mdp` |
| `thermostat` | `thermostat` | `V-rescale` | `V-rescale`, `nose-hoover` | `tcoupl` |
| `thermostatTauPs` | `thermostat_tau_ps` | 0.1 | 0.01–10 | `tau_t` |
| `barostat` | `barostat` | `C-rescale` | `C-rescale`, `Parrinello-Rahman` | `pcoupl` (NPT, MD) |
| `barostatTauPs` | `barostat_tau_ps` | 2 | 0.1–20 | `tau_p` |
| `compressibility` | `compressibility` | 4.5e-5 | >0–1e-3 | `compressibility` |
| `restrainProtein` | `restrain_protein` | true | true/false | `define = -DPOSRES` (NVT, NPT) |
| `energyIntervalPs` | `energy_interval_ps` | 10 | 1–1000 | `nstenergy`, `nstlog` |
| `cutoffNm` | `cutoff_nm` | empty = force field's value | 0.8–1.6 | `rcoulomb`, `rvdw` |
| `verificationParams.density` | `verification_density` | false | true/false | `gmx energy` "Density" on `npt.edr` (not an `.mdp` value) |

⚠️ Defaults and ranges are proof-of-concept assumptions from the 2018 GROMACS
lysozyme tutorial. Dr. Alavi reviews them after the demo. Changing one means a
new migration plus the matching Zod change (see section 8).

**Rules that apply to everyone:**

- **Defaults are filled in by the database.** A simulation created without
  these keys gets the defaults, so it can still be complete.
- **`null` clears a setting and makes the simulation incomplete,** except
  `cutoffNm` (empty means the force field's cutoff) and `density`.
- **Production is capped at 50 million MD steps** (`productionLengthNs × 1,000,000
  ÷ timeStepFs`). At 2 fs that's 100 ns; at 1 fs, 50 ns.
- **Versions saved before 006 have these columns empty.** They predate the
  settings. Show them as "not recorded", don't fill them in.
- **Not settings, never stored:** whether a stage generates velocities or
  continues from a checkpoint, file names, coupling groups, and the `.mdp`
  text itself. The generator works those out.

## 3. Frontend (Jackson)

Nothing breaks when 006 is applied: the current app doesn't send the new keys,
so the database fills in the defaults. These steps add the features.

1. **Get the new types and rules.** After 006 is applied, the backend repo runs
   `npm run sync:frontend -- <md-gooey path>`. That updates
   `src/lib/backend/schemas` and `src/lib/backend/client`. Don't edit those
   copies by hand; ask for changes in the backend repo.
2. **Wizard inputs.**
   - **Basic** (always visible): temperature, pressure, NVT, NPT and
     production lengths, frame save interval.
   - **Advanced** (collapsed): the rest of the table.
   - Pre-fill every input from `mdpDefaults`
     (`import { mdpDefaults } from '@/lib/backend/schemas/simulation'`).
   - Show units in the labels (K, bar, ps, ns, fs). The keys say the unit.
   - Validate with the synced schemas so users see range errors before saving.
     The step-cap error comes back on `productionLengthNs`.
   - Only show NVT or NPT length when that stage is selected in step 7.
3. **Density checkbox in step 8,** next to temperature, pressure and volume.
   Only offer it when NPT runs.
4. **Keep `density` when updating verification.** Saved simulations now come
   back with `verificationParams.density`. `updateVerification` in
   `SimulationProvider.tsx` builds a new object with only three fields, which
   drops it. Spread the previous object first
   (`{ ...previous.verificationParams, [field]: value }`), or every save will
   record a spurious "verificationParams changed" in the history.
5. **Detail page:** show the run settings. For drafts, show empty values as
   "not set"; for old versions, "not recorded".
6. **Cleared values must be `null`,** not `0` or `""`. `cleanSettingsForSave`
   only treats `boxDistance` 0 as "cleared"; for these settings 0 is refused
   by the database (every range starts above 0).
7. **Later, with the generator (section 6):** show and download the five
   `.mdp` files next to the script, and remove the "Remember to include the
   required .mdp file" text.

8. **Later, with the job runner (section 5):** a Submit button, a run status
   view that polls while a run is active, a results page with summary numbers
   and charts, and download links for result files.

`isSimulationComplete()` keeps working: a draft without run settings counts
them as defaults, the same way the database does.

## 4. Service layer / daemon (migration 007)

### Where 007 stands (Dec 10)

`migrations/007_daemon_job_runner.sql` is complete and passes
`npm run test:migrations` (every migration in an offline Postgres, then 007
from both the user's and the daemon's side). Applied to `data-api-dev` on Dec 12;
`npm run test:e2e:runs` passes 24/24. The `daemon` password is set (Dec 12);
ask the project owner for it.

**What it has, against the list below:**

| Item | In 007 |
| --- | --- |
| 2–3. Pinned, complete versions | Yes: runs store `simulation_version`; submit and claim both check `is_complete` |
| 7. Priority | **Deferred.** First in, first out for now |
| 8. Crash detection | Yes, as a renewed heartbeat: no heartbeat for 10 minutes re-queues the run (keeping its place); 3 lost attempts fail it. A nonzero GROMACS exit code fails at once |
| 9. Stopping a running job | Yes (Dec 12): `api.stop_simulation_run` sets a stop request; the runner sees it on its next heartbeat, stops, and confirms with `'cancelled'` |
| 10. Status values | Simulations (worked out on every read by `api.simulations`, not stored): `incomplete`, `ready`, `queued`, `running`, `finished`, `failed`. Runs: `queued`, `running`, `finished`, `failed`, `cancelled`. Users return finished/failed to `ready` with `api.acknowledge_run` (or by editing or resubmitting) |
| 11. Same rules | Yes; the `daemon` role has no other powers and logs in itself (one runner machine) |
| Section 5 `run_artifacts` | **Deferred** to a later migration, with the download decision |

**What the runner must do** (the daemon's side of the contract):

- Connect directly to Postgres as `daemon` (password from the project owner,
  kept only in the runner's config).
- Use a worker name that is unique per process start, for example
  `tower-<pid>`.
- Loop: `worker.daemon_claim_simulation(name)` returns a run with its frozen
  settings (snake_case), or NULL when the queue is empty. Claiming also
  recovers lost runs.
- While running: `worker.daemon_update_status(run, name, 'running', step)` at
  least **every minute**, including during long GROMACS steps (from a separate
  thread or timer). Ten minutes without one and the run is taken back.
- If any call returns `PT409`, the run is no longer yours: stop work on it.
- Each heartbeat reply includes `stop_requested`. When it is true, stop
  GROMACS and call `daemon_update_status(run, name, 'cancelled')`.
- Finish with `worker.daemon_add_sim_results(run, name, results)` (exit code 0
  finishes the run; anything else fails it), or
  `daemon_update_status(..., 'failed', step, message)` when there are no
  results. Hand a run back on a clean shutdown with `'queued'`.
- **Protein structures:** download `https://files.rcsb.org/download/<ID>.cif.gz`
  with trusted code (ID checked against the format again), verify it, keep a
  local cache, and convert to `.pdb` for `pdb2gmx`. Never take a structure file
  from the browser.

**Still to add later:** priority, `run_artifacts` and
download links, recording each run's input structure (hash and revision date),
and accepting extended PDB IDs (`pdb_00001abc`) before July 2027.

### Original plan

1. **Renumber to 007.** 006 is the run settings. If 006 needs a fix after it's
   applied, that becomes 007 and the daemon migration moves to 008. Migrations
   are never edited once applied.
2. **Run a pinned version, not the live simulation.** A run should reference
   `simulation_id` **and** `version_number` (or the version row's `id`), and the
   daemon should read the settings from `simulation_versions`. The user can
   keep editing the simulation without changing a queued or running job. Don't
   identify simulations by name: names aren't unique and can change.
3. **Only run complete versions.** Check `is_complete` on the version row when
   the job is created and again when it's claimed.
4. **Read every column in the section 2 table.** An empty `cutoff_nm` means
   "use the force field's cutoff"; the generator handles that.
5. **Generate, don't accept.** The daemon builds the script and `.mdp` files
   from those settings with the shared generator. It never receives a script
   or `.mdp` file from the browser (CLAUDE.md rule 2).
6. **Results line up with verification.** Temperature comes from `nvt.edr`;
   pressure and density from `npt.edr` (fix 2 in `mdp-proposal.md`). If
   `verification_density` is true, store the density result.
7. **Priority on `simulation_runs`, set by the system.** `priority smallint NOT
   NULL DEFAULT 0` with a CHECK range. Users can't set it, or everyone picks the
   maximum; admins or a database rule (for example, short runs first) change
   it. Claim with `ORDER BY priority DESC, requested_at ASC` and
   `FOR UPDATE SKIP LOCKED` so two daemons never take the same job, with an
   index on queued jobs in that order. Strict priority can starve low-priority
   jobs; "aging" can come later.
8. **Crash detection with a lease, not a fixed timeout.** Run times range from
   minutes to days. `report_progress` renews `lease_expires_at`; if the lease
   expires, the job returns to the queue (`attempt` + 1, resuming from its
   checkpoint), and after a few attempts it's marked `failed`. A GROMACS error
   (nonzero exit code) fails at once with no retry, since the same input fails
   the same way. Users are never prompted; they see the status and error.
9. **Stopping a running job:** a `cancel_requested` column the user sets through
   an `api` function. `report_progress` returns it, and the daemon stops
   `mdrun`. Pausing and resuming can wait for a later migration.
10. **Status values.** Agree on one set for runs (proposed: `queued`, `running`,
   `complete`, `failed`, `cancelled`) and decide whether `simulations.status`
   is dropped or derived from the latest run.
11. **Same rules as the rest of the database:** functions in the `worker`
   schema with `SECURITY DEFINER` and `SET search_path = ''`, explicit
   `REVOKE ... FROM PUBLIC` and `GRANT` to the daemon's role only, no direct
   table grants, and the daemon's password never committed. Applying 007
   (including creating the login) needs the project owner's approval.

## 5. Results coming back from the job runner

**In one sentence:** the result files live in object storage, Postgres holds
the run record, the small results and the list of stored files, and a run's
status becomes final only after every file it lists is safely uploaded.

### What goes where

| Data | Size | Where |
| --- | --- | --- |
| Status, current step, % done, lease, error message | Tiny | Postgres: `simulation_runs` |
| Summary numbers: exit code, start/finish times, runtime, GROMACS version (`gmx --version`), simulated time, final energy, average temperature, pressure, density, summary text | Tiny | Postgres: `simulation_results` (one row per run) |
| Chart data (temperature, pressure, density, RMSD over time), reduced to about 500–1000 points | KB | Postgres: a `jsonb` column on `simulation_results` |
| Trajectory (`.xtc`), `.tpr`, `.edr`, `.log`, final `.gro`, checkpoint (`.cpt`), full `.xvg` files | MB to GB | Object storage, under `runs/<run_id>/` |
| Which files exist, and how to check them | Tiny | Postgres: `run_artifacts` (one row per file) |

So users see the results page and charts straight from the database; object
storage is only touched when someone downloads a file.

**Sizes come from our settings.** A compressed trajectory costs a few bytes
per atom per frame. A lysozyme system (about 33,000 atoms) with the defaults
(1 ns, a frame every 10 ps, so 100 frames) is roughly tens of MB; 100 ns with
a frame every 1 ps is 100,000 frames, which is gigabytes. File-size limits
therefore come from the run-setting caps (production length, frame interval),
not from sample files. A later option that shrinks files a lot: save only the
protein in the trajectory (`compressed-x-grps` in `md.mdp`).

### The `run_artifacts` table

| Column | Meaning |
| --- | --- |
| `id` | Row ID |
| `run_id` | The run that produced the file |
| `kind` | `trajectory`, `structure`, `energy`, `log`, `checkpoint`, `run_input` (`.tpr`), `plot_data` |
| `object_key` | Where it is in the bucket, e.g. `runs/<run_id>/md.xtc` |
| `size_bytes` | File size |
| `sha256` | Checksum, computed by the daemon while uploading |
| `content_type` | For downloads |
| `created_at` | When it was recorded |

Unique on `(run_id, object_key)`.

### "Ready" is the order of operations, not a flag

1. **Upload first.** The daemon uploads every file to the run's own folder
   (`runs/<run_id>/...`) and checks each upload's size and checksum.
2. **Then one database call.** `worker.complete_run(run_id, results, files)`
   runs as a single transaction: it inserts the `simulation_results` row and
   one `run_artifacts` row per file, and sets `status = 'complete'` and
   `finished_at`.
3. **The frontend trusts only the database.** Whatever the status, every file
   listed in `run_artifacts` is guaranteed to be in storage.

Why this order:

- **The daemon dies between steps 1 and 2:** the lease expires and the job is
  retried. The leftover files sit in that run's folder, where a retry
  overwrites them or a cleanup job removes them. Users never see them.
- **Never the reverse.** Marking a run complete before uploading could tell
  users results are ready when the files aren't there.
- **Duplicate calls are harmless.** If a network glitch makes the daemon send
  `complete_run` twice, unique constraints (one results row per run, one
  artifact row per file) make the second call do nothing.

**Failed runs can have files too.** `worker.fail_run(run_id, error, files)`
records the error message and any files worth keeping, usually the `.log` and
GROMACS error output, so the user can see what went wrong. The guarantee
above holds for every final status.

### What the frontend shows

| Run status | Shown | Read from |
| --- | --- | --- |
| `queued`, `running` | Progress (step, % done); poll every 15–30 s while active | `api.simulation_runs` |
| `complete` | Summary numbers, charts, and a download link per file | `api.run_results`, `api.run_artifacts` |
| `failed` | Error message and log downloads | `api.simulation_runs`, `api.run_artifacts` |
| `cancelled` | That it was cancelled | `api.simulation_runs` |

These are `security_invoker` views with row-level security, like today's
reads: users see only runs of their own simulations. Neon also offers
Realtime for push updates; polling is simpler for the proof of concept.

### Downloads: the decision still to make

Neon object storage uses access keys, not user sign-ins, and Neon's docs say
to create presigned URLs (temporary download links) on the server side. We
have no server, so something trusted must create the links. Private files
can't be downloaded straight from the browser.

| Option | How | Trade-off |
| --- | --- | --- |
| **A. A small Neon Function** (recommended) | Checks the user's sign-in token, asks the Data API for the artifact row as that user (row-level security proves ownership), returns a link valid for about 15 minutes | Our first server code, but about 30 lines, and it holds the only read key |
| B. Links created by the daemon | Stores long-lived links in the database when the run finishes | No server, but links expire within days and anyone with one can download. Demo only |
| C. Public bucket | | Ruled out: anyone could read everyone's results |

### Keys and logins

- **Daemon:** its Postgres login (only `worker` functions) and a storage key
  with `storage:write`.
- **Download function (option A):** its own `storage:read` key.
- **Browser:** nothing storage-related, ever.
- None of these are committed, and creating any of them (and the bucket on
  `data-api-dev`) is a Neon change that needs the project owner's approval.

## 6. Backend (this repo)

1. **Apply 006** to `data-api-dev` after approval, run `npm run test:e2e`, then
   run `sync:frontend`.
2. **Build the `.mdp` generator** in `src/`: a pure, tested function from saved
   settings to the five `.mdp` texts. It holds the cutoff table per force-field
   family and the velocity/continuation logic. Both the frontend and the daemon
   use it. If the daemon isn't written in TypeScript, decide how it gets the
   same logic before building.
3. **Command fixes,** with Jackson, in `gromacs.utils.ts` (details in
   `mdp-proposal.md`, "Step 2 in detail"):
   - no `-t em.cpt`: the first stage after minimization starts fresh;
   - verification reads each value from the stage that controls it;
   - `set -e` and `set -o pipefail` at the top of the script.
4. **User-facing run functions and views** (against 007's tables): the
   `api.run_results` and `api.run_artifacts` views from section 5, plus client
   functions for Jackson.
5. **Download links:** once option A or B in section 5 is chosen, build it
   (with approval for any Neon Function or storage key).
6. **Submit step for the user:** done in 007 (`api.submit_simulation`,
   `api.cancel_simulation_run`, `api.simulation_runs`,
   `api.simulation_results`). Still to do once 007 is applied: client
   functions in `src/client/data-api.ts` for Jackson, then sync.

## 7. Order and dependencies

```
006 applied ──┬── sync:frontend ── wizard inputs, density, detail page (Jackson)
              ├── .mdp generator ── .mdp downloads (Jackson)
              │                 └── command fixes (Jackson + backend)
              └── 007 (service layer) ── submit/cancel API, run views (backend) ── submit button, run status (Jackson)
                                      ├── daemon runs pinned versions with the generator
                                      └── bucket + download links (backend, needs approval) ── results page, downloads (Jackson)
Demo ── Dr. Alavi reviews ⚠️ values ── one migration to adjust defaults/ranges
```

Nothing after "006 applied" blocks the others: the frontend inputs, the
generator and 007 can proceed in parallel.

## 8. Working rules (from `CLAUDE.md`)

- **No Neon changes without the project owner's approval.** That includes
  applying any migration and creating database logins. Write the request with
  `/neon-change`. Never touch the `production` branch.
- **Never edit an applied migration;** add a new one.
- **Every rule change needs three things:** a migration (CHECK), the matching Zod
  change in `src/schemas/simulation.ts`, and tests. A unit test fails if the
  migration's defaults and `mdpDefaults` disagree.
- **Never store or accept scripts or `.mdp` text.** Generate them from settings.
- **The frontend decides scientific values;** the backend decides security
  limits (formats, lengths, the step cap).
- **Run `npm test` and `npm run test:e2e`** after backend changes; the e2e run
  signs up throwaway `@example.com` users on the dev branch, which is expected.

## 9. Open questions

- The daemon's language, which decides where the generator lives.
- How users download result files: a small Neon Function (recommended) or
  daemon-created links (section 5).
- Whether 3 attempts, a 10-minute heartbeat timeout and 3 active runs per
  user are right (all assumptions in 007).
- How long result files are kept, and who can delete them.
- Dr. Alavi's review of the ⚠️ values after the demo.
