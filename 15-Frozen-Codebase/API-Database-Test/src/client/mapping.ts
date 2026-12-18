// Converts rows from the api.simulations / api.simulation_versions views
// (snake_case columns) into the camelCase settings shape that the MD Gooey
// frontend, the Zod schemas, and the write functions use.

import type { SimulationParamsDraftInput } from "../schemas/simulation";

// Columns shared by both views. Values may be null for drafts.
export type SimulationSettingsRow = {
  sim_name: string;
  gromacs_version: string | null;
  protein_id: string | null;
  protein_metadata_entry_id: string | null;
  protein_metadata_title: string | null;
  protein_metadata_deposited_atom_count: number | null;
  protein_metadata_experimental_method: string | null;
  protein_metadata_molecular_weight: number | null;
  protein_metadata_pdbx_database_id_doi: string | null;
  protein_metadata_citation_title: string | null;
  protein_metadata_pdbx_keywords: string[] | null;
  protein_metadata_initial_release_date: string | null;
  protein_metadata_revision_date: string | null;
  clean_protein: boolean | null;
  force_field: string | null;
  water_model: string | null;
  box_type: string | null;
  box_distance: number | null;
  positive_ion: string | null;
  negative_ion: string | null;
  solvent_group: string | null;
  ion_concentration: number | null;
  neutralize_system: boolean | null;
  use_gpu: boolean | null;
  equilibration_options: string | null;
  verification_temperature: boolean | null;
  verification_pressure: boolean | null;
  verification_system_volume: boolean | null;
  verification_density: boolean | null;
  enable_max_ions_warning: boolean | null;
  max_ion_warnings: number | null;
  enable_max_minimization_warning: boolean | null;
  max_minimization_warnings: number | null;
  enable_max_equilibration_warning: boolean | null;
  max_equilibration_warnings: number | null;
  enable_run_simulation_warning: boolean | null;
  max_run_simulation_warnings: number | null;
  temperature_k: number | null;
  pressure_bar: number | null;
  nvt_length_ps: number | null;
  npt_length_ps: number | null;
  production_length_ns: number | null;
  frame_interval_ps: number | null;
  time_step_fs: number | null;
  bond_constraints: string | null;
  minimization_algorithm: string | null;
  minimization_force_tolerance: number | null;
  minimization_max_steps: number | null;
  thermostat: string | null;
  thermostat_tau_ps: number | null;
  barostat: string | null;
  barostat_tau_ps: number | null;
  compressibility: number | null;
  restrain_protein: boolean | null;
  energy_interval_ps: number | null;
  cutoff_nm: number | null;
  is_complete: boolean;
};

// A row of api.simulations. status is worked out by the database (see
// simulationStatusSchema); latest_run_id is the run to cancel, stop or
// acknowledge; stop_requested is true while a stop waits for the job runner.
export type SimulationRow = SimulationSettingsRow & {
  id: string;
  status: "incomplete" | "ready" | "queued" | "running" | "finished" | "failed";
  latest_run_id: string | null;
  stop_requested: boolean;
  current_version: number;
  created_at: string;
  updated_at: string;
};

// A row of api.simulation_versions.
export type SimulationVersionRow = SimulationSettingsRow & {
  id: string;
  simulation_id: string;
  version_number: number;
  script_generator_version: string | null;
  changed_fields: string[] | null;
  change_summary: string | null;
  created_at: string;
};

// Returns the settings in the shape of simulationParamsDraftSchema. Unset
// settings are null. proteinMetadata is null when no lookup was saved, and
// verificationParams is null when that step was never filled in.
export function rowToSettings(row: SimulationSettingsRow): SimulationParamsDraftInput {
  const hasMetadata = row.protein_metadata_entry_id !== null;
  const hasVerification =
    row.verification_temperature !== null ||
    row.verification_pressure !== null ||
    row.verification_system_volume !== null ||
    row.verification_density !== null;

  return {
    gromacsVersion: row.gromacs_version as SimulationParamsDraftInput["gromacsVersion"],
    proteinId: row.protein_id,
    proteinMetadata: hasMetadata
      ? {
          entryId: row.protein_metadata_entry_id as string,
          title: row.protein_metadata_title,
          deposited_atom_count: row.protein_metadata_deposited_atom_count,
          experimental_method: row.protein_metadata_experimental_method,
          molecular_weight: row.protein_metadata_molecular_weight,
          pdbx_database_id_DOI: row.protein_metadata_pdbx_database_id_doi,
          citation_title: row.protein_metadata_citation_title,
          pdbx_keywords: row.protein_metadata_pdbx_keywords ?? [],
          initial_release_date: row.protein_metadata_initial_release_date,
          revision_date: row.protein_metadata_revision_date,
        }
      : null,
    cleanProtein: row.clean_protein,
    forceField: row.force_field as SimulationParamsDraftInput["forceField"],
    waterModel: row.water_model as SimulationParamsDraftInput["waterModel"],
    boxType: row.box_type as SimulationParamsDraftInput["boxType"],
    boxDistance: row.box_distance,
    positiveIon: row.positive_ion as SimulationParamsDraftInput["positiveIon"],
    negativeIon: row.negative_ion as SimulationParamsDraftInput["negativeIon"],
    solventGroup: row.solvent_group as SimulationParamsDraftInput["solventGroup"],
    ionConcentration: row.ion_concentration,
    neutralizeSystem: row.neutralize_system,
    useGpu: row.use_gpu,
    equilibrationOptions:
      row.equilibration_options as SimulationParamsDraftInput["equilibrationOptions"],
    verificationParams: hasVerification
      ? {
          temperature: row.verification_temperature ?? false,
          pressure: row.verification_pressure ?? false,
          system_volume: row.verification_system_volume ?? false,
          density: row.verification_density ?? false,
        }
      : null,
    enableMaxIonsWarning: row.enable_max_ions_warning,
    maxIonWarnings: row.max_ion_warnings,
    enableMaxMinimizationWarning: row.enable_max_minimization_warning,
    maxMinimizationWarnings: row.max_minimization_warnings,
    enableMaxEquilibrationWarning: row.enable_max_equilibration_warning,
    maxEquilibrationWarnings: row.max_equilibration_warnings,
    enableRunSimulationWarning: row.enable_run_simulation_warning,
    maxRunSimulationWarnings: row.max_run_simulation_warnings,
    temperatureK: row.temperature_k,
    pressureBar: row.pressure_bar,
    nvtLengthPs: row.nvt_length_ps,
    nptLengthPs: row.npt_length_ps,
    productionLengthNs: row.production_length_ns,
    frameIntervalPs: row.frame_interval_ps,
    timeStepFs: row.time_step_fs,
    bondConstraints: row.bond_constraints as SimulationParamsDraftInput["bondConstraints"],
    minimizationAlgorithm:
      row.minimization_algorithm as SimulationParamsDraftInput["minimizationAlgorithm"],
    minimizationForceTolerance: row.minimization_force_tolerance,
    minimizationMaxSteps: row.minimization_max_steps,
    thermostat: row.thermostat as SimulationParamsDraftInput["thermostat"],
    thermostatTauPs: row.thermostat_tau_ps,
    barostat: row.barostat as SimulationParamsDraftInput["barostat"],
    barostatTauPs: row.barostat_tau_ps,
    compressibility: row.compressibility,
    restrainProtein: row.restrain_protein,
    energyIntervalPs: row.energy_interval_ps,
    cutoffNm: row.cutoff_nm,
  };
}

