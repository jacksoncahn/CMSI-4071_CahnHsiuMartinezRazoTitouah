import { z } from "zod";

// A simulation's status, worked out by the api.simulations view (migration
// 007) from is_complete and the latest run. Users never set it; they act
// through submit, cancel, stop and acknowledge.
//   incomplete  settings not complete
//   ready       complete and not running (never run, or the last run was
//               cancelled, stopped or acknowledged, or the simulation was
//               edited since)
//   queued / running   the latest run is waiting or running
//   finished / failed  the latest run ended that way and is not yet
//                      acknowledged
export const simulationStatusSchema = z.enum([
  "incomplete",
  "ready",
  "queued",
  "running",
  "finished",
  "failed",
]);

// A run's status (api.simulation_runs). cancelled covers both a queued run the
// user cancelled and a running run the user stopped.
export const runStatusSchema = z.enum([
  "queued",
  "running",
  "finished",
  "failed",
  "cancelled",
]);

export const gromacsVersionSchema = z.enum(["gmx", "gmx_mpi"]);

export const forceFieldSchema = z.enum([
  "amber03",
  "amber94",
  "amber96",
  "amber99",
  "amber99sb",
  "amber99sb-ildn",
  "ambergs",
  "charmm27",
  "gromos43a1",
  "gromos43a2",
  "gromos45a3",
  "gromos53a5",
  "gromos53a6",
  "gromos54a7",
  "oplsaa",
]);

export const waterModelSchema = z.enum([
  "SPC216",
  "tip3p",
  "TIPS3P",
  "tip4p",
  "tip4pew",
  "tip5p",
  "tip5pe",
  "spc",
  "spce",
  "None",
]);

export const boxTypeSchema = z.enum([
  "cubic",
  "triclinic",
  "octahedron",
  "dodecahedron",
]);

export const equilibrationOptionsSchema = z.enum([
  "none",
  "nvt",
  "npt",
  "both",
]);

export const bondConstraintsSchema = z.enum(["h-bonds", "all-bonds", "none"]);

export const minimizationAlgorithmSchema = z.enum(["steep", "cg"]);

export const thermostatSchema = z.enum(["V-rescale", "nose-hoover"]);

export const barostatSchema = z.enum(["C-rescale", "Parrinello-Rahman"]);

const forceFieldWaterModelMap: Record<
  z.infer<typeof forceFieldSchema>,
  readonly z.infer<typeof waterModelSchema>[]
> = {
  // The MD Gooey frontend offers amber03 with every water model.
  amber03: waterModelSchema.options,
  amber94: ["None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"],
  amber96: ["None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"],
  amber99: ["None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"],
  amber99sb: ["None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"],
  "amber99sb-ildn": [
    "None",
    "spc",
    "spce",
    "tip3p",
    "tip4p",
    "tip4pew",
    "tip5p",
  ],
  ambergs: ["None", "spc", "spce", "tip3p", "tip4p", "tip4pew", "tip5p"],
  charmm27: ["None", "tip3p", "tip4p", "TIPS3P", "tip5p", "spc", "spce"],
  gromos43a1: ["None", "spc", "spce"],
  gromos43a2: ["None", "spc", "spce"],
  gromos45a3: ["None", "spc", "spce"],
  gromos53a5: ["None", "spc", "spce"],
  gromos53a6: ["None", "spc", "spce"],
  gromos54a7: ["None", "spc", "spce"],
  oplsaa: [
    "None",
    "tip4p",
    "tip4pew",
    "tip3p",
    "tip5p",
    "tip5pe",
    "spc",
    "spce",
  ],
} as const;

// Settings may reach a future job runner, so free-text fields get strict
// formats or length limits. Keep these in sync with the CHECK constraints in
// migrations/003_write_functions.sql.
export const proteinIdSchema = z
  .string()
  .regex(/^[1-9][A-Za-z0-9]{3}$/, "Must be a 4-character PDB ID, e.g. 1ABC");

export const simNameSchema = z
  .string()
  .regex(
    /^[A-Za-z0-9 _.-]{1,100}$/,
    "Use 1-100 letters, numbers, spaces, hyphens, underscores, or periods",
  );

const proteinMetadataSchema = z
  .object({
    entryId: z.string().max(200),
    title: z.string().max(1000).nullable(),
    deposited_atom_count: z.number().int().nullable(),
    experimental_method: z.string().max(200).nullable(),
    molecular_weight: z.number().nullable(),
    pdbx_database_id_DOI: z.string().max(200).nullable(),
    citation_title: z.string().max(1000).nullable(),
    pdbx_keywords: z
      .array(z.string())
      .max(100)
      .refine((keywords) => keywords.join(",").length <= 10000, {
        message: "Keywords are too long",
      }),
    initial_release_date: z.string().max(50).nullable(),
    revision_date: z.string().max(50).nullable(),
  })
  .strict();

