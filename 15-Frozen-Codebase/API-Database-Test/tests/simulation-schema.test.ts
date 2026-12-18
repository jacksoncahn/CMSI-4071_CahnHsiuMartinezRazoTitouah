import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  createSimulationSchema,
  simulationEditSchema,
  simulationParamsDraftSchema,
  simulationParamsSchema,
  mdpDefaults,
  runStatusSchema,
  simulationStatusSchema,
  type CreateSimulationInput,
} from "../src/schemas/simulation";

const validSimulation: CreateSimulationInput = {
  simName: "POC simulation",
  simulation_params: {
    gromacsVersion: "gmx",
    proteinId: "1ABC",
    proteinMetadata: null,
    cleanProtein: true,
    forceField: "amber94",
    waterModel: "tip3p",
    boxType: "cubic",
    boxDistance: 1,
    positiveIon: "NA",
    negativeIon: "CL",
    solventGroup: "SOL",
    ionConcentration: null,
    neutralizeSystem: true,
    useGpu: false,
    equilibrationOptions: "none",
    verificationParams: {
      temperature: true,
      pressure: true,
      system_volume: false,
    },
    enableMaxIonsWarning: false,
    maxIonWarnings: null,
    enableMaxMinimizationWarning: false,
    maxMinimizationWarnings: null,
    enableMaxEquilibrationWarning: false,
    maxEquilibrationWarnings: null,
    enableRunSimulationWarning: false,
    maxRunSimulationWarnings: null,
  },
};

