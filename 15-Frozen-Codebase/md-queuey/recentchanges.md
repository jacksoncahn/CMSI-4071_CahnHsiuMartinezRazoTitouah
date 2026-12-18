# Changes completed in most recent commit

Recorded on 2026-12-06. This log covers the simulation-version unpacker,
protein-ligand tutorial demo, and daemon-side MDP generator completed during
this conversation, including work committed before the generator was added.

The entries below preserve earlier milestones. The 2026-12-07 correction at
the end replaces the version-row input with the `simulations` table and records
the current APIs and verification results.

The latest entry replaces the two GROMACS demos with a lysozyme workflow while
retaining the mock scheduler. Earlier demo paths and commands below are historical.

## Simulation-version unpacker

- Added `src/unpacker/versions.py` (subsequently replaced by
  [simulations.py](src/unpacker/simulations.py)) with immutable
  `SimulationVersionRecord` snapshots and `unpack_simulation_versions()`.
  Exported the new APIs through [src/unpacker/__init__.py](src/unpacker/__init__.py).
- Implemented the supplied 44-column `simulation_versions` structure, using the
  schema screenshot and JSON export as reference data. Preserved version ID,
  parent simulation ID, version number, creation time, generator version,
  change summary, changed fields, and nullable completeness.
- Required the five non-null columns; restored omitted nullable columns as null.
  Added validation for column types, UUIDs, positive version numbers, finite
  numbers, timezone-aware timestamps, and unknown fields. Batch errors identify
  their row index; input order and multiple versions are retained.
- Mapped flat database columns to camelCase settings, nested protein metadata,
  and verification flags. Matched `md-gooey`'s `dev` branch `rowToSettings`
  behavior at commit `d9dc9d66f748ae148c513e24c20d47f39a63c652`: metadata requires
  an entry ID; null keywords map to an empty array; completely unset verification
  maps to `None`; remaining null flags become false once a verification flag is set.
- Preserved original database nulls and values in `to_dict()`, independently of
  frontend normalization. Returned settings and arrays are independent copies.
- Added explicit conversion to `SimulationRecord`, requiring parent timestamps
  and source status from the caller. History loading does not select a current
  version or submit jobs; drafts remain unschedulable.
- Updated [src/unpacker/validation.py](src/unpacker/validation.py) to accept
  PostgreSQL timestamp exports on Python 3.10, including shortened UTC offsets
  and variable microsecond precision, with UTC normalization. Updated the
  unpacker model documentation.
- Added [tests/test_unpacker.py](tests/test_unpacker.py), representative synthetic
  version fixtures (subsequently migrated to
  [simulation fixtures](tests/fixtures/simulations.json)), and model tests.
  Updated README, [reference data-flow notes](docs/reference-data-flow.md), and
  [Neon integration notes](docs/neon-auth.md) to distinguish saved versions from
  execution submissions and worker claims.

Verification: checked all 76 supplied rows across 24 simulations, including raw
round trips and conversion with explicit parent context. Compared Python mapping
against the actual frontend TypeScript mapping for all 76 rows and 162 additional
nullable metadata/verification combinations. The project suite passed 136 tests
at this milestone. No frontend or live database changes were made.

## Protein-ligand tutorial demo

- Added `src/demo_exclusive/gromacs_complex_demo.py` (retired; see the lysozyme replacement below),
  implementing the 3HTB T4 lysozyme/JZ4 protein-ligand tutorial as a standalone
  Linux/WSL recipe using the existing bounded GROMACS subprocess executor.
- Added `src/demo_exclusive/complex_inputs.py` (retired; see the lysozyme replacement below) for a separate
  fetch operation, pinned source URLs and SHA-256 hashes, bounded downloads,
  checked archive extraction, and input-manifest reporting. Every run verifies
  both downloaded inputs and extracted force-field files before execution.
- Used the tutorial author's published JZ4 converter reference output with
  matching CHARMM36 February 2026/CGenFF 4.6 parameters. Documented the difference
  from the current tutorial's CGenFF 5.0 workflow. The fixed example needs no
  CGenFF account or local converter installation.
- Added five packaged [MDP templates](src/demo_exclusive/fixtures/gromacs-complex/)
  and updated [pyproject.toml](pyproject.toml) to include them in the wheel.
- Implemented protein preparation with explicit NH3+/COO- terminal checks,
  ligand assembly with preserved atom order and coordinate frame, topology
  inclusion, and restraints for the ligand's ten heavy atoms.
