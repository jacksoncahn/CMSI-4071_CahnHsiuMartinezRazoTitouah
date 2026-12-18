import { z } from 'zod'
import { backend } from '.'
import { DataApiError } from './client/data-api'
import type {
  AcknowledgeRunResult as BackendAcknowledgeRunResult,
  CancelSimulationRunResult as BackendCancelSimulationRunResult,
  StopSimulationRunResult as BackendStopSimulationRunResult,
  SubmitSimulationResult as BackendSubmitSimulationResult
} from './client/data-api'
import {
  cleanSettingsForSave,
  diffSettings,
  rowToSimulation,
  versionRowToVersion,
  type SimulationRecord,
  type SimulationRow,
  type SimulationVersionRecord,
  type SimulationVersionRow
} from './client/mapping'
import { simNameSchema, simulationParamsDraftSchema } from './schemas/simulation'
import type { SimulationParamsDraftInput } from './schemas/simulation'

declare const APP_VERSION: string

//frontend save result
export type SaveResult = { id: string; version: number; isComplete: boolean }

export type SubmitSimulationResult = {
  id: string
  runId: number
  version: number
  status: string
}

export type CancelSimulationRunResult = {
  runId: string
  status: 'cancelled'
}

export type StopSimulationRunResult = {
  runId: string
  status: 'running'
  stopRequested: true
}

export type AcknowledgeRunResult = {
  runId: string
  status: 'finished' | 'failed'
  acknowledged: true
}

export class SimulationValidationError extends Error {
  readonly fieldErrors: Record<string, string[]>

  constructor(fieldErrors: Record<string, string[]>) {
    super('Some settings are not valid')
    this.name = 'SimulationValidationError'
    this.fieldErrors = fieldErrors
  }
}

export class SimulationConflictError extends Error {
  constructor() {
    super('This simulation was changed in another tab or device. Reload to see the latest version.')
    this.name = 'SimulationConflictError'
  }
}

type SimulationInput = { simName: string; settings: Record<string, unknown> }

/**
 * Validates a simulation name and settings.
 *
 * @param input - The simulation name and settings to validate.
 * @returns The cleaned and validated simulation name and settings.
 * @throws {SimulationValidationError} If the name or settings are invalid.
 */
function validate(input: SimulationInput): { simName: string; settings: SimulationParamsDraftInput } {
  const fieldErrors: Record<string, string[]> = {}
  const name = simNameSchema.safeParse(input.simName)
  if (!name.success) {
    fieldErrors.simName = name.error.issues.map(issue => issue.message)
  }
  const settings = simulationParamsDraftSchema.safeParse(cleanSettingsForSave(input.settings))
  if (!settings.success) {
    const flattened = z.flattenError(settings.error)
    Object.assign(fieldErrors, flattened.fieldErrors)
    if (flattened.formErrors.length > 0) {
      fieldErrors.settings = flattened.formErrors
    }
  }
  if (!name.success || !settings.success) {
    throw new SimulationValidationError(fieldErrors)
  }
  return { simName: name.data, settings: settings.data }
}

function toSaveResult(result: { id: string; version: number; is_complete: boolean }): SaveResult {
  return { id: result.id, version: result.version, isComplete: result.is_complete }
}

/** Lists all simulations belonging to the signed-in user. */
export async function listSimulations(): Promise<SimulationRecord[]> {
  const rows = await backend.listSimulations<SimulationRow>()
  return rows.map(rowToSimulation)
}

/**
 * Gets a simulation by ID.
 *
 * @param id - The simulation ID.
 * @returns The simulation, or `null` if it does not exist or belongs to another user.
 */
export async function getSimulation(id: string): Promise<SimulationRecord | null> {
  const row = await backend.getSimulation<SimulationRow>(id)
  return row ? rowToSimulation(row) : null
}

/**
 * Lists the saved versions of a simulation, newest first.
 *
 * @param simulationId - The ID of the simulation whose versions to list.
 * @returns The simulation's versions in descending creation order.
 */
export async function listVersions(simulationId: string): Promise<SimulationVersionRecord[]> {
  const rows = await backend.listVersions<SimulationVersionRow>(simulationId)
  return rows.map(versionRowToVersion)
}

