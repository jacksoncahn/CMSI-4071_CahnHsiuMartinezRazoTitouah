import { z } from 'zod'

export const simulationStatusSchema = z.enum([
  'incomplete',
  'ready',
  'queued',
  'running',
  'finished',
  'failed'
])

export const gromacsVersionSchema = z.enum(['gmx', 'gmx_mpi'])

export const forceFieldSchema = z.enum([
  'amber03',
  'amber94',
  'amber96',
  'amber99',
  'amber99sb',
  'amber99sb-ildn',
  'ambergs',
  'charmm27',
  'gromos43a1',
  'gromos43a2',
  'gromos45a3',
  'gromos53a5',
  'gromos53a6',
  'gromos54a7',
  'oplsaa'
])

export const waterModelSchema = z.enum([
  'SPC216',
  'tip3p',
  'TIPS3P',
  'tip4p',
  'tip4pew',
  'tip5p',
  'tip5pe',
  'spc',
  'spce',
  'None'
])

export const boxTypeSchema = z.enum(['cubic', 'triclinic', 'octahedron', 'dodecahedron'])

export const equilibrationOptionsSchema = z.enum(['none', 'nvt', 'npt', 'both'])

//also used for step nine
export const bondConstraintsSchema = z.enum(['h-bonds', 'all-bonds', 'none'])

//also used for step nine
export const minimizationAlgorithmSchema = z.enum(['steep', 'cg'])

//also used for step nine
export const thermostatSchema = z.enum(['V-rescale', 'nose-hoover'])

//also used for step nine
export const barostatSchema = z.enum(['C-rescale', 'Parrinello-Rahman'])

//used in checkWaterModel / UI to make sure the selected water model is usable with the selected forcefield
export const forceFieldWaterModelMap: Record<
  z.infer<typeof forceFieldSchema>,
  readonly z.infer<typeof waterModelSchema>[]
> = {
  amber03: waterModelSchema.options,
  amber94: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'),
  amber96: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'),
  amber99: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'),
  amber99sb: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'),
  'amber99sb-ildn': waterModelSchema.options.filter(
    model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'
  ),
  ambergs: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P' && model !== 'tip5pe'),
  charmm27: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'tip5pe' && model !== 'tip4pew'),
  gromos43a1: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  gromos43a2: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  gromos45a3: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  gromos53a5: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  gromos53a6: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  gromos54a7: waterModelSchema.options.filter(model => ['None', 'spc', 'spce'].includes(model)),
  oplsaa: waterModelSchema.options.filter(model => model !== 'SPC216' && model !== 'TIPS3P')
} as const

/** GROMACS `-cs` coordinate file for each water model. */
export const waterModelCoordinateTemplates: Record<z.infer<typeof waterModelSchema>, string> = {
  tip3p: 'spc216.gro',
  TIPS3P: 'spc216.gro',
  spc: 'spc216.gro',
  spce: 'spc216.gro',
  SPC216: 'spc216.gro',
  tip4p: 'tip4p.gro',
  tip4pew: 'tip4p.gro',
  tip5p: 'tip5p.gro',
  tip5pe: 'tip5p.gro',
  None: ''
}

//schemas so free-text fields get strict formats and length limits.
//These should be kept in sync with the CHECK constraints in the database to avoid failed writes.
export const proteinIdSchema = z.string().regex(/^[1-9][A-Za-z0-9]{3}$/, 'Must be a 4-character PDB ID, e.g. 1ABC')

export const simNameSchema = z
  .string()
  .regex(/^[A-Za-z0-9 _.-]{1,100}$/, 'Use 1-100 letters, numbers, spaces, hyphens, underscores, or periods')

export const proteinMetadataSchema = z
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
      .refine(keywords => keywords.join(',').length <= 10000, {
        message: 'Keywords are too long'
      }),
    initial_release_date: z.string().max(50).nullable(),
    revision_date: z.string().max(50).nullable()
  })
  .strict()

