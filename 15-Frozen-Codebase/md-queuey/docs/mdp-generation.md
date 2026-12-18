# MDP generation for saved simulation settings

`src.mdp` generates GROMACS parameter files for proteins in water. It uses the
unpacker's saved camelCase settings as the base for generation, with optional
local MDP overrides. The generator is a pure Python function: it reads no files, accesses
no network or database, and executes no commands. Its CLI writes only `.mdp`
files into a new directory.

This is a provisional settings contract for review with Dr. Alavi. Defaults,
limits, and force-field presets are engineering assumptions, not scientifically
validated recommendations. The target preprocessing version is GROMACS 2025.3.

## Run the generator

From the repository root in the activated Ubuntu environment with Python 3.10+ run

```console
python -m src.mdp --settings examples/mdp/settings.json --output-dir .runs/mdp-defaults
python -m src.mdp --settings examples/mdp/settings.json --mdp-options examples/mdp/options.json --output-dir .runs/mdp-overrides
python -m src.mdp --simulation-row tests/fixtures/simulation_mdp.json --output-dir .runs/mdp-from-simulation
python -m src.mdp --help
```

These commands do not launch GROMACS. Every destination must be new, including empty
directories. All input validation and rendering finish before output creation.
On a write failure or interruption, the CLI removes only files it created and
attempts to remove its new directory. If the filesystem prevents cleanup, any
partial files remain for inspection. Existing destinations are never modified.

Use either `--settings` for a mapped settings object or `--simulation-row` for one
raw `simulations` row. The latter uses the standard unpacker; an array
of simulations is rejected; select a single row explicitly. `--mdp-options` is
optional for both inputs.

The CLI prints a JSON summary to stdout containing resolved settings, defaulted
fields, `option_sources`, versions, warnings, step counts, limits, and output filenames. Failures
are JSON on stderr. Exit codes are 0 for generation, 2 for input or filesystem
failure, and 130 for interruption. There is no command manifest or Bash script.

## Python API and existing records

```python
from src.mdp import generate_mdp

# simulation is a SimulationRow loaded by the unpacker.
bundle = generate_mdp(simulation.parameters)
print(bundle.files["md.mdp"])
print(bundle.resolved_settings)
print(bundle.defaulted_fields)
print(bundle.warnings)
# Optional local override, recorded separately from the saved source:
preview = generate_mdp(simulation.parameters, {"temperatureK": 315})
```

`generate_mdp(settings, mdp_options=None, *, limits=GenerationLimits())`
returns an immutable `MdpBundle`. `files` maps filenames to text; `metadata`,
`resolved_settings`, and `to_dict()` return independent copies. `to_dict()`
combines the metadata with all file contents for a future trusted caller.
`MdpOptions.from_dict()` provides standalone type and value validation; complete
profile, stage, and workload checks happen in `generate_mdp()`.

The settings object requires `forceField`, `waterModel`, and
`equilibrationOptions`. Non-null saved MDP choices are read from the same object.
Other known existing simulation settings are accepted but do not affect MDP
generation. This includes protein metadata, box/ion settings,
GPU selection, verification flags, and warning allowances. They never become
MDP directives. The function accepts the settings object itself, not a full
simulation record or raw database row. Use the unpacker or CLI `--simulation-row`
for raw rows. Unknown fields are rejected.

Older saved settings use defaults for omitted or null **saved MDP choices**.
Missing or null force fields, water models, and equilibration choices are errors.
Explicit null values in **local MDP overrides** are errors: omit the key to keep
the saved value or its default. A supplied options
file must be a JSON object; a file containing `null` is rejected. Repeated JSON
keys, nonfinite numbers, raw MDP text, and arbitrary extra directives are rejected.

