import { createContext } from 'react'
import type {
  SimulationParamsDraftInput,
  ForceField,
  WaterModel,
  BoxType,
  PositiveIonType,
  NegativeIonType,
  EquilibrationOptions,
  ProteinMetadata,
  SolventGroup
} from '@/lib/backend/schemas/simulation'
import type { SaveResult } from '@/lib/backend/api'
import type { SimulationRecord } from '@/lib/backend/client/mapping'

interface SimulationContextType {
  previousSnapshot: {
    id?: string
    currentVersion?: number
    simName?: string
    simulation_params?: SimulationParamsDraftInput
  }
  simName: string
  simulationParams: SimulationParamsDraftInput
  updateSimulationParam: <K extends keyof SimulationParamsDraftInput>(
    key: K,
    value: SimulationParamsDraftInput[K]
  ) => void
  createSimulation: () => Promise<SaveResult>
  updateSimulation: () => Promise<SaveResult | null>
  getSimulationById: (id: string) => Promise<SimulationRecord | null>
  updateGromacsVersion: (version: string) => void
  updateSimulationName: (name: string) => void
  updateProteinId: (proteinId: string) => void
  updateCleanProtein: (cleanProtein: boolean) => void
  updateProteinMetadata: (metadata: ProteinMetadata | null) => void
  updateForceField: (forceField: ForceField) => void
  updateWaterModel: (waterModel: WaterModel | null) => void
  updateBoxDistance: (distance: number) => void
  updateBoxType: (boxType: BoxType) => void
  updatePositiveIon: (ion: PositiveIonType) => void
  updateNegativeIon: (ion: NegativeIonType) => void
  updateSolventGroup: (group: SolventGroup) => void
  updateIonConcentration: (concentration: number | null) => void
  updateNeutralizeSystem: (neutralize: boolean) => void
  updateUseGpu: (useGpu: boolean) => void
  updateEquilibration: (equilibration: EquilibrationOptions) => void
  updateVerification: (field: 'temperature' | 'pressure' | 'system_volume' | 'density', value: boolean) => void
  updateEnableMaxIonsWarning: (enabled: boolean) => void
  updateIonMaxWarnings: (maxIonWarnings: number | null) => void
  updateEnableMaxMinimizationWarning: (enabled: boolean) => void
  updateMinimizationMaxWarnings: (maxWarnings: number | null) => void
  updateEnableMaxEquilibrationWarning: (enabled: boolean) => void
  updateMaxEquilibrationWarnings: (maxWarnings: number | null) => void
  updateEnableRunSimulationWarning: (enabled: boolean) => void
  updateMaxRunSimulationWarnings: (maxWarnings: number | null) => void
  completeSimulation: () => void
  resetSimulation: () => void
}

export const SimulationContext = createContext<SimulationContextType | undefined>(undefined)