describe("createSimulationSchema", () => {
  it("accepts a complete configuration with an allowed force-field/water pair", () => {
    expect(createSimulationSchema.safeParse(validSimulation).success).toBe(true);
  });

  it("accepts drafts with missing or null settings", () => {
    for (const simulation_params of [
      {},
      { gromacsVersion: "gmx", proteinId: "1ABC" },
      { forceField: "amber94", waterModel: null, boxDistance: null },
    ]) {
      expect(
        createSimulationSchema.safeParse({
          simName: "Draft",
          simulation_params,
        }).success,
      ).toBe(true);
    }
  });

  it("still validates settings that a draft does include", () => {
    for (const simulation_params of [
      { proteinId: "nope" },
      { boxDistance: 0 },
      { forceField: "gromos43a1", waterModel: "tip3p" },
      { useGpu: "yes" },
    ]) {
      expect(
        createSimulationSchema.safeParse({
          simName: "Draft",
          simulation_params,
        }).success,
      ).toBe(false);
    }
  });

  it("accepts optional protein metadata when supplied", () => {
    const input = structuredClone(validSimulation);
    input.simulation_params.proteinMetadata = {
      entryId: "1ABC",
      title: null,
      deposited_atom_count: 120,
      experimental_method: "X-RAY DIFFRACTION",
      molecular_weight: 42.5,
      pdbx_database_id_DOI: null,
      citation_title: null,
      pdbx_keywords: ["PROTEIN"],
      initial_release_date: null,
      revision_date: null,
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(true);
  });

  it("requires every setting only for a complete configuration, and rejects incorrect types", () => {
    const { useGpu: _useGpu, ...paramsWithoutGpu } =
      validSimulation.simulation_params;
    const missingField = {
      ...validSimulation,
      simulation_params: paramsWithoutGpu,
    };
    const wrongType = {
      ...validSimulation,
      simulation_params: {
        ...validSimulation.simulation_params,
        boxDistance: "1",
      },
    };

    expect(
      simulationParamsSchema.safeParse(missingField.simulation_params).success,
    ).toBe(false);
    expect(createSimulationSchema.safeParse(missingField).success).toBe(true);
    expect(createSimulationSchema.safeParse(wrongType).success).toBe(false);
  });

  it("requires warning counts to be whole numbers when present", () => {
    const input = {
      ...validSimulation,
      simulation_params: {
        ...validSimulation.simulation_params,
        maxIonWarnings: 1.5,
      },
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(false);
  });

  it("rejects unknown keys rather than silently accepting them", () => {
    const input = {
      ...validSimulation,
      simulation_params: {
        ...validSimulation.simulation_params,
        owner_user_id: "untrusted-owner",
      },
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(false);
  });

  it("rejects a force-field/water-model pair excluded by the source map", () => {
    const input = {
      ...validSimulation,
      simulation_params: {
        ...validSimulation.simulation_params,
        forceField: "gromos43a1",
      },
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(false);
  });

  it("accepts amber03 with any water model, matching the frontend", () => {
    for (const waterModel of ["SPC216", "TIPS3P", "tip5pe", "None"] as const) {
      const input = structuredClone(validSimulation);
      input.simulation_params.forceField = "amber03";
      input.simulation_params.waterModel = waterModel;
      expect(createSimulationSchema.safeParse(input).success).toBe(true);
    }
  });

  it("rejects SPC216 because the source compatibility map pairs it with no force field", () => {
    const input = {
      ...validSimulation,
      simulation_params: {
        ...validSimulation.simulation_params,
        waterModel: "SPC216",
      },
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(false);
  });
});

describe("free-text settings that could reach a script", () => {
  it("accepts 4-character PDB IDs in either case", () => {
    for (const proteinId of ["1ABC", "4hhb", "9Z9z"]) {
      const input = structuredClone(validSimulation);
      input.simulation_params.proteinId = proteinId;
      expect(createSimulationSchema.safeParse(input).success).toBe(true);
    }
  });

  it("rejects protein IDs that are not 4-character PDB IDs", () => {
    for (const proteinId of [
      "",
      "1AB",
      "1ABCD",
      "0ABC",
      "ABCD",
      "1AB-",
      "1ABC; rm -rf /",
      "1A C",
    ]) {
      const input = structuredClone(validSimulation);
      input.simulation_params.proteinId = proteinId;
      expect(createSimulationSchema.safeParse(input).success).toBe(false);
    }
  });

  it("rejects empty, overlong, and control-character simulation names", () => {
    for (const simName of ["", "x".repeat(101), "line\nbreak", "tab\there"]) {
      expect(
        createSimulationSchema.safeParse({ ...validSimulation, simName })
          .success,
      ).toBe(false);
    }
    expect(
      createSimulationSchema.safeParse({
        ...validSimulation,
        simName: "x".repeat(100),
      }).success,
    ).toBe(true);
  });

  it("rejects overlong protein metadata text", () => {
    const input = structuredClone(validSimulation);
    input.simulation_params.proteinMetadata = {
      entryId: "1ABC",
      title: "x".repeat(1001),
      deposited_atom_count: null,
      experimental_method: null,
      molecular_weight: null,
      pdbx_database_id_DOI: null,
      citation_title: null,
      pdbx_keywords: [],
      initial_release_date: null,
      revision_date: null,
    };

    expect(createSimulationSchema.safeParse(input).success).toBe(false);
  });
});

describe("simulationEditSchema", () => {
  it("accepts changes to any setting, including the name", () => {
    for (const changes of [
      { boxType: "triclinic" },
      { boxDistance: 1.5 },
      { simName: "Renamed" },
      { forceField: "charmm27", waterModel: "TIPS3P" },
      { useGpu: true, verificationParams: null },
    ]) {
      expect(
        simulationEditSchema.safeParse({ expectedVersion: 1, changes }).success,
      ).toBe(true);
    }
  });

  it("allows null to clear a setting but not the name", () => {
    expect(
      simulationEditSchema.safeParse({
        expectedVersion: 1,
        changes: { waterModel: null },
      }).success,
    ).toBe(true);
    expect(
      simulationEditSchema.safeParse({
        expectedVersion: 1,
        changes: { simName: null },
      }).success,
    ).toBe(false);
  });

  it("rejects empty changes, invalid versions, unknown keys, and bad values", () => {
    for (const input of [
      { expectedVersion: 1, changes: {} },
      { expectedVersion: 0, changes: { boxType: "cubic" } },
      { expectedVersion: 1, changes: { owner_user_id: "untrusted-owner" } },
      { expectedVersion: 1, changes: { status: "running" } },
      { expectedVersion: 1, changes: { proteinId: "1ABC; ls" } },
      { expectedVersion: 1, changes: { boxDistance: -1 } },
    ]) {
      expect(simulationEditSchema.safeParse(input).success).toBe(false);
    }
  });
});

describe("simulationParamsSchema", () => {
  it("treats a draft as incomplete until every setting is filled in", () => {
    const draft = { gromacsVersion: "gmx", proteinId: "1ABC" };
    expect(simulationParamsDraftSchema.safeParse(draft).success).toBe(true);
    expect(simulationParamsSchema.safeParse(draft).success).toBe(false);
  });

  it("rejects unknown nested verification fields", () => {
    const params = {
      ...validSimulation.simulation_params,
      verificationParams: {
        ...validSimulation.simulation_params.verificationParams,
        ownerId: "untrusted-owner",
      },
    };

    expect(simulationParamsSchema.safeParse(params).success).toBe(false);
  });
});

describe("run settings for .mdp generation", () => {
  const complete = validSimulation.simulation_params;

  it("fills in the defaults for a complete configuration that omits them", () => {
    const parsed = simulationParamsSchema.parse(complete);
    expect(parsed).toMatchObject(mdpDefaults);
    expect(parsed.cutoffNm).toBeUndefined();
  });

  it("accepts every setting chosen explicitly", () => {
    const params = {
      ...complete,
      temperatureK: 310,
      pressureBar: 1.01325,
      nvtLengthPs: 50,
      nptLengthPs: 200,
      productionLengthNs: 10,
      frameIntervalPs: 2,
      timeStepFs: 1,
      bondConstraints: "all-bonds",
      minimizationAlgorithm: "cg",
      minimizationForceTolerance: 100,
      minimizationMaxSteps: 5000,
      thermostat: "nose-hoover",
      thermostatTauPs: 1,
      barostat: "Parrinello-Rahman",
      barostatTauPs: 5,
      compressibility: 4.6e-5,
      restrainProtein: false,
      energyIntervalPs: 1,
      cutoffNm: 1.2,
    };
    expect(simulationParamsSchema.safeParse(params).success).toBe(true);
  });

  it("rejects values outside the allowed ranges and unknown options", () => {
    for (const change of [
      { temperatureK: 100 },
      { temperatureK: 600 },
      { pressureBar: 0 },
      { nvtLengthPs: 0 },
      { nptLengthPs: 20000 },
      { productionLengthNs: 101 },
      { frameIntervalPs: 0.5 },
      { timeStepFs: 4 },
      { bondConstraints: "h-angles" },
      { minimizationAlgorithm: "lbfgs" },
      { minimizationForceTolerance: 0 },
      { minimizationMaxSteps: 10.5 },
      { thermostat: "berendsen" },
      { thermostatTauPs: 0 },
      { barostat: "berendsen" },
      { barostatTauPs: 50 },
      { compressibility: 0 },
      { restrainProtein: "yes" },
      { energyIntervalPs: 0 },
      { cutoffNm: 0.5 },
      { temperatureK: "300" },
    ]) {
      expect(simulationParamsSchema.safeParse({ ...complete, ...change }).success).toBe(false);
      expect(simulationParamsDraftSchema.safeParse(change).success).toBe(false);
    }
  });

  it("caps production at 50 million steps", () => {
    expect(
      simulationParamsSchema.safeParse({ ...complete, productionLengthNs: 100, timeStepFs: 2 })
        .success,
    ).toBe(true);
    const tooLong = simulationParamsSchema.safeParse({
      ...complete,
      productionLengthNs: 100,
      timeStepFs: 1,
    });
    expect(tooLong.success).toBe(false);
    expect(tooLong.error?.issues[0]?.path).toEqual(["productionLengthNs"]);
    // The default 2 fs time step applies when it is omitted.
    expect(simulationParamsSchema.safeParse({ ...complete, productionLengthNs: 100 }).success).toBe(
      true,
    );
    // A draft is only checked when both values are present.
    expect(simulationParamsDraftSchema.safeParse({ productionLengthNs: 100 }).success).toBe(true);
    expect(
      simulationParamsDraftSchema.safeParse({ productionLengthNs: 60, timeStepFs: 1 }).success,
    ).toBe(false);
  });

  it("treats an explicitly cleared run setting as incomplete", () => {
    expect(simulationParamsSchema.safeParse({ ...complete, temperatureK: null }).success).toBe(
      false,
    );
    expect(simulationParamsSchema.safeParse({ ...complete, cutoffNm: null }).success).toBe(true);
    expect(
      simulationEditSchema.safeParse({ expectedVersion: 1, changes: { temperatureK: null } })
        .success,
    ).toBe(true);
  });

  it("accepts the density check as optional", () => {
    const withDensity = {
      ...complete,
      verificationParams: { temperature: true, pressure: true, system_volume: false, density: true },
    };
    expect(simulationParamsSchema.safeParse(withDensity).success).toBe(true);
    expect(simulationParamsSchema.safeParse(complete).success).toBe(true);
    expect(
      simulationParamsSchema.safeParse({
        ...complete,
        verificationParams: { ...withDensity.verificationParams, density: "yes" },
      }).success,
    ).toBe(false);
  });

  it("uses the same defaults as migration 006", () => {
    // Vitest runs from the repository root.
    const migration = readFileSync("migrations/006_mdp_settings.sql", "utf8");
    const columns: Record<keyof typeof mdpDefaults, string> = {
      temperatureK: "temperature_k",
      pressureBar: "pressure_bar",
      nvtLengthPs: "nvt_length_ps",
      nptLengthPs: "npt_length_ps",
      productionLengthNs: "production_length_ns",
      frameIntervalPs: "frame_interval_ps",
      timeStepFs: "time_step_fs",
      bondConstraints: "bond_constraints",
      minimizationAlgorithm: "minimization_algorithm",
      minimizationForceTolerance: "minimization_force_tolerance",
      minimizationMaxSteps: "minimization_max_steps",
      thermostat: "thermostat",
      thermostatTauPs: "thermostat_tau_ps",
      barostat: "barostat",
      barostatTauPs: "barostat_tau_ps",
      compressibility: "compressibility",
      restrainProtein: "restrain_protein",
      energyIntervalPs: "energy_interval_ps",
    };
    for (const [key, column] of Object.entries(columns)) {
      const match = migration.match(new RegExp(`ADD COLUMN ${column} \\w[\\w ]* DEFAULT ('[^']*'|[^\\s,]+)`));
      expect(match, column).not.toBeNull();
      const sqlDefault = match![1].replace(/^'|'$/g, "");
      const expected = mdpDefaults[key as keyof typeof mdpDefaults];
      if (typeof expected === "number") {
        expect(Number(sqlDefault), column).toBe(expected);
      } else {
        expect(sqlDefault, column).toBe(String(expected));
      }
    }
  });
});

describe("status values (migration 007)", () => {
  const migration = readFileSync("migrations/007_daemon_job_runner.sql", "utf8");

  it("run statuses match the simulation_runs CHECK", () => {
    const check = migration.match(/CHECK \(status IN \(([^)]*)\)\)/);
    expect(check, "status CHECK in 007").not.toBeNull();
    const sqlValues = [...check![1].matchAll(/'([^']+)'/g)].map((m) => m[1]);
    expect(sqlValues).toEqual(runStatusSchema.options);
  });

  it("simulation statuses match what the api.simulations view can return", () => {
    const view = migration.slice(migration.indexOf("CREATE VIEW api.simulations"));
    const caseBlock = view.slice(view.indexOf("CASE"), view.indexOf("END AS status"));
    // Literal results plus the run statuses passed through for queued/running
    // and finished/failed.
    const literals = [...caseBlock.matchAll(/THEN '([^']+)'|ELSE '([^']+)'/g)].map((m) => m[1] ?? m[2]);
    const passedThrough = ["queued", "running", "finished", "failed"];
    expect(new Set([...passedThrough, ...literals])).toEqual(new Set(simulationStatusSchema.options));
  });

  it("rejects the old status values", () => {
    for (const old of ["unknown", "complete", "paused"]) {
      expect(simulationStatusSchema.safeParse(old).success, old).toBe(false);
    }
  });
});
