import { describe, expect, it } from "vitest";
import {
  cleanSettingsForSave,
  diffSettings,
  rowToSettings,
  rowToSimulation,
  versionRowToVersion,
  type SimulationRow,
  type SimulationSettingsRow,
  type SimulationVersionRow,
} from "../src/client/mapping";
import {
  simulationParamsDraftSchema,
  simulationParamsSchema,
} from "../src/schemas/simulation";

const emptyDraftRow: SimulationSettingsRow = {
  sim_name: "Draft",
  gromacs_version: null,
  protein_id: "1ABC",
  protein_metadata_entry_id: null,
  protein_metadata_title: null,
  protein_metadata_deposited_atom_count: null,
  protein_metadata_experimental_method: null,
  protein_metadata_molecular_weight: null,
  protein_metadata_pdbx_database_id_doi: null,
  protein_metadata_citation_title: null,
  protein_metadata_pdbx_keywords: null,
  protein_metadata_initial_release_date: null,
  protein_metadata_revision_date: null,
  clean_protein: null,
  force_field: null,
  water_model: null,
  box_type: null,
  box_distance: null,
  positive_ion: null,
  negative_ion: null,
  solvent_group: null,
  ion_concentration: null,
  neutralize_system: null,
  use_gpu: null,
  equilibration_options: null,
  verification_temperature: null,
  verification_pressure: null,
  verification_system_volume: null,
  verification_density: null,
  enable_max_ions_warning: null,
  max_ion_warnings: null,
  enable_max_minimization_warning: null,
  max_minimization_warnings: null,
  enable_max_equilibration_warning: null,
  max_equilibration_warnings: null,
  enable_run_simulation_warning: null,
  max_run_simulation_warnings: null,
  temperature_k: null,
  pressure_bar: null,
  nvt_length_ps: null,
  npt_length_ps: null,
  production_length_ns: null,
  frame_interval_ps: null,
  time_step_fs: null,
  bond_constraints: null,
  minimization_algorithm: null,
  minimization_force_tolerance: null,
  minimization_max_steps: null,
  thermostat: null,
  thermostat_tau_ps: null,
  barostat: null,
  barostat_tau_ps: null,
  compressibility: null,
  restrain_protein: null,
  energy_interval_ps: null,
  cutoff_nm: null,
  is_complete: false,
};

const completeRow: SimulationSettingsRow = {
  ...emptyDraftRow,
  gromacs_version: "gmx",
  protein_metadata_entry_id: "1ABC",
  protein_metadata_title: "Example",
  protein_metadata_pdbx_keywords: ["PROTEIN"],
  clean_protein: true,
  force_field: "amber94",
  water_model: "tip3p",
  box_type: "cubic",
  box_distance: 1,
  positive_ion: "NA",
  negative_ion: "CL",
  solvent_group: "SOL",
  neutralize_system: true,
  use_gpu: false,
  equilibration_options: "none",
  verification_temperature: true,
  verification_pressure: false,
  verification_system_volume: false,
  verification_density: false,
  enable_max_ions_warning: false,
  enable_max_minimization_warning: false,
  enable_max_equilibration_warning: false,
  enable_run_simulation_warning: false,
  temperature_k: 300,
  pressure_bar: 1,
  nvt_length_ps: 100,
  npt_length_ps: 100,
  production_length_ns: 1,
  frame_interval_ps: 10,
  time_step_fs: 2,
  bond_constraints: "h-bonds",
  minimization_algorithm: "steep",
  minimization_force_tolerance: 1000,
  minimization_max_steps: 50000,
  thermostat: "V-rescale",
  thermostat_tau_ps: 0.1,
  barostat: "C-rescale",
  barostat_tau_ps: 2,
  compressibility: 4.5e-5,
  restrain_protein: true,
  energy_interval_ps: 10,
  is_complete: true,
};