- Added dodecahedral box construction, solvation, neutralization, energy
  minimization, restrained NVT/NPT, unrestrained production MD, and checkpoint
  handoff. Added convergence, constraint, trajectory, output, and measurement
  checks; failures and interruptions preserve logs and partial artifacts.
- Added default `smoke` and optional `tutorial` profiles. Smoke runs 2 ps each
  of NVT, NPT, and production; tutorial uses 100 ps NVT, 100 ps NPT, and 10 ns
  production. Runs use fresh directories, CPU/thread-MPI execution, bounded
  thread counts and command timeouts, and explicit seeds.
- Added energy extraction, centered/fitted trajectories, a visualization
  structure, ligand heavy-atom RMSD, and the JZ4-Gln102 contact distance.
- Extended analysis to the ordered Gln102 OE1-JZ4 OAB-JZ4 H12 angle and a
  separate CPU rerun for short-range protein-ligand Coulomb and Lennard-Jones
  energies. Generated `ie.mdp` from production settings with energy groups.
- Added frame-alignment validation and report statistics: mean, population
  standard deviation, final value, and the fraction of sampled frames meeting
  the 0.35 nm/30 degree contact criteria. Documented that interaction energies
  are not binding free energies and deviations are not uncertainty estimates.
- Added `tests/test_complex_demo.py` (retired; see the lysozyme replacement below), a detailed
  `docs/gromacs-complex-demo.md` (retired; see the lysozyme replacement below), and README/water-demo guide
  links and capability updates.

Verification: the final smoke run completed all 28 commands with GROMACS 2025.3
and two CPU threads in approximately 66 seconds of command time. It contained
2,614 protein atoms, 22 ligand atoms, 10,288 waters, and six chloride ions.
Minimization converged in 157 steps; each dynamics stage produced 21 frames
through 2 ps, and interaction analysis covered every production frame.
Results remain in `.runs/gromacs-complex-check-3/`. The full 10 ns profile was
not executed. These short-run results demonstrate the pipeline, not equilibration
or binding stability.

At this milestone, all 149 project tests passed on Windows and the 13 demo tests
passed in WSL. The built wheel included the five templates and the demo CLI was
checked outside the source package directory.

## Daemon-side MDP generator

Implemented the agreed generator-only milestone from the supplied next-steps
document. Its scope is MDP files, with no frontend code, Bash generation, command
manifest, queue execution, or database migration. GROMOS remains a later milestone.

- Added the [src/mdp/](src/mdp/) package: public exports, typed options and
  daemon limits, versioned force-field profiles, a pure generator, and a CLI.
- Exposed `generate_mdp(settings, mdp_options=None, *, limits=...)`, returning
  an immutable `MdpBundle`. It accepts existing unpacked camelCase settings
  and separate MDP overrides, preserving the existing 44-column database contract.
- Required explicit force-field, water-model, and equilibration selections.
  Applied and recorded defaults for omitted MDP choices in older settings;
  rejected explicit null options, unsupported choices, unknown fields, raw MDP
  text, and arbitrary directives.
- Added all listed basic and advanced options: temperature, pressure, stage
  lengths, output intervals, timestep, constraints, minimizer/tolerance/step
  limit, thermostat/barostat and coupling times, compressibility, protein
  restraints, cutoff, and CHARMM27 switching distance.
- Centralized provisional defaults under `protein-water-poc-v1`: 300 K, 1 bar,
  100 ps NVT/NPT, 1 ns production, 10 ps output intervals, 2 fs timestep,
  hydrogen-bond constraints, steepest descent with a 1,000 force threshold and
  50,000-step maximum, V-rescale at 0.1 ps, C-rescale at 2 ps, compressibility
  4.5e-5 bar inverse, and restrained equilibration. Generator version is `1.0.0`.
- Added built-in AMBER, OPLS-AA, and CHARMM27 profiles and water-model
  compatibility checks against GROMACS 2025.3 definitions. Normalized frontend
  `TIPS3P` spelling; rejected vacuum, coordinate-template water names, external
  force fields, and GROMOS. Kept CHARMM27 separate from the CHARMM36 ligand demo.
- Added conjugate-gradient minimization with flexible-water inputs and rejected
  OPLS-AA/TIP5P-Ew for that minimizer because its topology lacks flexible support.
  Added cutoff-override and Parrinello-Rahman startup warnings.
