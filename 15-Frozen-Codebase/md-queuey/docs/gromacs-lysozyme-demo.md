# Lysozyme in water: simulations row to GROMACS

This standalone demo follows Justin Lemkul's
[lysozyme-in-water workflow](http://www.mdtutorials.com/gmx/lysozyme/index.html)
using hen egg-white lysozyme, PDB **1AKI**. It replaces the earlier water-box and
protein–ligand demos. The mock scheduler remains available through `python -m src.demo_exclusive.main`.

The input is a full 63-column [`simulations` row](../src/demo_exclusive/fixtures/lysozyme.json).
`SimulationRow` unpacks and validates it; `generate_mdp` produces the five MDP
files. The demo then prepares the protein, solvent and ions, minimizes the
system, runs the selected equilibration stages and production MD, extracts
selected verification data, and calculates backbone RMSD. No separate MDP
templates or database connection are needed.

## Tutorial adaptation

The live [topology tutorial](http://www.mdtutorials.com/gmx/lysozyme/01_pdb2gmx.html)
now uses external CHARMM36 February 2026 parameters with TIP3P water. The demo
uses **OPLS-AA/SPC/E**, a combination already supported by the unpacker and
generator. This is an adaptation of the workflow, not an exact reproduction of
the current force field or numerical results. The generator's existing
provisional profiles still require scientific review.

The bundled row uses a 1.2 nm cubic-box margin, neutralizing sodium/chloride
ions with no added salt, 298 K, 1 bar, 2 fs timesteps, hydrogen-bond constraints,
steepest-descent minimization to 1000 kJ/mol/nm (maximum 50,000 steps), V-rescale
temperature coupling and C-rescale pressure coupling. The saved durations match
the current tutorial parameter files: 100 ps NVT, 500 ps NPT, and 10 ns MD.
The generator uses its OPLS nonbonded profile (1.0 nm cutoff, potential shift,
dispersion correction), separate Protein/non-Protein temperature groups and a
fixed velocity seed. These deliberately differ from the current tutorial's
CHARMM settings. Saved frame and energy intervals apply to every dynamics stage;
the energy interval also controls log output.

## Run in Ubuntu or Ubuntu on WSL

This workstation has Ubuntu 22.04 WSL, Python 3.10.12, and CPU/thread-MPI GROMACS
2025.3 at `/usr/local/gromacs/bin/gmx`. The demo checks that exact GROMACS release.
The runner finds this location automatically when `gmx` is absent from
`PATH`. Use `--gmx` to specify another executable.

From the repository root in your Ubuntu terminal:

```bash
python3 -m src.demo_exclusive.gromacs_lysozyme_demo fetch
python3 -m src.demo_exclusive.gromacs_lysozyme_demo run
```

The first command downloads [1AKI from RCSB](https://files.rcsb.org/download/1AKI.pdb)
into a new `.runs/lysozyme-inputs/` directory. Its SHA-256 is pinned to
`c75d7a689617248cdd92dc6633531d2506fb9bef1e6e21e26c8f579ae6955abb`.
Subsequent runs validate the input and run offline. Download and run destinations
must be new; existing files are never overwritten.

Fetch once; use the existing input directory on later runs. Each run creates
`.runs/gromacs-lysozyme-<UTC timestamp>/` unless `--output-dir` is supplied.

| Option | Behavior |
| --- | --- |
| `--profile smoke` | Default: 2 ps per selected dynamics stage; frames, energy, and logs every 1 ps |
| `--profile saved` | Use the row's saved values, without smoke overrides |
| `--simulation-row PATH` | Read one raw `simulations` JSON object; defaults to the bundled lysozyme row |
| `--inputs PATH` | Directory containing the pinned `1AKI.pdb` |
| `--output-dir PATH` | New output directory |
| `--threads N` | 1–8 CPU threads; default 2, with one thread-MPI rank |
| `--timeout SECONDS` | Per-command timeout; default 900 for smoke, 86400 for saved |

To explicitly request the longer saved calculation:

```bash
python3 -m src.demo_exclusive.gromacs_lysozyme_demo run --profile saved --output-dir .runs/lysozyme-10ns
```

The local demo has a fixed budget of 5,350,000 total requested steps to fit that
row, including minimization. This does not change the daemon generator's
default five-million-step policy. The default smoke run is an execution check;
its short stages do not establish equilibration. The full saved run has not
been executed as part of this implementation.

## Data flow and outputs

The run saves `simulation-row.json`, `mdp-bundle.json`, the original PDB, the
cleaned PDB, and generated `ions.mdp`, `minim.mdp`, and selected dynamics MDPs.
The original row retains its saved durations. Bundle metadata identifies each
smoke override and the effective settings, which also appear in MDP comments.

Preparation uses the row's force field, water model, box type/distance, ion
choices, salt concentration, and solvent group. This bounded recipe requires
1AKI, crystal-water removal, neutralization, CPU `gmx`, disabled warning
overrides, and a supported three-site water model. It rejects incompatible
settings before creating output. Saved dynamics durations must be multiples
of both output intervals so the final samples can be checked.

The first dynamics stage starts from `em.gro` without a checkpoint. Later stages
receive the preceding dynamics coordinates and checkpoint. Restrained
equilibration receives matching reference coordinates; production is unrestrained.
`equilibration_options` controls which stages run, using the same selection as
the MDP generator. No `-maxwarn` allowance is added.

| Output | Meaning |
| --- | --- |
| `demo-result.json` | Status, command arguments/timings/exit codes, source identity, MDP provenance, artifacts, and analysis summaries |
| Named command `.log` files | Captured GROMACS output; failures stop the pipeline |
| `em.*`, `nvt.*`, `npt.*`, `md.*` | Available stage inputs, coordinates, energies, trajectories, checkpoints, and engine logs |
| `potential.xvg` | Minimization potential energy |
| `temperature.xvg` | Selected NVT temperature samples |
| `pressure.xvg`, `system_volume.xvg`, `density.xvg` | Selected NPT verification samples |
| `md_center.xtc` | Production trajectory centered on the protein with molecules made whole |
| `rmsd.xvg`, `rmsd_crystal.xvg` | Backbone RMSD relative to the production starting structure and pre-minimization reference, in nm versus ps |

Verification flags control extraction. If their required equilibration stage
is absent, the report marks them skipped. Extracted values are measurements;
they are not automatic scientific pass/fail criteria. RMSD follows the
[tutorial analysis](http://www.mdtutorials.com/gmx/lysozyme/09_analysis.html)
and does not establish convergence on its own.

Execution uses the shared bounded subprocess runner. Timeouts and interrupts
stop the active process and preserve logs and partial outputs. Missing files,
unconverged minimization, constraint warnings, incomplete trajectories, and
nonfinite or truncated measurements fail the run. CLI exit codes are 0 for
success, 1 for a run failure, 2 for setup failure, and 130 for interruption.

## Verification

On this workstation, `.runs/gromacs-lysozyme-check/` completed all **25 commands**
with GROMACS 2025.3 and two CPU threads. Each of NVT, NPT, and production reached
2 ps with three trajectory frames. Temperature, pressure, volume, density,
potential energy, and both RMSD series were extracted successfully.

Regular tests cover row-to-command mapping, MDP provenance, stage ordering,
checkpoints, restraints, verification selections, input checksums, preservation
of existing output, interruption, failure, and output validation. Shared executor
tests remain independent of the demo recipe. The opt-in MDP preprocessing test
now uses the same pinned 1AKI input instead of the removed complex-demo input.

```bash
python3 -m unittest discover -s tests -v
MD_QUEUEY_TEST_GROMACS=1 python3 -m unittest tests.test_mdp_gromacs -v
```

The demo is manually invoked and does not poll Neon, claim jobs, or update source
statuses. Existing archived `.runs/` results from earlier demos remain on disk.