// Returns only the settings in `edited` that differ from `saved`, for the
// `changes` argument of update_simulation. Pass simName separately if it
// changed. Nested objects are compared by value and sent whole.
export function diffSettings(
  saved: SimulationParamsDraftInput,
  edited: SimulationParamsDraftInput,
): Partial<SimulationParamsDraftInput> {
  const changes: Record<string, unknown> = {};
  const keys = new Set([...Object.keys(saved), ...Object.keys(edited)]);
  for (const key of keys) {
    const before = (saved as Record<string, unknown>)[key] ?? null;
    const after = (edited as Record<string, unknown>)[key] ?? null;
    if (JSON.stringify(before) !== JSON.stringify(after)) {
      changes[key] = after;
    }
  }
  return changes as Partial<SimulationParamsDraftInput>;
}

// A saved simulation in the frontend's shape. `id` is a UUID string.
// `isComplete` is the database's settings flag; `status` is the run state
// (incomplete, ready, queued, running, finished, failed). Show "Stopping..."
// when `stopRequested` is true.
export type SimulationRecord = {
  id: string;
  simName: string;
  created_at: string;
  updated_at: string;
  status: SimulationRow["status"];
  latestRunId: string | null;
  stopRequested: boolean;
  currentVersion: number;
  isComplete: boolean;
  simulation_params: SimulationParamsDraftInput;
};

export function rowToSimulation(row: SimulationRow): SimulationRecord {
  return {
    id: row.id,
    simName: row.sim_name,
    created_at: row.created_at,
    updated_at: row.updated_at,
    status: row.status,
    latestRunId: row.latest_run_id,
    stopRequested: row.stop_requested,
    currentVersion: row.current_version,
    isComplete: row.is_complete,
    simulation_params: rowToSettings(row),
  };
}

// One immutable saved version, in the frontend's shape.
export type SimulationVersionRecord = {
  id: string;
  simulationId: string;
  versionNumber: number;
  simName: string;
  scriptGeneratorVersion: string | null;
  changedFields: string[];
  changeSummary: string | null;
  created_at: string;
  isComplete: boolean;
  simulation_params: SimulationParamsDraftInput;
};

export function versionRowToVersion(row: SimulationVersionRow): SimulationVersionRecord {
  return {
    id: row.id,
    simulationId: row.simulation_id,
    versionNumber: row.version_number,
    simName: row.sim_name,
    scriptGeneratorVersion: row.script_generator_version,
    changedFields: row.changed_fields ?? [],
    changeSummary: row.change_summary,
    created_at: row.created_at,
    isComplete: row.is_complete,
    simulation_params: rowToSettings(row),
  };
}

// Converts the wizard's "not set" markers to null before validating and
// saving: "" (for example the water model reset when the force field changes)
// becomes null for any key, and a cleared boxDistance (stored as 0 or NaN)
// becomes null. Other numeric fields keep 0 as a real value. Keys whose value
// is undefined are dropped. proteinMetadata.pdbx_keywords is turned into a
// list when it is a string, because RCSB returns a single string although the
// frontend's type says string[]. Returns a new object; the input is not
// changed.
export function cleanSettingsForSave(settings: Record<string, unknown>): Record<string, unknown> {
  const cleaned: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(settings)) {
    if (value === undefined) {
      continue;
    }
    if (value === "") {
      cleaned[key] = null;
    } else if (key === "boxDistance" && (value === 0 || Number.isNaN(value))) {
      cleaned[key] = null;
    } else if (key === "proteinMetadata" && isObject(value) && typeof value.pdbx_keywords === "string") {
      const keywords = value.pdbx_keywords.trim();
      cleaned[key] = { ...value, pdbx_keywords: keywords ? [keywords] : [] };
    } else {
      cleaned[key] = value;
    }
  }
  return cleaned;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