- Generated `ions.mdp`, `minim.mdp`, and `md.mdp` plus only the selected NVT/NPT
  files. Derived initial velocities and continuation from all four equilibration
  paths. The first dynamics stage generates velocities with seed 1729; later
  stages continue. NVT disables pressure coupling; NPT/production enable it.
- Fixed temperature groups to `Protein non-Protein`, periodic boundaries to
  `xyz`, and dynamics constraints to LINCS. Applied `POSRES` only to selected,
  restrained equilibration stages and center-of-mass reference scaling for NPT.
- Used cutoff electrostatics for zero-step ion-placement preprocessing, avoiding
  the PME net-charge warning before neutralization. Minimization and dynamics
  retain profile-based PME. Ion-placement input is not intended for `mdrun`.
- Added exact decimal duration/interval conversion, fractional-step rejection,
  timestep/constraint limits, finite positive numeric validation, and oversized
  integer rejection. Output intervals cannot exceed active stage lengths.
- Enforced daemon-owned defaults of five million total minimization/dynamics
  steps and a minimum 1 ps dynamics trajectory, energy, and log interval.
  Saved settings and CLI arguments cannot override those policies.
- Embedded resolved settings, defaulted fields, profile versions, limits,
  requested steps, and warnings in each MDP file. Rendering is deterministic,
  uses LF newlines, and includes no timestamps or workstation paths.
- Added `python -m src.mdp` with settings/options JSON input, exclusive output
  directory creation, JSON reporting, and cleanup of newly created files on
  write failure or interruption. Generation requires no GROMACS, network,
  database, or additional Python dependencies.
- Added [example JSON inputs](examples/mdp/), the
  [MDP generation guide](docs/mdp-generation.md), and README usage, package-layout,
  capability, and verification updates.
- Added [generator tests](tests/test_mdp.py), [CLI tests](tests/test_mdp_cli.py),
  and [opt-in GROMACS preprocessing tests](tests/test_mdp_gromacs.py).

Verification:

| Check | Result |
| --- | --- |
| Final Windows project suite | 168 passed; one opt-in GROMACS test skipped by default |
| Generator/CLI tests in WSL | 19 passed |
| Separate GROMACS 2025.3 check | 79 commands succeeded, including 66 `grompp` calls across AMBER, CHARMM27, and OPLS-AA |
| Stage coverage | All four equilibration paths, plus alternate minimization/coupling/constraint options |
| Package check | All five generator modules matched source in the wheel; extracted-package CLI generated all five MDP files |
| Whitespace check | `git diff --check` passed |

The preprocessing checks never invoked `mdrun`. Their artifacts are in
`.runs/mdp-preprocessing-20261206T210003661670Z/`; final package-check artifacts
are in `.runs/mdp-package-final/`. Downloaded inputs, execution output, and build
artifacts under `.runs/` remain ignored by Git.

## Deferred work and integration requirements

- Review provisional scientific defaults, limits, and force-field profiles with
  Dr. Alavi. Preprocessing success does not establish physical validity.
- Plan GROMOS separately, including modern cutoff compatibility and dedicated
  scientific validation before enabling it.
- Define and approve database migration 006 and persistence of MDP settings.
  No live Neon reads/writes, schema changes, or worker-claim integration were
  performed for these additions.
- Connect the existing frontend to the generator later. Its commands still need
  checkpoint selection matching the chosen stages, restraint references,
  stage-specific verification, and fail-fast execution. The MDP generator alone
  does not fix the frontend's nonexistent minimization-checkpoint references.
- Implement job-driven GROMACS execution, submission/claim semantics, and remote
  result reporting in later milestones. Existing standalone demos and mock
  queue behavior remain separate.

## Quick commands

```console
python -m src.mdp --settings examples/mdp/settings.json --output-dir .runs/mdp-defaults
python -m src.mdp --settings examples/mdp/settings.json --mdp-options examples/mdp/options.json --output-dir .runs/mdp-overrides
python -m unittest discover -s tests -v
```

For the standalone tutorial demo, from the repository root in WSL with its
reference inputs already fetched:

```bash
python3 -m src.demo_exclusive.gromacs_complex_demo run --gmx /usr/local/gromacs/bin/gmx
```

## Subsequent changes: expanded Neon schema (2026-12-06)

The supplied schema now contains 64 columns: the previous 44 plus nineteen
saved MDP settings and `verification_density`. This update consumes that
contract and supersedes the earlier persistence/migration deferral above.
No database migration or live Neon operation was performed by this update.