// Run settings the .mdp generator reads (migration 006). Defaults and ranges
// are proof-of-concept assumptions from the 2018 GROMACS lysozyme tutorial,
// to be reviewed with Dr. Alavi. Keep them in sync with the column DEFAULTs
// and CHECK constraints in migrations/006_mdp_settings.sql.
export const mdpDefaults = {
  temperatureK: 300,
  pressureBar: 1,
  nvtLengthPs: 100,
  nptLengthPs: 100,
  productionLengthNs: 1,
  frameIntervalPs: 10,
  timeStepFs: 2,
  bondConstraints: "h-bonds",
  minimizationAlgorithm: "steep",
  minimizationForceTolerance: 1000,
  minimizationMaxSteps: 50000,
  thermostat: "V-rescale",
  thermostatTauPs: 0.1,
  barostat: "C-rescale",
  barostatTauPs: 2,
  compressibility: 4.5e-5,
  restrainProtein: true,
  energyIntervalPs: 10,
} as const;

// Production runs on shared hardware are capped at this many MD steps.
export const MAX_PRODUCTION_STEPS = 50_000_000;

const mdpFields = {
  temperatureK: z.number().min(200).max(500),
  pressureBar: z.number().positive().max(1000),
  nvtLengthPs: z.number().positive().max(10000),
  nptLengthPs: z.number().positive().max(10000),
  productionLengthNs: z.number().positive().max(100),
  frameIntervalPs: z.number().min(1).max(1000),
  timeStepFs: z.number().min(0.5).max(2),
  bondConstraints: bondConstraintsSchema,
  minimizationAlgorithm: minimizationAlgorithmSchema,
  minimizationForceTolerance: z.number().min(1).max(100000),
  minimizationMaxSteps: z.number().int().min(1).max(1000000),
  thermostat: thermostatSchema,
  thermostatTauPs: z.number().min(0.01).max(10),
  barostat: barostatSchema,
  barostatTauPs: z.number().min(0.1).max(20),
  compressibility: z.number().positive().max(1e-3),
  restrainProtein: z.boolean(),
  energyIntervalPs: z.number().min(1).max(1000),
  // Optional override; null or missing means the force field's own cutoff.
  cutoffNm: z.number().min(0.8).max(1.6),
};

// For a complete configuration, a missing run setting takes its default,
// matching the database, which fills in the column DEFAULT when a simulation
// is created without it. cutoffNm stays optional.
const mdpCompleteFields = {
  temperatureK: mdpFields.temperatureK.default(mdpDefaults.temperatureK),
  pressureBar: mdpFields.pressureBar.default(mdpDefaults.pressureBar),
  nvtLengthPs: mdpFields.nvtLengthPs.default(mdpDefaults.nvtLengthPs),
  nptLengthPs: mdpFields.nptLengthPs.default(mdpDefaults.nptLengthPs),
  productionLengthNs: mdpFields.productionLengthNs.default(mdpDefaults.productionLengthNs),
  frameIntervalPs: mdpFields.frameIntervalPs.default(mdpDefaults.frameIntervalPs),
  timeStepFs: mdpFields.timeStepFs.default(mdpDefaults.timeStepFs),
  bondConstraints: mdpFields.bondConstraints.default(mdpDefaults.bondConstraints),
  minimizationAlgorithm: mdpFields.minimizationAlgorithm.default(mdpDefaults.minimizationAlgorithm),
  minimizationForceTolerance: mdpFields.minimizationForceTolerance.default(mdpDefaults.minimizationForceTolerance),
  minimizationMaxSteps: mdpFields.minimizationMaxSteps.default(mdpDefaults.minimizationMaxSteps),
  thermostat: mdpFields.thermostat.default(mdpDefaults.thermostat),
  thermostatTauPs: mdpFields.thermostatTauPs.default(mdpDefaults.thermostatTauPs),
  barostat: mdpFields.barostat.default(mdpDefaults.barostat),
  barostatTauPs: mdpFields.barostatTauPs.default(mdpDefaults.barostatTauPs),
  compressibility: mdpFields.compressibility.default(mdpDefaults.compressibility),
  restrainProtein: mdpFields.restrainProtein.default(mdpDefaults.restrainProtein),
  energyIntervalPs: mdpFields.energyIntervalPs.default(mdpDefaults.energyIntervalPs),
  cutoffNm: mdpFields.cutoffNm.nullable().optional(),
};

