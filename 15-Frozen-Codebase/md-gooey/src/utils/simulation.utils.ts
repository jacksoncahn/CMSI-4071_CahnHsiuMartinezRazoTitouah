import { mdpSettingsSchema, type SimulationParamsDraftInput } from '@/lib/backend/schemas/simulation'
import type { ProteinMetadata } from '@/lib/backend/schemas/simulation'

/**
 * Validation rules for each step, given a - {@link SimulationParamsDraftInput}
 * @returns - {@link boolean}
 */
const validators: Record<number, (params: SimulationParamsDraftInput) => boolean> = {
  1: params => Boolean(params.gromacsVersion),
  2: params =>
    Boolean(params?.proteinId?.trim()) &&
    Boolean(params?.proteinMetadata) &&
    params?.proteinMetadata?.entryId.toUpperCase() === params?.proteinId?.trim().toUpperCase(),
  3: params => Boolean(params.forceField) && Boolean(params.waterModel),
  4: params => Boolean(params?.boxDistance) && (params?.boxDistance ?? 0) > 0 && Boolean(params?.boxType),
  5: params =>
    Boolean(params?.positiveIon) &&
    Boolean(params?.negativeIon) &&
    Boolean(params?.solventGroup) &&
    (params?.enableMaxIonsWarning ? params?.maxIonWarnings != null : true),
  6: params => (params?.enableMaxMinimizationWarning ? params.maxMinimizationWarnings != null : true),
  7: params =>
    Boolean(params?.equilibrationOptions) &&
    ((params?.equilibrationOptions === 'nvt' ||
      params?.equilibrationOptions === 'npt' ||
      params?.equilibrationOptions === 'both') &&
    params?.enableMaxEquilibrationWarning
      ? params?.maxEquilibrationWarnings != null
      : true),
  8: () => true,
  9: params => {
    return (
      [
        params.temperatureK,
        params.pressureBar,
        params.nvtLengthPs,
        params.nptLengthPs,
        params.productionLengthNs,
        params.frameIntervalPs,
        params.timeStepFs,
        params.bondConstraints,
        params.minimizationAlgorithm,
        params.minimizationForceTolerance,
        params.minimizationMaxSteps,
        params.thermostat,
        params.thermostatTauPs,
        params.barostat,
        params.barostatTauPs,
        params.compressibility,
        params.restrainProtein,
        params.energyIntervalPs
      ].every(value => value != null) &&
      mdpSettingsSchema.safeParse({
        temperatureK: params.temperatureK,
        pressureBar: params.pressureBar,
        nvtLengthPs: params.nvtLengthPs,
        nptLengthPs: params.nptLengthPs,
        productionLengthNs: params.productionLengthNs,
        frameIntervalPs: params.frameIntervalPs,
        timeStepFs: params.timeStepFs,
        bondConstraints: params.bondConstraints,
        minimizationAlgorithm: params.minimizationAlgorithm,
        minimizationForceTolerance: params.minimizationForceTolerance,
        minimizationMaxSteps: params.minimizationMaxSteps,
        thermostat: params.thermostat,
        thermostatTauPs: params.thermostatTauPs,
        barostat: params.barostat,
        barostatTauPs: params.barostatTauPs,
        compressibility: params.compressibility,
        restrainProtein: params.restrainProtein,
        energyIntervalPs: params.energyIntervalPs,
        cutoffNm: params.cutoffNm
      }).success
    )
  },
  10: params => (params?.enableRunSimulationWarning ? params.maxRunSimulationWarnings != null : true),
  0: () => true,
  11: () => true
}

/**
 * Validation rules for each step
 * Returns true if the step has all required fields filled
 */
export const validateStep = (step: number, simName: string, simulationParams: SimulationParamsDraftInput): boolean => {
  if (step === 0) {
    return Boolean(simName.trim())
  }

  return Boolean(validators[step]?.(simulationParams))
}

/**
 * Validate PDB ID format
 * Format: 4 characters, first is digit, rest are alphanumeric
 */
export const isValidPDBId = (pdbId: string): boolean => {
  if (!pdbId) {
    return false
  }
  const pdbPattern = /^[0-9][A-Za-z0-9]{3}$/
  return pdbPattern.test(pdbId.trim())
}

// PDB LOOKUP UTILITIES

/**
 * Handle PDB lookup logic - fetches metadata and updates simulation state
 * Returns object with status and error for state management in hooks
 */
export const handlePDBLookupLogic = async (
  proteinId: string,
  updateProteinMetadata: (metadata: ProteinMetadata | null) => void
): Promise<{
  status: 'success' | 'not_found' | 'error'
  error: string | null
}> => {
  try {
    const { fetchPDBMetadata } = await import('@/services/rscb')
    const result = await fetchPDBMetadata(proteinId)

    if (result.status === 'success' && result.data) {
      updateProteinMetadata(result.data)
      return { status: 'success', error: null }
    } else if (result.status === 'not_found') {
      updateProteinMetadata(null)
      return {
        status: 'not_found',
        error: `No metadata found for PDB ID ${proteinId}`
      }
    } else if (result.status === 'error') {
      updateProteinMetadata(null)
      return { status: 'error', error: result.message }
    }
  } catch (error) {
    updateProteinMetadata(null)
    return {
      status: 'error',
      error: error instanceof Error ? error.message : 'An unknown error occurred'
    }
  }

  return { status: 'error', error: 'Unknown error occurred' }
}