- Added [src/unpacker/mdp_fields.py](src/unpacker/mdp_fields.py) as the shared
  mapping of SQL columns, nullable types, camelCase settings, and MDP option
  names. Supported every new field: temperature, pressure, NVT/NPT/production
  lengths, frame interval, timestep, bond constraints, minimization algorithm,
  force tolerance and step limit, thermostat and coupling time, barostat and
  coupling time, compressibility, protein restraints, energy interval, cutoff,
  and the separate density verification flag.
- Extended `SimulationVersionRecord` to read and export all 64 columns. Older
  44-column rows remain readable; their new columns become null. Raw values,
  including false, zero, null, and original coupling-name spellings, remain
  intact instead of being replaced during unpacking.
- Extended mapped `SimulationRecord` validation to accept optional nullable
  saved MDP choices. Added `verificationParams.density`; old three-flag mapped
  records still load. If all four raw verification flags are null, the mapped
  value remains `None`; otherwise, unset flags normalize to false.
- Made `generate_mdp(version.parameters)` consume saved non-null settings
  directly. Translated names such as `nvtLengthPs`, `productionLengthNs`,
  `bondConstraints`, `minimizationForceTolerance`, and `compressibility` to the
  existing generator option names. Lowercase saved thermostat/barostat names
  normalize for generation while raw records preserve their spelling.
- Defined precedence as explicit local overrides, then non-null saved choices,
  then versioned defaults. Applied semantic validation after merging so saved
  settings and overrides are checked together. Invalid effective values still
  fail validation; saved choices cannot bypass daemon resource limits.
- As requested, used the effective `energy_interval_ps`/`energyIntervalPs` value
  for both energy and log frequency. An explicit local `logIntervalPs` can still
  choose a different log interval. Density remains a verification selection
  and is not emitted as an MDP directive or executed as an analysis command.
- Added `option_sources` to bundle/report metadata and embedded MDP comments
  to identify saved settings, explicit overrides, and defaults. Advanced the
  generator version to `1.1.0`; numerical default profiles remain unchanged.
- Added CLI `--version-row` for one raw saved-version JSON object, mutually
  exclusive with `--settings`. Arrays are rejected rather than selecting a
  version implicitly. The CLI uses saved settings without requiring a separate
  options file and retains the existing optional override mechanism.
- Added a synthetic 64-column fixture (subsequently migrated to the
  [63-column simulation fixture](tests/fixtures/simulation_mdp.json))
  and [saved-settings generation tests](tests/test_saved_mdp.py). Expanded
  unpacker, mapped-model, CLI, legacy-compatibility, and GROMACS preprocessing
  tests. Updated the example settings JSON to demonstrate persisted fields.
