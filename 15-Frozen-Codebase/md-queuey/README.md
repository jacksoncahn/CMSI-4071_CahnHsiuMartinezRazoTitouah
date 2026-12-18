# MD-Queuey

MD-Queuey runs one submitted GROMACS simulation at a time. MD-Gooey submits
a version to Neon, the worker reserves it and reports progress and outcomes.
The operator console starts with polling **off**. Opening it makes no network
requests. All worker connections are outbound.

## Quick start on Ubuntu

MD-Queuey targets Ubuntu, including Ubuntu under WSL. Run all commands in
the Ubuntu terminal. The worker uses Linux file locks and process groups.
The tested environment is Ubuntu 22.04 on WSL with Python 3.10 and
GROMACS 2025.3.

For a first install, use Python 3.10+ with `python3-venv`. From the repo root run

```bash
python3 -m venv "$HOME/.venvs/md-queuey"
source "$HOME/.venvs/md-queuey/bin/activate"
python -m pip install -e .
md-queuey
```

For later sessions run `source "$HOME/.venvs/md-queuey/bin/activate"` and
`md-queuey` from the repo root. You can also use `python -m src`.
The runner looks for `gmx` on `PATH` and then at `/usr/local/gromacs/bin/gmx`.
Use `--gmx /path/to/gmx` to select a different installation.

For development database setup, see the
[three-layer live demo](docs/live-demo.md). For server changes see the
[database handoff](src/daemon_allowlists.md).

| Task | Command |
| --- | --- |
| Open the database console | `md-queuey --env-file .env.local` |
| Inspect options | `python -m src --help` |
| Run the separate local JSON workflow | `python -m src.workflow --jobs simulations.json` |
| Resume the local JSON queue | `python -m src.workflow --resume` |
| Run the offline mock demo | `python -m src.demo_exclusive.main` |
| Run offline tests | `python -m unittest discover -s tests -v` |

## Database console

Supply `DAEMON_CONNECTION_STRING` through the process environment or an
explicit `--env-file` based on [.env.example](.env.example). Process values take
precedence. Use a direct TLS PostgreSQL URL for the dedicated `daemon` role.
The worker uses psycopg 3, closes connections after each operation and never
listens for requests. It downloads input structures via outbound RCSB HTTPS.
The service uses local thread-MPI GROMACS 2025.3 to avoid external MPI
listeners. The separate JSON workflow retains external MPI support.

In Neon, open **Connect**, select the development branch and database, choose
the **daemon** role and turn **Connection pooling** off. The pooler rejects
the worker's startup timeouts. Copy the complete URL into
`DAEMON_CONNECTION_STRING` in `.env.local`. Each role has its own password.
If the daemon credentials are unavailable, ask the project owner for the
team's saved connection string. Restart `md-queuey --env-file .env.local`
after editing the file and press **7** to verify access with polling off.

Source and editable installs use the [simulation list](src/allowed_simulations.txt)
and [owner list](src/allowed_uids.txt) in the checkout by default. Review them
before enabling polling. For a wheel install, supply `--allowlist-dir` pointing
to a private directory containing both `allowed_simulations.txt` and
`allowed_uids.txt`. Distribution packages exclude workstation approvals.
Enter one identifier per line. Blank lines, duplicate entries and full-line
`#` comments are ignored. Missing, invalid or unreadable files prevent new
reservations. Changes are read on subsequent polls.

- A simulation UUID **or** its exact owner UID may grant access. This only
  applies to explicitly submitted runs. Migration 007 returns simulation UUIDs
  without owner IDs, so use simulation UUIDs until the extension is available.
- **Migration 007 uses a shared queue.** Polling marks each excluded submission
  `failed` in Neon, including submissions from other users. An empty simulation
  list excludes every submission under 007. Review **2** and **9** first.
  The worker checks the actual reservation and records the failure in the
  same transaction. It skips GROMACS and checks the next submission immediately.
- Only enable `--filtered-rpcs` after the database team deploys both proposed
  overloads. Submissions filtered out by the database stay queued.