export const positiveIonSchema = z.literal('NA')
export const negativeIonSchema = z.literal('CL')
export const solventGroupSchema = z.literal('SOL')

export const verificationParamsSchema = z
  .object({
    temperature: z.boolean(),
    pressure: z.boolean(),
    system_volume: z.boolean(),
    density: z.boolean().optional()
  })
  .strict()

//defaults on the frontend are redundant, need to remove this
export const mdpDefaults = {
  temperatureK: 300,
  pressureBar: 1,
  nvtLengthPs: 100,
  nptLengthPs: 100,
  productionLengthNs: 1,
  frameIntervalPs: 10,
  timeStepFs: 2,
  bondConstraints: 'h-bonds',
  minimizationAlgorithm: 'steep',
  minimizationForceTolerance: 1000,
  minimizationMaxSteps: 50000,
  thermostat: 'V-rescale',
  thermostatTauPs: 0.1,
  barostat: 'C-rescale',
  barostatTauPs: 2,
  compressibility: 4.5e-5,
  restrainProtein: true,
  energyIntervalPs: 10
} as const

// Production runs on shared hardware are capped at this many MD steps.
export const MAX_PRODUCTION_STEPS = 50_000_000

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
  cutoffNm: z.number().min(0.8).max(1.6)
}

// For a complete configuration, a missing run setting takes its default,
// matching the database, which fills in the column DEFAULT when a simulation
// is created without it (which is always, at first, because simulations are created as soon as the user enters a name). cutoffNm stays optional.
//defaults on the frontend are redundant, need to remove this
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
  cutoffNm: mdpFields.cutoffNm.nullable().optional()
}

const simulationParamsFields = {
  gromacsVersion: gromacsVersionSchema,
  proteinId: proteinIdSchema,
  proteinMetadata: proteinMetadataSchema.nullable().optional(),
  cleanProtein: z.boolean(),
  forceField: forceFieldSchema,
  waterModel: waterModelSchema,
  boxType: boxTypeSchema,
  boxDistance: z.number().positive(),
  positiveIon: positiveIonSchema,
  negativeIon: negativeIonSchema,
  solventGroup: solventGroupSchema,
  ionConcentration: z.number().nullable(),
  neutralizeSystem: z.boolean(),
  useGpu: z.boolean(),
  equilibrationOptions: equilibrationOptionsSchema,
  verificationParams: verificationParamsSchema,
  enableMaxIonsWarning: z.boolean(),
  maxIonWarnings: z.number().int().nullable(),
  enableMaxMinimizationWarning: z.boolean(),
  maxMinimizationWarnings: z.number().int().nullable(),
  enableMaxEquilibrationWarning: z.boolean(),
  maxEquilibrationWarnings: z.number().int().nullable(),
  enableRunSimulationWarning: z.boolean(),
  maxRunSimulationWarnings: z.number().int().nullable(),
  ...mdpFields
}

// Converts simulationParamsFields into nullable optional fields for draft and update schemas.
function draftShape<T extends Record<string, z.ZodType>>(shape: T) {
  return Object.fromEntries(Object.entries(shape).map(([key, schema]) => [key, schema.nullable().optional()])) as {
    [K in keyof T]: z.ZodOptional<z.ZodNullable<T[K]>>
  }
}

// Checks forceField against forceFieldWaterModelMap through checkSettings.
function checkWaterModel(
  params: {
    forceField?: z.infer<typeof forceFieldSchema> | null
    waterModel?: z.infer<typeof waterModelSchema> | null
  },
  context: z.RefinementCtx
) {
  if (
    params.forceField &&
    params.waterModel &&
    !forceFieldWaterModelMap[params.forceField].includes(params.waterModel)
  ) {
    context.addIssue({
      code: 'custom',
      path: ['waterModel'],
      message: `${params.waterModel} is not supported with ${params.forceField}`
    })
  }
}