/**
 * Creates a simulation as a draft or complete record.
 *
 * @param input - The simulation name and settings to save.
 * @returns The created simulation's ID, version, and completion status.
 * @throws {SimulationValidationError} If the name or settings are invalid. No request is sent in this case.
 */
export async function createSimulation(input: SimulationInput): Promise<SaveResult> {
  const { simName, settings } = validate(input)
  const result = await backend.createSimulation({ simName, settings, scriptGeneratorVersion: APP_VERSION })
  return toSaveResult(result)
}

/**
 * Saves the differences between the last loaded or saved input and the edited input as a new version.
 *
 * @param input - The simulation ID, expected version, saved state, and edited state.
 * @returns The new version's save result, or `null` if nothing changed.
 * @throws {SimulationValidationError} If the edited name or settings are invalid.
 * @throws {SimulationConflictError} If the expected version is out of date.
 */
export async function updateSimulation(input: {
  simulationId: string
  expectedVersion: number
  saved: SimulationInput
  edited: SimulationInput
}): Promise<SaveResult | null> {
  // Validate the full edited settings, not just the changes, so that a new
  // force field is checked against an unchanged water model.
  const edited = validate(input.edited)
  const saved = cleanSettingsForSave(input.saved.settings) as SimulationParamsDraftInput
  const changes: Record<string, unknown> = diffSettings(saved, edited.settings)
  if (edited.simName !== input.saved.simName) {
    changes.simName = edited.simName
  }
  if (Object.keys(changes).length === 0) {
    return null
  }
  try {
    const result = await backend.updateSimulation({
      simulationId: input.simulationId,
      expectedVersion: input.expectedVersion,
      changes,
      scriptGeneratorVersion: APP_VERSION
    })
    return toSaveResult(result)
  } catch (error) {
    if (error instanceof DataApiError && error.status === 409) {
      throw new SimulationConflictError()
    }
    throw error
  }
}

function toSubmitSimulationResult(result: BackendSubmitSimulationResult): SubmitSimulationResult {
  return {
    id: result.id,
    runId: result.run_id,
    version: result.version,
    status: result.status
  }
}

function toCancelSimulationRunResult(result: BackendCancelSimulationRunResult): CancelSimulationRunResult {
  return { runId: result.run_id, status: result.status }
}

function toStopSimulationRunResult(result: BackendStopSimulationRunResult): StopSimulationRunResult {
  return {
    runId: result.run_id,
    status: result.status,
    stopRequested: result.stop_requested
  }
}

function toAcknowledgeRunResult(result: BackendAcknowledgeRunResult): AcknowledgeRunResult {
  return {
    runId: result.run_id,
    status: result.status,
    acknowledged: result.acknowledged
  }
}

/**
 * Submits a complete simulation for execution.
 *
 * @param input - The simulation ID and expected version.
 * @returns The submitted simulation id, run id, version, and status.
 * @throws {SimulationConflictError} If the expected version is out of date.
 */
export async function submitSimulation(input: {
  simulationId: string
  expectedVersion: number
}): Promise<SubmitSimulationResult> {
  try {
    const result = await backend.submitSimulation(input)
    return toSubmitSimulationResult(result)
  } catch (error) {
    if (error instanceof DataApiError && error.status === 409) {
      throw new SimulationConflictError()
    }
    throw error
  }
}

/**
 * Cancels a simulation run.
 *
 * @param runId - The run ID to cancel.
 * @returns The run id and cancelled status.
 */
export async function cancelSimulationRun(runId: string): Promise<CancelSimulationRunResult> {
  const result = await backend.cancelSimulationRun({ runId })
  return toCancelSimulationRunResult(result)
}

/**
 * Requests a stop for a running simulation.
 *
 * @param runId - The run ID to stop.
 * @returns The run id, running status, and stop_requested flag.
 */
export async function stopSimulationRun(runId: string): Promise<StopSimulationRunResult> {
  const result = await backend.stopSimulationRun({ runId })
  return toStopSimulationRunResult(result)
}

/**
 * Acknowledges a finished or failed simulation run.
 *
 * @param runId - The run ID to acknowledge.
 * @returns The run id, status, and acknowledged flag.
 */
export async function acknowledgeRun(runId: string): Promise<AcknowledgeRunResult> {
  const result = await backend.acknowledgeRun({ runId })
  return toAcknowledgeRunResult(result)
}