const simulationParamsFields = {
  gromacsVersion: gromacsVersionSchema,
  proteinId: proteinIdSchema,
  proteinMetadata: proteinMetadataSchema.nullable().optional(),
  cleanProtein: z.boolean(),
  forceField: forceFieldSchema,
  waterModel: waterModelSchema,
  boxType: boxTypeSchema,
  boxDistance: z.number().positive(),
  positiveIon: z.literal("NA"),
  negativeIon: z.literal("CL"),
  solventGroup: z.literal("SOL"),
  ionConcentration: z.number().nullable(),
  neutralizeSystem: z.boolean(),
  useGpu: z.boolean(),
  equilibrationOptions: equilibrationOptionsSchema,
  verificationParams: z
    .object({
      temperature: z.boolean(),
      pressure: z.boolean(),
      system_volume: z.boolean(),
      // Optional so callers that predate the density check still validate;
      // the database stores a missing value as false.
      density: z.boolean().optional(),
    })
    .strict(),
  enableMaxIonsWarning: z.boolean(),
  maxIonWarnings: z.number().int().nullable(),
  enableMaxMinimizationWarning: z.boolean(),
  maxMinimizationWarnings: z.number().int().nullable(),
  enableMaxEquilibrationWarning: z.boolean(),
  maxEquilibrationWarnings: z.number().int().nullable(),
  enableRunSimulationWarning: z.boolean(),
  maxRunSimulationWarnings: z.number().int().nullable(),
  ...mdpFields,
};

// Draft fields may be omitted or null; present values follow the same rules.
function draftShape<T extends Record<string, z.ZodType>>(shape: T) {
  return Object.fromEntries(
    Object.entries(shape).map(([key, schema]) => [
      key,
      schema.nullable().optional(),
    ]),
  ) as { [K in keyof T]: z.ZodOptional<z.ZodNullable<T[K]>> };
}

function checkWaterModel(
  params: {
    forceField?: z.infer<typeof forceFieldSchema> | null;
    waterModel?: z.infer<typeof waterModelSchema> | null;
  },
  context: z.RefinementCtx,
) {
  if (
    params.forceField &&
    params.waterModel &&
    !forceFieldWaterModelMap[params.forceField].includes(params.waterModel)
  ) {
    context.addIssue({
      code: "custom",
      path: ["waterModel"],
      message: `${params.waterModel} is not supported with ${params.forceField}`,
    });
  }
}

// Matches the database's production steps check. Only checked when both
// values are present.
function checkRunLimits(
  params: { productionLengthNs?: number | null; timeStepFs?: number | null },
  context: z.RefinementCtx,
) {
  if (
    typeof params.productionLengthNs === "number" &&
    typeof params.timeStepFs === "number" &&
    (params.productionLengthNs * 1_000_000) / params.timeStepFs > MAX_PRODUCTION_STEPS
  ) {
    context.addIssue({
      code: "custom",
      path: ["productionLengthNs"],
      message: `Production is limited to ${MAX_PRODUCTION_STEPS.toLocaleString("en-US")} steps; shorten it or use a longer time step`,
    });
  }
}

type CheckedSettings = Parameters<typeof checkWaterModel>[0] &
  Parameters<typeof checkRunLimits>[0];

function checkSettings(params: CheckedSettings, context: z.RefinementCtx) {
  checkWaterModel(params, context);
  checkRunLimits(params, context);
}

// Every required setting is filled in; matches is_complete in the database.
// Missing run settings take their defaults (see mdpCompleteFields).
export const simulationParamsSchema = z
  .object({ ...simulationParamsFields, ...mdpCompleteFields })
  .strict()
  .superRefine(checkSettings);

// A saved draft: any subset of settings.
export const simulationParamsDraftSchema = z
  .object(draftShape(simulationParamsFields))
  .strict()
  .superRefine(checkSettings);

// Body for api.create_simulation, sent as { sim_name, settings }.
export const createSimulationSchema = z
  .object({
    simName: simNameSchema,
    simulation_params: simulationParamsDraftSchema,
  })
  .strict();

// changes for api.update_simulation: absent keys stay unchanged, null clears.
export const simulationChangesSchema = z
  .object({
    simName: simNameSchema.optional(),
    ...draftShape(simulationParamsFields),
  })
  .strict()
  .superRefine(checkSettings)
  .refine((changes) => Object.keys(changes).length > 0, {
    message: "At least one change must be supplied",
  });

export const simulationEditSchema = z
  .object({
    expectedVersion: z.number().int().positive(),
    changes: simulationChangesSchema,
  })
  .strict();

export type SimulationParamsInput = z.infer<typeof simulationParamsSchema>;
export type SimulationParamsDraftInput = z.infer<
  typeof simulationParamsDraftSchema
>;
export type CreateSimulationInput = z.infer<typeof createSimulationSchema>;
export type SimulationEditInput = z.infer<typeof simulationEditSchema>;