- **7** verifies the dedicated login, function access, allowlists, output and
  executable. **2** reads a FIFO preview of up to 100 runs. Neither reserves
  work. **9** shows the current approval files.
- **1** toggles polling and runs the checks before enabling it. **3** shows
  active progress. **8** follows the activity log until Enter. **6** shows
  local history. Pausing stops new admissions and keeps active reports going.
- **4** saves a local cancellation by run ID. When that run can be reserved,
  it is reported as failed without launching GROMACS. **5** stops the active
  run with an operator failure. MD-Gooey stop requests are confirmed as
  cancelled after stopping. **0** waits for the active run to finish and exits.
  Ctrl+C requests an operator stop and exits.

Polling and heartbeats default to 30 seconds. Configure these with
`--poll-interval` and `--heartbeat-interval` (1–30 seconds for heartbeats).
Use one `--output-dir` per workstation and database branch. A process lock
prevents a second worker using that directory. The default is `.runs/service`.
Keep it separate from local JSON and demo directories.

The worker uses the version returned by the database reservation. It saves
`claim.json`, generated files, command logs and `result.json` under
`runs/<simulation-id>/<run-id>/<attempt>/`. It keeps local cancellations,
history and one outstanding report in `service-state.json`. Restart with the
same directory and enable polling to retry an unconfirmed report with its
original worker identity before taking new work. Never delete state to
resolve a connection error.

Database ownership loss stops execution without uploading results. The
worker also stops after prolonged heartbeat loss before 007's ten-minute
recovery threshold. A subsequent claim check runs server-side recovery.
One job may have several attempts following a crash.

## Run the GROMACS queue

From the activated Ubuntu environment run

```bash
python -m src.workflow --jobs simulations.json --output-dir .runs/worker
python -m src.workflow --resume --output-dir .runs/worker
```

Use one flat [simulation row](src/demo_exclusive/fixtures/lysozyme.json) or a
JSON array of rows. Explicit local submissions require `is_complete: true` and
either a public export without `status`, a `ready` API row, or a legacy export
with `status: "unknown"`. A public export contains no server run state. Each
local submission gets its own execution ID. The worker validates each row independently,
including MDP generation and enabled warning counts. Invalid rows appear in
`summary.json` with zero-based indices. A malformed JSON document fails as a whole.
The worker reads local files and uses outbound HTTPS to `files.rcsb.org`.
It runs independently of Neon and requires no database credentials.

The row supplies the protein ID, preparation settings, durations, active stages,
and verification choices. Each execution saves the original PDB and its SHA-256
hash. The worker accepts a single PDB model up to 16 MiB. Cleaning removes
crystal waters. Structures must be compatible with the selected built-in
force field and unattended topology preparation. See [MDP settings](docs/mdp-generation.md)
for supported combinations and defaults.

- The default limit is 5,000,000 total steps per submission. Use
  `--max-total-steps 5350000` to admit the bundled example at its full saved
  length of 10 ns production plus equilibration and minimization. The queue
  records the admission limit with the job.
- Normal-priority jobs run FIFO. Submitting a waiting ID replaces its settings
  in place. Submitting a running ID queues one follow-up. Later submissions
  replace that waiting follow-up. A finished or interrupted ID gets a fresh
  execution on explicit resubmission. `current_version` is metadata.
- Additional invocations with the same output directory can submit while a
  worker is running. They report `worker_active` and return after the queue
  update. The active worker supplies the executable paths and resource settings.
  Use the same OS and local filesystem for all invocations sharing a queue.
- `--resume` drains pending jobs and marks an abandoned running attempt
  interrupted. Use it after a crash to avoid explicitly resubmitting finished
  work. The workflow and mock demo have separate state formats and directories.
- `--threads` defaults to 2 per rank. `--timeout` defaults to 86,400 seconds
  per command. For `gmx_mpi`, configure `--gmx-mpi`, `--mpirun` and
  `--mpi-ranks` (default 2) for single-host MPI. GPU requests use GROMACS
  device selection for short-range nonbonded work. Unavailable MPI or GPU
  support falls back to CPU. Each result records the selection and reasons.