// Matches the database's production-step limit for MDP and simulation schemas.
function checkRunLimits(
  params: { productionLengthNs?: number | null; timeStepFs?: number | null },
  context: z.RefinementCtx
) {
  if (
    typeof params.productionLengthNs === 'number' &&
    typeof params.timeStepFs === 'number' &&
    (params.productionLengthNs * 1_000_000) / params.timeStepFs > MAX_PRODUCTION_STEPS
  ) {
    context.addIssue({
      code: 'custom',
      path: ['productionLengthNs'],
      message: `Production is limited to ${MAX_PRODUCTION_STEPS.toLocaleString('en-US')} steps; shorten it or use a longer time step`
    })
  }
}

// Derived parameter shape shared by checkWaterModel and checkRunLimits.
type CheckedSettings = Parameters<typeof checkWaterModel>[0] & Parameters<typeof checkRunLimits>[0]

// Calls both cross-field checks for complete, draft, and change schemas.
function checkSettings(params: CheckedSettings, context: z.RefinementCtx) {
  checkWaterModel(params, context)
  checkRunLimits(params, context)
}

// Validates complete MDP fields and applies checkRunLimits directly.
export const mdpSettingsSchema = z.object(mdpCompleteFields).strict().superRefine(checkRunLimits)

// Validates complete settings and produces SimulationParamsInput with MDP defaults.
export const simulationParamsSchema = z
  .object({ ...simulationParamsFields, ...mdpCompleteFields })
  .strict()
  .superRefine(checkSettings)

// Validates draft settings and produces SimulationParamsDraftInput.
export const simulationParamsDraftSchema = z
  .object(draftShape(simulationParamsFields))
  .strict()
  .superRefine(checkSettings)

// Validates create_simulation bodies and produces CreateSimulationInput.
export const createSimulationSchema = z
  .object({
    simName: simNameSchema,
    simulation_params: simulationParamsDraftSchema
  })
  .strict()

// Validates update_simulation changes; absent fields stay unchanged and null clears values.
export const simulationChangesSchema = z
  .object({
    simName: simNameSchema.optional(),
    ...draftShape(simulationParamsFields)
  })
  .strict()
  .superRefine(checkSettings)
  .refine(changes => Object.keys(changes).length > 0, {
    message: 'At least one change must be supplied'
  })

// Validates edit requests with a version and changes, producing SimulationEditInput.
export const simulationEditSchema = z
  .object({
    expectedVersion: z.number().int().positive(),
    changes: simulationChangesSchema
  })
  .strict()

//THE FOLLOWING ARE THE MAIN EXPORTS OF THIS FILE

/** Validated, complete simulation settings with required fields and MDP defaults. */
export type SimulationParamsInput = z.infer<typeof simulationParamsSchema>

/** Validated saved or in-progress settings; fields may be omitted or null. */
export type SimulationParamsDraftInput = z.infer<typeof simulationParamsDraftSchema>

/** Validated request payload for creating a simulation draft or complete simulation. */
export type CreateSimulationInput = z.infer<typeof createSimulationSchema>

/** Validated edit payload containing an expected version and settings changes. */
export type SimulationEditInput = z.infer<typeof simulationEditSchema>

export type SimulationStatus = z.infer<typeof simulationStatusSchema>
export type GromacsVersion = z.infer<typeof gromacsVersionSchema>
export type ForceField = z.infer<typeof forceFieldSchema>
export type WaterModel = z.infer<typeof waterModelSchema>
export type BoxType = z.infer<typeof boxTypeSchema>
export type EquilibrationOptions = z.infer<typeof equilibrationOptionsSchema>
export type PositiveIonType = z.infer<typeof positiveIonSchema>
export type NegativeIonType = z.infer<typeof negativeIonSchema>
export type SolventGroup = z.infer<typeof solventGroupSchema>
export type VerificationParams = z.infer<typeof verificationParamsSchema>
export type ProteinMetadata = z.infer<typeof proteinMetadataSchema>