describe("rowToSettings", () => {
  it("turns a draft row into valid draft settings with nulls for unset fields", () => {
    const settings = rowToSettings(emptyDraftRow);

    expect(settings.proteinId).toBe("1ABC");
    expect(settings.boxType).toBeNull();
    expect(settings.proteinMetadata).toBeNull();
    expect(settings.verificationParams).toBeNull();
    expect(simulationParamsDraftSchema.safeParse(settings).success).toBe(true);
    expect(simulationParamsSchema.safeParse(settings).success).toBe(false);
  });

  it("turns a complete row into settings that pass the complete schema", () => {
    const settings = rowToSettings(completeRow);

    expect(settings.proteinMetadata?.title).toBe("Example");
    expect(settings.proteinMetadata?.pdbx_keywords).toEqual(["PROTEIN"]);
    expect(settings.verificationParams).toEqual({
      temperature: true,
      pressure: false,
      system_volume: false,
      density: false,
    });
    expect(simulationParamsSchema.safeParse(settings).success).toBe(true);
  });

  it("maps the run settings, and keeps a missing cutoff override as null", () => {
    const settings = rowToSettings({ ...completeRow, cutoff_nm: null, thermostat: "nose-hoover" });

    expect(settings.temperatureK).toBe(300);
    expect(settings.productionLengthNs).toBe(1);
    expect(settings.bondConstraints).toBe("h-bonds");
    expect(settings.thermostat).toBe("nose-hoover");
    expect(settings.compressibility).toBe(4.5e-5);
    expect(settings.cutoffNm).toBeNull();
    expect(rowToSettings({ ...completeRow, cutoff_nm: 1.2 }).cutoffNm).toBe(1.2);
  });

  it("keeps a draft's unset run settings as null", () => {
    const settings = rowToSettings(emptyDraftRow);
    expect(settings.temperatureK).toBeNull();
    expect(settings.restrainProtein).toBeNull();
  });

  it("reads density as true when it was checked", () => {
    const settings = rowToSettings({ ...completeRow, verification_density: true });
    expect(settings.verificationParams?.density).toBe(true);
  });
});

describe("diffSettings", () => {
  it("returns only changed settings, with null for cleared ones", () => {
    const saved = rowToSettings(completeRow);
    const edited = {
      ...saved,
      boxType: "dodecahedron" as const,
      waterModel: null,
    };

    expect(diffSettings(saved, edited)).toEqual({
      boxType: "dodecahedron",
      waterModel: null,
    });
  });

  it("treats missing and null as the same and sends nested objects whole", () => {
    const saved = rowToSettings(completeRow);
    const { maxIonWarnings: _unused, ...withoutKey } = saved;
    const edited = {
      ...withoutKey,
      verificationParams: { temperature: true, pressure: true, system_volume: false },
    };

    expect(diffSettings(saved, edited)).toEqual({
      verificationParams: { temperature: true, pressure: true, system_volume: false },
    });
  });

  it("returns an empty object when nothing changed", () => {
    const saved = rowToSettings(completeRow);
    expect(diffSettings(saved, structuredClone(saved))).toEqual({});
  });

  // The path md-gooey's api.ts updateSimulation takes: the loaded settings go
  // through the wizard (sessionStorage, so JSON), get cleaned and validated
  // with the draft schema, and are compared with the cleaned saved settings.
  // Run settings the wizard has no inputs for must come through unchanged.
  it("sends only the edited field after a wizard round trip, keeping run settings", () => {
    const loaded = rowToSettings({ ...completeRow, cutoff_nm: 1.2, verification_density: true });
    const saved = cleanSettingsForSave(loaded);
    const roundTrip = (settings: object) =>
      simulationParamsDraftSchema.parse(cleanSettingsForSave(JSON.parse(JSON.stringify(settings))));

    expect(diffSettings(saved, roundTrip(loaded))).toEqual({});
    expect(diffSettings(saved, roundTrip({ ...loaded, boxType: "dodecahedron" }))).toEqual({
      boxType: "dodecahedron",
    });
  });
});

const simulationRow: SimulationRow = {
  ...completeRow,
  id: "11111111-1111-4111-8111-111111111111",
  status: "running",
  latest_run_id: "22222222-2222-4222-8222-222222222222",
  stop_requested: true,
  current_version: 3,
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-02T10:00:00Z",
};

describe("rowToSimulation", () => {
  it("maps every field into the frontend shape", () => {
    expect(rowToSimulation(simulationRow)).toEqual({
      id: "11111111-1111-4111-8111-111111111111",
      simName: "Draft",
      created_at: "2026-11-01T10:00:00Z",
      updated_at: "2026-11-02T10:00:00Z",
      status: "running",
      latestRunId: "22222222-2222-4222-8222-222222222222",
      stopRequested: true,
      currentVersion: 3,
      isComplete: true,
      simulation_params: rowToSettings(completeRow),
    });
  });

  it("keeps a draft's unset settings as null", () => {
    const record = rowToSimulation({ ...simulationRow, ...emptyDraftRow });
    expect(record.isComplete).toBe(false);
    expect(record.simulation_params.forceField).toBeNull();
    expect(record.simulation_params.proteinMetadata).toBeNull();
  });
});