- Updated README, the [MDP guide](docs/mdp-generation.md#saved-neon-fields), and
  [data-flow notes](docs/reference-data-flow.md#expanded-saved-mdp-schema) with
  column mappings, null behavior, precedence, density, the shared energy/log
  interval, and the new CLI input. Preserved the existing user-edited changelog
  heading and earlier milestone history.

Verification:

| Check | Result |
| --- | --- |
| Windows project suite | 181 passed; one opt-in test skipped by default |
| WSL unpacker/model/MDP/CLI tests | 63 passed |
| Expanded GROMACS 2025.3 preprocessing | 94 commands passed, including 81 `grompp` calls; saved settings compiled for all three supported force-field families |
| Wheel | Ten MDP/unpacker modules matched source; extracted-package CLI consumed the 64-column fixture and generated its non-default values |

Preprocessing artifacts are in `.runs/mdp-preprocessing-20261207T065636928547Z/`;
package and generated-file checks are in `.runs/mdp-schema-package-check/`.
No dynamics were started. Frontend changes, verification execution, GROMOS
support, job submission/claim integration, and live database operations remain
outside this change.

## Subsequent correction: simulations table (2026-12-07)

The user identified `simulations` as the source table. Its 63-column schema
shares all MDP settings with `simulation_versions`; the differences concern
simulation identity and metadata.

- Replaced the raw version unpacker with
  [src/unpacker/simulations.py](src/unpacker/simulations.py), exporting
  `SimulationRow` and `unpack_simulations`. These read single simulation rows,
  exported arrays, and the API client's existing simulation read results.
- Added required `owner_user_id` (text), `status` (text), `current_version`
  (positive integer), and `updated_at` (timezone-aware timestamp). Preserved
  owner text verbatim and normalized both timestamps to UTC. The row's `id`
  is used directly as the simulation ID.
- Removed version-only `simulation_id`, `version_number`,
  `script_generator_version`, `change_summary`, and `changed_fields` from the
  accepted raw-row contract. Supplying them now produces a validation error.
  Seven required fields must be present; omitted nullable settings remain null
  rather than receiving SQL insert defaults.
- Made `to_simulation_record()` use the row's own identity, owner, status,
  current version, and timestamps without caller-supplied parent context.
  Mapped records retain ownership as `ownerUserId`; this field remains optional
  for previously saved mapped fixtures/state. Raw status remains text, with
  supported execution statuses checked during mapped-record conversion.
- Replaced CLI `--version-row` with `--simulation-row`. Renamed and migrated
  the synthetic fixtures, updated unpacker/model/CLI/generation tests, and
  updated README, MDP, Neon, and data-flow documentation. The existing
  `list_versions` history transport operation remains separate from unpacking.
- Preserved all shared MDP mappings, defaults, overrides, density selection,
  and the shared energy/log interval. Generator version remains `1.1.0`:
  a before/after comparison confirmed identical contents for all five MDP files
  and identical bundle metadata. Added regression coverage proving simulation
  metadata and mapped-record conversion do not alter generation.

Verification:

| Check | Result |
| --- | --- |
| Windows project suite | 184 passed; one opt-in test skipped |
| WSL targeted suite | 66 passed, plus the enabled GROMACS integration test |
| GROMACS 2025.3 preprocessing | All 94 commands passed, including 81 `grompp` calls across AMBER, CHARMM27, and OPLS-AA |
| MDP comparison | All five files and bundle metadata unchanged from the pre-switch baseline |
| Wheel | Ten MDP/unpacker modules matched source; obsolete versions module absent; extracted-package CLI generated the same five files |

Artifacts: `.runs/mdp-preprocessing-20261207T083327241262Z/`,
`.runs/simulations-schema-baseline/`, and `.runs/simulations-package-check/`.
These checks performed preprocessing only; no dynamics or live database
operations were started.

Generate from the current synthetic simulation row:

```console
python -m src.mdp --simulation-row tests/fixtures/simulation_mdp.json --output-dir .runs/mdp-from-simulation
```

## Lysozyme tutorial replacement (2026-12-07)

The user requested the lysozyme-in-water tutorial because it matches the
unpacked simulation data more closely, and explicitly chose to keep the mock
scheduler while replacing the water-box and protein–ligand demos.

- Removed both old GROMACS demo modules, the complex-input downloader, their
  eight static MDP/topology files, obsolete guides, and recipe-specific tests.
  Kept the mock CLI, mock fixtures, scheduler, shared GROMACS executor, and
  archived `.runs/` outputs. Moved five shared process-execution tests into
  [tests/test_gromacs.py](tests/test_gromacs.py).
- Completed the requested follow-up cleanup: removed the empty former
  water/complex fixture directories and confirmed there are no active imports,
  commands, package entries, or guide references to the retired workflows.
  Lysozyme is now the sole GROMACS demo workflow; the mock scheduler remains.
- Added [gromacs_lysozyme_demo.py](src/demo_exclusive/gromacs_lysozyme_demo.py)
  and [lysozyme_inputs.py](src/demo_exclusive/lysozyme_inputs.py). Fetch downloads
  the public RCSB 1AKI structure with a size limit and pinned SHA-256; runs verify
  that input and operate offline. Existing destinations are never overwritten.
- Added a packaged [63-column simulations row](src/demo_exclusive/fixtures/lysozyme.json).
  The demo uses `SimulationRow`, mapped-record validation, and `generate_mdp`;
  all MDP files are generated from settings instead of bundled templates.
- Implemented crystal-water cleaning, topology generation, a solvated cubic
  box, neutralizing ions, energy minimization, selected NVT/NPT equilibration,
  production dynamics, and trajectory completeness checks. Preparation uses
  the row's supported force-field, water, box, ion, and salt settings.
- Carried checkpoints only between dynamics stages and supplied reference
  coordinates only for restrained equilibration. Added CPU/thread-MPI and
  GROMACS 2025.3 checks, bounded command runtimes, fail-fast behavior, and
  preservation of failed/interrupted run artifacts. Unsupported execution
  settings fail before output creation; warning overrides are not enabled.
- Added selected NVT temperature and NPT pressure/volume/density extraction,
  minimization potential energy, centered production trajectory, and backbone
  RMSD against production-start and pre-minimization references. Omitted-stage
  verification is recorded as skipped; extracted measurements are not treated
  as scientific convergence criteria.
- Added the default smoke profile (2 ps per selected dynamics stage, output
  every 1 ps) and saved profile (bundled row: 100 ps NVT, 500 ps NPT, 10 ns MD).
  Smoke overrides are recorded in generator metadata without changing the
  saved row. A fixed demo-only 5,350,000-step limit accommodates the longer
  profile; daemon defaults and numerical generation profiles are unchanged.
- Inspected the live tutorial: it now uses external CHARMM36 February 2026 with
  TIP3P. Documented this demo as an OPLS-AA/SPC/E adaptation using existing
  supported profiles, including the differences in nonbonded settings,
  thermostat groups, velocity seed, and common output intervals.
- Added [lysozyme regression tests](tests/test_lysozyme_demo.py), updated the
  opt-in preprocessing matrix to use the pinned 1AKI input, and updated package
  data, README, the MDP guide, and the new
  [lysozyme guide](docs/gromacs-lysozyme-demo.md). The wheel includes the mock
  and lysozyme JSON fixtures and excludes the retired demos and templates.

Verification:

| Check | Result |
| --- | --- |
| Real GROMACS 2025.3 smoke run | All 25 commands completed on two CPU threads; NVT, NPT, and MD each reached 2 ps with three trajectory frames |
| Analysis | Potential, selected temperature/pressure/volume/density, centered trajectory, and both backbone RMSD series produced |
| Windows project suite | 174 passed; one opt-in test skipped (175 discovered) |
| WSL targeted checks | 17 demo/executor tests passed plus the enabled preprocessing integration test |
| Updated 1AKI preprocessing matrix | 94 commands passed, including 81 `grompp` calls across AMBER, CHARMM27, and OPLS-AA |
| Wheel | Retired code/assets absent; both fixtures match source; mock and lysozyme help commands and packaged-row MDP generation work outside the source tree |

The real run is saved in `.runs/gromacs-lysozyme-check/`. Package checks are in
`.runs/lysozyme-package-check/`. The 10 ns saved profile was generated and
validated but not executed. No live Neon operations were performed.

Run another short demo from WSL using the downloaded input:

```bash
python3 -m src.demo_exclusive.gromacs_lysozyme_demo run --gmx /usr/local/gromacs/bin/gmx
```

## Migration 007 unpacker update (2026-12-16)

- Compared the local read-only MD-Gooey and API-Database-Test mappings with
  migrations 006 and 007. All 55 settings columns and mapped names agree.
- Updated [simulation rows](src/unpacker/simulations.py) and
  [mapped records](src/unpacker/models.py) for the 62-column public table
  and 64-column API view. Public rows retain their owner and omit status.
  API rows retain computed status, latest run ID and the stop flag when present.
  The frontend can omit the flag. The unpacker distinguishes absence from
  false and continues to read older exports and persisted local jobs.
- Added [worker response decoders](src/unpacker/worker.py) for pending runs,
  nullable claims, status updates, result receipts and stale-run recovery.
  Claims validate the 38 required settings in the pinned version before
  normalization. They preserve run and simulation IDs independently.
- Added [run and result row decoders](src/unpacker/runs.py) for lifecycle
  timestamps, attempts, optional worker details, metrics, summaries and logs.
- Updated explicit local submissions to accept complete public exports,
  ready API rows and legacy unknown-status exports. Local jobs receive fresh
  execution IDs. The local queue rejects server-side queued or running rows
  and nested claims. Public exports contain no server run state.
- Updated the README, reference data flow, MDP and Neon guides. The generator
  and service layer are unchanged. No live database operations were performed.

### Verification

- [Migration regression tests](tests/test_migration_007.py) cover row
  round trips, malformed data, version pinning, worker responses and history.
  A claim and a flat row with the same settings generated identical MDP files.
- Checked the SQL view columns, both TypeScript mappings, reference draft and
  complete examples, and the local legacy export in memory. A temporary mock
  queue accepted and rejected the expected inputs and resumed without repeats.
- `python -m unittest discover -s tests -q` found 208 tests. 206 passed and
  the two opt-in GROMACS checks were skipped.