Inspect `state.json` for snapshots and `summary.json` for execution order,
errors, hardware use, and result links. Each `runs/<simulation-id>/<execution-id>/`
directory holds the row, input structure, MDP bundle and files, command and
stage logs, output artifacts, and terminal `result.json`. The `commands.json`
report includes trajectory checks and selected measurements. Temperature uses
NVT. Pressure, volume, and density use NPT. Omitted stages are marked skipped.

Exit codes are `0` for success, `1` for rejected rows or failed/interrupted
attempts encountered by this invocation, `2` for input file, configuration or
storage errors, and `130` for Ctrl+C. Individual simulation failures allow the
next job to run. Storage errors stop the worker.

## Run the demonstration

From the repository root:

```console
python -m src.demo_exclusive.main
```

The packaged [fixture](src/demo_exclusive/fixtures/demo.json) intentionally lists
one pair of jobs out of submission order. The resulting execution order is:

| Order | Name | Priority | Outcome |
| --- | --- | --- | --- |
| 1 | High first | 3 | complete |
| 2 | High second | 3 | complete |
| 3 | Normal first | 2 | complete |
| 4 | Normal deliberate failure | 2 | failed |
| 5 | Low priority | 1 | complete |

Every attempted job transitions from `queued` to `running` to `complete` or
`failed`. The failure is deliberate and the worker continues to the low-priority
job. The mock demo exits when the local queue drains.

The command logs JSON events to stderr and writes:

```text
.runs/demo/
  .worker.lock                 # persistent lock file; ownership is held by the OS
  state.json                   # local job snapshots, status history, and results
  summary.json                 # execution order, counts, and result paths
  runs/<simulation-uuid>/
    runner.log
    mock-output.json           # successful mock runs only; no physical measurements
    result.json                # identity, mode, timestamps, exit code, artifacts, error
```

Exit codes are `0` when all stored jobs succeeded, `1` if any stored job failed
or was interrupted, `2` for invalid input/configuration or a worker/state error,
and `130` for Ctrl+C. **The bundled demo returns 1 on purpose.** A repeated run
also returns 1 because the intentional failure remains in its saved history.

Running the same command again skips existing jobs. For a fresh demonstration,
choose a new output directory:

```console
python -m src.demo_exclusive.main --output-dir .runs/another-demo --mock-duration 0
python -m src.demo_exclusive.main --help
```

## Configuration and custom fixtures

| Command-line option | Environment variable | Default |
| --- | --- | --- |
| `--jobs` | `MD_QUEUEY_JOBS` | bundled `src/demo_exclusive/fixtures/demo.json` |
| `--output-dir` | `MD_QUEUEY_OUTPUT_DIR` | `.runs/demo`, relative to the current directory |
| `--mock-duration` | `MD_QUEUEY_MOCK_DURATION_SECONDS` | `0.05` seconds per job |
| `--log-level` | `MD_QUEUEY_LOG_LEVEL` | `INFO` |

Command-line options override environment variables. Durations must be finite
and nonnegative. The mock command does not load `.env` files or read Neon secrets.

Copy the fixture to change the demo inputs, then run:

```console
python -m src.demo_exclusive.main --jobs path/to/jobs.json --output-dir .runs/custom
```

Its envelope is **local fixture data**, not a database API payload:

```text
{
  "format": "md-queuey.mock-jobs.v1",
  "jobs": [
    {
      "simulation": <complete SimulationRecord from the frontend's mapping>,
      "submitted_at": <ISO 8601 timestamp with timezone>,
      "priority": 2,
      "mock_failure": false
    }
  ]
}
```

Use the included JSON for a complete, runnable example. `priority` defaults to
normal (2), and `mock_failure` defaults to false. The record uses UUID IDs,
`simName`, `created_at`, `updated_at`, `status`, `currentVersion`, `isComplete`,
and `simulation_params`, with optional `ownerUserId`. Mock fixtures accept the **mapped frontend shape**,
not flattened raw Data API rows. They reject unknown fields, invalid parameter
choices/types, incomplete configurations, nonfinite numbers, and ambiguous JSON
with repeated object keys. All records are validated before execution begins.