The unpacker accepts [migration 007 public and API rows](reference-data-flow.md#current-simulations-schema)
and legacy exports. For a worker claim, pass `claim.parameters` from
`unpack_claim(response)` to `generate_mdp` to use the pinned version's settings.
Owner, run state, version and timestamps remain separate from the MDP settings.
Generation never updates saved records, changes `is_complete`, or submits work.
Draft settings can be previewed when the three required selections are present;
successful generation says nothing about overall simulation readiness.

## Saved Neon fields

The database columns remain nullable. Unpacking preserves their values and types;
generation translates them to the existing MDP option names below. No separate
options file is needed for persisted choices.

| Neon column | Unpacked setting | Generator option / behavior |
| --- | --- | --- |
| `temperature_k` | `temperatureK` | `temperatureK` |
| `pressure_bar` | `pressureBar` | `pressureBar` |
| `nvt_length_ps` | `nvtLengthPs` | `nvtDurationPs` |
| `npt_length_ps` | `nptLengthPs` | `nptDurationPs` |
| `production_length_ns` | `productionLengthNs` | `productionDurationNs` |
| `frame_interval_ps` | `frameIntervalPs` | `frameIntervalPs` |
| `time_step_fs` | `timeStepFs` | `timeStepFs` |
| `bond_constraints` | `bondConstraints` | `constraints` |
| `minimization_algorithm` | `minimizationAlgorithm` | `minimizationAlgorithm` |
| `minimization_force_tolerance` | `minimizationForceTolerance` | `minimizationTolerance` |
| `minimization_max_steps` | `minimizationMaxSteps` | `minimizationMaxSteps` |
| `thermostat` | `thermostat` | `thermostat` |
| `thermostat_tau_ps` | `thermostatTauPs` | `thermostatTauPs` |
| `barostat` | `barostat` | `barostat` |
| `barostat_tau_ps` | `barostatTauPs` | `barostatTauPs` |
| `compressibility` | `compressibility` | `compressibilityBarInverse` |
| `restrain_protein` | `restrainProtein` | `restrainProtein` |
| `energy_interval_ps` | `energyIntervalPs` | `energyIntervalPs` and `logIntervalPs` |
| `cutoff_nm` | `cutoffNm` | `cutoffNm` |
| `verification_density` | `verificationParams.density` | Verification selection; no MDP directive |

Precedence is **explicit local override > non-null saved choice > versioned
default**. Defaults never replace a saved `false` or an invalid zero. Saved
column types are validated before merging; the effective options then undergo
the usual algorithm, range, timestep, and resource checks. Valid overrides are
checked together with saved values, so a saved 1 fs timestep can support a local
`constraints = none` override. Saved coupling names accept lowercase spellings
and emit canonical GROMACS names; raw snapshots retain the original spelling.

There is no log-interval column. The effective energy interval controls both
`nstenergy` and `nstlog`, including when energy is locally overridden. A local
`logIntervalPs` explicitly overrides that linkage. `option_sources` identifies
the saved setting or override behind every effective option, or `default`.
Both intervals and all saved choices remain subject to daemon limits.

Density joins the original three nullable verification flags: all four null
produce `verificationParams = None`; once one is set, unset flags map to false.
Raw nulls remain intact in `to_dict()`. Older mapped records without a density
key remain readable. The queued runner extracts selected density data from
NPT output and records a skipped check when that stage is omitted.

## Options and provisional defaults

Names encode their units. All numbers must be finite and positive; booleans and
numeric strings are not numbers. `minimizationMaxSteps` must be an integer.
The accepted local-override algorithm names below are case-sensitive. Saved
thermostat/barostat values additionally accept their lowercase spellings.

| Option | Default | Meaning / choices |
| --- | --- | --- |
| `temperatureK` | 300 | Target and initial velocity temperature in kelvin |
| `pressureBar` | 1 | Target isotropic pressure in bar |
| `nvtDurationPs` | 100 | NVT length in ps |
| `nptDurationPs` | 100 | NPT length in ps |
| `productionDurationNs` | 1 | Production length in ns |
| `frameIntervalPs` | 10 | Compressed trajectory interval in ps |
| `energyIntervalPs` | 10 | Dynamics energy interval in ps |
| `logIntervalPs` | 10 | Dynamics log interval in ps |
| `timeStepFs` | 2 | Timestep in fs; at most 2 with constraints, 1 without |
| `constraints` | `h-bonds` | `none`, `h-bonds`, or `all-bonds` during dynamics |
| `minimizationAlgorithm` | `steep` | `steep` or `cg` |
| `minimizationTolerance` | 1000 | Maximum force threshold in kJ mol⁻¹ nm⁻¹ |
| `minimizationMaxSteps` | 50000 | Maximum minimization iterations |
| `thermostat` | `V-rescale` | `V-rescale` or `Nose-Hoover` |
| `thermostatTauPs` | 0.1 | Temperature-coupling time in ps, for both groups |
| `barostat` | `C-rescale` | `C-rescale` or `Parrinello-Rahman` |
| `barostatTauPs` | 2 | Pressure-coupling time in ps |
| `compressibilityBarInverse` | 0.000045 | Isotropic compressibility in bar⁻¹ |
| `restrainProtein` | `true` | Enable protein `POSRES` during equilibration |
| `cutoffNm` | Profile-dependent | Common electrostatic and van der Waals cutoff |
| `switchDistanceNm` | CHARMM27: 1.0 | CHARMM27 switching start; must be below cutoff |

An omitted `switchDistanceNm` resolves to null for AMBER/OPLS because switching
is not used there. Providing this option for either family is an error.
The generator records a warning when a cutoff differs from its profile.
Parrinello–Rahman selection also records its unequilibrated-start caveat.

The default profile remains `protein-water-poc-v1`; the generator version is `1.1.0`.
Every MDP file embeds the full metadata as comments, including applied defaults
the source of each option, and the force-field profile version. Output has stable ordering and LF newlines,
with no timestamps or workstation paths. Equivalent repeated requests produce
identical contents. Defaults and numerical policy changes require a profile
version change; retain the generated files with each eventual execution.

## Stage behavior and fixed choices

`ions.mdp`, `minim.mdp`, and `md.mdp` are always emitted. Equilibration files
appear only when their stages are selected:

| Selection | Dynamics sequence | First stage (`gen-vel = yes`, `continuation = no`) |
| --- | --- | --- |
| `both` | NVT → NPT → MD | NVT |
| `nvt` | NVT → MD | NVT |
| `npt` | NPT → MD | NPT |
| `none` | MD | MD |

Every later stage uses `gen-vel = no` and `continuation = yes`. The first stage
uses velocity seed 1729 and the chosen target temperature. These choices cannot
be overridden independently. This avoids MDP files asking for inherited
velocities immediately after minimization, which supplies no checkpoint.

Dynamics use `integrator = md`, LINCS, periodic boundaries in all directions,
and temperature groups `Protein non-Protein`, with two matching temperature and
coupling-time entries. NVT disables pressure coupling; NPT and production use
the selected isotropic barostat. Selected restrained NVT/NPT stages define
`POSRES`; restrained NPT also uses `refcoord-scaling = com`. Production always
releases protein restraints. Compressed coordinates include the whole system;
uncompressed coordinate, velocity, and force trajectory output is disabled.

`ions.mdp` is exclusively for `grompp`/ion placement: zero steps, no thermostat,
barostat, or generated velocities, and cutoff electrostatics. PME at this point
would warn about the protein's net charge before ions have been added. Never
execute this file with `mdrun`. Minimization and dynamics use PME.

Minimization does not use the dynamics timestep or time-based save intervals.
It writes energy/log entries every 100 iterations and no trajectory. Protein
bond constraints are off. Steepest descent retains the topology's rigid water;
conjugate gradient defines `FLEXIBLE` for the supported water topologies.
OPLS-AA/TIP5P-Ew (`tip5pe`) lacks that option and is rejected for `cg`.

Duration and interval conversion uses exact decimal arithmetic. Non-integral
step counts are errors, not rounded. Save intervals cannot exceed an active
stage's length. Inactive NVT/NPT lengths do not contribute to step counts or
restrict output, but their supplied values must still be positive numbers.

## Force-field coverage and daemon limits

| Family | Built-in identifiers | Provisional nonbonded settings |
| --- | --- | --- |
| AMBER | `amber03`, `amber94`, `amber96`, `amber99`, `amber99sb`, `amber99sb-ildn`, `ambergs` | PME/Verlet; 1.0 nm; potential shift; `DispCorr = EnerPres` |
| OPLS-AA | `oplsaa` | PME/Verlet; 1.0 nm; potential shift; `DispCorr = EnerPres` |
| CHARMM27 | `charmm27` | PME/Verlet; 1.2 nm; force switch from 1.0 nm; `DispCorr = no` |

Water-model support is pinned to GROMACS 2025.3's bundled `watermodels.dat`
and water topology definitions. AMBER supports `tip3p`, `tip4p`, `tip4pew`,
`tip5p`, `spc`, and `spce`; CHARMM27 supports `tip3p`, `tip4p`, `tips3p`,
`tip5p`, `spc`, and `spce`; OPLS adds `tip5pe` to the AMBER list. The frontend
spelling `TIPS3P` normalizes to `tips3p`. `SPC216` describes a coordinate
template, not a water topology, and is rejected along with vacuum (`None`).
The runner maps the saved frontend identifier `ambergs` to the installed
`amberGS` directory name for topology generation.

CHARMM27 is a separate provisional profile; the existing CHARMM36/JZ4 demo
parameters are not reused. External force fields and GROMOS are rejected.
GROMOS needs a separate scientific compatibility review and validation milestone:
the [GROMACS documentation](https://manual.gromacs.org/documentation/2025.3/user-guide/force-fields.html#gromos)
describes concerns with its historical cutoff parameterization. The
[2025.3 MDP reference](https://manual.gromacs.org/documentation/2025.3/user-guide/mdp-options.html)
defines the supported directives and algorithms.

`GenerationLimits` is trusted worker configuration. The queue operator can set
`--max-total-steps` on `src.workflow` for new submissions. The generator CLI
uses the defaults, which cap minimization maximum steps plus all active dynamics
steps at **5,000,000**, and require trajectory/energy/log intervals of at least
**1 ps**. The standard recipe requests 650,000 total steps. There is no silent
clamping or truncation. These limits bound requested steps and output frequency;
they do not estimate wall time or disk bytes for arbitrary atom counts.

## Verification and handoff

Regular offline tests:

```console
python -m unittest discover -s tests -v
```

Opt-in GROMACS 2025.3 preprocessing tests in WSL, using the pinned structure
already fetched for the lysozyme demo:

```bash
MD_QUEUEY_TEST_GROMACS=1 python3 -m unittest tests.test_mdp_gromacs -v
```

The default coordinate path is `.runs/lysozyme-inputs/1AKI.pdb`; set
`MD_QUEUEY_MDP_PDB` to another copy of that same checksum-verified file. If it
has not been downloaded, the [lysozyme demo](gromacs-lysozyme-demo.md)'s `fetch` command retrieves
it. The tests themselves are offline. They build a solvated, neutralized protein
for each family and compile all four stage selections, advanced options, and
non-default choices unpacked from a synthetic 63-column `simulations` row.
Logs, generated and GROMACS-processed MDPs, topologies, and TPRs remain under
`.runs/mdp-preprocessing-<UTC timestamp>/`. They never invoke `mdrun` and do not
prove equilibration, checkpoint handoff, or scientific validity.

The initial generator was checked with 168 passing project tests on Windows
(the opt-in check is skipped by default) and 19 passing generator/CLI tests in
WSL. The separate GROMACS 2025.3 check completed all 79 commands, including 66
`grompp` calls, in `.runs/mdp-preprocessing-20261206T210003661670Z/` on this
workstation. A built wheel was checked for all five generator modules and its
CLI generated files from an extracted package outside the source directory.

After adding the expanded Neon schema, 181 project tests passed on Windows
(one opt-in test skipped), and 63 unpacker/model/generator/CLI tests passed in
WSL. The expanded preprocessing check completed all 94 commands, including
81 `grompp` calls and the saved-settings cases, under
`.runs/mdp-preprocessing-20261207T065636928547Z/`. The updated wheel's CLI also
generated the saved fixture's non-default parameters outside the source package.

After switching the input table to `simulations`, 184 regular project tests passed
on Windows (one opt-in test skipped). WSL passed 66 targeted tests plus the
GROMACS check: all 94 commands, including 81 `grompp` calls, succeeded under
`.runs/mdp-preprocessing-20261207T083327241262Z/`. A before/after comparison found
all five MDP files and bundle metadata identical. The extracted wheel's
`--simulation-row` CLI reproduced those same files; the package contains the
new simulations module and excludes the replaced versions module.

The [local workflow](../README.md#run-the-gromacs-queue) validates generation
before queueing each row. The runner uses the saved settings and admission limit
to render the bundle in the execution directory. The first dynamics stage
starts from minimized coordinates. Later stages receive the previous checkpoint
with `-t`. Restrained equilibration uses `-r` reference coordinates. The runner
extracts temperature from NVT and pressure, volume, and density from NPT,
skipping unselected measurements and omitted stages.

The standalone [lysozyme demo](gromacs-lysozyme-demo.md) now exercises this
API through a raw `simulations` row, real dynamics, checkpoint handoff, and
selected verification extraction. The generic queue runner remains separate.
Its explicit local step budget supports the bundled 10 ns row; default generator
limits and numerical MDP profiles are unchanged.