describe("versionRowToVersion", () => {
  const versionRow: SimulationVersionRow = {
    ...completeRow,
    id: "22222222-2222-4222-8222-222222222222",
    simulation_id: "11111111-1111-4111-8111-111111111111",
    version_number: 2,
    script_generator_version: "1.0.0",
    changed_fields: ["boxType"],
    change_summary: null,
    created_at: "2026-11-02T10:00:00Z",
  };

  it("maps every field into the frontend shape", () => {
    expect(versionRowToVersion(versionRow)).toEqual({
      id: "22222222-2222-4222-8222-222222222222",
      simulationId: "11111111-1111-4111-8111-111111111111",
      versionNumber: 2,
      simName: "Draft",
      scriptGeneratorVersion: "1.0.0",
      changedFields: ["boxType"],
      changeSummary: null,
      created_at: "2026-11-02T10:00:00Z",
      isComplete: true,
      simulation_params: rowToSettings(completeRow),
    });
  });

  it("turns missing changed_fields into an empty list", () => {
    expect(versionRowToVersion({ ...versionRow, changed_fields: null }).changedFields).toEqual([]);
  });
});

describe("cleanSettingsForSave", () => {
  it('turns "" into null for any key', () => {
    expect(cleanSettingsForSave({ waterModel: "", proteinId: "" })).toEqual({
      waterModel: null,
      proteinId: null,
    });
  });

  it("turns a cleared boxDistance (0 or NaN) into null and keeps real values", () => {
    expect(cleanSettingsForSave({ boxDistance: 0 })).toEqual({ boxDistance: null });
    expect(cleanSettingsForSave({ boxDistance: Number.NaN })).toEqual({ boxDistance: null });
    expect(cleanSettingsForSave({ boxDistance: 1.2 })).toEqual({ boxDistance: 1.2 });
  });

  it("keeps 0 as a real value for other numeric fields", () => {
    expect(cleanSettingsForSave({ ionConcentration: 0, maxIonWarnings: 0 })).toEqual({
      ionConcentration: 0,
      maxIonWarnings: 0,
    });
  });

  it("drops undefined keys and passes other values through unchanged", () => {
    const metadata = { entryId: "1ABC" };
    expect(
      cleanSettingsForSave({ forceField: undefined, useGpu: false, proteinMetadata: metadata }),
    ).toEqual({ useGpu: false, proteinMetadata: metadata });
  });

  it("turns RCSB's keywords string into a list and leaves lists alone", () => {
    const lookup = { entryId: "4HHB", title: null, pdbx_keywords: "OXYGEN TRANSPORT" };
    const cleaned = cleanSettingsForSave({ proteinId: "4HHB", proteinMetadata: lookup });

    expect(cleaned.proteinMetadata).toEqual({ ...lookup, pdbx_keywords: ["OXYGEN TRANSPORT"] });
    expect(lookup.pdbx_keywords).toBe("OXYGEN TRANSPORT");
    expect(
      cleanSettingsForSave({ proteinMetadata: { entryId: "4HHB", pdbx_keywords: "  " } }).proteinMetadata,
    ).toEqual({ entryId: "4HHB", pdbx_keywords: [] });
    expect(
      cleanSettingsForSave({ proteinMetadata: { entryId: "4HHB", pdbx_keywords: ["A"] } }).proteinMetadata,
    ).toEqual({ entryId: "4HHB", pdbx_keywords: ["A"] });
    expect(cleanSettingsForSave({ proteinMetadata: null })).toEqual({ proteinMetadata: null });
  });

  it("makes a real RCSB lookup result pass the draft schema", () => {
    const rcsbMetadata = {
      entryId: "4HHB",
      title: "THE CRYSTAL STRUCTURE OF HUMAN DEOXYHAEMOGLOBIN AT 1.74 ANGSTROMS RESOLUTION",
      deposited_atom_count: 4779,
      experimental_method: "X-ray",
      molecular_weight: 64.74,
      pdbx_database_id_DOI: "10.1016/0022-2836(84)90472-8",
      citation_title: "The crystal structure of human deoxyhaemoglobin at 1.74 A resolution",
      pdbx_keywords: "OXYGEN TRANSPORT",
      initial_release_date: "1984-07-17T00:00:00Z",
      revision_date: "2024-05-22T00:00:00Z",
    };
    const draft = { proteinId: "4HHB", proteinMetadata: rcsbMetadata };

    expect(simulationParamsDraftSchema.safeParse(draft).success).toBe(false);
    expect(simulationParamsDraftSchema.safeParse(cleanSettingsForSave(draft)).success).toBe(true);
  });

  it("does not change its input", () => {
    const input = { waterModel: "", boxDistance: 0 };
    cleanSettingsForSave(input);
    expect(input).toEqual({ waterModel: "", boxDistance: 0 });
  });

  it("makes a wizard draft with reset markers pass the draft schema", () => {
    const wizardDraft = {
      gromacsVersion: "gmx",
      proteinId: "1ABC",
      forceField: "amber94",
      waterModel: "",
      boxType: "cubic",
      boxDistance: 0,
      useGpu: undefined,
    };
    expect(simulationParamsDraftSchema.safeParse(wizardDraft).success).toBe(false);
    expect(simulationParamsDraftSchema.safeParse(cleanSettingsForSave(wizardDraft)).success).toBe(
      true,
    );
  });
});