Mock submissions require `isComplete: true` and source `status: "unknown"`.
Loading a record explicitly in a fixture is the submission action; `unknown`
and `isComplete` alone never imply eligibility in the database worker.
The source record remains unchanged while local execution statuses evolve.

## Unpack simulations

[`src/unpacker/simulations.py`](src/unpacker/simulations.py) accepts both
migration 007 row formats and earlier exports.

| Source | Full columns | Metadata alongside the settings |
| --- | ---: | --- |
| `public.simulations` | 62 | `owner_user_id`, no stored status |
| `api.simulations` | 64 | Computed `status`, nullable `latest_run_id` and boolean `stop_requested`, no owner |
| Legacy public export | 63 | `owner_user_id` and the old stored `status` |

To read a JSON array of rows, use the following code.

```python
from pathlib import Path

from src.json_io import read_json
from src.unpacker import unpack_simulations

simulations = unpack_simulations(read_json(Path("public.simulations.loaded-rows.json")))
for simulation in simulations:
    print(simulation.id, simulation.owner_user_id, simulation.current_version, simulation.status)
```

The same helper accepts `client.list_simulations()`. For one row, including a
`client.get_simulation(id)` result, use `SimulationRow.from_dict(row)`. Each
immutable row preserves the source metadata. `simulation.parameters` maps all
55 settings columns to camelCase settings with nested `proteinMetadata` and
`verificationParams`. `simulation.to_dict()` returns snake_case columns with
canonical UUIDs, UTC timestamps and original owner text when available.
Omitted nullable settings become null. Returned arrays and dictionaries are
independent copies. Batch errors identify the zero-based row index.

The API reports `incomplete`, `ready`, `queued`, `running`, `finished` or
`failed`. A `ready` row can still identify a previous run. The frontend can
omit `stop_requested`, which stays absent on export and reads as `None`.

The earlier version-row API has been replaced. `simulation_id`, `version_number`,
`script_generator_version`, `change_summary`, and `changed_fields` belong to
`simulation_versions` and are rejected by this unpacker. Its `id` is already
the simulation ID. The CLI now uses `--simulation-row` instead of `--version-row`.

Mapped settings follow the inspected frontend normalization: metadata appears
when its entry ID is set, with null keywords mapped to `[]`. An untouched
verification step maps to `None`; once any flag is set, remaining null flags map
to `False`. This includes `verificationParams.density`. Raw nullable values
remain available through `to_dict()`. Older mapped three-flag records still load.

All nineteen saved MDP choices remain in `simulation.parameters` with the same
names and values. `generate_mdp(simulation.parameters)` uses non-null saved
choices; see the [column mappings](docs/mdp-generation.md#saved-neon-fields).
Null choices use recorded generator defaults, and false values remain intact.
The table switch does not change the generated MDP files or their metadata.
Energy and log output continue to share the saved energy interval.

Call `simulation.to_simulation_record()` to validate settings for the daemon.
The mapped record preserves `ownerUserId` or the API's `latestRunId` and
`stopRequested` when available. Conversion requires boolean completeness.
Reading a row never submits a job.

For a decoded `worker.daemon_claim_simulation` response, use `unpack_claim`.
An empty claim returns `None`. Each successful claim carries the requested
version's settings even if the current simulation was edited later.

```python
from src.mdp import generate_mdp
from src.unpacker import unpack_claim

claim = unpack_claim(response)
if claim is not None:
    bundle = generate_mdp(claim.parameters)
```

See [migration 007 data formats](docs/reference-data-flow.md#current-simulations-schema)
for the other offline worker and history decoders.

## Real GROMACS lysozyme demo

The [lysozyme-in-water demo](docs/gromacs-lysozyme-demo.md) follows the
[1AKI tutorial](http://www.mdtutorials.com/gmx/lysozyme/index.html) with an
OPLS-AA/SPC/E adaptation supported by the existing unpacker and MDP generator.
The current upstream tutorial uses external CHARMM36/TIP3P; the guide documents
that difference. A packaged 63-column `simulations` row supplies the settings.

From the repository root in Ubuntu run

```bash
python -m src.demo_exclusive.gromacs_lysozyme_demo fetch
python -m src.demo_exclusive.gromacs_lysozyme_demo run
```

Fetch downloads and verifies the public 1AKI structure once. Runs then work
offline, using a fresh output directory. The default `smoke` profile runs 2 ps
each of NVT, NPT, and production MD, with frames/energy/logs every 1 ps. The
`--profile saved` option honors the saved row (bundled values: 100 ps NVT,
500 ps NPT, 10 ns production). A custom `--simulation-row` can supply supported
1AKI settings. The long saved run is available but has not been executed here.

The demo cleans crystal waters, prepares topology, solvent and neutralizing
ions, minimizes, equilibrates, runs production, extracts selected temperature,
pressure, volume and density data, centers the trajectory, and calculates
backbone RMSD. Source rows, generated MDPs and their provenance, command logs,
trajectories, and measurements are saved with `demo-result.json`. It uses the
shared bounded subprocess executor and stops on missing output, failed stages,
or incomplete/nonfinite measurements. Verification extraction does not imply
that a short run has equilibrated.

The verified short run completed all 25 commands on GROMACS 2025.3 with two CPU
threads. See the [guide](docs/gromacs-lysozyme-demo.md) for Ubuntu commands,
resource limits, artifacts, and the exact tutorial adaptations. The mock
scheduler remains unchanged; this demo does not read or update live Neon jobs.

## Generate MDP files

The [MDP generator](docs/mdp-generation.md) turns the unpacker's saved settings
into parameter files for proteins in water:

```python
from src.mdp import generate_mdp

bundle = generate_mdp(simulation.parameters)
print(bundle.files["md.mdp"])
```

For a single exported simulation row, unpack and generate directly:

```console
python -m src.mdp --simulation-row tests/fixtures/simulation_mdp.json --output-dir .runs/mdp-from-simulation
```

Explicit local MDP overrides remain available and take precedence over saved
choices; `option_sources` records where each effective value came from. The
saved energy interval controls both energy and log output unless a separate
local log interval is explicitly supplied. Density remains a verification flag.

`ions.mdp`, `minim.mdp`, and `md.mdp` are always generated; NVT/NPT files follow
the selected equilibration path. The generator controls initial velocities,
continuation, restraints, and force-field-specific settings. It supports built-in
AMBER, OPLS-AA, and CHARMM27; GROMOS awaits a separate review.

Older records receive versioned provisional defaults, recorded in every file.
Typed options cover all basic and advanced settings in the proposal. Daemon-owned
limits cap total requested steps at five million and save frequency at once per
picosecond. The CLI writes only MDP files to a new directory and prints JSON
metadata; it generates no commands and runs no simulations. The guide documents
the frontend command fixes needed before integrating these files.

## Mock demo scheduling and recovery

- A `heapq` orders immutable snapshots by descending priority, ascending explicit
  submission timestamp, and insertion sequence when timestamps tie. The fixture's
  submission time is separate from configuration creation time. All timestamps
  are normalized to UTC. The database queue breaks ties by run ID.
- IDs are canonical UUID strings. Queue membership is queryable by ID; the
  queue's seen-ID set retains popped IDs to suppress accidental re-enqueueing.
  The store also rejects a changed configuration/priority under an existing ID.
  Dynamic reprioritization and execution retries are deferred.
- Only the scheduler changes status. It persists `running` before calling the
  runner, writes the result before marking the job terminal, and runs jobs
  synchronously. A runner exception fails that job and permits the next job.
  State/result persistence errors stop processing so unresolved outcomes are
  not silently reported as complete.
- State snapshots use a temporary file, flush/fsync, and atomic replacement.
  This supports the tested process-interruption recovery; it is not a guarantee
  against filesystem damage or every power-loss scenario.
- An exclusive Linux `flock` covers the entire output directory's run.
  A process exit releases ownership, so the `.worker.lock` file does not need
  deletion. Use a local disk. Two workers using **different output directories**
  have separate demo state and can execute the same fixtures; this mechanism
  provides no cross-workstation claim.
- On restart, queued jobs resume; complete/failed/interrupted jobs are skipped.
  A previously running job becomes `interrupted`, even if some output files
  exist. Review its artifacts before any deliberate rerun. There is no automatic
  retry, checkpoint resume, or claim of exactly-once execution after a crash.
- Ctrl+C preserves partial artifacts and marks the active job interrupted when
  possible. If interruption occurs between writes, restart recovery handles the
  persisted running state. Corrupt state, missing state with existing run
  artifacts, or a working-directory collision causes an error rather than
  overwriting evidence. Restore saved state or use a new directory for an
  explicitly fresh mock experiment.

Neon determines run state and queue order for the database worker.

## Project layout and responsibilities

The repository and Python project share one root:

```text
md-queuey/
  src/
  tests/
  docs/
  pyproject.toml
  .env.example
  .gitignore
  README.md
  .runs/            Local state and artifacts, ignored by Git
```

The source is grouped by responsibility:

```text
src/
  workflow.py       Local JSON submission and GROMACS queue entry point
  service/          Operator console, approval checks, PostgreSQL and reporting
  unpacker/         Simulation JSON parsing, field validation, record snapshots
  scheduler/        Job types, priority queue, lifecycle, storage interface
  runner/           Runner interface, GROMACS processes, result artifacts
  mdp/              Pure parameter generation, profiles, validation, and CLI
  demo_exclusive/   Demo CLI/configuration, mocks, storage, GROMACS recipes
    fixtures/       Mock submissions and a raw lysozyme simulation row
  __init__.py       Package metadata and version
  __main__.py       Entry point for python -m src
  json_io.py        Shared strict JSON reads and atomic writes
  logging_utils.py  Shared structured logging
```

`unpacker` accepts mapped frontend records and raw `simulations` rows.
`src.workflow` turns explicitly submitted rows into local `SubmittedJob` snapshots.
`src.scheduler.models.SimulationJob` holds a simulation record, submission time,
and priority. `src.demo_exclusive.models.MockSimulationJob` adds fixture-only
failure controls, and `MockJobState` handles the local demo's serialization.
The scheduler accepts the `JobStore` interface from `src/scheduler/state_store.py`;
`src/scheduler/local_store.py` supplies the workflow queue and
`src/demo_exclusive/state_store.py` supplies the mock store.
The four reusable subpackages do not import `demo_exclusive`.

`src/runner/simulation_runner.py` defines `SimulationRunner` and `RunResult`.
The mock implementation lives in `src/demo_exclusive/mock_runner.py`.
`src/runner/results_processor.py` handles working directories and validated
per-job results; demo summaries live in `src/demo_exclusive/summary.py`.
`src/runner/gromacs.py` owns process execution and cleanup. The lysozyme
workflow and report wiring live in `src/demo_exclusive/gromacs_lysozyme_demo.py`.

| File | Responsibility |
| --- | --- |
| `src/__main__.py`, `src/demo_exclusive/main.py` | Database console and separate mock demo entry points |
| `src/demo_exclusive/config.py` | Paths, duration, and logging configuration |
| `src/unpacker/models.py`, `src/unpacker/validation.py` | Frontend record conversion, settings validation, shared field validators |
| `src/unpacker/simulations.py` | Raw simulation-row validation, owner/status metadata, nested settings mapping |
| `src/unpacker/worker.py`, `src/unpacker/runs.py` | Pinned claims, worker responses, run and result rows |
| `src/scheduler/models.py`, `src/scheduler/state_store.py` | Immutable jobs, priorities, status transitions, storage interface |
| `src/scheduler/queue_manager.py` | Priority/FIFO selection, ID membership, duplicate suppression |
| `src/scheduler/scheduler.py` | One-worker execution and status transitions |
| `src/runner/simulation_runner.py` | Runner protocol and structured execution results |
| `src/runner/gromacs.py` | Bounded subprocess execution, logs, timeout and interruption cleanup |
| `src/runner/gromacs_runner.py`, `src/runner/pipeline.py`, `src/runner/structures.py` | Hardware selection, GROMACS stages, verification, and RCSB retrieval |
| `src/runner/results_processor.py` | Working directories and result/artifact validation |
| `src/demo_exclusive/mock_runner.py`, `src/demo_exclusive/models.py` | Synthetic execution, fixture controls, mock-state serialization |
| `src/demo_exclusive/state_store.py`, `src/demo_exclusive/summary.py` | Local JSON persistence, process lock, recovery, demo summary |
| `src/json_io.py`, `src/logging_utils.py` | Atomic JSON files and structured logs |
| `src/service/`, `.env.example` | Console, configuration, access lists, database calls, execution and recovery |
| `src/demo_exclusive/fixtures/demo.json` | Five example submissions, including deliberate failure |
| `src/demo_exclusive/gromacs_lysozyme_demo.py`, `src/demo_exclusive/lysozyme_inputs.py`, `src/demo_exclusive/fixtures/lysozyme.json` | Lysozyme workflow, pinned input download, saved settings, and analysis |
| `src/mdp/`, `examples/mdp/`, `docs/mdp-generation.md` | Protein-in-water parameter generator, examples, and integration contract |
| `tests/` | Queue, validation, runner, persistence, recovery, lock, and CLI tests |
| `docs/reference-data-flow.md` | Source inspection, authentication findings, integration gaps |
| `docs/live-demo.md` | Live demonstration, setup and recovery checks |
| `docs/gromacs-lysozyme-demo.md` | Verified lysozyme run, WSL commands, input contract, outputs, and tutorial adaptations |

## Packaging and validation

[`pyproject.toml`](pyproject.toml) declares version `0.1.0`, Python `>=3.10`,
psycopg 3 for database access and the setuptools build backend. Package
discovery includes `src` and its subpackages. The wheel explicitly bundles
the mock JSON fixture and lysozyme simulation-row fixture under
`src.demo_exclusive`. Lysozyme MDP files are generated at runtime.

The offline tests and mock demo run from source without psycopg. To install the `md-queuey` console
command with a Python environment that includes pip, run from the repository root:

```console
python -m pip install .
md-queuey --help
```

The old nested project directory has been removed. Use the root `pyproject.toml`
and root commands above. Python imports use `src` in place of the earlier
`md_queuey` package; the distribution name, environment-variable names, and
saved JSON format identifiers retain their `md-queuey` / `MD_QUEUEY` names.
Existing `.runs/` results were moved to the root and their saved job state
remains compatible. `.runs/`, build output, and Python caches are ignored by Git.

Run all tests from the repository root:

```console
python -m unittest discover -s tests -v
```

Run the opt-in queue and service tests in Ubuntu with RCSB access and GROMACS.
These two checks use local or simulated database state.

```bash
MD_QUEUEY_TEST_WORKFLOW=1 python -m unittest tests.test_workflow.WorkflowTests.test_real_short_run tests.test_service.ServiceTests.test_real_runner_with_simulated_database -v
```

Default tests use temporary directories, zero-duration mocks, and no network. They
exercise an actual abrupt child-process exit and competing process lock, as
well as malformed input, state write failures, output preservation, legal status
transitions, and repeated CLI runs. Subprocess tests cover command failures,
timeouts, interruption handling, and output validation without needing GROMACS.
The lysozyme smoke run completed all 25 real GROMACS commands;
NVT, NPT, and production each reached 2 ps with three frames. The MDP
compatibility matrix also passed all 81 preprocessing calls using 1AKI across
AMBER, CHARMM27, and OPLS-AA. Shared executor regression tests are retained
independently of the retired demo recipes. The default
service tests use simulated database responses, including cancellation,
lost ownership, replay after restart and authorization changes. See the
[live demonstration](docs/live-demo.md) for the opt-in development checks.
